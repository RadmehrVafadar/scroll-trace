import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import lightgbm  # noqa: F401
    import numpy as np
except ImportError as exc:
    raise unittest.SkipTest("Install requirements-ridge.txt for the ridge tests.") from exc

from surface_grow import grow, main
from surface_native_benchmark import read_mesh
from surface_ridge_benchmark import targets, verify_inputs
from surface_ridge_train import TRAINING


class RidgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        z, y, _ = np.ogrid[:80, :88, :80]
        center = 42 + .009 * (z - 40) ** 2
        bright = 112 * np.exp(-((y - center) / 3.1) ** 2)
        neighbor = 119 * np.exp(-((y - center - 9) / 2.7) ** 2)
        cls.ct = np.broadcast_to((65 + bright + neighbor).astype(np.uint8), (80, 88, 80))
        cls.marks = np.array([[x, 42, 40] for x in (16, 32, 48, 64)], dtype=float)

    def test_geographic_panel_and_training_exclusions(self):
        inputs = verify_inputs()
        self.assertEqual(len(TRAINING), 15)
        self.assertEqual(len(inputs["hashes"]), 16)
        self.assertTrue(set(TRAINING).isdisjoint(inputs["selected_origins"]))

    def test_thresholds_are_strict_and_unrounded(self):
        row = {"eligible": 10000, "methods": {"ridge": {"target": 9400, "other_sheet": 71}}}
        self.assertEqual(list(targets(row).values()), [False, False])
        row["methods"]["ridge"] = {"target": 9401, "other_sheet": 70}
        self.assertEqual(list(targets(row).values()), [True, True])

    def test_ridge_preserves_four_marks_and_stays_in_the_seeded_band(self):
        mesh, base, _, normal = grow(self.ct, self.marks, comparisons=True, mode="ridge")
        np.testing.assert_array_equal(mesh[12, ::8], self.marks)
        self.assertTrue(np.isfinite(mesh).all())
        self.assertLessEqual(abs((mesh - base) @ normal).max(), 24)
        error = np.abs(mesh[..., 1] - (42 + .009 * (mesh[..., 2] - 40) ** 2))
        self.assertLess(np.quantile(error, .95), 3)

    def test_cli_exports_ridge_and_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            np.save(folder / "ct.npy", self.ct)
            guide = folder / "guide.json"
            guide.write_text(json.dumps({"control_points": [{"xyz": xyz.tolist()} for xyz in self.marks]}))
            output = folder / "mesh"
            args = ["surface_grow.py", str(folder / "ct.npy"), str(guide), str(output),
                    "--mode", "ridge", "--review"]
            with patch("sys.argv", args):
                main()
            np.testing.assert_array_equal(read_mesh(output)[12, ::8], self.marks)
            self.assertIn('"mode":"ridge"', (output / "review.html").read_text())
