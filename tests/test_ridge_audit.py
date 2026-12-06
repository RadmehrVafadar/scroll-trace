import hashlib
import json
import struct
import unittest
from unittest.mock import patch

from ridge_audit import (
    AUDIT_PATH,
    FRESH_G,
    CubeScores,
    SmallStep,
    budget_cutoff,
    catches_at_budget,
    score_cube,
    summarize,
)
from scan_data import ROOT, SIZE


class RidgeAuditTests(unittest.TestCase):
    def test_audit_reproduces_the_hidden_crossings_and_old_false_alarm_budget(self):
        audit = json.loads(AUDIT_PATH.read_bytes())
        old = json.loads((ROOT / "docs/continuation-results.json").read_bytes())
        self.assertEqual(audit["development"], old["fresh"])
        prior = {r["cube"]: r for r in old["regions"]}
        hidden = caught = cost = frozen_fp = 0
        for region in audit["regions"]:
            previous = prior[region["cube"]]
            methods = region["methods"]
            self.assertEqual(
                methods["continuation"]["by_small_step"],
                previous["continuation_by_small_step"],
            )
            self.assertEqual(methods["texture"]["all"], previous["counts"]["combined"])
            self.assertEqual(region["duplicates"], previous["duplicates"])
            self.assertEqual(
                region["unlabeled_small_steps"] + region["unlabeled_large_steps"],
                previous["unlabeled"],
            )
            self.assertEqual(
                region["ridge_checks"],
                region["unlabeled_small_steps"]
                + sum(sum(c.values()) for c in previous["combined_by_small_step"]),
            )
            for c in region["below_texture_25_at_55"]:
                hidden += c["tp"] + c["fn"]
                caught += c["tp"]
                cost += c["fp"]
            frozen_fp += sum(c["fp"] for c in methods["frozen_ridge"]["by_small_step"])
        self.assertEqual((hidden, caught, cost), (98, 4, 1629))
        self.assertEqual(
            frozen_fp, audit["rule"]["calibration_small_false_alarm_budget"]
        )
        self.assertEqual((frozen_fp, audit["rule"]["min_trough_percent"]), (60, 76.54))

    def test_holdout_uses_the_frozen_audit_on_a_disjoint_cube(self):
        raw = AUDIT_PATH.read_bytes().replace(b"\r\n", b"\n")
        audit = json.loads(raw)
        result = json.loads((ROOT / "docs/ridge-holdout.json").read_bytes())
        self.assertEqual(result["frozen_audit_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["rule"], audit["rule"])
        self.assertEqual(result["region"]["cube"], FRESH_G)
        old = json.loads((ROOT / "docs/continuation-results.json").read_bytes())
        origin = int(FRESH_G.split("_")[0])
        self.assertTrue(
            all(
                abs(origin - int(r["cube"].split("_")[0])) >= SIZE
                for r in old["regions"]
            )
        )
        region = result["region"]
        budget = result["budget_check"]
        counts = region["methods"]["frozen_ridge"]["by_small_step"]
        same = sum(c["fp"] + c["tn"] for c in counts)
        self.assertEqual(budget["small_fp_at_calibration_rate"], same * 60 // 98932)
        self.assertEqual(budget["frozen_small_fp"], sum(c["fp"] for c in counts))
        self.assertEqual([c["tp"] + c["fn"] for c in counts], [39, 14])
        self.assertEqual(sum(c["tp"] for c in counts), 0)
        self.assertEqual(
            (budget["frozen_small_fp"], budget["small_fp_at_calibration_rate"]), (6, 22)
        )
        self.assertFalse(budget["meets_criterion"])
        self.assertEqual(
            result["ridge_ranking_at_matched_budget"],
            {"small_fp_ceiling": 22, "small_caught": 1},
        )
        self.assertEqual(
            region["ridge_checks"]
            + region["unlabeled_large_steps"]
            + sum(region["large_steps"].values())
            + region["duplicates"],
            2048 * 59,
        )

    def test_every_unique_small_step_reaches_ridge_even_with_zero_texture(self):
        shape = (1, 3, 64)
        ct = bytes([120]) * (3 * 64)
        labels = [1] * 32 + [2] * 32
        labels[8] = 0
        mask = struct.pack("<192H", *(labels * 3))
        observed = []
        with (
            patch("ridge_audit.SECTIONS", [0]),
            patch("ridge_audit.STARTS", [0]),
            patch("evaluate.SEEDS", [1, 1]),
            patch("ridge_audit.TextureDetector.score", return_value=0),
            patch("ridge_audit.ContinuationDetector.trough", return_value=55) as ridge,
        ):
            scores = score_cube(
                "flat",
                ct,
                mask,
                shape,
                observe_small=lambda *args: observed.append(args),
            )
        self.assertEqual(ridge.call_count, 59)
        self.assertEqual([entry[-1] for entry in observed], scores.small)
        self.assertEqual(
            [entry[:-1] for entry in observed if entry[-1].crossing],
            [(0, 32, 1, 1, 1, 2)],
        )
        self.assertEqual(scores.duplicates, 59)
        summary = summarize(scores, 55)
        self.assertEqual(summary["ridge_checks"], 59)
        self.assertEqual(summary["unlabeled_small_steps"], 2)
        self.assertEqual(
            summary["below_texture_25_at_55"][0], {"tp": 1, "fp": 56, "fn": 0, "tn": 0}
        )

    def test_cutoff_keeps_ties_together_within_the_negative_budget(self):
        self.assertEqual(budget_cutoff([55.0, 70.0, 70.0, 90.0], 2), 70.01)
        self.assertEqual(budget_cutoff([55.008, 80.0], 1), 55.01)
        self.assertEqual(budget_cutoff([100.0], 0), 100.01)
        self.assertEqual(budget_cutoff([], 0), 0.0)

    def test_ranking_metric_charges_tied_negatives_and_ignores_unlabeled_steps(self):
        steps = [
            SmallStep(0, truth, 0, score)
            for truth, score in (
                (True, 80),
                (True, 70),
                (False, 90),
                (False, 70),
                (False, 70),
                (None, 100),
            )
        ]
        self.assertEqual(catches_at_budget(steps, 1), 1)
        self.assertEqual(catches_at_budget(steps, 2), 1)
        self.assertEqual(catches_at_budget(steps, 3), 2)

    def test_low_texture_crossing_high_texture_override_and_unlabeled_step(self):
        data = CubeScores(
            "test",
            [
                SmallStep(0, True, 24.99, 55.0),
                SmallStep(1, True, 25.0, 54.99),
                SmallStep(1, False, 75.0, 0.0),
                SmallStep(0, False, 0.0, 70.0),
                SmallStep(1, None, 0.0, 100.0),
            ],
            {"tp": 1, "fn": 2, "fp": 3, "tn": 4},
            0,
            0,
        )
        result = summarize(data, 70.0)
        self.assertEqual(result["ridge_checks"], 5)
        self.assertEqual(result["unlabeled_small_steps"], 1)
        self.assertEqual(result["below_texture_25_at_55"][0]["tp"], 1)
        self.assertEqual(result["methods"]["continuation"]["all"]["fp"], 4)
        self.assertEqual(result["methods"]["remove_floor_at_55"]["all"]["fp"], 5)
        self.assertEqual(result["methods"]["ridge_at_55"]["all"]["tp"], 2)
        self.assertEqual(
            result["methods"]["frozen_ridge"]["all"],
            {"tp": 1, "fn": 4, "fp": 4, "tn": 5},
        )
