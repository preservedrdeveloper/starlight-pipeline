"""Interactive selection must predict the exact integration and leave sources intact."""

import tempfile
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import numpy as np
from astropy.io import fits
from stack_fixture import lights

from starlight.stacking import StackOptions, analyze, preview, stack_analyzed
from starlight.stacking.cli import main
from starlight.stacking.recipe import Recipe
from starlight.stacking.selection import select
from starlight.web import create_app


class AnalysisTest(TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.files = lights(cls.root, 6)
        cls.analysis = analyze(cls.files)

    def test_preview_and_integration_share_plan_without_reanalysis(self):
        a = self.analysis
        original = preview(a)
        indices = [i for i in range(1, 7) if i != a.reference]
        opts = StackOptions(method="mean", reference=indices[-1], keep=0.8)
        with (
            patch("starlight.stacking.pipeline.measure", side_effect=AssertionError),
            patch("starlight.stacking.pipeline.register", side_effect=AssertionError),
        ):
            with patch(
                "starlight.stacking.integration.pixels", side_effect=AssertionError
            ):
                plan = preview(a, opts, indices=indices)
            master = stack_analyzed(a, opts, indices=indices)
            other = stack_analyzed(a, StackOptions(sigma=None))
        self.assertEqual(plan["frames"], master.report["frames"])
        self.assertEqual(plan["accepted"], 4)
        self.assertEqual(plan["seconds"], 40)
        self.assertEqual(plan["reference"], indices[-1])
        self.assertEqual(plan["registration_reference"], a.reference)
        self.assertEqual(plan["frames"][a.reference - 1]["reason"], "手动排除")
        self.assertEqual(other.report["accepted"], 6)
        self.assertEqual(preview(a), original)
        self.assertFalse(plan["clipping_active"])
        self.assertTrue(np.isfinite(master.image).all())
        self.assertGreaterEqual(master.coverage.min(), 1)

    def test_rebase_maps_output_xy_to_each_source(self):
        a = self.analysis
        ref = 1 if a.reference != 1 else 2
        _, used = select(a, StackOptions(reference=ref), None)
        np.testing.assert_array_equal(used[0].inverse, np.eye(3))
        for candidate in used:
            base = a.candidates[candidate.metrics.index - 1]
            np.testing.assert_allclose(
                candidate.inverse @ a.candidates[ref - 1].inverse,
                base.inverse,
                atol=1e-10,
            )

    def test_thresholds_before_ranking_and_empty_preview(self):
        a = self.analysis
        for opts in [
            StackOptions(min_stars=999999),
            StackOptions(max_fwhm=0.1),
            StackOptions(max_eccentricity=0.001),
            StackOptions(max_rms=0.00001),
        ]:
            p = preview(a, opts)
            self.assertLess(p["accepted"], 2)
            with self.assertRaises(ValueError):
                stack_analyzed(a, opts)
        self.assertEqual(preview(a, indices=[])["accepted"], 0)
        self.assertEqual(
            preview(a, StackOptions(keep=0.5), indices=[1, 2, 3])["accepted"], 2
        )
        with self.assertRaisesRegex(ValueError, "参考帧"):
            preview(a, StackOptions(reference=1), indices=[2, 3])
        for bad in [[1, 1], [0, 2], [2, 7], [True, 2], "all"]:
            with self.assertRaises(ValueError):
                preview(a, indices=bad)

    def test_recipe_rejects_changed_sequence_and_invalid_version(self):
        recipe = self.root / "test.toml"
        output = self.root / "unexpected.fits"
        text = f'version = 1\ndigest = "{self.analysis.digest}"\nindices = [1,2,3]\n[stack]\nsigma = 0\n'
        recipe.write_text(text)
        self.assertIsNone(Recipe.load(recipe).options.sigma)
        err = StringIO()
        with (
            self.assertRaises(SystemExit),
            redirect_stderr(err),
            redirect_stdout(StringIO()),
        ):
            main(
                [
                    *map(str, reversed(self.files)),
                    "--recipe",
                    str(recipe),
                    "-o",
                    str(output),
                ]
            )
        self.assertIn("排列顺序", err.getvalue())
        self.assertFalse(output.exists())
        for bad in [
            text.replace("version = 1", "version = 2"),
            text + "typo = 1",
            text + '[render]\npreset = "/private/path"',
        ]:
            recipe.write_text(bad)
            with self.assertRaises(ValueError):
                Recipe.load(recipe)


class LocalBatchTest(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.files = lights(Path(tmp.name), 4)
        app = create_app()
        app.testing = True
        self.cache = app.extensions["stack_cache"]
        self.addCleanup(self.cache.clear)
        self.c = app.test_client()
        self.headers = {"X-Starlight": "1"}
        self.url = f"/stack/{uuid4()}"

    def upload(self, url):
        r = self.c.post(
            url + "/analyze",
            data={
                "frames": [
                    (BytesIO(p.read_bytes()), "../input.fit") for p in self.files
                ]
            },
            headers=self.headers,
        )
        r.request.environ["wsgi.input"].close()
        self.assertEqual(r.status_code, 200, r.data)
        self.assertNotIn(b"input.fit", r.data)
        self.assertNotIn(b"SITELAT", r.data)
        return r.json

    def test_repeated_integration_and_clear(self):
        data = self.upload(self.url)
        folder = Path(self.cache.folder.name)
        self.assertEqual(len(list(folder.glob("*.fit"))), 4)
        self.assertEqual(self.c.delete(self.url).status_code, 403)
        self.assertEqual(
            self.c.post(
                self.url + "/preview",
                headers={**self.headers, "Origin": "https://other.example"},
                json={},
            ).status_code,
            403,
        )
        with patch("starlight.web.cache.analyze", side_effect=AssertionError):
            for indices in [[1, 2], [2, 3, 4]]:
                args = {"indices": indices, "stack": {"sigma": 0, "iterations": 1}}
                planned = self.c.post(
                    self.url + "/preview", headers=self.headers, json=args
                ).json
                self.assertEqual(data["digest"], planned["digest"])
                with self.c.post(
                    self.url + "/integrate", headers=self.headers, json=args
                ) as r:
                    self.assertEqual(r.status_code, 200)
                    self.assertEqual(
                        fits.getheader(BytesIO(r.data))["TOTALEXP"], planned["seconds"]
                    )
        self.assertEqual(self.c.delete(self.url, headers=self.headers).status_code, 204)
        self.assertFalse(folder.exists())
        self.assertEqual(
            self.c.post(
                self.url + "/integrate", headers=self.headers, json={}
            ).status_code,
            410,
        )

    def test_expiry_and_replacement_cannot_delete_new_upload(self):
        self.upload(self.url)
        timer = self.cache.timer
        folder = Path(self.cache.folder.name)
        other = f"/stack/{uuid4()}"
        self.upload(other)
        self.assertFalse(folder.exists())
        timer.function()
        self.assertEqual(self.c.delete(self.url, headers=self.headers).status_code, 410)
        self.assertEqual(
            self.c.post(other + "/preview", headers=self.headers, json={}).status_code,
            200,
        )
        folder = Path(self.cache.folder.name)
        # Simulate expiry deterministically, without waiting half an hour.
        current = self.cache.timer
        current.function()
        self.assertFalse(folder.exists())
        self.assertEqual(
            self.c.post(other + "/preview", headers=self.headers, json={}).status_code,
            410,
        )

    def test_bad_plan_does_not_poison_cache(self):
        self.upload(self.url)
        for payload in [
            {"indices": [1]},
            {"stack": {"tile": 17.5}},
            {"stack": {"iterations": 0}},
            {"stack": {"keep": True}},
            {"stack": {"max_rms": 1}},
            {"stack": {"min_stars": -2}},
            {"stack": {"max_eccentricity": 1.5}},
            {"typo": 4},
            [],
        ]:
            r = self.c.post(self.url + "/integrate", headers=self.headers, json=payload)
            self.assertEqual(r.status_code, 400)
        self.assertEqual(
            self.c.post(self.url + "/preview", headers=self.headers, json={}).json[
                "accepted"
            ],
            4,
        )
