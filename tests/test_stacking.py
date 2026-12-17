"""Numerical acceptance tests with known geometry and signal, and both I/O paths."""

import json
import subprocess
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import numpy as np
from astropy.io import fits
from stack_fixture import lights

from starlight.pipeline import prepare, prepare_rgb
from starlight.stacking import StackOptions, save_master, stack
from starlight.stacking.integration import combine
from starlight.stacking.session import PATTERNS, debayer, inspect_frame, pixels, session
from starlight.web import create_app


class Integration(unittest.TestCase):
    def test_no_zero_fill_and_per_pixel_weights(self):
        tile = np.array([[[[1, 2]]] * 3, [[[5, np.nan]]] * 3], dtype="f")
        out, cov, reject = combine(tile, np.array([0.25, 0.75]), None)
        np.testing.assert_allclose(out[:, 0], [[4, 2]] * 3)
        np.testing.assert_array_equal(cov, [[2, 1]])
        self.assertFalse(reject.any())

    def test_outlier_mask_shared_by_all_channels(self):
        tile = np.full((9, 3, 2, 2), 100, dtype="f")
        tile[-1, 1, 0, 0] = 60000
        tile[-1, 2, 1, 1] = 104
        tile[:5, :, 1, 0] = np.nan
        tile[-1, 0, 1, 0] = 200
        out, cov, reject = combine(tile, np.ones(9), 4, 2)
        self.assertEqual(cov[0, 0], 8)
        self.assertEqual(reject.sum(), 1)
        self.assertEqual(out[1, 0, 0], 100)
        self.assertEqual(out[0, 1, 0], 125)
        self.assertEqual(cov[1, 1], 9)

    def test_all_cfa_phases_and_borders(self):
        for pattern in PATTERNS:
            for x, y in ((0, 0), (1, 0), (0, 1), (1, 1)):
                mosaic = np.tile(
                    np.array([dict(R=71, G=49, B=12)[c] for c in pattern]).reshape(
                        2, 2
                    ),
                    (12, 14),
                )
                out = debayer(mosaic[y:, x:].astype("f"), pattern, y, x)
                for plane, expected in zip(out, (71, 49, 12)):
                    np.testing.assert_array_equal(plane, expected)

    def test_options(self):
        for args in (
            dict(method="unknown"),
            dict(sigma=np.nan),
            dict(keep=0),
            dict(tile=0),
        ):
            with self.assertRaises(ValueError):
                StackOptions(**args)


