"""Preview locally before sharing the identical sanitized report on explicit opt-in."""

import json
from hashlib import sha256

from flask import Blueprint, Response, current_app, request

from ..advisor import build_report
from ..advisor.stack import interpret
from ..advisor.tuning import evaluate, local_trial
from ..llm import LLMError
from ..stacking.recipe import parameters
from .llm_config import get_llm_provider, llm_status

advisor = Blueprint("advisor", __name__)


@advisor.post("/stack/<uuid:token>/advisor")
def review(token):
    request.max_content_length = 64 * 1024
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return Response("请提供选帧设置", 400)
    objective = data.pop("objective", "balanced")
    confirm = data.pop("confirm", None)
    cache = current_app.extensions["stack_cache"]
    if not cache.lock.acquire(blocking=False):
        return Response("正在处理图像，请稍后重试", 409)
    try:
        if cache.token != token:
            return Response("请重新分析单帧", 410)
        opts, indices = parameters(data)
        analysis = cache.analysis
        report = build_report(analysis, opts, indices=indices, objective=objective)
        cache.refresh()
    except ValueError as exc:
        return Response(str(exc), 400, mimetype="text/plain")
    finally:
        cache.lock.release()

    digest = sha256(
        json.dumps(report, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()
    if confirm is None:
        return dict(
            report=report,
            confirmation=digest,
            **llm_status(),
            local_trial=local_trial(analysis, opts, indices, report),
        )
    if confirm != digest:
        return Response("报告已改变，请重新查看后再发送", 409)
    provider = get_llm_provider()
    if provider is None:
        return Response("请先在 AI 设置中配置 API Key", 503)
    # Never hold the image processing lock during network I/O.
    lock = current_app.extensions["advisor_lock"]
    if not lock.acquire(blocking=False):
        return Response("已有解读请求，请稍后再试", 409)
    try:
        advice = interpret(report, provider)
        try:
            trial = evaluate(analysis, opts, indices, report, advice["changes"])
        except ValueError as exc:
            return Response(str(exc), 422, mimetype="text/plain")
        return dict(advice=advice, trial=trial)
    except LLMError as exc:
        return Response(str(exc), 502, mimetype="text/plain")
    finally:
        lock.release()
