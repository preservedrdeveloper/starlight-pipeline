"""Profile choices, algorithm dispatch, raw signal preservation and HTTP parity."""

import unittest
from io import BytesIO

import numpy as np
from astropy.io import fits

from starlight.config import Settings
from starlight.core.background import subtract_sky
from starlight.diagnostics.halo import measure_halos
from starlight.pipeline import prepare_rgb
from starlight.profiles import choose
from starlight.web import app


def fixture():
    y, x = np.mgrid[:160, :216]
    sky = 1000 + 0.3 * x + 0.4 * y + 0.002 * x**2
    dust = np.exp(-((x - 108) ** 2 + (y - 75) ** 2) / 1200)
    star = 800 * np.exp(-((x - 148) ** 2 + (y - 110) ** 2) / 5)
    rng = np.random.default_rng(4)
    return np.stack([sky + gain * dust + star for gain in (4, 8, 18)]).astype(
        "f"
    ) + rng.normal(0, 0.6, (3, 160, 216)).astype("f")


class Profiles(unittest.TestCase):
    def setUp(self):
        self.raw = fixture()

    def test_header_only_and_fallback(self):
        for target, expected in [
            ("M 45", "reflection"),
            ("NGC 1435", "reflection"),
            ("m42", "emission"),
            ("NGC2244", "emission"),
            ("M31", "galaxy"),
            ("M13", "cluster"),
            ("unknown", "default"),
        ]:
            with self.subTest(target=target):
                job = prepare_rgb(self.raw, {"OBJECT": target}, preset="auto")
                self.assertEqual(job.preset, expected)
                self.assertEqual(job.profile.requested, "auto")
                self.assertEqual(
                    job.profile.source,
                    "fallback" if expected == "default" else "header_label",
                )

    def test_verified_field_wins_over_incorrect_label(self):
        objects = [
            {"id": "NGC1435", "kind": "星云", "x": 107, "y": 79},
            {"id": "M31", "kind": "星系", "x": 5, "y": 5},
        ]
        result = choose(
            {"OBJECT": "M31"}, self.raw, {"status": "verified", "objects": objects}
        )
        self.assertEqual(
            (result.effective, result.source, result.target),
            ("reflection", "verified_catalog", "NGC1435"),
        )
        result = choose(
            {"OBJECT": "M45"}, self.raw, {"status": "verified", "objects": []}
        )
        self.assertEqual(result.effective, "default")

    def test_actual_wcs_matching_selects_emission(self):
        from test_sky import field

        from starlight.pipeline import prepare

        job = prepare(BytesIO(field()), preset="auto")
        self.assertEqual(
            (job.preset, job.profile.source, job.profile.target),
            ("emission", "verified_catalog", "M42"),
        )

    def test_manual_override_and_color_mapping_guard(self):
        job = prepare_rgb(
            self.raw, {"OBJECT": "M45"}, preset="galaxy", overrides={"stretch": 12}
        )
        self.assertEqual(job.profile.source, "manual")
        self.assertEqual(job.settings.stretch, 12)
        self.assertEqual(job.settings.tone_model, "broadband")
        with self.assertRaises(ValueError):
            prepare_rgb(
                self.raw,
                {"OBJECT": "M45"},
                preset="auto",
                overrides={"palette_strength": 1},
            )
        with self.assertRaises(ValueError):
            Settings(background_degree=3)

    def test_reflection_render_retains_real_blue_dust_and_neutral_star(self):
        before = self.raw.copy()
        job = prepare_rgb(self.raw, {"OBJECT": "M45"}, preset="auto")
        out = job.render()
        np.testing.assert_array_equal(self.raw, before)
        np.testing.assert_array_equal(out, job.render())
        self.assertEqual(out.dtype, np.uint16)
        self.assertGreater(out[2, 75, 108], out[1, 75, 108] + 500)
        self.assertGreater(out[1, 75, 108], out[0, 75, 108] + 500)
        self.assertLess(np.ptp(out[:, 110, 148].astype(float)), 4000)
        self.assertGreater(
            float(out[:, 75, 108].mean()), float(out[:, 8, 8].mean()) + 3000
        )
        self.assertFalse(
            np.array_equal(out, prepare_rgb(self.raw, {}, preset="default").render())
        )
        sky = subtract_sky(self.raw, job.settings.exclude, 2)
        self.assertLess(float(np.median(np.abs(sky[:, :10]))), 1.2)

    def test_neutral_input_does_not_invent_blue(self):
        gray = np.repeat(self.raw[:1], 3, axis=0)
        out = prepare_rgb(gray, {"OBJECT": "M45"}, preset="auto").render()
        np.testing.assert_array_equal(out[0], out[1])
        np.testing.assert_array_equal(out[1], out[2])

    def test_halo_measurement_is_read_only(self):
        y, x = np.mgrid[:160, :216]
        r = np.hypot(x - 50, y - 50)
        plane = 100 * np.exp(-(r**2) / 4) + 5 * np.exp(-(r**2) / 100)
        data = np.stack([plane] * 3).astype("f")
        before = data.copy()
        result = measure_halos(data, [[50, 50]])
        self.assertEqual(result["sample_count"], 1)
        self.assertGreater(result["median_wing_peak_ratio"], 0.01)
        np.testing.assert_array_equal(data, before)

    def test_native_api_and_replay(self):
        buf = BytesIO()
        fits.writeto(buf, self.raw, fits.Header({"OBJECT": "M45"}))
        args = dict(
            data=buf.getvalue(),
            content_type="application/octet-stream",
            headers={"X-Starlight": "1"},
        )
        client = app.test_client()
        result = client.post("/inspect?preset=auto", **args)
        self.assertEqual(result.status_code, 200)
        info = result.json["info"]
        self.assertEqual(info["profile"]["effective"], "reflection")
        self.assertEqual(info["settings"]["background_degree"], 2)
        self.assertIn("halo", info)
        self.assertEqual(info["color_calibration"], "native_rgb_unverified")
        reference = client.post("/render?preset=reflection", **args)
        from base64 import b64decode

        self.assertEqual(
            reference.data, b64decode(result.json["views"]["final"]["png"])
        )
        palette = client.post("/palettes?preset=auto", **args)
        self.assertEqual(palette.json["status"], "unsupported_profile")
        self.assertEqual(len(palette.json["candidates"]), 1)
