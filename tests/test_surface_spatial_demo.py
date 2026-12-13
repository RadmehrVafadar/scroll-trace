"""Check the separate v5 review geometry and label accounting."""

import unittest
from unittest.mock import patch

import numpy as np

from scan_data import SURFACE_TEST
from surface_spatial_demo import REGION, development_examples, largest_jump


class SpatialDemoTest(unittest.TestCase):
    def test_largest_jump_keeps_both_endpoints_and_ignores_blanks(self):
        self.assertEqual(largest_jump(np.array([[1., 5., np.nan], [1., 5., 6.]])),
                         {"voxels": 4., "vertices": [[0, 0], [1, 0]]})
        self.assertEqual(largest_jump(np.array([[1., 2.], [7., 9.]])),
                         {"voxels": 7., "vertices": [[1, 0], [1, 1]]})
        self.assertIsNone(largest_jump(np.array([[1., np.nan]])))

    def test_first_gain_and_loss_use_shared_eligible_rays_and_ct_only_prediction(self):
        self.assertEqual(REGION, min(key for key in SURFACE_TEST if key.startswith("10192_")))
        ct = np.zeros((9, 9, 9), dtype="u1")
        labels = np.zeros_like(ct, dtype="u2")
        marks = [object() for _ in range(4)]
        model = object()
        eligible = np.array([[True, True, True], [False] * 3])
        base = np.zeros((2, 3, 3))
        meshes = {"center": base.copy(), "spatial": base.copy()}
        with (patch("surface_spatial_demo.guides", return_value=[(5, mark) for mark in marks]),
              patch("surface_spatial_demo.predictions", return_value=(base, None, meshes)) as predict,
              patch("surface_spatial_demo.eligible_rays", return_value=eligible),
              patch("surface_spatial_demo.labels_at", side_effect=[
                  np.array([row, [0] * 3]) for row in ([5, 5, 0], [5, 5, 0], [5, 6, 0], [5, 5, 6],
                                                      [5, 6, 0], [5, 5, 6], [5, 5, 6], [5, 0, 6],
                                                      [5, 5, 6], [5, 0, 6])]),
              patch("surface_spatial_demo.inspection_case", side_effect=[
                  ({"sheet": 5, "eligible": 3, "methods": {"center": {"hits": 1, "wrong": 1, "blank": 0},
                                                          "spatial": {"hits": 2, "wrong": 1, "blank": 0}}}, None),
                  ({"sheet": 5, "eligible": 3, "methods": {"center": {"hits": 2, "wrong": 1, "blank": 0},
                                                          "spatial": {"hits": 1, "wrong": 1, "blank": 0}}}, None)
              ])):
            examples = development_examples(ct, labels, model)
        self.assertEqual(len(predict.call_args_list), 3)
        for call, mark in zip(predict.call_args_list, marks):
            self.assertIs(call.args[0], ct)
            self.assertIs(call.args[1], mark)
            self.assertIs(call.args[2], model)
        for (case, summary), index in zip(examples, (1, 2), strict=True):
            self.assertEqual(summary["guide_index"], index)
            self.assertEqual(summary["section"], 2)
            self.assertNotIn("sheet", case)
            for counts in summary["methods"].values():
                self.assertEqual(sum(counts.values()), summary["eligible"])
