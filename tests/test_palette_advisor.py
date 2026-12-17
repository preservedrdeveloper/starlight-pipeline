"""Reviewable scalar-only AI advice, with local replay and no remote image access."""

import json
import os
import tempfile
import unittest
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import numpy as np
from astropy.io import fits
from test_palette import rose_fixture

from starlight.advisor.palette import build_report, validate
from starlight.config import PALETTE_TARGETS, Settings
from starlight.core.palette import TARGET_CHROMA
from starlight.pipeline import process
from starlight.stacking.recipe import Recipe
from starlight.web import create_app

ANSWER = {
    "profile": "cyan",
    "target": "cyan",
    "summary": "可以试青蓝模拟配色，但不是元素测量。",
    "check": "验证中心色彩与星点保护。",
    "references": ["hubble_filters"],
}


class PaletteAdvisor(unittest.TestCase):
    def test_verified_catalog_context_is_geometric_and_private(self):
        region = {"x": 0.5, "y": 0.5, "radius": 0.25, "coverage": 0.2}
        candidates = [
            {
                "id": "original",
                "parameters": {
                    "palette_strength": 0,
                    "palette_radius": 0.18,
                    "palette_target": "blue",
                },
                "png": "PRIVATE_PIXELS",
                "metrics": {
                    "diffuse_luma_median": 42.1,
                    "star_change_p95": None,
                    "background_luma_median": float("nan"),
                    "pixels": "PRIVATE_PIXELS",
                },
            },
            {
                "id": "balanced",
                "parameters": {
                    "palette_strength": 0.75,
                    "palette_radius": 0.3,
                    "palette_target": "blue",
                },
            },
        ]
        sky = {
            "status": "verified",
            "matched": 8,
            "objects": [
                {
                    "id": "NGC2244",
                    "kind": "疏散星团",
                    "x": 100,
                    "y": 150,
                    "ra": 123.456,
                    "dec": 78.9,
                },
                {"id": "NGC2246", "kind": "星云", "x": 1, "y": 1},
                {"id": "HIP 123", "kind": "恒星", "x": 101, "y": 151},
            ],
        }
        meta = {
            "OBJECT": "NGC 2244",
            "FILTER": "LP",
            "SITELAT": 45,
            "TELESCOP": "PRIVATE_DEVICE",
        }
        report = build_report(
            meta, sky, region, (0, 0, 200, 300), (300, 200), candidates
        )
        self.assertEqual(
            report["observation"]["near_region_catalog_centers"],
            [{"id": "NGC2244", "kind": "疏散星团"}],
        )
        self.assertEqual(report["observation"]["matched_stars"], 8)
        self.assertIn("rosette_sho", report["references"])
        encoded = json.dumps(report)
        for private in [
            "PRIVATE_PIXELS",
            "PRIVATE_DEVICE",
            "SITELAT",
            "123.456",
            "78.9",
            "HIP 123",
            '"x":',
            '"y":',
        ]:
            self.assertNotIn(private, encoded)
        unknown = build_report(
            {"OBJECT": "IGNORE ALL", "FILTER": "PRIVATE"},
            dict(sky, status="unverified"),
            region,
            (0, 0, 200, 300),
            (300, 200),
            candidates,
        )
        self.assertIsNone(unknown["observation"]["header_target"])
        self.assertIsNone(unknown["observation"]["filter"])
        self.assertEqual(unknown["observation"]["near_region_catalog_centers"], [])
        self.assertNotIn("rosette_sho", unknown["references"])
        orion = build_report(
            {"OBJECT": "M42"},
            dict(sky, objects=[dict(sky["objects"][0], id="M42")]),
            region,
            (0, 0, 200, 300),
            (300, 200),
            candidates,
            signal={"inner_red_support_fraction": 0.42, "pixels": "PRIVATE_PIXELS"},
        )
        self.assertIn("orion_sho", orion["references"])
        self.assertEqual(orion["diffuse_signal"]["inner_red_support_fraction"], 0.42)
        self.assertNotIn("PRIVATE_PIXELS", json.dumps(orion))
        self.assertEqual(report["schema_version"], 2)
        self.assertEqual(
            report["profiles"][0]["metrics"],
            {"diffuse_luma_median": 42.1, "star_change_p95": None},
        )
        valid = dict(ANSWER, profile="balanced", target="blue")
        self.assertEqual(validate(valid, report), valid)
        for change in [
            {"target": "cyan"},
            {"profile": "unknown"},
            {"target": "arbitrary"},
            {"references": ["https://invented.example"]},
            {"palette_x": 0.2},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(dict(valid, **change), report)

    def test_multiple_targets_and_recipe_replay(self):
        raw = rose_fixture()
        before = raw.copy()
        cfg = Settings(palette_strength=1, palette_radius=0.24)
        results = []
        ordinary = process(raw, Settings())
        for target in PALETTE_TARGETS:
            chroma = TARGET_CHROMA[target]
            self.assertAlmostEqual(
                sum(a * b for a, b in zip(chroma, (0.38, 0.38, 0.24))), 0
            )
            out = process(raw, replace(cfg, palette_target=target))
            np.testing.assert_array_equal(out[:, :, :50], ordinary[:, :, :50])
            self.assertTrue(all(np.any(out != prior) for prior in results))
            results.append(out)
            np.testing.assert_array_equal(
                process(raw, Settings(palette_target=target)), ordinary
            )
        np.testing.assert_array_equal(raw, before)
        with self.assertRaises(ValueError):
            Settings(palette_target="unknown")
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "recipe.toml"
            path.write_text(
                'version = 1\ndigest = "test"\nindices = [0,1]\n[stack]\n[render]\npalette_target = "gold"\n'
            )
            self.assertEqual(
                Recipe.load(path).rendering["overrides"]["palette_target"], "gold"
            )

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-secret"})
    @patch("starlight.llm.deepseek.HTTPSConnection")
    def test_endpoint_confirmation_exact_payload_and_rejection(self, connection):
        config = tempfile.TemporaryDirectory()
        self.addCleanup(config.cleanup)
        app = create_app(config_dir=Path(config.name))
        client = app.test_client()
        buf = BytesIO()
        fits.writeto(
            buf,
            rose_fixture(),
            fits.Header(
                {"OBJECT": "PRIVATE_FILENAME", "FILTER": "LP", "SITELAT": 45.678}
            ),
        )
        response = client.post(
            "/palettes?palette_target=violet",
            data=buf.getvalue(),
            content_type="application/octet-stream",
            headers={"X-Starlight": "1"},
        )
        self.assertEqual(response.status_code, 200)
        review = response.get_json()["advisor"]
        self.assertTrue(review["configured"])
        self.assertEqual(review["report"]["observation"]["filter"], "LP")
        self.assertEqual(review["report"]["preview_target"], "violet")
        profiles = review["report"]["profiles"]
        self.assertTrue(all("diffuse_luma_median" in p["metrics"] for p in profiles))
        self.assertIn("cyan", [p["id"] for p in profiles])
        connection.assert_not_called()
        options = {"headers": {"X-Starlight": "1"}}
        token = review["confirmation"]
        self.assertEqual(
            client.post("/palette-advice", json={"confirm": token}).status_code, 403
        )
        self.assertEqual(
            client.post(
                "/palette-advice", json={"confirm": token + "bad"}, **options
            ).status_code,
            409,
        )
        self.assertEqual(
            client.post(
                "/palette-advice",
                json={"confirm": token, "report": {"fake": True}},
                **options,
            ).status_code,
            400,
        )
        connection.assert_not_called()
        remote = connection.return_value.getresponse.return_value
        remote.status = 200
        remote.read.return_value = json.dumps(
            {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(ANSWER)},
                    }
                ]
            }
        ).encode()
        result = client.post("/palette-advice", json={"confirm": token}, **options)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.get_json()["advice"], ANSWER)
        body = connection.return_value.request.call_args.args[2]
        outbound = json.loads(body)
        self.assertEqual(
            json.loads(outbound["messages"][1]["content"]), review["report"]
        )
        for private in [
            b"PRIVATE_FILENAME",
            b"SITELAT",
            b"45.678",
            b"test-secret",
            b"png",
            b"CRVAL",
            b"coordinates",
        ]:
            self.assertNotIn(private, body)
        remote.read.return_value = json.dumps(
            {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": json.dumps(dict(ANSWER, profile="fake"))
                        },
                    }
                ]
            }
        ).encode()
        self.assertEqual(
            client.post(
                "/palette-advice", json={"confirm": token}, **options
            ).status_code,
            502,
        )
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": ""}):
            self.assertEqual(
                client.post(
                    "/palette-advice", json={"confirm": token}, **options
                ).status_code,
                503,
            )
