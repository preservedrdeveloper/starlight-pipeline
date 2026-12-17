"""Drive adapter tests use the real Google client with an in-memory HTTP transport."""

import json
import tempfile
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from googleapiclient.discovery import build
from googleapiclient.http import HttpMockSequence

from starlight.publishing import auth, drive
from starlight.web import create_app

USER = "observer@example.org"
ROOT = dict(id="root-id", shared=False, ownedByMe=True, mimeType=drive.FOLDER)
FOLDER = dict(ROOT, id="session-id")
PNG = b"\x89PNG\r\n\x1a\nfixture"
FILE = dict(
    id="image", shared=False, ownedByMe=True, sha256Checksum=sha256(PNG).hexdigest()
)


class Transport(HttpMockSequence):
    def __init__(self, *responses):
        super().__init__(
            [
                r if isinstance(r, tuple) else ({"status": "200"}, json.dumps(r))
                for r in responses
            ]
        )
        self.sent = bytearray()

    def request(self, uri, method="GET", body=None, **kwargs):
        if method == "PUT":
            self.sent.extend(body.read() if hasattr(body, "read") else body)
        return super().request(uri, method, body=body, **kwargs)


class Drive(TestCase):
    def send(self, transport, raw=PNG):
        api = build("drive", "v3", http=transport, static_discovery=True)
        return drive.archive(
            api, "猎户座 M42", "processed.png", "image/png", BytesIO(raw)
        )

    def test_create_private_folders_and_stream_two_chunks(self):
        data = PNG + bytes(8 * 1024**2)
        http = Transport(
            {"files": []},
            ROOT,
            {"files": []},
            FOLDER,
            {"files": []},
            ({"status": "200", "location": "https://example.org/session"}, ""),
            ({"status": "308", "range": "bytes=0-8388607"}, ""),
            dict(FILE, sha256Checksum=sha256(data).hexdigest()),
        )
        self.assertEqual(
            self.send(http, data), dict(folderId=FOLDER["id"], skipped=False)
        )
        self.assertEqual(data, http.sent)
        steps = http.request_sequence
        self.assertEqual(
            [r[1] for r in steps],
            ["GET", "POST", "GET", "POST", "GET", "POST", "PUT", "PUT"],
        )
        for idx, name, parent in [
            (1, "Starleaf", "root"),
            (3, "猎户座 M42", "root-id"),
            (5, "processed.png", "session-id"),
        ]:
            self.assertEqual(json.loads(steps[idx][2])["name"], name)
            self.assertEqual(json.loads(steps[idx][2])["parents"], [parent])
        self.assertIn("uploadType=resumable", steps[5][0])

    def test_skip_identical_and_reject_overwrite(self):
        def existing():
            return Transport({"files": [ROOT]}, {"files": [FOLDER]}, {"files": [FILE]})

        http = existing()
        self.assertTrue(self.send(http)["skipped"])
        self.assertTrue(all(r[1] == "GET" for r in http.request_sequence))
        with self.assertRaisesRegex(drive.ArchiveError, "未覆盖"):
            self.send(existing(), PNG + b"changed")

    def test_never_write_to_ambiguous_shared_or_foreign_folder(self):
        for items in [
            [ROOT, ROOT],
            [dict(ROOT, shared=True)],
            [dict(ROOT, ownedByMe=False)],
            [dict(ROOT, mimeType="image/png")],
        ]:
            http = Transport({"files": items})
            with self.assertRaises(drive.ArchiveError):
                self.send(http)
            self.assertEqual(len(http.request_sequence), 1)

    def test_require_integrity_after_upload(self):
        http = Transport(
            {"files": [ROOT]},
            {"files": [FOLDER]},
            {"files": []},
            ({"status": "200", "location": "https://example.org/session"}, ""),
            dict(FILE, sha256Checksum="mismatch"),
        )
        with self.assertRaisesRegex(drive.ArchiveError, "校验值"):
            self.send(http)

    @patch("google_auth_oauthlib.flow.InstalledAppFlow.from_client_config")
    def test_auth_loopback_single_scope_and_private_token(self, start):
        with tempfile.TemporaryDirectory() as root:
            client = Path(root) / "client.json"
            token = Path(root) / "token.json"
            client.write_text(
                json.dumps(
                    dict(
                        installed=dict(
                            auth_uri="https://accounts.google.com/o/oauth2/auth",
                            token_uri="https://oauth2.googleapis.com/token",
                        )
                    )
                )
            )
            login = start.return_value.run_local_server
            login.return_value = Mock(granted_scopes=[auth.SCOPE], refresh_token="mock")
            login.return_value.to_json.return_value = "mock"
            with (
                patch.object(auth, "CLIENT", client),
                patch.object(auth, "TOKEN", token),
            ):
                auth.authorize()
                self.assertEqual(start.call_args.args[1], [auth.SCOPE])
                self.assertTrue(start.call_args.kwargs["autogenerate_code_verifier"])
                self.assertEqual(login.call_args.kwargs["host"], "127.0.0.1")
                self.assertEqual(token.stat().st_mode & 0o077, 0)
                login.return_value.granted_scopes.append("excess")
                with self.assertRaises(ValueError):
                    auth.authorize()
                self.assertEqual(token.read_text(), "mock")


