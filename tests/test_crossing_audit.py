import csv
import hashlib
import json
import unittest
from statistics import median

from crossing_audit import (
    DEVELOPMENT,
    FREEZE_PATH,
    FRESH_I,
    Edge,
    Region,
    fit_thresholds,
    flank_alert,
    flank_profile,
    rank_rows,
)
from evaluate import FRESH, HOLDOUTS
from scan_data import CUBE, ROOT, SIZE


class CrossingAuditTests(unittest.TestCase):
    def test_profile_tracks_each_endpoint_and_clips_at_section_border(self):
        shape = (2, 10, 2)
        volume = bytes(
            20 * z + 2 * y + x for z in range(2) for y in range(10) for x in range(2)
        )
        # At z=0 the first plane occurs twice. The two centers occupy different rows.
        self.assertEqual(flank_profile(volume, shape, 0, 1, 4, 5), (97, 145))
        self.assertEqual(flank_profile(volume, shape, 0, 1, 0, 0), (43, 91))

    def test_either_ct_signal_requires_a_nearly_as_bright_flank(self):
        rule = {"min_texture": 81, "min_trough_percent": 75}
        for texture, ridge, expected in (
            (81, 0, True),
            (0, 75, True),
            (80.99, 74.99, False),
        ):
            self.assertEqual(flank_alert(200, 190, texture, ridge, rule), expected)
            self.assertFalse(flank_alert(200, 189, texture, ridge, rule))
        self.assertFalse(flank_alert(0, 0, 100, 100, rule))

    def test_rank_includes_unlabeled_ties_and_only_charges_labeled_same_sheet(self):
        def edge(i, before, after, score):
            return Edge(1, i, 8, 8, before, after, 81, score, 100, 100)

        region = Region(
            "test",
            [
                edge(1, 0, 0, 90),
                edge(2, 2, 2, 80),
                edge(3, 2, 3, 70),
                edge(4, 2, 2, 70),
            ],
            {},
        )
        rule = {
            "previous_upper_tail_ppm": 500_000,
            "min_texture": 81,
            "min_trough_percent": 75,
        }
        crossing, false_alarm = rank_rows(region, rule)
        self.assertEqual(
            (crossing["ridge_rank_first"], crossing["ridge_rank_last"]), (3, 4)
        )
        self.assertEqual(crossing["same_sheet_at_or_above_ridge"], 2)
        self.assertEqual(false_alarm["column"], 2)
        self.assertFalse(crossing["percentile_alert"])
        self.assertTrue(crossing["flank_alert"])

    def test_fit_charges_the_union_and_ignores_unreviewed_edges(self):
        def edge(a, b, texture, ridge):
            return Edge(0, 8, 3, 3, a, b, texture, ridge, 6, 6)

        edges = [
            edge(1, 2, 81.23, 20),
            edge(2, 3, 5, 75.28),
            edge(1, 1, 83, 79),
            edge(1, 1, 20, 25),
            edge(0, 0, 99, 99),
        ]
        regions = [Region(str(i), edges, {}) for i in range(4)]
        self.assertEqual(fit_thresholds(regions, [2, 1, 1]), (81, 75))
        self.assertEqual(fit_thresholds(regions, [0, 0, 0]), (101, 101))

    def test_all_h_crossings_and_previous_false_alarms_are_inspectable(self):
        with (ROOT / "docs/h-ridge-ranks.csv").open(newline="") as handle:
            rows = list(csv.DictReader(handle))
        crossings = [r for r in rows if r["event"] == "crossing"]
        false = [r for r in rows if r["event"] == "false_alarm"]
        self.assertEqual((len(crossings), len(false)), (59, 35))
        ranks = [int(r["ridge_rank_last"]) for r in crossings]
        self.assertEqual((min(ranks), median(ranks), max(ranks)), (438, 20_671, 57_968))
        self.assertEqual(
            min(int(r["same_sheet_at_or_above_ridge"]) for r in crossings), 399
        )
        self.assertEqual(sum(float(r["ridge_percent"]) == 0 for r in crossings), 28)
        self.assertEqual(sum(r["flank_alert"] == "True" for r in false), 4)
        (hit,) = [r for r in crossings if r["continuation_route"] != "none"]
        self.assertEqual(
            [
                int(hit[k])
                for k in (
                    "section",
                    "column",
                    "row_before",
                    "row_after",
                    "sheet_before",
                    "sheet_after",
                )
            ],
            [204, 149, 207, 206, 83, 84],
        )
        self.assertEqual(
            [
                int(hit[k])
                for k in (
                    "ridge_rank_first",
                    "ridge_rank_last",
                    "texture_rank_last",
                    "same_sheet_at_or_above_ridge",
                )
            ],
            [3147, 3148, 11, 2584],
        )
        self.assertEqual(hit["flank_alert"], "True")

    def test_fresh_i_uses_the_frozen_rule_and_same_review_budget(self):
        raw = FREEZE_PATH.read_bytes().replace(b"\r\n", b"\n")
        frozen = json.loads(raw)
        result = json.loads((ROOT / "docs/flank-holdout.json").read_bytes())
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(
            digest, "3f3948206050541f96e126761730e213b42b6a2726d13977775ac55a816cf21d"
        )
        self.assertEqual(result["frozen_calibration_sha256"], digest)
        self.assertEqual(result["rule"], frozen["rule"])
        region = result["region"]
        self.assertEqual(region["cube"], FRESH_I)
        self.assertTrue(
            all(
                abs(int(FRESH_I[:5]) - int(c[:5])) >= SIZE
                for c in (CUBE, *HOLDOUTS, *FRESH, *DEVELOPMENT)
            )
        )
        self.assertEqual(frozen["fit_caps_ef_g_h"], [60, 22, 21])
        cap = region["same_sheet_small_steps"] * 60 // 98_932
        self.assertEqual(
            (cap, region["budget_check"]["small_fp_at_calibration_rate"]), (19, 19)
        )
        candidate = region["methods"]["flank"]["by_small_step"]
        self.assertEqual(
            [(c["tp"], c["fn"], c["fp"]) for c in candidate], [(0, 31, 12), (0, 20, 3)]
        )
        self.assertFalse(region["budget_check"]["meets_criterion"])
