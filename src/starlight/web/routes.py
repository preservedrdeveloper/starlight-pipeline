"""HTTP boundary for the bundled UI. Restrict untrusted inputs here."""

from base64 import b64encode
from io import BytesIO

from flask import Blueprint, Response, current_app, request, send_file

from ..config import RENDER_KNOBS, STRING_KNOBS
from ..diagnostics import inspect_job
from ..diagnostics.palette_proofs import palette_proofs
from ..image_io import encode_png
from ..pipeline import prepare
from .palette_advisor import issue_palette_review

studio = Blueprint("studio", __name__)
KNOBS = RENDER_KNOBS


@studio.get("/")
@studio.get("/index.html")
def index():
    with current_app.open_resource("static/index.html") as stream:
        return (
            stream.read()
            .decode("utf8")
            .replace('data-native="false"', 'data-native="true"')
        )


@studio.after_app_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def uploaded_job():
    args = request.args
    if set(args) - KNOBS - {"preset", "view"} or any(
        len(args.getlist(k)) != 1 for k in args
    ):
        raise ValueError("Unknown or duplicate argument")
    overrides = {
        k: args[k] if k in STRING_KNOBS else float(args[k]) for k in KNOBS & args.keys()
    }
    blob = request.get_data(cache=False)
    if not blob.startswith(b"SIMPLE  ="):
        raise ValueError("Expected uncompressed FITS")
    # HTTP accepts preset names only. The CLI can also pass a local Path.
    return prepare(
        BytesIO(blob),
        preset=args.get("preset", "default"),
        view=args.get("view", "full"),
        overrides=overrides,
        max_pixels=12_000_000,
    )


def inspection_response(job):
    report = inspect_job(job)
    for view in report["views"].values():
        view["png"] = b64encode(view["png"]).decode("ascii")
    return report


def render_response(job):
    out = BytesIO()
    encode_png(out, job.render())
    out.seek(0)
    return send_file(
        out, mimetype="image/png", as_attachment=True, download_name="starlight.png"
    )


@studio.before_app_request
def guard():
    if request.method != "POST" and request.blueprint != "batch":
        return None
    origin = request.host_url.rstrip("/")
    if (
        request.headers.get("X-Starlight") != "1"
        or request.headers.get("Origin", origin) != origin
    ):
        return Response("只接受同源请求", 403)
    return None


@studio.post("/inspect", defaults={"kind": "inspect"})
@studio.post("/render", defaults={"kind": "render"})
@studio.post("/palettes", defaults={"kind": "palettes"})
def submit(kind):
    if request.mimetype != "application/octet-stream":
        return Response("请选择 FITS 文件", 415)
    lock = current_app.extensions["render_lock"]
    if not lock.acquire(blocking=False):
        return Response("已有导出任务，请稍后重试", 409)
    try:
        try:
            job = uploaded_job()
        except (
            ValueError,
            OSError,
            EOFError,
            TypeError,
            OverflowError,
            KeyError,
            IndexError,
        ):
            return Response("请检查 FITS 文件、预设、画幅和处理参数", 400)
        try:
            if kind == "palettes":
                report = palette_proofs(job)
                report["advisor"] = issue_palette_review(
                    report.pop("advisor_report", None)
                )
                for proof in report["candidates"]:
                    for key in ("png", "focus_png"):
                        if key in proof:
                            proof[key] = b64encode(proof[key]).decode("ascii")
                return report
            return (
                inspection_response(job) if kind == "inspect" else render_response(job)
            )
        except ValueError:
            return Response("无法处理该图像，请检查背景采样区域与图像数据", 400)
    finally:
        lock.release()
