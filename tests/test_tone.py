"""Spatial display diagnostics with fixed samples and conservative fallbacks."""

import unittest

import numpy as np

from starlight.diagnostics.tone import estimate_regions, measure_tone


class ToneDiagnostics(unittest.TestCase):
    def test_regions_are_spatial_and_ignore_isolated_bright_star(self):
        rng = np.random.default_rng(9)
        corrected = rng.normal(0, 0.7, (3, 100, 120)).astype(np.float32)
        corrected[:, 32:72, 45:91] += np.array([35, 14, 10])[:, None, None]
        corrected[:, 15, 15] += 5000
        before = corrected.copy()
        regions = estimate_regions(corrected)
        self.assertFalse(regions.sky[15, 15])
        self.assertFalse(regions.diffuse[15, 15])
        self.assertTrue(regions.sky[12, 12])
        self.assertTrue(regions.diffuse[50, 60])
        self.assertFalse(np.any(regions.sky & regions.diffuse))
        np.testing.assert_array_equal(corrected, before)

        base = np.broadcast_to(
            np.array([10, 13, 20], dtype=np.uint16)[:, None, None] * 257,
            corrected.shape,
        ).copy()
        base[:, regions.diffuse] = 36 * 257
        stronger = base.copy()
        stronger[:, regions.diffuse] = 76 * 257
        original = base.copy()
        a = measure_tone(base, regions, (10, 13, 20))
        b = measure_tone(stronger, regions, (10, 13, 20))
        self.assertEqual(a["sky"], b["sky"])
        self.assertEqual(a["sky"]["rgb"], [10, 13, 20])
        self.assertAlmostEqual(a["sky"]["luma"], 13.54, places=2)
        self.assertEqual(a["diffuse"]["luma"], 36)
        self.assertEqual(b["diffuse"]["luma"], 76)
        self.assertEqual(a["diffuse"]["samples"], b["diffuse"]["samples"])
        np.testing.assert_array_equal(base, original)

    def test_unsupported_regions_are_null_and_blank_never_invents_nebula(self):
        for value in (0, 100):
            corrected = np.full((3, 80, 100), value, dtype=np.float32)
            out = np.full(corrected.shape, 12 * 257, dtype=np.uint16)
            metrics = measure_tone(out, estimate_regions(corrected), (10, 13, 20))
            if value == 0:
                self.assertIsNone(metrics["diffuse"])
                self.assertIsNotNone(metrics["sky"])
            else:
                self.assertIsNone(metrics["sky"])
                self.assertIsNotNone(metrics["diffuse"])
        tiny = np.zeros((3, 5, 5), dtype=np.float32)
        metrics = measure_tone(
            tiny.astype(np.uint16), estimate_regions(tiny), (10, 13, 20)
        )
        self.assertIsNone(metrics["sky"])
        self.assertIsNone(metrics["diffuse"])

    def test_noise_is_display_local_variation_and_sampling_is_bounded(self):
        corrected = np.zeros((3, 800, 1200), dtype=np.float32)
        regions = estimate_regions(corrected)
        self.assertEqual(regions.stride, 2)
        self.assertEqual(regions.sky.shape, (400, 600))
        rng = np.random.default_rng(42)
        noisy = np.clip(rng.normal(20, 4, corrected.shape), 0, 255)
        out = np.round(noisy * 257).astype(np.uint16)
        metrics = measure_tone(out, regions, (10, 13, 20))
        self.assertEqual(metrics["sample_count"], 400 * 600)
        self.assertGreater(metrics["sky"]["noise"], 1)
        self.assertLess(metrics["sky"]["noise"], 4)
