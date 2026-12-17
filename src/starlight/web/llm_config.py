"""Local process-only DeepSeek credentials shared by the optional advisors."""

import os
from threading import Lock

from flask import Blueprint, Response, current_app, request

llm_config = Blueprint("llm_config", __name__)


def setup_llm_config(app):
    app.extensions["deepseek_key"] = None
    app.extensions["llm_config_lock"] = Lock()
    app.register_blueprint(llm_config)


def _credential():
    with current_app.extensions["llm_config_lock"]:
        key = current_app.extensions["deepseek_key"]
        if key is not None:
            return key, "session"
        key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        return key, "environment" if key else "none"


def get_deepseek_key():
    return _credential()[0]


def _status():
    key, source = _credential()
    return dict(provider="deepseek", configured=bool(key), source=source)


@llm_config.get("/llm-config")
def config_status():
    return _status()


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
        if not isinstance(key, str):
            return Response("API Key 格式无效", 400)
        key = key.strip()
        if not 8 <= len(key) <= 512 or not all(33 <= ord(c) <= 126 for c in key):
            return Response("API Key 格式无效", 400)
    else:
        return Response("配置格式无效", 400)
    with current_app.extensions["llm_config_lock"]:
        current_app.extensions["deepseek_key"] = key
    return _status()
