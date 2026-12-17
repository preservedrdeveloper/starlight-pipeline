import unittest
import unittest.mock
from io import BytesIO

import numpy as np
import png
from astropy.io import fits
from test_pipeline import fixture

from starlight.config import Settings
from starlight.pipeline import process
from starlight.web import app, create_app


def encoded(data):
    buf = BytesIO()
    fits.writeto(buf, data)
    return buf.getvalue()


class Web(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.blob = encoded(fixture())

    def post(self, args="", data=None, **headers):
        return self.client.post(
            "/render" + args,
            data=self.blob if data is None else data,
            content_type="application/octet-stream",
            headers={"X-Starlight": "1", **headers},
        )

    def test_ui(self):
        for route in ("/", "/index.html"):
            self.assertIn(b'data-native="true"', self.client.get(route).data)
        for asset in (
            "engine.js",
            "studio.js",
            "style.css",
            "worker.js",
            "album.js",
            "album-paint.js",
            "album-ui.js",
            "album.css",
        ):
            with self.client.get("/" + asset) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn("no-store", response.cache_control)

    def test_brand_assets(self):
        for name in ("shixing.svg", "shixing-icon.svg"):
            with self.client.get("/" + name) as response:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.mimetype, "image/svg+xml")

    def test_matches_cli(self):
        result = self.post("?stars=0.85&stretch=6")
        self.assertEqual(result.status_code, 200)
        w, h, rows, meta = png.Reader(bytes=result.data).read()
        self.assertEqual((w, h, meta["bitdepth"]), (216, 160, 16))
        expected = process(fixture().astype("f"), Settings(stars=0.85, stretch=6))
        np.testing.assert_array_equal(
            np.array(list(rows)).reshape(h, w, 3), expected.transpose(1, 2, 0)
        )

    def test_reject_input(self):
        for data in (b"", b"SIMPLE  =", b"not fits", encoded(fixture()[0])):
            self.assertEqual(self.post(data=data).status_code, 400)

    def test_limits(self):
        for args in (
            "?preset=/tmp/data",
            "?stars=nan",
            "?contrast=-1",
            "?preset=m42",
            "?view=detail",
            "?abc=3",
            "?stars=1&stars=2",
        ):
            self.assertEqual(self.post(args).status_code, 400)
        with app.extensions["render_lock"]:
            self.assertEqual(self.post().status_code, 409)
        with unittest.mock.patch.dict(app.config, MAX_CONTENT_LENGTH=1024):
            self.assertEqual(self.post().status_code, 413)

    def test_origin(self):
        self.assertEqual(self.client.post("/render").status_code, 403)
        self.assertEqual(self.post(Origin="https://another.invalid").status_code, 403)
        self.assertEqual(self.post(Host="another.invalid").status_code, 400)

    def test_independent_app_and_single_origin(self):
        other = create_app()
        self.assertIsNot(app.extensions["render_lock"], other.extensions["render_lock"])
        client = other.test_client()
        self.assertIn(b'data-native="true"', client.get("/").data)
        self.assertEqual(
            client.post("/render", headers={"X-Starlight": "1"}).status_code, 415
        )
        with app.extensions["render_lock"]:
            self.assertEqual(
                client.post(
                    "/inspect",
                    data=self.blob,
                    headers={"X-Starlight": "1"},
                    content_type="application/octet-stream",
                ).status_code,
                200,
            )

    def test_lock_released_on_error(self):
        self.assertEqual(self.post(data=b"malformed").status_code, 400)
        self.assertEqual(self.post().status_code, 200)