class Batch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_known_geometry_coverage_and_replay(self):
        files = lights(self.root)
        events = []
        m = stack(files, progress=lambda *args: events.append(args))
        self.assertEqual(m.metadata["TOTALEXP"], 80)
        self.assertEqual(m.metadata["STACKCNT"], 8)
        self.assertEqual(m.image.dtype, np.float32)
        self.assertEqual(events[-1], ("integrate", 1, 1))
        self.assertEqual(m.coverage.min(), 1)
        self.assertEqual(m.coverage.max(), 8)
        self.assertGreater(m.image.min(), 1100)
        self.assertLess(m.rejection.sum(), 0.01 * m.coverage.sum())
        ref = m.report["reference"]
        for f in m.report["frames"]:
            self.assertAlmostEqual(f["rotation"], 0.52 * (ref - f["index"]), delta=0.06)
            self.assertLess(f["rms"], 0.18)
            self.assertGreater(f["matches"], 18)
        path = self.root / "master.fits"
        save_master(path, m)
        with fits.open(path) as hdus:
            self.assertNotIn("SITELAT", hdus[0].header)
            np.testing.assert_array_equal(hdus["COVERAGE"].data, m.coverage)
            np.testing.assert_array_equal(hdus["REJECTED"].data, m.rejection)
        loaded = prepare(path)
        np.testing.assert_array_equal(loaded.image, m.image)
        np.testing.assert_array_equal(
            loaded.render(), prepare_rgb(m.image, m.metadata).render()
        )

    def test_bayer_tile_boundaries(self):
        files = lights(self.root, 6, bayer=True)
        small = stack(files, StackOptions(tile=53))
        large = stack(files, StackOptions(tile=256))
        self.assertEqual(small.report["format"], "RGGB")
        self.assertEqual(small.report["accepted"], 6)
        np.testing.assert_allclose(small.image, large.image, atol=0.001)
        np.testing.assert_array_equal(small.coverage, large.coverage)

    def test_quality_selection_and_noise_reduction(self):
        files = lights(self.root, 10, moving=False)
        fits.writeto(
            self.root / "blank.fit",
            np.zeros((3, 180, 224), dtype="uint16"),
            fits.getheader(files[0]),
        )
        m = stack(
            [*files, self.root / "blank.fit"],
            StackOptions(method="mean", keep=0.8, sigma=None),
        )
        self.assertEqual(m.report["accepted"], 8)
        self.assertTrue(m.report["frames"][-1]["reason"])
        self.assertFalse(m.report["clipping_active"])
        for row in m.report["frames"]:
            self.assertEqual(row["weight"], 0 if row["reason"] else 0.125)
        self.assertLess(m.image[0, 2:10, 10:-10].std(), 3.0)
        self.assertAlmostEqual(
            m.image[0, 2:10, 10:-10].mean(),
            1200 + 15 * (m.report["reference"] - 1),
            delta=2.0,
        )

    def test_inverse_variance_downweights_noise(self):
        files = lights(self.root, 3)
        with fits.open(files[-1], mode="update") as hdus:
            hdus[0].data = (
                hdus[0].data
                + np.random.default_rng(4).normal(0, 12, hdus[0].data.shape)
            ).astype("uint16")
        m = stack(files)
        rows = m.report["frames"]
        self.assertEqual(m.report["accepted"], 3)
        self.assertLess(rows[-1]["weight"], rows[0]["weight"] * 0.4)
        self.assertAlmostEqual(sum(f["weight"] for f in rows), 1.0)

    def test_reject_incompatible_and_truncated(self):
        files = lights(self.root, 2)
        for key, value in [
            ("EXPTIME", 5),
            ("GAIN", 20),
            ("OBJECT", "Other"),
            ("FILTER", "UV"),
            ("DARKCOR", True),
            ("STACKCNT", 54),
            ("IMAGETYP", "DARK"),
        ]:
            bad = self.root / "bad.fit"
            hdr = fits.getheader(files[0])
            hdr[key] = value
            fits.writeto(bad, fits.getdata(files[0]), hdr, overwrite=True)
            with self.assertRaisesRegex(ValueError, "第 2 帧"):
                session([files[0], bad])
        bad.write_bytes(files[0].read_bytes()[:-5000])
        with self.assertRaisesRegex(ValueError, "数据不完整"):
            session([files[0], bad])
        with self.assertRaises(ValueError):
            stack(files[:1])

    def test_stream_parity(self):
        paths = lights(self.root, 2)
        blobs = [BytesIO(p.read_bytes()) for p in paths]
        streams = session(blobs)
        np.testing.assert_array_equal(pixels(streams[0]), fits.getdata(paths[0]))
        self.assertFalse(blobs[0].closed)

    def test_duplicate_pixels_are_not_extra_exposure(self):
        files = lights(self.root, 2)
        duplicate = self.root / "copy.fit"
        duplicate.write_bytes(files[0].read_bytes())
        with self.assertRaisesRegex(ValueError, "重复"):
            session([*files, duplicate])

    def test_registration_rejects_unrelated_field(self):
        files = lights(self.root, 4)
        with fits.open(files[-1], mode="update") as hdus:
            hdus[0].data = hdus[0].data[:, :, ::-1].copy()
        master = stack(files)
        self.assertEqual(master.report["accepted"], 3)
        self.assertEqual(master.metadata["TOTALEXP"], 30)
        self.assertIn("配准", master.report["frames"][-1]["reason"])

    def test_raw_offsets_and_unsigned_scaling(self):
        files = lights(self.root, 2, bayer=True)
        fits.setval(files[0], "XBAYROFF", value=1)
        fits.setval(files[0], "YBAYROFF", value=1)
        f = inspect_frame(files[0])
        self.assertEqual(f.pattern, "BGGR")
        np.testing.assert_array_equal(
            pixels(f)[2, ::2, ::2], fits.getdata(files[0])[::2, ::2]
        )
        fits.delval(files[0], "BAYERPAT")
        with self.assertRaisesRegex(ValueError, "BAYERPAT"):
            inspect_frame(files[0])

    def test_cli_batch(self):
        files = lights(self.root, 3)
        output = self.root / "out/master.fits"
        report = self.root / "out/report.json"
        cmd = [
            sys.executable,
            "-m",
            "starlight.cli",
            "stack",
            self.root,
            "-o",
            output,
            "--report",
            report,
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        self.assertEqual(json.loads(report.read_text())["accepted"], 3)
        self.assertEqual(fits.getheader(output)["BITPIX"], -32)
        self.assertNotEqual(
            subprocess.run(
                [*cmd, "-o", files[0], "--force"], capture_output=True
            ).returncode,
            0,
        )

    def test_local_web_roundtrip(self):
        app = create_app()
        app.testing = True
        c = app.test_client()
        files = lights(self.root, 5)
        url = f"/stack/{uuid4()}"
        headers = {"X-Starlight": "1"}

        def send():
            response = c.post(
                url,
                data={"frames": [(BytesIO(p.read_bytes()), p.name) for p in files]},
                headers=headers,
            )
            # Werkzeug's multipart test builder spills the request body to disk.
            response.call_on_close(response.request.environ["wsgi.input"].close)
            return response

        self.assertEqual(c.post(url).status_code, 403)
        self.assertEqual(c.get(url).status_code, 403)
        self.assertEqual(c.get(url, headers=headers).json["stage"], "waiting")
        self.assertEqual(c.post(url, headers=headers).status_code, 415)
        app.config["MAX_BATCH_BYTES"] = 4096
        with send() as response:
            self.assertEqual(response.status_code, 413)
        app.config["MAX_BATCH_BYTES"] = 12 * 1024**3
        with app.extensions["render_lock"], send() as response:
            self.assertEqual(response.status_code, 409)
        with send() as r:
            self.assertEqual(r.status_code, 200)
            result = r.data
        info = c.get(url, headers=headers).json
        self.assertEqual(info["report"]["accepted"], 5)
        self.assertEqual(len(info["maps"]), 2)
        self.assertNotIn("SITELAT", json.dumps(info))
        resp = c.post(
            "/inspect",
            headers=headers,
            data=result,
            content_type="application/octet-stream",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json["info"]["float32"])
        self.assertEqual(resp.json["info"]["frames"], 5)
