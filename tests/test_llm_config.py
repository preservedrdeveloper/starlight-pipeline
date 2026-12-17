"""Credentials are write-only, local and persistent, and never sent to an advisor implicitly."""

import os
import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from starlight.web import create_app
from starlight.web.llm_config import get_llm_provider

HEADERS = {"X-Starlight": "1"}


class LLMConfigTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name) / "config"
        self.key_path = self.directory / "deepseek.key"

    def app(self):
        return create_app(config_dir=self.directory)

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": ""})
    def test_file_lifecycle_and_restart(self):
        app = self.app()
        client = app.test_client()
        response = client.get("/llm-config")
        self.assertEqual(
            {k: response.json[k] for k in ("provider", "configured", "source")},
            {"provider": "deepseek", "configured": False, "source": "none"},
        )
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        secret = "sk-fixture-123456789"
        payload = {"action": "set", "key": secret}
        with patch("starlight.llm.deepseek.HTTPSConnection") as network:
            response = client.post("/llm-config", json=payload, headers=HEADERS)
            network.assert_not_called()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["source"], "file")
        self.assertNotIn(secret, response.get_data(as_text=True))
        status = app.test_client().get("/llm-config")
        self.assertTrue(status.json["configured"])
        self.assertNotIn(secret, status.get_data(as_text=True))
        with app.app_context():
            self.assertEqual(get_llm_provider()._key, secret)
        self.assertEqual(self.key_path.read_text(), secret + "\n")
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.key_path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
        restarted = self.app()
        self.assertTrue(restarted.test_client().get("/llm-config").json["configured"])
        with restarted.app_context():
            self.assertEqual(get_llm_provider()._key, secret)
        self.assertFalse(
            create_app(config_dir=self.directory.parent / "other")
            .test_client()
            .get("/llm-config")
            .json["configured"]
        )
        response = client.post("/llm-config", json={"action": "clear"}, headers=HEADERS)
        self.assertEqual(response.json["source"], "none")
        self.assertFalse(self.key_path.exists())
        self.assertFalse(self.app().test_client().get("/llm-config").json["configured"])

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "env-fixture-key"})
    def test_environment_fallback_and_guard(self):
        app = self.app()
        client = app.test_client()
        self.assertEqual(client.get("/llm-config").json["source"], "environment")
        payload = {"action": "set", "key": "session-fixture-key"}
        self.assertEqual(client.post("/llm-config", json=payload).status_code, 403)
        self.assertEqual(
            client.post(
                "/llm-config",
                json=payload,
                headers={**HEADERS, "Origin": "https://other.example"},
            ).status_code,
            403,
        )
        for invalid in [
            {"action": "set", "key": "secret with spaces"},
            {"action": "set", "key": "short"},
            {"action": "set", "key": 1337},
            {"action": "set", "key": "a" * 513},
            {"action": "set", "key": "valid-key", "provider": "other"},
            {"action": "clear", "key": "unexpected"},
        ]:
            self.assertEqual(
                client.post("/llm-config", json=invalid, headers=HEADERS).status_code,
                400,
            )
        self.assertEqual(client.get("/llm-config").json["source"], "environment")
        self.assertEqual(
            client.post("/llm-config", json=payload, headers=HEADERS).json["source"],
            "file",
        )
        with app.app_context():
            self.assertEqual(get_llm_provider()._key, "session-fixture-key")
        self.assertEqual(
            client.post("/llm-config", json={"action": "clear"}, headers=HEADERS).json[
                "source"
            ],
            "environment",
        )
        with app.app_context():
            self.assertEqual(get_llm_provider()._key, "env-fixture-key")

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "env-fixture-key"})
    def test_failed_replacement_preserves_key_and_cleans_temp_file(self):
        client = self.app().test_client()
        self.assertEqual(
            client.post(
                "/llm-config",
                json={"action": "set", "key": "first-fixture-key"},
                headers=HEADERS,
            ).status_code,
            200,
        )
        with patch(
            "starlight.web.llm_config.os.replace", side_effect=OSError("private-error")
        ):
            response = client.post(
                "/llm-config",
                json={"action": "set", "key": "other-fixture-key"},
                headers=HEADERS,
            )
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private-error", response.get_data(as_text=True))
        self.assertNotIn("other-fixture-key", response.get_data(as_text=True))
        self.assertEqual(self.key_path.read_text(), "first-fixture-key\n")
        self.assertEqual(list(self.directory.iterdir()), [self.key_path])

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "env-fixture-key"})
    def test_malformed_local_file_falls_back(self):
        self.directory.mkdir()
        self.key_path.write_bytes(b"bad\xffkey")
        app = self.app()
        self.assertEqual(
            app.test_client().get("/llm-config").json["source"], "environment"
        )
        with app.app_context():
            self.assertEqual(get_llm_provider()._key, "env-fixture-key")
