import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import png
from astropy.io import fits

from starlight.config import Settings, load_settings
from starlight.core.background import subtract_sky
from starlight.core.filters import box
from starlight.image_io import read_rgb
from starlight.pipeline import process


def fixture():
    y, x = np.mgrid[:160, :216]
    image = 1000 + x * 0.3 + y * 0.4
    cloud = np.exp(-((x - 109) ** 2 + (y - 75) ** 2) / 230.0)
    star = np.exp(-((x - 148) ** 2 + (y - 110) ** 2) / 5.0)
    return np.stack(
        [image + gain * cloud + 45000 * star for gain in (800, 320, 180)]
    ).astype("uint16")


class Pipeline(unittest.TestCase):
    def test_truncated_box(self):
        plane = np.arange(15, dtype=np.float32).reshape(3, 5)
        np.testing.assert_allclose(box(plane, 8), 7, atol=1e-5)
        self.assertAlmostEqual(box(plane, 1)[0, 0], 3, places=5)

    def test_gradient(self):
        sky = subtract_sky(fixture().astype("f"), Settings().exclude)
        self.assertLess(float(np.abs(sky[:, :20]).mean()), 1.5)
        self.assertGreater(sky[0, 75, 109], 780)

    def test_config(self):
        cfg = load_settings("m42")
        self.assertEqual(cfg.crop("detail", 2160, 3840), (495, 995, 1360, 1700))
        with self.assertRaises(ValueError):
            cfg.crop("detail", 512, 512)
        with self.assertRaises(ValueError):
            Settings(stretch=0)
        with self.assertRaises(ValueError):
            Settings(exclude=(0, 0, 0, 1))

    def test_stars_and_contrast(self):
        raw = fixture().astype("f")
        out = process(raw, Settings())
        self.assertEqual(out.dtype, np.uint16)
        self.assertEqual(out.shape, raw.shape)
        self.assertGreater(out[0, 75, 109], out[2, 75, 109])
        self.assertGreater(out[1, 110, 148], out[1, 5, 5] + 20000.0)
        np.testing.assert_array_equal(out, process(raw, Settings()))

    def test_reject_single_plane(self):
        with tempfile.TemporaryDirectory() as root:
            src = Path(root) / "mono.fits"
            fits.writeto(src, fixture()[0])
            with self.assertRaisesRegex(ValueError, "three RGB"):
                read_rgb(src)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as root:
            src = Path(root) / "my test.fit"
            dst = Path(root) / "out/result.png"
            cfg = Path(root) / "test.toml"
            cfg.write_text("[views]\ncenter=[50, 30, 120, 90]\n")
            data = fixture()
            fits.writeto(src, data)
            np.testing.assert_array_equal(read_rgb(src), data)
            cmd = [
                sys.executable,
                "-m",
                "starlight.cli",
                src,
                dst,
                "--preset",
                cfg,
                "--view",
                "center",
            ]
            subprocess.run(cmd, check=True, capture_output=True)
            w, h, rows, info = png.Reader(bytes=dst.read_bytes()).read()
            self.assertEqual((w, h, info["bitdepth"], info["planes"]), (120, 90, 16, 3))
            expected = process(data.astype("f"), Settings())[:, 30:120, 50:170]
            np.testing.assert_array_equal(
                np.array(list(rows)).reshape(h, w, 3), expected.transpose(1, 2, 0)
            )
            self.assertIn(
                b"exists", subprocess.run(cmd, check=False, capture_output=True).stderr
            )
            np.testing.assert_array_equal(read_rgb(src), data)
