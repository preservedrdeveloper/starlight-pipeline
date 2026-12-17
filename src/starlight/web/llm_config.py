"""Write-only local LLM configuration, shared by the optional advisors."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from flask import Blueprint, Response, current_app, request

llm_config = Blueprint("llm_config", __name__)


def setup_llm_config(app):
    app.extensions["llm_config_lock"] = Lock()
    app.register_blueprint(llm_config)


def _spec():
    return current_app.extensions["llm_provider"]


def _path():
    return Path(current_app.config["LLM_CONFIG_DIR"]) / _spec().key_file


def _valid_key(key):
    return (
        isinstance(key, str)
        and 8 <= len(key) <= 512
        and all(33 <= ord(c) <= 126 for c in key)
    )


def _read_key(path):
    # A missing, malformed or inaccessible file must not break offline processing.
    try:
        if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
            return ""
        with path.open("r", encoding="ascii") as source:
            key = source.read(514).strip()
        return key if _valid_key(key) else ""
    except (OSError, UnicodeError):
        return ""


def _save_key(path, key):
    if path.parent.is_symlink():
        raise OSError("Unexpected configuration directory")
    if key is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # A private temporary file, then atomic replace: no partial or public key file.
    temp_path = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="ascii", dir=path.parent, delete=False
        ) as temporary:
            temp_path = Path(temporary.name)
            temporary.write(key + "\n")
        os.replace(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def _credential():
    with current_app.extensions["llm_config_lock"]:
        key = _read_key(_path())
        if key:
            return key, "file"
        key = os.environ.get(_spec().key_env, "").strip()
        return key, "environment" if key else "none"


def get_llm_provider():
    """Construct only the active adapter, with its own credential."""
    key, _ = _credential()
    return _spec().factory(key) if key else None


def llm_status():
    key, source = _credential()
    return dict(**_spec().public(), configured=bool(key), source=source)


@llm_config.get("/llm-config")
def config_status():
    return llm_status()


@llm_config.post("/llm-config")
def update_config():
    request.max_content_length = 4096
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return Response("配置格式无效", 400)
    if data == {"action": "clear"}:
        key = None
    elif set(data) == {"action", "key"} and data["action"] == "set":
        key = data["key"]
        if not isinstance(key, str) or not _valid_key(key.strip()):
            return Response("API Key 格式无效", 400)
        key = key.strip()
    else:
        return Response("配置格式无效", 400)
    try:
        with current_app.extensions["llm_config_lock"]:
            _save_key(_path(), key)
    except OSError:
        return Response("无法保存或清除本机密钥，请检查配置目录权限", 503)
    return llm_status()
