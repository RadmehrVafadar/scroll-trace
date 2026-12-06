import base64
import hashlib
import json
import struct
import tempfile
import unittest
from html.parser import HTMLParser
from itertools import pairwise
from pathlib import Path
from unittest.mock import patch

import build
import detector
from texture import TextureDetector


class EmbeddedData(HTMLParser):
    def __init__(self):
        super().__init__()
        self.reading = False
        self.data = None

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.reading = dict(attrs).get("id") == "replay-data"

    def handle_data(self, text):
        if self.reading:
            self.data = json.loads(text)

    def handle_endtag(self, tag):
        if tag == "script":
            self.reading = False


class DetectorTests(unittest.TestCase):
    def test_texture_border_boxes_on_uniform_ct(self):
        shape = (3, 4, 5)
        texture = TextureDetector(bytes([128]) * 60, shape)
        self.assertEqual(texture.sums[-1], 60 * 128)
        for a, b in ((0, 0), (0, 1), (1, 0)):
            self.assertEqual(
                texture.score(0, 1, a, b), texture.score(2, 4, a + 2, b + 2)
            )
        self.assertEqual(texture.score(0, 1, 0, 2), 0.0)
        with self.assertRaises(ValueError):
            texture.score(0, 0, 0, 1)

    def test_persistent_gap_and_local_only_dip(self):
        depth, height, width = 64, 8, 70
        shape = (depth, height, width)
        volume = bytearray([160]) * (depth * height * width)
        for z in range(depth):
            start = (z * height + 3) * width
            volume[start : start + width] = bytes([80]) * width
        self.assertEqual(detector.gap_score(volume, shape, 32, 32, 2, 5), 50)
        self.assertEqual(detector.gap_score(volume, shape, 32, 32, 5, 2), 50)
        self.assertEqual(detector.gap_score(volume, shape, 32, 32, 2, 3), 0)
        volume[:] = bytes([160]) * len(volume)
        center = (32 * height + 3) * width + 31
        volume[center : center + 2] = bytes([80, 80])
        self.assertEqual(detector.gap_score(volume, shape, 32, 32, 2, 5), 0)

    def test_out_of_bounds_rays_do_not_duplicate_edge_evidence(self):
        self.assertEqual(
            detector.gap_score(bytes([200, 1, 200]) * 3, (1, 3, 3), 0, 1, 0, 2), 0
        )

    def test_uniform_ct_preserves_seed_including_borders(self):
        plane = [bytes([180] * 14) for _ in range(12)]
        for y in [0, 5, 11]:
            self.assertEqual(detector.track(plane, 2, 13, y), [y] * 12)
        self.assertEqual(detector.track(plane, 0, 0, 0), [0])

    def test_bright_band_wins_and_steps_are_bounded(self):
        plane = [bytes([220 if 5 <= y <= 7 else 20] * 15) for y in range(20)]
        path = detector.track(plane, 0, 14, 2)
        self.assertEqual(path, [2] + [6] * 14)
        self.assertEqual(detector.step_sizes(path), [0, 4] + [0] * 13)
        self.assertEqual(detector.step_sizes([]), [])

    def test_invalid_seed_and_inconsistent_row_width(self):
        for plane, start, stop, seed in [
            ([], 0, 1, 0),
            ([b"12"], 1, 0, 0),
            ([b"12"], 0, 1, 1),
            ([b"12", b"7"], 0, 1, 0),
        ]:
            with self.assertRaises(ValueError):
                detector.track(plane, start, stop, seed)

    def test_classification_including_equal_cutoff_and_missing_mask(self):
        for before, after, step, expected in [
            (7, 8, 6, "caught"),
            (7, 8, 5, "missed"),
            (7, 7, 6, "false_alarm"),
            (7, 7, 5, "same_sheet"),
            (0, 7, 8, "unlabeled"),
            (7, 0, 8, "unlabeled"),
        ]:
            self.assertEqual(detector.classify(before, after, step, 6), expected)

    def test_bad_cache_is_rejected_before_decoding(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            (cache / f"{build.CUBE}_mask.nrrd").write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
                build.cube_bytes(cache, "mask", True)
            with self.assertRaises(FileNotFoundError):
                build.cube_bytes(cache, "volume", True)


class PublishedCaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cache = build.ROOT / ".scan-cache"
        if not (build.ROOT / "replay.html").exists():
            raise unittest.SkipTest("Run python build.py to check the real CT cases.")
        parser = EmbeddedData()
        parser.feed((build.ROOT / "replay.html").read_text(encoding="utf-8"))
        cls.payload = parser.data

    def test_test_b_catches_zero_and_one_pixel_crossings_with_false_alarm_budget(self):
        region = next(
            r for r in self.payload["regions"] if r["cube"] == "10192_03792_03792"
        )
        counts = region["counts"]["combined"]
        self.assertLess(counts["fp"] / (counts["tn"] + counts["fp"]), 0.01)
        self.assertEqual([c["tp"] for c in region["combined_by_small_step"]], [22, 13])
        caught_sizes = {
            c["steps"][c["focus"] - c["start"]]
            for c in self.payload["cases"]
            if c["cube"] == region["cube"] and c["verdict"] == "caught"
        }
        self.assertTrue(
            {0, 1} <= caught_sizes,
            f"Test B crossing sizes caught in replay: {caught_sizes}",
        )

    def test_default_detector_recognizes_both_crossings_and_rejects_same_sheet(self):
        expected = {
            "Abrupt crossing": "caught",
            "Close layers": "caught",
            "Same sheet": "same_sheet",
        }
        for case in self.payload["cases"][:3]:
            with self.subTest(case=case["title"]):
                self.assertEqual(case["verdict"], expected[case["title"]])

    def test_default_outcomes_and_sheet_identity_over_the_whole_trace(self):
        expected = [
            (204, 129, 242, 241, 10, 42.20, "caught", "caught"),
            (36, 45, 246, 247, 4, 17.14, "missed", "caught"),
            (192, 164, 248, 248, 8, 5.71, "false_alarm", "same_sheet"),
            (20, 85, 148, 147, 4, 13.00, "missed", "caught"),
            (20, 71, 36, 140, 1, 0.00, "missed", "caught"),
            (68, 85, 37, 38, 0, 0.00, "missed", "caught"),
            (28, 34, 380, 379, 0, 0.00, "missed", "missed"),
            (4, 53, 368, 368, 1, 0.00, "same_sheet", "false_alarm"),
            (68, 44, 57, 55, 1, 0.00, "missed", "caught"),
        ]
        self.assertEqual(len(self.payload["cases"]), len(expected))
        self.assertEqual(self.payload["threshold"], 6)
        self.assertEqual(self.payload["gapThreshold"], 10)
        self.assertEqual(self.payload["textureThreshold"], 63)
        self.assertEqual(
            [c["textures"][c["focus"] - c["start"]] for c in self.payload["cases"]],
            [0, 0, 0, 0, 82.93, 83.88, 2.78, 81.77, 68.93],
        )
        for c, (section, column, before, after, step, gap, baseline, verdict) in zip(
            self.payload["cases"], expected
        ):
            i = column - c["start"]
            self.assertEqual(
                (
                    c["section"],
                    c["focus"],
                    c["steps"][i],
                    c["gaps"][i],
                    c["baselineVerdict"],
                    c["verdict"],
                ),
                (section, column, step, gap, baseline, verdict),
            )
            self.assertEqual(set(c["labels"][:i]), {before})
            self.assertEqual(set(c["labels"][i:]), {after})
            self.assertEqual(c["steps"], detector.step_sizes(c["ys"]))
            for key in ["image", "mask"]:
                raw = base64.b64decode(c[key].split(",", 1)[1], validate=True)
                self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")
                self.assertEqual(struct.unpack(">2I", raw[16:24]), (256, 256))

    def test_heldout_report_uses_disjoint_regions_and_accounts_for_every_step(self):
        regions = self.payload["regions"]
        self.assertEqual(
            regions,
            json.loads((build.ROOT / "docs/texture-results.json").read_text())[
                "regions"
            ],
        )
        origins = sorted(
            int(c.split("_")[0]) for c in [build.CUBE, *(r["cube"] for r in regions)]
        )
        self.assertTrue(all(b - a >= build.SIZE for a, b in pairwise(origins)))
        self.assertEqual(list(build.FRESH), self.payload["fresh"])
        historical = json.loads(
            (build.ROOT / "docs/validation-results.json").read_bytes()
        )
        for old, new in zip(historical["regions"], regions):
            for key in (
                "cube",
                "crossings_by_step_px",
                "paired",
                "scored",
                "unlabeled",
                "duplicates",
            ):
                self.assertEqual(old[key], new[key])
            for name in ("step", "gap"):
                self.assertEqual(old["counts"][name], new["counts"][name])
        for r in regions:
            self.assertEqual(r["scored"] + r["unlabeled"] + r["duplicates"], 2048 * 59)
            for counts in r["counts"].values():
                self.assertEqual(sum(counts.values()), r["scored"])
                self.assertEqual(
                    counts["tp"] + counts["fn"], sum(r["crossings_by_step_px"])
                )
            gap, combined = r["counts"]["gap"], r["counts"]["combined"]
            small = r["combined_by_small_step"]
            self.assertEqual(
                [c["tp"] + c["fn"] for c in small], r["crossings_by_step_px"][:2]
            )
            for key in ("tp", "fp"):
                self.assertEqual(combined[key] - gap[key], sum(c[key] for c in small))

    def test_every_path_point_against_source_mask_and_offline_rebuild(self):
        if not (self.cache / f"{build.CUBE}_mask.nrrd").exists():
            self.skipTest(
                "The original source cube is required for an independent rebuild."
            )
        masks = {}
        for c in self.payload["cases"]:
            if c["cube"] not in masks:
                raw = build.cube_bytes(self.cache, "mask", True, c["cube"])
                masks[c["cube"]] = build.unpack_nrrd(raw, "mask")
            mask = masks[c["cube"]]
            for i, y in enumerate(c["ys"]):
                voxel = (c["section"] * 256 + y) * 256 + c["start"] + i
                self.assertEqual(
                    struct.unpack_from("<H", mask, 2 * voxel)[0], c["labels"][i]
                )
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("urllib.request.urlopen") as network,
        ):
            output = Path(directory) / "copy.html"
            build.build(self.cache, output, True)
            network.assert_not_called()
            self.assertEqual(
                hashlib.sha256(output.read_bytes()).digest(),
                hashlib.sha256((build.ROOT / "replay.html").read_bytes()).digest(),
            )
