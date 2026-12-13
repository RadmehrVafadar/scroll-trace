import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import numba  # noqa: F401
    import numpy as np
    import torch
except ImportError as exc:
    raise unittest.SkipTest("Install requirements-spatial.txt for spatial tracing tests.") from exc

from surface_grow import grow
from surface_native_benchmark import read_mesh
from surface_ridge_benchmark import disjoint
from surface_spatial import SpatialDecoder, decode, main, paths, track_surface
from surface_spatial_benchmark import goal, verify_lock
from surface_spatial_net import AxialMix, reflect_columns
from surface_spatial_panel import historical, read_manifest


class SpatialTests(unittest.TestCase):
    def test_sealed_inventory_contains_all_remaining_cubes(self):
        manifest = read_manifest()
        training, previous, former = historical()
        self.assertEqual((len(training), len(previous), len(former)), (31, 20, 16))
        panel = manifest["selected_origins"]
        self.assertEqual(len(panel), 13)
        self.assertTrue(all(name.startswith("10192_") for name in panel))
        self.assertTrue(all(disjoint(a, b) for a in panel for b in (*training, *previous, *former)))

    def test_cross_column_network_does_not_mix_separate_charts(self):
        torch.set_num_threads(1)
        mixer = AxialMix(1, 1)
        with torch.no_grad():
            mixer.mix.weight[0, 1, 0, 0] = 1
        features = torch.tensor([0., 1., 2., 40., 41., 42.]).reshape(6, 1, 1, 1)
        pooled = mixer(features, 3)
        torch.testing.assert_close(pooled.flatten(), torch.tensor([1., 3., 3., 41., 43., 43.]))
        x = torch.arange(2 * 9.).reshape(1, 2, 9, 1, 1)
        torch.testing.assert_close(reflect_columns(reflect_columns(x)), x)

    def test_coherent_path_preserves_seed_and_follows_candidate_peaks(self):
        score = np.full((7, 3, 17), -20, dtype=np.float32)
        for row in range(7):
            score[row, :, row + 5] = 1
        peaks = paths(score, np.zeros(3), .05)
        np.testing.assert_array_equal(peaks[:, 0], np.arange(5, 12))
        labels = np.zeros((7, 3, 17, 3), dtype=np.float32)
        labels[..., 0] = 1
        for row in range(7):
            labels[row, :, row + 5, 2] = 1
        output = decode(labels, np.zeros((7, 3)), np.zeros(3), np.ones(labels.shape[:-1], dtype=bool),
                        SpatialDecoder(10, path_cost=.05, lateral=.07))
        np.testing.assert_allclose(output[:, 0], np.arange(-3, 4), atol=.49)

    def test_both_goals_are_strict_on_the_same_eligible_points(self):
        row = {"eligible": 10000, "methods": {"spatial": {"target": 9400, "other_sheet": 71}}}
        self.assertEqual(list(goal(row, "spatial").values()), [False, False])
        row["methods"]["spatial"] = {"target": 9401, "other_sheet": 70}
        self.assertEqual(list(goal(row, "spatial").values()), [True, True])

    def test_export_uses_the_same_inference_and_preserves_marks(self):
        verify_lock()
        z, y, _ = np.ogrid[:80, :88, :80]
        middle = 42 + .009 * (z - 40) ** 2
        ct = np.broadcast_to((65 + 112 * np.exp(-((y - middle) / 3.1) ** 2)
                              + 117 * np.exp(-((y - middle - 9) / 2.7) ** 2)).astype(np.uint8), (80, 88, 80))
        marks = np.array([[x, 42, 40] for x in (16, 32, 48, 64)], dtype=float)
        profile, base, _, normal = grow(ct, marks, comparisons=True)
        mesh = track_surface(ct, profile, base, normal, 24, 2)
        np.testing.assert_array_equal(mesh[12, ::8], marks)
        self.assertTrue(np.isfinite(mesh).all())
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            np.save(root / "ct.npy", ct)
            guide = root / "guide.json"
            guide.write_text(json.dumps({"control_points": [{"xyz": xyz.tolist()} for xyz in marks]}))
            out = root / "mesh"
            with patch("sys.argv", ["surface_spatial.py", str(root / "ct.npy"), str(guide), str(out)]):
                main()
            np.testing.assert_allclose(read_mesh(out), mesh, atol=1e-5, rtol=0)
