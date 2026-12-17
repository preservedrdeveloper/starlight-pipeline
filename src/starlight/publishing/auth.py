"""Desktop OAuth. Only the local CLI opens a browser or writes credentials."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

SCOPE = "https://www.googleapis.com/auth/drive.file"
HOME = Path.home() / ".config" / "starleaf"
CLIENT = HOME / "google-client.json"
TOKEN = HOME / "drive-token.json"


def authorize():
    from google_auth_oauthlib.flow import InstalledAppFlow

    config = json.loads(CLIENT.read_text(encoding="utf8"))["installed"]
    if (
        config["auth_uri"] != "https://accounts.google.com/o/oauth2/auth"
        or config["token_uri"] != "https://oauth2.googleapis.com/token"
    ):
        raise ValueError("Unexpected OAuth endpoints")
    flow = InstalledAppFlow.from_client_config(
        {"installed": config}, [SCOPE], autogenerate_code_verifier=True
    )
    creds = flow.run_local_server(
        host="127.0.0.1",
        port=0,
        timeout_seconds=180,
        prompt="consent",
        authorization_prompt_message=None,
        success_message="Return to Starleaf to verify your account before uploading.",
    )
    if not creds.refresh_token or set(creds.granted_scopes or creds.scopes) != {SCOPE}:
        raise ValueError("Unexpected Google authorization")
    # Atomic replacement also drops any wider permissions on a previous file.
    tmp = NamedTemporaryFile(dir=TOKEN.parent, mode="w", delete=False)
    path = Path(tmp.name)
    try:
        with tmp:
            tmp.write(creds.to_json())
        path.replace(TOKEN)
    finally:
        path.unlink(missing_ok=True)


def service():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    info = json.loads(TOKEN.read_text(encoding="utf8"))
    if info["scopes"] != [SCOPE]:
        raise ValueError("Reconnect with drive.file only")
    credentials = Credentials.from_authorized_user_info(info, scopes=[SCOPE])
    return build("drive", "v3", credentials=credentials, static_discovery=True)


def main():
    if not CLIENT.is_file():
        raise SystemExit(
            f"请先将 Google 桌面应用 OAuth JSON 放到 {CLIENT}，详见 README。"
        )
    try:
        authorize()
    except Exception:
        raise SystemExit(
            "未完成 Google 授权。请检查桌面应用配置和测试用户，再试一次。"
        ) from None
    print(f"Google Drive 授权已保存到 {TOKEN}，请回到拾星核对账号。")


if __name__ == "__main__":
    main()