class DriveWeb(TestCase):
    def setUp(self):
        self.app = create_app()
        self.client = self.app.test_client()
        self.headers = {"X-Starlight": "1"}
        self.enterContext(patch.object(auth, "TOKEN", Path(__file__)))
        self.service = self.enterContext(patch.object(auth, "service"))
        self.service.return_value.about.return_value.get.return_value.execute.return_value = {
            "user": {"emailAddress": USER}
        }
        self.archive = self.enterContext(
            patch.object(
                drive, "archive", return_value={"folderId": "abc", "skipped": False}
            )
        )

    def upload(self, name="processed.png", data=PNG, **extra):
        values = {
            "account": USER,
            "folder": "M42",
            "confirm": "upload",
            "asset": (BytesIO(data), name),
        }
        return self.client.post(
            "/drive/upload", data=values | extra, headers=self.headers
        )

    def test_account_then_upload_only_requested_bytes(self):
        result = self.client.post("/drive/account", headers=self.headers)
        self.assertEqual(result.json, {"email": USER})
        self.archive.assert_not_called()

        def check(service, folder, name, mime, stream):
            self.assertEqual(
                (folder, name, mime, stream.read()),
                ("M42", "processed.png", "image/png", PNG),
            )
            return {"folderId": "abc", "skipped": False}

        self.archive.side_effect = check
        self.assertEqual(self.upload().json["folderId"], "abc")

    def test_invalid_or_unconfirmed_requests_never_call_drive(self):
        for data in (
            dict(name="raw.fits"),
            dict(name="master.fits", data=b"SIMPLE  ="),
            dict(data=b"other"),
            dict(confirm=""),
            dict(folder="../new"),
            dict(folder="evil'"),
            dict(name="report.json", data=b""),
        ):
            self.assertEqual(self.upload(**data).status_code, 400)
        self.headers["Origin"] = "https://example.org"
        self.assertEqual(self.upload().status_code, 403)
        self.service.assert_not_called()

    def test_account_change_lock_unconfigured_and_upstream_error(self):
        self.assertEqual(self.upload(account="wrong").status_code, 409)
        with self.app.extensions["drive_lock"]:
            self.assertEqual(self.upload().status_code, 409)
        with patch.object(auth, "TOKEN", Path(__file__).with_suffix(".missing")):
            self.assertEqual(self.upload().status_code, 503)
        self.service.side_effect = RuntimeError("SECRET")
        result = self.upload()
        self.assertEqual(result.status_code, 502)
        self.assertNotIn(b"SECRET", result.data)
        self.archive.assert_not_called()
