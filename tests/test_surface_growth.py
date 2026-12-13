import json
import os
import subprocess
import sys
import tempfile
import unittest
from itertools import combinations
from pathlib import Path
from unittest.mock import patch

try:
    import numpy as np
    from PIL import Image
except ImportError as error:
    raise unittest.SkipTest("The surface experiment uses NumPy and Pillow.") from error

from surface_benchmark import HOLDOUT, METHODS, labels_at
from surface_grow import grow, load_crop, main, new_directory, sample, write_tifxyz
from surface_native_benchmark import intersect_rays


class SurfaceGrowthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        z, y, x = np.indices((88, 96, 96), dtype=np.float32)
        center = 43 + 0.014 * (z - 43) ** 2 + 0.008 * (x - 45) ** 2
        cls.ct = (38 + 125 * np.exp(-((y - center) / 2.4) ** 2)).astype("u1")
        xs = np.array([23.0, 36.0, 51.0, 66.0])
        cls.anchors = np.column_stack((xs, 43 + 0.008 * (xs - 45) ** 2, np.full(4, 43)))

    def test_volume_sampling_keeps_native_axis_order_and_outside(self):
        z, y, x = np.indices((4, 5, 6))
        v = 100 * z + 10 * y + x
        result = sample(v, np.array([[2.5, 1.5, 2], [5, 4, 3], [-0.1, 1, 1], [np.nan, 2, 2]]))
        np.testing.assert_allclose(result[:2], [217.5, 345])
        self.assertTrue(np.isnan(result[2:]).all())

    def test_missing_mesh_intersection_is_outside_for_unsigned_manual_labels(self):
        labels = np.zeros((3, 3, 3), dtype=np.uint16)
        labels[1, 1, 1] = 420
        xyz = np.array([[1, 1, 1], [0, 0, 0], [np.nan, 1, 1], [3, 1, 1]])
        np.testing.assert_array_equal(labels_at(labels, xyz), [420, 0, -1, -1])

    def test_grows_bending_sheet_and_preserves_all_four_controls(self):
        mesh, flat, _, _ = grow(self.ct, self.anchors, 20, 2, comparisons=True)
        for p in self.anchors:
            self.assertLess(np.linalg.norm(mesh[len(mesh) // 2] - p, axis=-1).min(), 1e-6)

        def error(points):
            x, y, z = np.moveaxis(points, -1, 0)
            return np.abs(y - (43 + 0.014 * (z - 43) ** 2 + 0.008 * (x - 45) ** 2)).mean()

        self.assertLess(error(mesh), 0.6 * error(flat))
        with self.assertRaisesRegex(ValueError, "orientation"):
            grow(np.zeros_like(self.ct), self.anchors)

    def test_atomic_output_preserves_existing_mesh_and_masks_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "mesh"
            coords = np.full((2, 3, 3), [1.25, 2.5, 3.75])
            coords[0, 1] = np.nan
            write_tifxyz(out, coords, 2, (10, 20, 30))
            with Image.open(out / "x.tif") as xs, Image.open(out / "mask.tif") as mask:
                self.assertEqual(xs.getpixel((0, 0)), 11.25)
                self.assertEqual(xs.getpixel((1, 0)), -1)
                self.assertEqual(mask.getpixel((1, 0)), 0)
            with self.assertRaises(FileExistsError):
                write_tifxyz(out, coords, 1)
            with self.assertRaises(RuntimeError), new_directory(Path(tmp) / "interrupted"):
                raise RuntimeError("interrupted write")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["mesh"])

    @unittest.skipUnless(os.name == "nt", "Windows ACL inheritance")
    def test_published_directory_inherits_viewer_access(self):
        import ctypes
        from ctypes import wintypes

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "mesh"
            with new_directory(dest):
                pass
            security = ctypes.windll.advapi32
            needed = wintypes.DWORD()
            security.GetFileSecurityW(str(dest), 4, None, 0, ctypes.byref(needed))
            descriptor = ctypes.create_string_buffer(needed.value)
            self.assertTrue(security.GetFileSecurityW(str(dest), 4, descriptor, needed, ctypes.byref(needed)))
            flags, revision = wintypes.WORD(), wintypes.DWORD()
            self.assertTrue(security.GetSecurityDescriptorControl(descriptor, ctypes.byref(flags),
                                                                   ctypes.byref(revision)))
            self.assertFalse(flags.value & 0x1000, "The output DACL must inherit viewer access from its parent.")

    def test_native_comparison_intersects_physical_rays(self):
        y, x = np.indices((4, 5), dtype=float)
        mesh = np.stack((x, y, x / 4 + y / 2), axis=-1)
        base = np.array([[[0.25, 0.5, 0], [3, 1.5, 0], [8, 8, 0]]])
        ray = intersect_rays(mesh, base, np.array([0, 0, 1]), np.array([1, 0, 0]))
        np.testing.assert_allclose(ray[0, :2, 2], [0.3125, 1.5])
        self.assertTrue(np.isnan(ray[0, 2]).all())

    def test_published_surface_counts_and_spatial_holdout(self):
        from scan_data import HASHES, SIZE

        report = json.loads((Path(__file__).resolve().parents[1] / "docs/surface-results.json").read_text())
        for a, b in combinations(HASHES, 2):
            if a in HOLDOUT or b in HOLDOUT:
                self.assertTrue(any(abs(int(x) - int(y)) >= SIZE for x, y in zip(a.split("_"), b.split("_"))))
        ct = report["ct_only"]
        self.assertEqual(set(ct["regions"]), set(HOLDOUT))
        self.assertEqual(ct["overall"]["charts"], 244)
        for region in [ct["overall"], *ct["regions"].values()]:
            self.assertLessEqual(region["eligible"], region["attempted"])
            for method in METHODS:
                self.assertEqual(sum(region[method].values()), region["eligible"])
        for method in METHODS:
            for label, n in ct["overall"][method].items():
                self.assertEqual(n, sum(r[method][label] for r in ct["regions"].values()))
        native = report["vc3d"]
        self.assertEqual(set(native["regions"]) | set(report["unavailable_for_vc3d"]), set(HOLDOUT))
        self.assertEqual(native["overall"]["charts"], 32)
        for region in native["regions"].values():
            self.assertEqual(region["grown"]["outside_all"], 0)
            self.assertEqual(region["growpatch"]["outside_all"], region["eligible"] - region["common"])
            for method in ("grown", "growpatch"):
                counts = region[method]
                self.assertLessEqual(counts["target_common"] + counts["other_common"], region["common"])
                self.assertLessEqual(counts["target_all"] + counts["outside_all"], region["eligible"])

    def test_cli_saves_full_volume_coordinates_from_an_offset_crop(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            origin = np.array([100, 200, 300])
            np.save(root / "ct.npy", self.ct)
            (root / "guide.json").write_text(json.dumps({"control_points": [
                {"xyz": p.tolist()} for p in self.anchors + origin]}))
            command = [sys.executable, str(Path(__file__).resolve().parents[1] / "surface_grow.py"),
                       str(root / "ct.npy"), str(root / "guide.json"), str(root / "mesh"),
                       "--origin", *map(str, origin), "--half-width", "12"]
            subprocess.run(command, check=True, capture_output=True)
            meta = json.loads((root / "mesh/meta.json").read_text())
            self.assertTrue(np.all(np.array(meta["bbox"][0]) > origin))
            self.assertEqual(meta["scale"], [0.5, 0.5])

    def test_ome_zarr_loads_same_voxels_as_numpy(self):
        try:
            import zarr
        except ImportError:
            self.skipTest("The optional Zarr reader is not installed.")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            group = zarr.open_group(str(root / "ct.zarr"), mode="w", zarr_format=2)
            group.create_array("0", data=self.ct, chunks=(22, 24, 24))
            np.save(root / "ct.npy", self.ct)
            for path in (root / "ct.zarr", root / "ct.npy"):
                data, origin = load_crop(path, self.anchors, np.zeros(3, int), 8)
                x, y, z = origin
                dz, dy, dx = data.shape
                np.testing.assert_array_equal(data, self.ct[z:z + dz, y:y + dy, x:x + dx])

    def test_cli_keeps_http_zarr_url_intact_on_windows(self):
        try:
            import zarr
        except ImportError:
            self.skipTest("The optional Zarr reader is not installed.")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            url = "https://example.org/pub/scroll.zarr"
            guide = root / "guide.json"
            guide.write_text(json.dumps({"control_points": [{"xyz": p.tolist()} for p in self.anchors]}))
            args = ["surface_grow.py", url, str(guide), str(root / "mesh"), "--half-width", "10"]
            with patch.object(zarr, "open", return_value=self.ct) as reader, patch.object(sys, "argv", args):
                main()
            reader.assert_called_once_with(url, mode="r")
            self.assertTrue((root / "mesh/z.tif").is_file())
