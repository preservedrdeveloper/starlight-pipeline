import unittest
from base64 import b64decode
from io import BytesIO

import numpy as np
import png
from astropy.io import fits
from test_pipeline import fixture

from starlight.config import Settings
from starlight.diagnostics import detect_stars, histogram, inspect_job
from starlight.pipeline import RenderJob, process
from starlight.web import app


def decode(view):
    data = view["png"]
    if isinstance(data, str):
        data = b64decode(data)
    w, h, rows, meta = png.Reader(bytes=data).read()
    return np.array(list(rows)).reshape(h, w, 3).transpose(2, 0, 1), meta["bitdepth"]


class Diagnostics(unittest.TestCase):
    def test_rgb_channels_and_endpoints(self):
        rgb = np.array(
            [[[0, 1, 255, 256]], [[400, 410, 411, 420]], [[2, 65534, 65535, 65535]]],
            dtype=np.uint16,
        )
        hist = histogram(rgb, 16)
        self.assertEqual([sum(channel) for channel in hist["bins"]], [4] * 3)
        self.assertEqual(hist["low"], [1, 0, 0])
        self.assertEqual(hist["high"], [0, 0, 2])
        self.assertEqual(hist["bins"][0][:2], [3, 1])
        self.assertEqual(hist["bins"][2][-1], 3)

    def test_blank_sky_and_known_stars(self):
        data = np.zeros((3, 170, 160), dtype=np.float32)
        self.assertEqual(detect_stars(data)["count"], 0)
        y, x = np.mgrid[:170, :160]
        for u, v, height in [(45, 65, 700), (99, 80, 300)]:
            data += height * np.exp(-((x - u) ** 2 + (y - v) ** 2) / 3)
        data += np.random.default_rng(2).normal(0, 0.5, data.shape)
        stars = detect_stars(data, limit=1, threshold_sigma=8)
        self.assertEqual(stars["count"], 2)
        np.testing.assert_allclose(stars["points"], [[45, 65]], atol=0.25)

    def test_stages_do_not_mutate_input_or_change_output(self):
        raw = fixture().astype("f")
        before = raw.copy()
        seen = []
        out = process(
            raw, Settings(), observe=lambda s: seen.append((s.name, s.elapsed_ms))
        )
        self.assertEqual(
            [name for name, _ in seen], ["source", "corrected", "denoised", "final"]
        )
        self.assertTrue(all(ms >= 0 for _, ms in seen))
        np.testing.assert_array_equal(raw, before)
        np.testing.assert_array_equal(out, process(raw, Settings()))

    def test_model_is_actual_removed_gradient(self):
        raw = fixture().astype("f")
        crop = (35, 10, 155, 135)
        report = inspect_job(RenderJob(raw, {}, "default", Settings(), crop))
        self.assertTrue(report["views"]["final"]["png"].startswith(b"\x89PNG"))
        sky, bits = decode(report["views"]["sky"])
        self.assertEqual(bits, 8)
        self.assertGreater(float(sky[0, -10, -10]), float(sky[0, 10, 10]) + 140)
        self.assertLess(abs(float(sky[0, 65, 74]) - float(sky[0, 65, 75])), 4)
        # Candidate positions must be relative to the crop, not the sensor.
        self.assertTrue(
            any(
                abs(x - 113) < 1 and abs(y - 100) < 1
                for x, y in report["stars"]["points"]
            )
        )
        rendered, bits = decode(report["views"]["final"])
        self.assertEqual(bits, 16)
        np.testing.assert_array_equal(
            rendered, process(raw, Settings())[:, 10:145, 35:190]
        )

    def test_inspection_download_equals_render(self):
        header = fits.Header(
            {
                "OBJECT": "M 42",
                "EXPTIME": 10,
                "STACKCNT": 54,
                "SITELAT": 44.5,
                "TELESCOP": "private_serial",
            }
        )
        buf = BytesIO()
        fits.writeto(buf, fixture(), header)
        options = dict(
            data=buf.getvalue(),
            content_type="application/octet-stream",
            headers={"X-Starlight": "1"},
        )
        client = app.test_client()
        args = "?preset=auto&stars=0.75&noise_scale=1.5&contrast=0.3&stretch=4.2&saturation=1.2"
        response = client.post("/inspect" + args, **options)
        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertNotIn(b"private_serial", response.data)
        self.assertNotIn(b"SITELAT", response.data)
        self.assertEqual(result["info"]["preset"], "emission")
        self.assertEqual(result["info"]["frames"], 54)
        self.assertEqual(
            set(result["views"]), {"source", "sky", "corrected", "denoised", "final"}
        )
        view = result["views"]["final"]
        self.assertEqual(
            b64decode(view["png"]), client.post("/render" + args, **options).data
        )
        self.assertEqual(view["stats"], histogram(decode(view)[0], 16))
        self.assertIn("tone", view)
        self.assertIn("sky", view["tone"])
        self.assertIn("diffuse", view["tone"])
        self.assertEqual(view["tone"]["sample_count"], 216 * 160)
        self.assertTrue(
            all(
                "tone" not in v
                for name, v in result["views"].items()
                if name != "final"
            )
        )
        self.assertEqual(result["input"], histogram(fixture(), 16))

    def test_inspect_guards(self):
        client = app.test_client()
        self.assertEqual(client.post("/inspect").status_code, 403)
        self.assertEqual(
            client.post(
                "/inspect",
                headers={"X-Starlight": "1"},
                content_type="application/octet-stream",
                data=b"jpeg",
            ).status_code,
            400,
        )
