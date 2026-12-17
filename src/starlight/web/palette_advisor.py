"""Explicit review and opt-in for a signed, short-lived scalar palette report."""

import secrets

from flask import Blueprint, Response, current_app, request
from itsdangerous import BadSignature, URLSafeTimedSerializer

from ..advisor.deepseek import AdvisorError
from ..advisor.palette import interpret_palette
from .llm_config import get_deepseek_key

palette_advisor = Blueprint("palette_advisor", __name__)


def serializer():
    return URLSafeTimedSerializer(
        current_app.extensions["palette_review_key"], salt="palette-review-v1"
    )


def setup_palette_advisor(app):
    app.extensions["palette_review_key"] = secrets.token_bytes(32)
    app.register_blueprint(palette_advisor)


def issue_palette_review(report):
    if report is None:
        return None
    return {
        "report": report,
        "confirmation": serializer().dumps(report),
        "configured": bool(get_deepseek_key()),
    }


@palette_advisor.post("/palette-advice")
def review_palette():
    request.max_content_length = 16 * 1024
    data = request.get_json(silent=True)
    if (
        not isinstance(data, dict)
        or set(data) != {"confirm"}
        or not isinstance(data["confirm"], str)
    ):
        return Response("请先生成配色报告并确认", 400)
    try:
        report = serializer().loads(data["confirm"], max_age=600)
    except BadSignature:
        return Response("报告已过期或不匹配，请重新生成预览", 409)
    key = get_deepseek_key()
    if not key:
        return Response("请先在 AI 设置中配置 DeepSeek API Key", 503)
    lock = current_app.extensions["advisor_lock"]
    if not lock.acquire(blocking=False):
        return Response("已有解读请求，请稍后再试", 409)
    try:
        return {"advice": interpret_palette(report, key)}
    except AdvisorError as exc:
        return Response(str(exc), 502, mimetype="text/plain")
    finally:
        lock.release()
