"""Automatic region proposals, exact sampled proofs, and local route guards."""

import unittest
from dataclasses import replace
from io import BytesIO
from unittest.mock import patch

import numpy as np
from astropy.io import fits
from test_inspection import decode
from test_palette import rose_fixture

from starlight.config import Settings
from starlight.core.nebula_region import locate_nebula
from starlight.core.render import compose, prepare_layers
from starlight.diagnostics import palette_proofs as proofs_module
from starlight.diagnostics.palette_proofs import palette_proofs
from starlight.pipeline import prepare_rgb
from starlight.web import app


def field(centers, shape=(280, 320), ring=True):
    y, x = np.mgrid[: shape[0], : shape[1]].astype(np.float32)
    signal = np.zeros_like(x)
    for cx, cy in centers:
        r = np.hypot(x - cx, y - cy)
        signal += (
            35 * np.exp(-(((r - 38) / 11) ** 2))
            if ring
            else 35 * np.exp(-((r / 21) ** 2))
        )
    # Raw red excess should be supported by spatially extended signal.
    return np.stack([signal, signal * 0.4, signal * 0.2])


class PaletteProofs(unittest.TestCase):
    def test_off_center_region_and_blank_star_rejection(self):
        diffuse = field([(97, 171)])
        unchanged = diffuse.copy()
        region = locate_nebula(diffuse)
        self.assertIsNotNone(region)
        self.assertAlmostEqual(region.x, 97.5 / 320, delta=0.025)
        self.assertAlmostEqual(region.y, 171.5 / 280, delta=0.025)
        self.assertGreater(region.radius, 0.12)
        np.testing.assert_array_equal(diffuse, unchanged)

        for signal in (
            np.zeros_like(diffuse),
            np.random.default_rng(7).normal(0, 1, diffuse.shape).astype(np.float32),
            np.ones_like(diffuse) * np.array([30, 10, 8])[:, None, None],
            field([(15, 100)]),
            field([(74, 140), (246, 140)]),
        ):
            self.assertIsNone(locate_nebula(signal))
        stars = np.zeros_like(diffuse)
        stars[0, 100:103, 100:103] = 65000
        self.assertIsNone(locate_nebula(stars))
        trail = np.zeros_like(diffuse)
        y, x = np.mgrid[:280, :320]
        trail[0] = 40 * np.exp(-(((x - y - 20) / 4) ** 2)) * (y > 45) * (y < 235)
        self.assertIsNone(locate_nebula(trail))

    def test_sampled_compose_exact_at_crop_origin(self):
        rng = np.random.default_rng(11)
        rgb = rng.uniform(0, 100, (3, 97, 121)).astype(np.float32)
        cfg = Settings(palette_strength=0.75, palette_x=0.62, palette_y=0.4)
        layers = prepare_layers(rgb, rgb.copy(), rgb.copy(), cfg)
        crop = (13, 15, 89, 71)
        for config in (
            cfg,
            replace(cfg, palette_model="display", palette_gain=2.2, palette_hue=12),
        ):
            full = compose(layers, config)
            np.testing.assert_array_equal(
                compose(layers, config, crop, 3), full[:, 15:86:3, 13:102:3]
            )

    def test_proofs_reuse_layers_and_match_selected_render(self):
        raw = rose_fixture()
        before = raw.copy()
        job = replace(prepare_rgb(raw, {}), crop=(29, 31, 184, 246))
        with (
            patch.object(proofs_module, "PROOF_EDGE", 96),
            patch.object(
                proofs_module, "background", wraps=proofs_module.background
            ) as bg,
            patch.object(
                proofs_module, "denoise", wraps=proofs_module.denoise
            ) as denoise,
            patch.object(
                proofs_module, "prepare_layers", wraps=prepare_layers
            ) as layers,
        ):
            result = palette_proofs(job)
        bg.assert_called_once()
        denoise.assert_called_once()
        layers.assert_called_once()
        self.assertEqual(result["status"], "ready")
        self.assertEqual(
            [p["id"] for p in result["candidates"]],
            [
                "original",
                "enhanced",
                "soft",
                "balanced",
                "bold",
                "cyan",
                "violet",
                "gold",
            ],
        )
        self.assertGreater(result["stride"], 1)
        by_id = {p["id"]: p for p in result["candidates"]}
        self.assertGreater(result["auto_gain"], 1)
        base, enhanced, blue, cyan = (
            by_id[k]["metrics"] for k in ("original", "enhanced", "balanced", "cyan")
        )
        self.assertGreater(enhanced["diffuse_luma_median"], base["diffuse_luma_median"])
        self.assertAlmostEqual(
            blue["diffuse_luma_median"], enhanced["diffuse_luma_median"], delta=0.5
        )
        self.assertGreater(
            blue["inner_b_median"] - blue["inner_g_median"],
            cyan["inner_b_median"] - cyan["inner_g_median"],
        )
        self.assertEqual(blue["background_luma_median"], base["background_luma_median"])
        self.assertEqual(blue["star_change_p95"], 0)
        old = None
        for proof in result["candidates"]:
            cfg = replace(job.settings, **proof["parameters"])
            # Values must replay exactly from the existing two-decimal UI controls.
            self.assertTrue(
                all(
                    round(v, 2) == v
                    for v in proof["parameters"].values()
                    if isinstance(v, (float, int))
                )
            )
            expected = replace(job, settings=cfg).render()
            stride = result["stride"]
            expected = (
                (expected[:, ::stride, ::stride].astype(np.uint32) + 128) // 257
            ).astype(np.uint8)
            rgb, bits = decode(proof)
            self.assertEqual(bits, 8)
            self.assertLessEqual(max(rgb.shape[1:]), 96)
            np.testing.assert_array_equal(rgb, expected)
            if result["overview_crop"] is not None:
                x, y, w, h = result["overview_crop"]
                detail, _ = decode({"png": proof["focus_png"]})
                np.testing.assert_array_equal(detail, rgb[:, y : y + h, x : x + w])
            if old is not None:
                self.assertTrue(np.any(rgb != old))
            old = rgb
        np.testing.assert_array_equal(raw, before)
        self.assertEqual(job.settings.palette_strength, 0)
        outside = palette_proofs(replace(job, crop=(0, 0, 40, 40)))
        self.assertEqual(outside["status"], "outside_view")
        self.assertEqual(len(outside["candidates"]), 1)

    def test_blank_and_route(self):
        raw = rose_fixture()
        buf = BytesIO()
        fits.writeto(
            buf, raw, fits.Header({"OBJECT": "private-object", "SITELAT": 45.0})
        )
        client = app.test_client()
        options = dict(
            data=buf.getvalue(),
            content_type="application/octet-stream",
            headers={"X-Starlight": "1"},
        )
        response = client.post("/palettes", **options)
        self.assertEqual(response.status_code, 200)
        report = response.get_json()
        self.assertEqual(report["status"], "ready")
        self.assertIsNotNone(report["overview_crop"])
        self.assertTrue(all("focus_png" in p for p in report["candidates"]))
        self.assertNotIn(b"private-object", response.data)
        self.assertNotIn(b"SITELAT", response.data)
        self.assertEqual(
            client.post("/palettes?palette_x=nan", **options).status_code, 400
        )
        self.assertEqual(client.post("/palettes", data=buf.getvalue()).status_code, 403)
        response = client.post(
            "/palettes",
            **dict(
                options,
                headers={"X-Starlight": "1", "Origin": "https://external.example"},
            ),
        )
        self.assertEqual(response.status_code, 403)
        lock = app.extensions["render_lock"]
        with lock:
            self.assertEqual(client.post("/palettes", **options).status_code, 409)
        blank = palette_proofs(prepare_rgb(np.full_like(raw, 1000), {}))
        self.assertEqual(blank["status"], "no_region")
        self.assertIsNone(blank["region"])
        self.assertEqual([p["id"] for p in blank["candidates"]], ["original"])
