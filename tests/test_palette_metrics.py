"""Guard the automatic display gain and preview metric semantics."""

import unittest

import numpy as np

from starlight.diagnostics.palette_metrics import ProofMasks, measure, proposed_gain


class PaletteMetrics(unittest.TestCase):
    def test_gain_is_bounded_and_refuses_weak_or_missing_signal(self):
        eligible = np.ones((8, 8), dtype=bool)
        empty = np.zeros_like(eligible)
        masks = ProofMasks(eligible, eligible, eligible, empty, empty)
        for value, expected in ((13, 1), (20, 1), (25, 3.5), (46, 2.0), (90, 1)):
            with self.subTest(value=value):
                rgb = np.full((3, 8, 8), value, dtype=np.float32)
                self.assertAlmostEqual(
                    proposed_gain(rgb, masks, (10, 13, 20)), expected, delta=0.05
                )
        self.assertEqual(
            proposed_gain(
                rgb, ProofMasks(empty, empty, empty, empty, empty), (10, 13, 20)
            ),
            1,
        )
        self.assertIsNone(measure(rgb, rgb, masks)["star_change_p95"])
        self.assertIsNone(measure(rgb, rgb, masks)["background_luma_median"])
