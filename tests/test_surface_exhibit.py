"""Check data and assets shared by the offline Scroll Trace exhibit."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from surface_exhibit import contact_codes, overview_plane, panel_json


class ExhibitTest(unittest.TestCase):
    def test_marks_contacts_from_actual_labels_in_section_order(self):
        eligible = np.array([[True, False, True], [True, True, True]])
        labels = np.array([[1, 2, 4], [0, 1, -1]])
        self.assertEqual(contact_codes(labels, 1, eligible), "tm-twm")

    def test_checkout_preserves_frozen_v5_files(self):
        root = Path(__file__).resolve().parents[1]
        lock = json.loads((root / "docs/surface-spatial-lock.json").read_bytes())
        changed = [name for name, expected in lock["files"].items()
                   if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected]
        self.assertEqual(changed, [])

    def test_fresh_panel_is_bound_to_frozen_model(self):
        data = json.loads(panel_json())
        self.assertEqual(len(data["regions"]), 13)
        self.assertEqual(data["groups"]["all"]["eligible"], 569337)
        self.assertEqual(data["groups"]["all"]["methods"]["spatial"]["other_sheet"], 1830)
        self.assertEqual(data["groups"]["all"]["methods"]["spatial"]["target"], 541283)

    def test_offline_overview_fails_on_missing_or_changed_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            with self.assertRaises(FileNotFoundError):
                overview_plane(path, offline=True)
            damaged = bytes(2044**2)
            (path / "4-z761.raw").write_bytes(damaged)
            with self.assertRaises(ValueError):
                overview_plane(path, offline=True)
            with patch("surface_exhibit.PLANE_SHA256", hashlib.sha256(damaged).hexdigest()):
                self.assertEqual(overview_plane(path, offline=True).shape, (2044, 2044))
