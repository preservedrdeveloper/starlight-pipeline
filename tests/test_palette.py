"""Numerical fixture for the optional, illustrative palette (no private data)."""

import tempfile
import unittest
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import numpy as np
from astropy.io import fits
from test_inspection import decode

from starlight.config import Settings, load_settings
from starlight.core.filters import luminance
from starlight.core.palette import COOL_CHROMA, display_palette, palette_weight
from starlight.pipeline import prepare_rgb, process
from starlight.stacking.recipe import Recipe
from starlight.web import app


def rose_fixture():
    y, x = np.mgrid[:320, :240].astype(np.float32)
    r = np.hypot(x - 120, y - 160)
    # Ring plus real diffuse emission near the middle, with stellar points.
    diffuse = 160 * np.exp(-(((r - 59) / 17) ** 2)) + 38 * np.exp(-((r / 32) ** 2))
    stars = sum(
        brightness * np.exp(-((x - u) ** 2 + (y - v) ** 2) / 2)
        for u, v, brightness in [(120, 160, 2500), (112, 149, 1800), (170, 216, 1500)]
    )
    return np.stack(
        [1000 + 0.2 * x + 0.1 * y + k * diffuse + stars for k in (1, 0.4, 0.25)]
    ).astype(np.float32)


class Palette(unittest.TestCase):
    def test_local_mask(self):
        light = np.ones((40, 80), dtype=np.float32) * 30
        broad = np.stack([light * 2, light, light])
        stars = np.zeros_like(light)
        broad[:, 19, 38] = 0
        broad[:, 20, 39] = 30
        stars[20, 40] = 100
        weights = palette_weight(
            broad,
            luminance(broad),
            stars,
            Settings(palette_strength=1, palette_radius=0.4),
        )
        self.assertEqual(weights[19, 38], 0)  # dark
        self.assertEqual(weights[20, 39], 0)  # neutral
        self.assertEqual(weights[20, 40], 0)  # star
        self.assertEqual(weights[20, 41], 1)
        self.assertEqual(weights[20, 56], 0)  # beyond radius
        self.assertTrue(0 < weights[20, 51] < 1)  # feathered
        self.assertAlmostEqual(
            sum(a * b for a, b in zip(COOL_CHROMA, [0.38, 0.38, 0.24])), 0
        )

    def test_render_repeatability_and_crop(self):
        raw = rose_fixture()
        before = raw.copy()
        base = Settings(exclude=(0.5, 0.5, 0.4, 0.3))
        off = process(raw, base)
        np.testing.assert_array_equal(
            off, process(raw, replace(base, palette_x=0.28, palette_radius=0.6))
        )
        cfg = replace(base, palette_strength=1, palette_radius=0.24)
        out = process(raw, cfg)
        self.assertGreater(off[0, 160, 136], off[2, 160, 136])
        self.assertGreater(out[2, 160, 136], out[0, 160, 136])
        np.testing.assert_array_equal(out[:, 160, 120], off[:, 160, 120])
        np.testing.assert_array_equal(out[:, :, :50], off[:, :, :50])
        np.testing.assert_array_equal(raw, before)
        np.testing.assert_array_equal(process(raw, cfg), out)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "settings.toml"
            path.write_text(
                "exclude = [0.5, 0.5, 0.4, 0.3]\npalette_strength = 1\n"
                "palette_radius = 0.24\n[views]\nclose = [80, 115, 90, 100]\n"
            )
            self.assertEqual(load_settings(path).palette_strength, 1)
            job = prepare_rgb(raw, {}, preset=path, view="close")
            np.testing.assert_array_equal(job.render(), out[:, 115:215, 80:170])

    def test_display_hue_preserves_luma_and_gamut(self):
        source = np.array(
            [[[10, 210, 250]], [[13, 75, 252]], [[20, 40, 254]]], dtype=np.float32
        )
        weights = np.array([[0, 1, 1]], dtype=np.float32)
        cfg = Settings(palette_model="display", palette_strength=1, palette_chroma=1.2)
        blue = display_palette(source.copy(), weights, cfg)
        cyan = display_palette(
            source.copy(), weights, replace(cfg, palette_target="cyan")
        )
        muted = display_palette(source.copy(), weights, replace(cfg, palette_chroma=0))
        deeper = display_palette(source.copy(), weights, replace(cfg, palette_hue=20))
        self.assertGreater(blue[2, 0, 1] - blue[1, 0, 1], cyan[2, 0, 1] - cyan[1, 0, 1])
        self.assertGreater(
            deeper[2, 0, 1] - deeper[1, 0, 1], blue[2, 0, 1] - blue[1, 0, 1]
        )
        self.assertAlmostEqual(muted[0, 0, 1], muted[2, 0, 1], places=4)
        for image in (blue, cyan, muted, deeper):
            np.testing.assert_allclose(luminance(image), luminance(source), atol=0.0001)
            np.testing.assert_array_equal(image[:, :, 0], source[:, :, 0])
            self.assertTrue(np.all((image >= 0) & (image <= 255)))

    def test_bounds_recipe_and_web(self):
        for key, value in [
            ("palette_strength", 1.1),
            ("palette_x", -1),
            ("palette_y", float("nan")),
            ("palette_radius", 0),
            ("palette_radius", 0.81),
            ("palette_model", "unknown"),
            ("palette_gain", 0.9),
            ("palette_gain", 3.6),
            ("palette_hue", -36),
            ("palette_chroma", 1.21),
        ]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                Settings(**{key: value})
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "recipe.toml"
            path.write_text(
                'version = 1\ndigest = "fixture"\nindices = [0, 1]\n[stack]\n'
                "[render]\npalette_strength = 0.8\npalette_x = 0.45\n"
                "palette_y = 0.55\npalette_radius = 0.24\n"
            )
            recipe = Recipe.load(path)
            self.assertEqual(recipe.rendering["overrides"]["palette_strength"], 0.8)

        raw = rose_fixture()
        buf = BytesIO()
        fits.writeto(buf, raw)
        client = app.test_client()
        options = dict(
            data=buf.getvalue(),
            content_type="application/octet-stream",
            headers={"X-Starlight": "1"},
        )
        args = "?palette_strength=1&palette_radius=0.24"
        response = client.post("/inspect" + args, **options)
        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        out, bits = decode(result["views"]["final"])
        self.assertEqual(bits, 16)
        self.assertEqual((result["info"]["crop_x"], result["info"]["crop_y"]), (0, 0))
        np.testing.assert_array_equal(
            out, process(raw, Settings(palette_strength=1, palette_radius=0.24))
        )
        self.assertEqual(
            client.post("/render?palette_radius=nan", **options).status_code, 400
        )
