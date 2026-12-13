import json
import tempfile
import unittest
from itertools import combinations
from pathlib import Path
from unittest.mock import patch

try:
    import cv2  # noqa: F401
    import numpy as np
except ImportError as exc:
    raise unittest.SkipTest("Install requirements-surface.txt for the center tests.") from exc

from scan_data import HASHES, SIZE, SURFACE_TEST, unpack_nrrd
from surface_benchmark import STEP, WIDTH, eligible_rays, optical_flow
from surface_grow import grow, main, read_guide, refine
from surface_native_benchmark import read_mesh
from surface_review import depth_plate, review_html
from surface_validation import comparison_figure, measure


class CenterTests(unittest.TestCase):
    @patch("scan_data.SIZE", 2)
    def test_raw_little_endian_ct_retains_high_byte_and_requires_exact_payload(self):
        header = b"NRRD0005\ntype: uint16\nsizes: 2 2 2\nendian: little\nencoding: raw\n\n"
        data = bytes(range(16))
        self.assertEqual(unpack_nrrd(header + data, "volume"), data[1::2])
        with self.assertRaisesRegex(ValueError, "payload"):
            unpack_nrrd(header + data[:-1], "volume")
        with self.assertRaisesRegex(ValueError, "layout"):
            unpack_nrrd(header.replace(b"little", b"big") + data, "volume")

    @classmethod
    def setUpClass(cls):
        z, y, _x = np.indices((90, 90, 90), dtype=float)
        middle = 45 + 0.01 * (z - 45) ** 2
        cls.ct = (72 + 112 * np.exp(-((y - middle) / 3) ** 2)).astype("u1")
        cls.points = np.array([[x, 45, 45] for x in (20, 36, 52, 68)], dtype=float)

    def test_ct_center_and_cautious_keep_marks_and_follow_bend(self):
        center = grow(self.ct, self.points, mode="center")
        cautious = grow(self.ct, self.points, mode="cautious")
        good = np.isfinite(cautious).all(axis=-1)
        self.assertTrue(good.all())
        np.testing.assert_array_equal(cautious, center)
        np.testing.assert_array_equal(center[12, ::8], self.points)
        self.assertLess(abs(center[..., 1] - (45 + .01 * (center[..., 2] - 45) ** 2)).max(), .65)

    def test_never_fill_missing_ct_or_extend_beyond_an_uncertain_row(self):
        points = self.points.copy()
        points[:, 2] = 8
        ct = np.broadcast_to(self.ct[45], self.ct.shape)
        for mode in ("center", "cautious"):
            mesh = grow(ct, points, mode=mode)
            self.assertTrue(np.isnan(mesh).all(axis=-1).any())
            self.assertTrue(np.isfinite(mesh[12]).all())
            self.assertTrue((mesh[np.isfinite(mesh).all(axis=-1)] >= 0).all())

    def test_vc3d_export_used_directly_by_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            np.save(root / "ct.npy", self.ct)
            points = [{"position": list(p)} for p in self.points]
            src = root / "trace.json"
            src.write_text(json.dumps({"point_collections": [{"control_points": points}]}))
            args = ["surface_grow.py", str(root / "ct.npy"), str(src), str(root / "mesh"),
                    "--mode", "center", "--review"]
            with patch("sys.argv", args):
                main()
            np.testing.assert_array_equal(read_mesh(root / "mesh")[12, ::8], self.points)
            self.assertTrue((root / "mesh/review.html").is_file())
            src.write_text(json.dumps({"point_collections": [{"control_points": points}] * 2}))
            with self.assertRaisesRegex(ValueError, "collection"):
                read_guide(src)
            np.testing.assert_array_equal(read_guide(src, 1), self.points)

    def test_review_escapes_user_supplied_filenames(self):
        html = review_html([{"description": "</script><script>alert(3)</script>"}])
        self.assertNotIn("</script><script>alert", html)
        self.assertNotIn("__CASES__", html)

    def test_depth_plate_uses_available_glyphs_and_saves_three_float_planes(self):
        from PIL import Image, ImageDraw, ImageFont

        font = ImageFont.load_default(size=20)
        missing = bytes(font.getmask("\u0378"))
        original = ImageDraw.ImageDraw.text

        def check_text(pen, xy, text, **kwargs):
            for char in text:
                self.assertNotEqual(bytes(font.getmask(char)), missing, f"Missing glyph {char!r}")
            return original(pen, xy, text, **kwargs)

        with tempfile.TemporaryDirectory() as tmp, patch.object(ImageDraw.ImageDraw, "text", check_text):
            mesh, _, _, normal = grow(self.ct, self.points, comparisons=True)
            depth_plate(self.ct, mesh, normal, Path(tmp))
            with Image.open(Path(tmp) / "depths.tif") as pages:
                self.assertEqual((pages.n_frames, pages.mode), (3, "F"))
                self.assertEqual(pages.size, (49, 49))

    def test_same_seed_corridor_and_missing_native_points_count_as_misses(self):
        profile, base, _, normal = grow(self.ct, self.points, comparisons=True)
        center, cautious, flow = refine(self.ct, profile, base, normal, WIDTH, STEP)
        np.testing.assert_allclose(flow, optical_flow(self.ct, base, normal))
        np.testing.assert_array_equal(grow(self.ct, self.points, mode="center"), center)
        np.testing.assert_array_equal(grow(self.ct, self.points, mode="cautious"), cautious)
        labels = np.ones_like(self.ct, dtype=np.uint16)
        rays = eligible_rays(labels, 1, base, normal, 1)
        self.assertFalse(rays[11:14].any())
        self.assertEqual(rays.sum(), 22 * base.shape[1])
        reference = center.copy()
        reference[:2] = np.nan
        row = measure(0, self.ct, labels, 1, self.points, base, normal, profile, reference)
        self.assertEqual(row["eligible"], rays.sum())
        self.assertEqual(row["common"], 20 * base.shape[1])
        self.assertEqual(row["methods"]["growpatch"]["outside"], 2 * base.shape[1])
        for result in row["methods"].values():
            self.assertEqual(sum(result.values()), row["eligible"])
        for result in row["shared"].values():
            self.assertEqual(sum(result.values()), row["common"])

    def test_rejects_non_byte_center_scan_without_silent_wrapping(self):
        with self.assertRaisesRegex(ValueError, "8-bit"):
            grow(self.ct.astype("uint16"), self.points, mode="center")

    def test_twenty_disjoint_regions_and_six_native_inputs(self):
        self.assertEqual(len(SURFACE_TEST), 20)
        self.assertEqual(sum("semantic" in x for x in SURFACE_TEST.values()), 6)
        for a, b in combinations(HASHES, 2):
            if a in SURFACE_TEST or b in SURFACE_TEST:
                self.assertTrue(any(abs(int(x) - int(y)) >= SIZE
                                    for x, y in zip(a.split("_"), b.split("_"))))

    def test_public_tables_and_figure_reconcile_every_region_and_method(self):
        docs = Path(__file__).resolve().parents[1] / "docs"
        report = json.loads((docs / "surface-validation.json").read_text())
        self.assertEqual(set(report["ct"]["regions"]), set(SURFACE_TEST))
        self.assertEqual(set(report["vc3d"]["regions"]),
                         {r for r, files in SURFACE_TEST.items() if "semantic" in files})
        for name, expected in (("ct", (1248, 847067)), ("vc3d", (48, 30210))):
            results = report[name]
            total, rows = results["overall"], list(results["regions"].values())
            self.assertEqual((total["charts"], total["eligible"]), expected)
            for group, base in (("methods", "eligible"), ("shared", "common")):
                if group not in total:
                    continue
                self.assertEqual(total[base], sum(row[base] for row in rows))
                for method, metrics in total[group].items():
                    for metric, value in metrics.items():
                        self.assertEqual(value, sum(row[group][method][metric] for row in rows))
                    for row in [*rows, total]:
                        scores = row[group][method]
                        self.assertEqual(row[base], sum(scores[k] for k in
                                         ("target", "other_sheet", "unlabeled", "outside")))
                        self.assertLessEqual(scores["charts_touching_other"], row["charts"])
            for row in rows:
                methods = row["methods"]
                self.assertGreater(methods["center"]["target"], methods["profile"]["target"])
                self.assertLessEqual(methods["cautious"]["other_sheet"], methods["center"]["other_sheet"])
        with tempfile.TemporaryDirectory() as tmp:
            outfile = Path(tmp) / "plot.svg"
            comparison_figure(report["ct"], outfile)
            self.assertEqual(outfile.read_text(), (docs / "surface-comparison.svg").read_text())
