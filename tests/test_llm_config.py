"""Credentials are write-only, process-scoped, and never sent to an advisor implicitly."""

import os
from unittest import TestCase
from unittest.mock import patch

from starlight.web import create_app
from starlight.web.llm_config import get_deepseek_key

HEADERS = {"X-Starlight": "1"}


class LLMConfigTests(TestCase):
    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": ""})
    def test_session_lifecycle_and_isolation(self):
        app = create_app()
        client = app.test_client()
        response = client.get("/llm-config")
        self.assertEqual(
            response.json,
            {"provider": "deepseek", "configured": False, "source": "none"},
        )
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        secret = "sk-fixture-123456789"
        payload = {"action": "set", "key": secret}
        with patch("starlight.advisor.deepseek.HTTPSConnection") as network:
            response = client.post("/llm-config", json=payload, headers=HEADERS)
            network.assert_not_called()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["source"], "session")
        self.assertNotIn(secret, response.get_data(as_text=True))
        status = app.test_client().get("/llm-config")
        self.assertTrue(status.json["configured"])
        self.assertNotIn(secret, status.get_data(as_text=True))
        with app.app_context():
            self.assertEqual(get_deepseek_key(), secret)
        self.assertFalse(
            create_app().test_client().get("/llm-config").json["configured"]
        )
        response = client.post("/llm-config", json={"action": "clear"}, headers=HEADERS)
        self.assertEqual(response.json["source"], "none")

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "env-fixture-key"})
    def test_environment_fallback_and_guard(self):
        app = create_app()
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
            "session",
        )
        with app.app_context():
            self.assertEqual(get_deepseek_key(), "session-fixture-key")
        self.assertEqual(
            client.post("/llm-config", json={"action": "clear"}, headers=HEADERS).json[
                "source"
            ],
            "environment",
        )
        with app.app_context():
            self.assertEqual(get_deepseek_key(), "env-fixture-key")
