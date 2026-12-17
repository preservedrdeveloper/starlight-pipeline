"""A different protocol adapter exercises both real advisor routes, with no HTTP."""

import os
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from astropy.io import fits
from test_advisor import ANSWER as STACK_ANSWER
from test_advisor import fixture
from test_palette import rose_fixture
from test_palette_advisor import ANSWER as PALETTE_ANSWER

from starlight.llm.providers import PROVIDERS, ProviderSpec
from starlight.web import create_app

HEADERS = {"X-Starlight": "1"}


class ProviderSwitch(TestCase):
    def test_alternate_provider_uses_same_advisors_and_own_key(self):
        # This mock is a second provider implementing only the public interface.
        adapter = Mock(spec=["generate_json"])
        factory = Mock(return_value=adapter)
        spec = ProviderSpec(
            "fixture",
            "Fixture LLM",
            "fixture-model",
            "FIXTURE_LLM_KEY",
            "https://example.org/keys",
            factory,
        )
        with (
            TemporaryDirectory() as root,
            patch.dict(PROVIDERS, {"fixture": spec}),
            patch.dict(
                os.environ,
                {"DEEPSEEK_API_KEY": "deepseek-only-key", "FIXTURE_LLM_KEY": ""},
            ),
        ):
            directory = Path(root) / "config"
            deepseek_app = create_app(config_dir=directory, llm_provider="deepseek")
            deepseek = deepseek_app.test_client()
            self.assertEqual(
                deepseek.post(
                    "/llm-config",
                    json={"action": "set", "key": "old-deepseek-key"},
                    headers=HEADERS,
                ).status_code,
                200,
            )
            app = create_app(config_dir=directory, llm_provider="fixture")
            client = app.test_client()
            status = client.get("/llm-config").json
            self.assertEqual(status["provider"], "fixture")
            self.assertFalse(status["configured"])
            self.assertEqual(status["key_file"], "./config/fixture.key")
            self.assertEqual(status["model"], "fixture-model")
            self.assertEqual(
                client.post(
                    "/llm-config",
                    json={"action": "set", "key": "fixture-only-key"},
                    headers=HEADERS,
                ).status_code,
                200,
            )
            self.assertEqual(
                (directory / "deepseek.key").read_text(), "old-deepseek-key\n"
            )
            self.assertEqual(
                (directory / "fixture.key").read_text(), "fixture-only-key\n"
            )
            # A real stack report and signed palette report, without sending anything.
            cache = app.extensions["stack_cache"]
            self.addCleanup(cache.clear)
            cache.analysis = fixture()
            cache.token = uuid4()
            stack_url = f"/stack/{cache.token}/advisor"
            stack_review = client.post(stack_url, json={}, headers=HEADERS).json
            self.assertEqual(stack_review["provider_name"], "Fixture LLM")
            buf = BytesIO()
            fits.writeto(buf, rose_fixture())
            palette_review = client.post(
                "/palettes",
                data=buf.getvalue(),
                content_type="application/octet-stream",
                headers=HEADERS,
            ).json["advisor"]
            self.assertEqual(palette_review["provider_name"], "Fixture LLM")
            factory.assert_not_called()
            adapter.generate_json.assert_not_called()

            for url, review, answer in [
                (stack_url, stack_review, STACK_ANSWER),
                ("/palette-advice", palette_review, PALETTE_ANSWER),
            ]:
                adapter.generate_json.return_value = answer
                response = client.post(
                    url, json={"confirm": review["confirmation"]}, headers=HEADERS
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json["advice"], answer)
                factory.assert_called_with("fixture-only-key")
                self.assertEqual(
                    adapter.generate_json.call_args.kwargs["report"], review["report"]
                )
                self.assertTrue(adapter.generate_json.call_args.kwargs["system_prompt"])
                # Domain validation is not delegated to provider transport.
                adapter.generate_json.return_value = {**answer, "action": "render"}
                self.assertEqual(
                    client.post(
                        url, json={"confirm": review["confirmation"]}, headers=HEADERS
                    ).status_code,
                    502,
                )

            self.assertEqual(
                client.post(
                    "/llm-config", json={"action": "clear"}, headers=HEADERS
                ).json["source"],
                "none",
            )
            self.assertTrue(deepseek.get("/llm-config").json["configured"])
            self.assertTrue((directory / "deepseek.key").exists())

    def test_unknown_provider_is_not_an_arbitrary_endpoint(self):
        with self.assertRaisesRegex(ValueError, "Unsupported LLM provider"):
            create_app(llm_provider="https://other.example")
