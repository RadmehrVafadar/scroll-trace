import json
import tempfile
import unittest
from itertools import combinations
from pathlib import Path
from unittest.mock import patch

try:
    import numpy as np
    import torch
except ImportError as exc:
    raise unittest.SkipTest("Install requirements-context.txt for the contextual tracing tests.") from exc

from surface_context import (
    continuous_path,
    local_subpixel,
    main,
    repair_isolated_peaks,
    track_surface,
)
from surface_context_benchmark import goals
from surface_context_data import planes
from surface_context_net import ContextNet
from surface_context_panel import read_manifest, split
from surface_context_train import affinity_targets, decision_loss
from surface_grow import grow
from surface_native_benchmark import read_mesh
from surface_ridge_benchmark import disjoint, verify_lock


class ContextTests(unittest.TestCase):
    def test_panel_has_no_earlier_or_mutually_overlapping_boxes(self):
        manifest = read_manifest()
        training, previous = split()
        self.assertEqual(len(training), 31)
        self.assertEqual(len(previous), 20)
        selected = manifest["selected_origins"]
        self.assertEqual(len(selected), 16)
        self.assertTrue(all(disjoint(a, b) for a, b in combinations(selected, 2)))
        self.assertTrue(all(disjoint(a, b) for a in selected for b in (*training, *previous)))
        verify_lock()

    def test_network_output_and_training_link_match_a_single_step(self):
        xs = planes(np.ones((25, 3, 69)), np.zeros((25, 3, 3)))
        torch.set_num_threads(1)
        output = ContextNet().eval()(torch.from_numpy(xs))
        self.assertEqual(tuple(output.shape), (3, 8, 25, 69))
        labels = torch.zeros((1, 4, 9), dtype=torch.long)
        labels[0, 1, 4] = 2
        labels[0, 2, 5] = 2
        links, known = affinity_targets(labels)
        self.assertTrue(bool(links[0, 3, 1, 4]))
        self.assertTrue(bool(known[0, 3, 1, 4]))
        self.assertEqual(int(links.sum()), 1)

    def test_affinity_path_uses_correct_link_directions(self):
        score = np.zeros((5, 1, 9), dtype=np.float32)
        affinity = np.zeros((*score.shape, 5), dtype=np.float32)
        for row in range(4):
            affinity[row, 0, row + 2, 3] = 1
        result = continuous_path(score, affinity, np.zeros(1), 2)
        np.testing.assert_array_equal(result[:, 0], [2, 3, 4, 5, 6])

    def test_isolated_peak_repair_selects_an_actual_candidate(self):
        score = np.zeros((5, 5, 17))
        score[2, 2, 14] = 4
        score[2, 2, 5] = 3
        indices = np.full((5, 5), 6)
        indices[2, 2] = 14
        repaired = repair_isolated_peaks(score, indices, np.ones_like(score, dtype=bool), 5)
        self.assertEqual(int(repaired[2, 2]), 5)
        self.assertEqual(int((repaired != indices).sum()), 1)

    def test_subpixel_interpolates_only_within_the_selected_peak(self):
        score = np.array([[[0, 5, 1, 0, 6, 3, 0]]], dtype=float)
        indices = np.array([[1]])
        result = local_subpixel(score, indices)
        self.assertGreater(float(result[0, 0]), 1)
        self.assertLess(float(result[0, 0]), 1.5)
        self.assertEqual(float(local_subpixel(score, np.array([[2]]))[0, 0]), 2)

    def test_exact_goals_and_finite_decision_gradient(self):
        row = {"eligible": 10000, "methods": {"context": {"target": 9400, "other_sheet": 71}}}
        self.assertEqual(list(goals(row, "context").values()), [False, False])
        row["methods"]["context"] = {"target": 9401, "other_sheet": 70}
        self.assertEqual(list(goals(row, "context").values()), [True, True])
        logits = torch.zeros((1, 8, 5, 49), requires_grad=True)
        truth = torch.zeros((1, 5, 49), dtype=torch.long)
        truth[:, 0, 24] = 2
        loss = decision_loss(logits, truth)
        loss.backward()
        self.assertTrue(bool(logits.grad.isfinite().all()))
        self.assertGreater(float(logits.grad.abs().sum()), 0)

    def test_cli_matches_context_prediction_and_keeps_four_marks(self):
        z, y, _ = np.ogrid[:80, :88, :80]
        center = 42 + .009 * (z - 40) ** 2
        bright = 112 * np.exp(-((y - center) / 3.1) ** 2)
        other = 119 * np.exp(-((y - center - 9) / 2.7) ** 2)
        ct = np.broadcast_to((65 + bright + other).astype(np.uint8), (80, 88, 80))
        marks = np.array([[x, 42, 40] for x in (16, 32, 48, 64)], dtype=float)
        profile, base, _, normal = grow(ct, marks, comparisons=True)
        mesh = track_surface(ct, profile, base, normal, 24, 2)
        np.testing.assert_array_equal(mesh[12, ::8], marks)
        self.assertTrue(np.isfinite(mesh).all())
        self.assertLessEqual(np.max(abs((mesh - base) @ normal)), 24 + 1e-6)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            np.save(root / "ct.npy", ct)
            guide = root / "guide.json"
            guide.write_text(json.dumps({"control_points": [{"xyz": xyz.tolist()} for xyz in marks]}))
            out = root / "mesh"
            with patch("sys.argv", ["surface_context.py", str(root / "ct.npy"), str(guide), str(out)]):
                main()
            np.testing.assert_allclose(read_mesh(out), mesh, rtol=0, atol=1e-5)
