"""No real photographs. Use a rotated, synthetic Orion field and known J2000 positions."""

import base64
import json
import tempfile
from io import BytesIO
from pathlib import Path
from unittest import TestCase

import numpy as np
from astropy.io import fits
from astropy.wcs import WCS
from stack_fixture import lights

from starlight.advisor import build_report
from starlight.astrometry.catalog import NAMES, TYPES, load, nearby
from starlight.astrometry.coordinates import sky_header
from starlight.astrometry.identify import _match, _project, identify
from starlight.stacking import StackOptions, analyze, stack_analyzed
from starlight.stacking.export import write_master
from starlight.web import create_app

HEADER = dict(
    CTYPE1="RA---TAN",
    CTYPE2="DEC--TAN",
    CRVAL1=83.818667,
    CRVAL2=-5.389667,
    CRPIX1=321,
    CRPIX2=401,
    CD1_1=-0.0016,
    CD1_2=0.0012,
    CD2_1=0.0012,
    CD2_2=0.0016,
)
STARS = [
    (83.84652, -4.838358),
    (83.858265, -5.909901),
    (83.845425, -5.41606),
    (83.88069, -5.267384),
    (84.06261, -5.647923),
    (84.148725, -6.064752),
]


def field():
    buf = BytesIO()
    y, x = np.mgrid[:800, :640]
    a = np.random.default_rng(2).normal(900, 3, x.shape)
    for u, v in WCS(HEADER).all_world2pix(STARS, 0):
        a += 9000 * np.exp(-((x - u) ** 2 + (y - v) ** 2) / 4)
    fits.writeto(
        buf,
        np.stack([a] * 3).astype("uint16"),
        fits.Header(
            dict(HEADER, OBJECT="Not the target", SITELAT=53.2, TELESCOP="PRIVATE")
        ),
    )
    return buf.getvalue()


class Sky(TestCase):
    def test_catalog_integrity_and_wraparound(self):
        rows, coords, _ = load()
        ids = {r[3] for r in rows}
        self.assertEqual(len(ids), len(rows))
        self.assertFalse(NAMES.keys() - ids)
        self.assertFalse({r[2] for r in rows} - TYPES.keys())
        self.assertTrue(np.isfinite(coords).all())
        self.assertTrue({"M42", "M43", "NGC2244", "M45", "M31", "HIP 26241"} <= ids)
        _, area = nearby([[0, 0], [358, 2], [2, -2]])
        self.assertTrue(any(area[:, 0] > 357) and any(area[:, 0] < 3))

    def test_catalog_center_is_not_a_detection_and_crop_offsets_are_exact(self):
        points = WCS(HEADER).all_world2pix(STARS, 0).tolist()
        result = identify(HEADER, (0, 0, 640, 800), points)
        self.assertEqual(result["status"], "verified")
        self.assertLess(result["median"], 0.001)
        objects = {obj["id"]: obj for obj in result["objects"]}
        self.assertIn("residual", objects["HIP 26241"])
        self.assertNotIn("residual", objects["M42"])
        self.assertEqual((objects["M42"]["x"], objects["M42"]["y"]), (320, 400))
        crop = (100, 100, 400, 590)
        xy = [[x - 100, y - 100] for x, y in points if 100 < x < 500 and 100 < y < 690]
        detail = identify(HEADER, crop, xy)
        self.assertEqual(detail["status"], "verified")
        m42 = next(o for o in detail["objects"] if o["id"] == "M42")
        self.assertEqual((m42["x"], m42["y"]), (220, 300))

    def test_sip_distortion_and_pc_transform(self):
        sip = dict(
            HEADER,
            CTYPE1="RA---TAN-SIP",
            CTYPE2="DEC--TAN-SIP",
            A_ORDER=2,
            B_ORDER=2,
            A_2_0=1e-5,
            B_1_1=-2e-5,
        )
        for h in [
            sip,
            {k: v for k, v in HEADER.items() if not k.startswith("CD")}
            | dict(CDELT1=-0.002, CDELT2=0.002),
        ]:
            found = _project(sky_header(h), (0, 0, 640, 800))
            item = next(o for o in found if o["id"] == "HIP 26241")
            np.testing.assert_allclose(
                [item["x"], item["y"]],
                WCS(h).all_world2pix([STARS[1]], 0)[0],
                atol=0.001,
            )

    def test_invalid_missing_or_unverified_never_guess(self):
        for h in [
            dict(OBJECT="M42"),
            dict(HEADER, CRPIX1=None),
            dict(HEADER, CRVAL2=99),
            dict(HEADER, CD1_1=0, CD1_2=0),
            dict(HEADER, CTYPE1="RA---AIT"),
            dict(HEADER, A_ORDER=99999),
            dict(HEADER, CRVAL1=float("nan")),
        ]:
            r = identify(h, (0, 0, 640, 800), [])
            self.assertIn(r["status"], ("missing", "invalid"))
            self.assertFalse(r["objects"])
        wrong = identify(HEADER, (0, 0, 640, 800), [[1, 1], [100, 200], [120, 20]])
        self.assertEqual(wrong["status"], "unverified")
        self.assertFalse(wrong["objects"])

    def test_ambiguous_matches_are_dropped(self):
        stars = [dict(x=1, y=1), dict(x=2, y=2)]
        self.assertEqual(_match(stars, [[1, 1]]), [])
        self.assertEqual(_match(stars[:1], [[1, 1], [1, 2]]), [])

    def test_measurements_and_unchanged_export(self):
        client = create_app().test_client()
        kwargs = dict(
            data=field(),
            content_type="application/octet-stream",
            headers={"X-Starlight": "1"},
        )
        result = client.post("/inspect", **kwargs).json
        self.assertEqual(result["sky"]["status"], "verified")
        self.assertGreaterEqual(result["sky"]["matched"], 5)
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertEqual(
            base64.b64decode(result["views"]["final"]["png"]),
            client.post("/render", **kwargs).data,
        )

    def test_reference_wcs_only_and_no_leak_to_advisor(self):
        with tempfile.TemporaryDirectory() as root:
            inputs = lights(Path(root), 5)
            for i, f in enumerate(inputs):
                with fits.open(f, mode="update") as hdus:
                    hdus[0].header.update(dict(HEADER, CRPIX1=100 + i))
            a = analyze(inputs)
            self.assertNotIn("CRPIX1", json.dumps(build_report(a)))
            ref = 1 if a.reference != 1 else 2
            master = stack_analyzed(a, StackOptions(reference=ref))
            buf = BytesIO()
            write_master(buf, master)
            buf.seek(0)
            h = fits.getheader(buf)
            self.assertEqual(h["CRPIX1"], 99 + ref)
            self.assertNotIn("SITELAT", h)
            a.candidates[ref - 1].frame.wcs = {}
            self.assertNotIn(
                "CRPIX1", stack_analyzed(a, StackOptions(reference=ref)).metadata
            )
