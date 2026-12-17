"""Check the shared render path without a Flask request or a private observation."""

import subprocess
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import numpy as np
from astropy.io import fits
from test_pipeline import fixture

from starlight.config import Settings
from starlight.pipeline import prepare, process


class Modules(unittest.TestCase):
    def setUp(self):
        self.raw = fixture()
        stream = BytesIO()
        fits.writeto(stream, self.raw)
        self.blob = stream.getvalue()

    def test_no_http_or_diagnostic_imports_for_cli(self):
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys, starlight.cli; from starlight.pipeline import process; "
                "assert not {'flask', 'photutils', 'starlight.web', 'starlight.diagnostics'} & sys.modules.keys()",
            ],
            check=True,
        )

    def test_file_and_stream_parity(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "stack.fit"
            src.write_bytes(self.blob)
            cli = prepare(src, overrides={"stars": 0.5})
            local = prepare(BytesIO(self.blob), preset="auto", overrides={"stars": 0.5})
            self.assertEqual(local.preset, "default")
            self.assertEqual(cli.settings, Settings(stars=0.5))
            np.testing.assert_array_equal(cli.render(), local.render())

    def test_preset_path_requires_explicit_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "custom.toml"
            path.write_text("stretch=6\n[views]\nsmall=[35,10,155,135]\n")
            with self.assertRaisesRegex(ValueError, "Unknown preset"):
                prepare(BytesIO(self.blob), preset=str(path))
            job = prepare(BytesIO(self.blob), preset=path, view="small")
            np.testing.assert_array_equal(
                job.render(),
                process(self.raw.astype("f"), Settings(stretch=6))[:, 10:145, 35:190],
            )

    def test_auto_requires_matching_object_and_frame(self):
        sensor = np.broadcast_to(np.float32(0), (3, 3840, 2160))
        with patch(
            "starlight.pipeline.read_frame", return_value=(sensor, {"OBJECT": " M 42 "})
        ):
            job = prepare(BytesIO(), preset="auto", view="detail")
            self.assertEqual(job.crop, (495, 995, 1360, 1700))
        with patch(
            "starlight.pipeline.read_frame", return_value=(sensor, {"OBJECT": "M31"})
        ):
            self.assertEqual(prepare(BytesIO(), preset="auto").preset, "default")
        with self.assertRaisesRegex(ValueError, "2160"):
            prepare(BytesIO(self.blob), preset="m42")

    def test_web_pixel_limit_does_not_limit_other_callers(self):
        with self.assertRaisesRegex(ValueError, "too large"):
            prepare(BytesIO(self.blob), max_pixels=10)
        self.assertEqual(prepare(BytesIO(self.blob)).crop, (0, 0, 216, 160))
