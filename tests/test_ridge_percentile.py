import hashlib
import json
import unittest

from evaluate import CONTINUATION_HOLDOUTS, FRESH, HOLDOUTS
from ridge_audit import AUDIT_PATH, FRESH_G, CubeScores, SmallStep
from ridge_percentile import CALIBRATION_PATH, FRESH_H, fit_tail_ppm, regional_cutoff
from scan_data import CUBE, ROOT, SIZE


class RidgePercentileTests(unittest.TestCase):
    def test_a_boundary_tie_never_spills_over_the_region_quota(self):
        scores = sorted([40.0, 90.0, 90.0, 95.0])
        self.assertEqual(regional_cutoff(scores, 500_000), 95.0)
        self.assertEqual(regional_cutoff(scores, 750_000), 90.0)
        self.assertIsNone(regional_cutoff(scores, 249_999))
        self.assertIsNone(regional_cutoff([], 1_000_000))
        self.assertIsNone(regional_cutoff([90.0, 90.0], 500_000))
        self.assertEqual(regional_cutoff(scores, 1_000_000), 40.0)

    def test_same_tail_fraction_uses_each_regions_own_ct_distribution(self):
        self.assertEqual(regional_cutoff([1.0, 2.0, 3.0, 4.0], 250_000), 4.0)
        self.assertEqual(regional_cutoff([1.0, 2.0, 3.0, 9.0], 250_000), 9.0)

    def test_fit_counts_tied_negatives_together_and_ranks_unlabeled_ct_steps(self):
        def region(scores):
            return CubeScores(
                "fixture",
                [SmallStep(1, truth, 0.0, s) for s, truth in scores],
                {},
                0,
                0,
            )

        first = region([(8.0, False), (8.0, False), (9.0, None), (7.0, True)])
        second = region([(100.0, True), (99.0, False), (98.0, None)])
        # One negative enters at ceil(2/3 * 1e6), then two more at 3/4.
        self.assertEqual(fit_tail_ppm([first, second], 0), 666_666)
        self.assertEqual(fit_tail_ppm([first, second], 1), 749_999)
        self.assertEqual(fit_tail_ppm([first, second], 2), 749_999)
        self.assertEqual(fit_tail_ppm([first, second], 3), 1_000_000)

    def test_calibration_reproduces_the_ef_controls_and_budget(self):
        calibration = json.loads(CALIBRATION_PATH.read_bytes())
        audit = json.loads(AUDIT_PATH.read_bytes())
        self.assertEqual(calibration["development"], list(CONTINUATION_HOLDOUTS))
        rule = calibration["rule"]
        self.assertEqual(rule["upper_tail_ppm"], 619)
        same = fp = 0
        for region, baseline in zip(
            calibration["regions"], audit["regions"], strict=True
        ):
            self.assertEqual(region["cube"], baseline["cube"])
            self.assertEqual(region["ridge_checks"], baseline["ridge_checks"])
            self.assertEqual(
                region["methods"]["absolute_ridge"], baseline["methods"]["frozen_ridge"]
            )
            self.assertEqual(
                region["methods"]["continuation"], baseline["methods"]["continuation"]
            )
            same += region["same_sheet_small_steps"]
            fp += sum(
                c["fp"]
                for c in region["methods"]["regional_percentile"]["by_small_step"]
            )
        self.assertEqual(same, rule["calibration_same_sheet_small_steps"])
        self.assertEqual((same, fp, rule["small_false_alarm_budget"]), (98_932, 60, 60))

    def test_validations_share_one_freeze_and_budget_on_disjoint_regions(self):
        raw = CALIBRATION_PATH.read_bytes().replace(b"\r\n", b"\n")
        frozen = json.loads(raw)
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(
            digest, "48a5d4fba6630fd2f74623519bd0dd721dc118386392ac29cc099b37c1f42f77"
        )
        self.assertEqual(frozen["fresh_region"], FRESH_H)
        self.assertEqual(frozen["known_jump_region"], FRESH_G)
        old = (CUBE, *HOLDOUTS, *FRESH, *CONTINUATION_HOLDOUTS, FRESH_G)
        self.assertTrue(all(abs(int(c[:5]) - int(FRESH_H[:5])) >= SIZE for c in old))
        for label, cube in (("g", FRESH_G), ("h", FRESH_H)):
            result = json.loads(
                (ROOT / f"docs/ridge-percentile-{label}.json").read_bytes()
            )
            region, checks = result["region"], result["budget_check"]
            methods = region["methods"]
            self.assertEqual(region["cube"], cube)
            self.assertEqual(result["frozen_calibration_sha256"], digest)
            self.assertEqual(result["upper_tail_ppm"], frozen["rule"]["upper_tail_ppm"])
            self.assertEqual(
                region["quota"],
                region["ridge_checks"] * result["upper_tail_ppm"] // 1_000_000,
            )
            self.assertLessEqual(region["alerts_including_unlabeled"], region["quota"])
            self.assertEqual(
                region["ridge_checks"],
                region["small_crossings"]
                + region["same_sheet_small_steps"]
                + region["unlabeled_small_steps"],
            )
            self.assertEqual(
                checks["small_fp_at_calibration_rate"],
                region["same_sheet_small_steps"] * 60 // 98_932,
            )
            for method in methods.values():
                small = method["by_small_step"]
                for key, count in method["all"].items():
                    self.assertEqual(
                        count, sum(c[key] for c in small) + region["large_steps"][key]
                    )
            candidate = methods["regional_percentile"]["by_small_step"]
            control = methods["continuation"]["by_small_step"]
            fp = sum(c["fp"] for c in candidate)
            cap = min(
                checks["small_fp_at_calibration_rate"], sum(c["fp"] for c in control)
            )
            self.assertEqual(checks["percentile_small_fp"], fp)
            self.assertEqual(
                checks["meets_criterion"],
                fp <= cap
                and sum(c["tp"] for c in candidate) > sum(c["tp"] for c in control),
            )

    def test_known_g_edge_is_caught_and_the_rate_ceiling_is_exceeded(self):
        result = json.loads((ROOT / "docs/ridge-percentile-g.json").read_bytes())
        region = result["region"]
        baseline = json.loads((ROOT / "docs/ridge-holdout.json").read_bytes())["region"]
        self.assertEqual(
            region["methods"]["absolute_ridge"], baseline["methods"]["frozen_ridge"]
        )
        target = result["known_jump"]
        self.assertEqual(
            (target["section"], target["column"], target["rows"], target["sheet_ids"]),
            (20, 89, [72, 73], [18, 19]),
        )
        self.assertEqual(round(target["trough_percent"], 2), 75.28)
        self.assertEqual((target["ct_scores_at_or_above"], region["quota"]), (15, 34))
        self.assertFalse(target["absolute_ridge_alert"])
        self.assertTrue(target["regional_percentile_alert"])
        budget = result["budget_check"]
        self.assertEqual(
            (budget["percentile_small_fp"], budget["small_fp_at_calibration_rate"]),
            (25, 22),
        )

    def test_fresh_h_misses_crossings_and_every_alert_is_a_false_alarm(self):
        result = json.loads((ROOT / "docs/ridge-percentile-h.json").read_bytes())
        region, budget = result["region"], result["budget_check"]
        candidate = region["methods"]["regional_percentile"]["by_small_step"]
        self.assertEqual([(c["tp"], c["fn"]) for c in candidate], [(0, 35), (0, 24)])
        self.assertEqual(budget["small_fp_at_calibration_rate"], 21)
        self.assertEqual(region["alerts_including_unlabeled"], 35)
        self.assertEqual(
            budget["percentile_small_fp"], region["alerts_including_unlabeled"]
        )
        self.assertFalse(budget["meets_criterion"])
