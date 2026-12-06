import gzip
import json
import struct
import unittest
from itertools import pairwise
from pathlib import Path
from unittest.mock import patch

import evaluate
import scan_data
from continuation import ContinuationDetector
from detector import track
from texture import TEXTURE_THRESHOLD, TextureDetector


class ContinuationTests(unittest.TestCase):
    def test_native_ct_storage_maps_to_the_trackers_uint8_scale(self):
        def nrrd(kind, payload):
            header = f"sizes: 2 2 2\ntype: {kind}\nencoding: gzip\nendian: little\n\n"
            return header.encode() + gzip.compress(payload)

        values = (0, 255, 256, 257, 32767, 32768, 65534, 65535)
        words = struct.pack("<8H", *values)
        expected = bytes(v >> 8 for v in values)
        with patch.object(scan_data, "SIZE", 2):
            for word_type in ("uint16", "unsigned short"):
                with self.subTest(word_type=word_type):
                    self.assertEqual(
                        scan_data.unpack_nrrd(nrrd(word_type, words), "volume"),
                        expected,
                    )
                    self.assertEqual(
                        scan_data.unpack_nrrd(nrrd(word_type, words), "mask"), words
                    )
            self.assertEqual(
                scan_data.unpack_nrrd(nrrd("unsigned char", expected), "volume"),
                expected,
            )
            with self.assertRaises(ValueError):
                scan_data.unpack_nrrd(nrrd("uint16", words[:-1]), "volume")

    def test_sustained_split_and_complete_bands(self):
        # Two initially touching bright bands diverge onto distinct ridges along z.
        shape = (9, 21, 2)
        volume = bytearray([20]) * (9 * 21 * 2)
        for z in range(9):
            for x, center in enumerate((10 - min(z, 6), 10 + min(z, 6))):
                for y in range(center - 1, center + 2):
                    volume[(z * 21 + y) * 2 + x] = 200
        probe = ContinuationDetector(volume, shape)
        self.assertEqual(probe.trough(0, 1, 10, 10), 90)
        self.assertTrue(probe.alert(0, 1, 10, 10, 25))
        # Only two sections of evidence exist in either direction.
        short = ContinuationDetector(volume[: 5 * 21 * 2], (5, 21, 2))
        self.assertEqual(short.trough(2, 1, 10, 10), 0)
        self.assertEqual(
            ContinuationDetector(bytes([128]) * len(volume), shape).trough(
                0, 1, 10, 10
            ),
            0,
        )
        reverse = b"".join(volume[i : i + 42] for i in range(8 * 42, -1, -42))
        self.assertEqual(ContinuationDetector(reverse, shape).trough(8, 1, 10, 10), 90)

    def test_cutoffs_are_inclusive(self):
        probe = ContinuationDetector(bytes(9), (1, 3, 3))
        for texture, trough, expected in (
            (24.99, 100, False),
            (25, 55, True),
            (74.99, 54.99, False),
            (75, 0, True),
        ):
            with patch.object(probe, "trough", return_value=trough):
                self.assertEqual(probe.alert(0, 1, 0, 1, texture), expected)
                self.assertFalse(probe.alert(0, 1, 0, 2, texture))

    def test_two_previously_missed_tracker_steps(self):
        cache = Path(__file__).resolve().parents[1] / ".scan-cache"
        for cube, z, x, a, b, expected_score in (
            (evaluate.FRESH[0], 68, 29, 237, 236, 34.58),
            (evaluate.FRESH[1], 108, 206, 140, 140, 27.58),
        ):
            with self.subTest(cube=cube):
                if any(
                    not (cache / f"{cube}_{k}.nrrd").exists()
                    for k in ("volume", "mask")
                ):
                    self.skipTest(
                        "Build the replay to reproduce the C and D crossings."
                    )
                ct, mask = (
                    scan_data.unpack_nrrd(
                        scan_data.cube_bytes(cache, kind, True, cube), kind
                    )
                    for kind in ("volume", "mask")
                )
                plane = struct.unpack_from("<65536H", mask, z * 256**2 * 2)
                before, after = plane[a * 256 + x - 1], plane[b * 256 + x]
                self.assertTrue(before and after)
                self.assertNotEqual(before, after)
                section = [
                    ct[(z * 256 + y) * 256 : (z * 256 + y + 1) * 256]
                    for y in range(256)
                ]
                start = x // 64 * 64
                self.assertTrue(
                    any(
                        track(section, start, x, seed)[-2:] == [a, b]
                        for seed in evaluate.SEEDS
                    )
                )
                score = TextureDetector(ct, evaluate.SHAPE).score(z, x, a, b)
                self.assertEqual(score, expected_score)
                self.assertLess(score, TEXTURE_THRESHOLD)
                self.assertTrue(
                    ContinuationDetector(ct, evaluate.SHAPE).alert(z, x, a, b, score)
                )

    def test_published_holdout_is_disjoint_and_accounts_for_every_alarm(self):
        report = json.loads(
            (scan_data.ROOT / "docs/continuation-results.json").read_bytes()
        )
        self.assertEqual(
            report["development"], [scan_data.CUBE, *evaluate.HOLDOUTS, *evaluate.FRESH]
        )
        self.assertEqual(report["fresh"], list(evaluate.CONTINUATION_HOLDOUTS))
        cubes = report["development"] + report["fresh"]
        self.assertEqual([r["cube"] for r in report["regions"]], cubes)
        origins = sorted(int(c.split("_")[0]) for c in cubes)
        self.assertTrue(all(b - a >= scan_data.SIZE for a, b in pairwise(origins)))
        for r in report["regions"]:
            old, new = r["counts"]["combined"], r["counts"]["continuation"]
            paired = r["continuation_vs_combined"]
            self.assertEqual(
                r["scored"] + r["unlabeled"] + r["duplicates"], r["traces"] * 59
            )
            self.assertEqual(sum(new.values()), r["scored"])
            self.assertEqual(
                new["tp"] - old["tp"], paired["rescued"] - paired["new_misses"]
            )
            self.assertEqual(
                new["fp"] - old["fp"],
                paired["new_false_alarms"] - paired["avoided_false_alarms"],
            )
            for size, small in enumerate(r["continuation_by_small_step"]):
                self.assertEqual(
                    sum(small.values()), sum(r["combined_by_small_step"][size].values())
                )
                self.assertEqual(
                    small["tp"] + small["fn"], r["crossings_by_step_px"][size]
                )
            for outcome in ("tp", "fp"):
                self.assertEqual(
                    new[outcome] - r["counts"]["gap"][outcome],
                    sum(s[outcome] for s in r["continuation_by_small_step"]),
                )
        fresh = [r for r in report["regions"] if r["cube"] in report["fresh"]]
        self.assertEqual(
            report["fresh_comparison"], evaluate.continuation_summary(fresh)
        )
        self.assertEqual(
            report["fresh_comparison"],
            {
                "small_crossings": 109,
                "same_sheet_steps": 105826,
                "combined": {"small_caught": 0, "false_alarms": 869},
                "continuation": {"small_caught": 0, "false_alarms": 851},
                "meets_criterion": False,
            },
        )
