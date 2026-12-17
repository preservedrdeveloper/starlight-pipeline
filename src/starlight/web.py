"""Loopback-only renderer. Static builds do previews entirely in the browser."""

import argparse
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from threading import Lock

from flask import Flask, Response, request, send_file

from .config import load_settings
from .image_io import encode_png, read_frame
from .inspection import describe, inspect_frame
from .pipeline import process

STATIC = Path(__file__).with_name("static")
app = Flask(__name__, static_folder="static", static_url_path="")
app.config.update(
    MAX_CONTENT_LENGTH=96 * 1024**2, TRUSTED_HOSTS=["127.0.0.1", "localhost"]
)
busy = Lock()
KNOBS = {"stretch", "contrast", "noise_scale", "saturation", "stars"}


@app.get("/")
def index():
    return (
        (STATIC / "index.html")
        .read_text(encoding="utf8")
        .replace('data-native="false"', 'data-native="true"')
    )


@app.after_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.post("/inspect")
@app.post("/render")
def export_png():
    # Never accept form posts or cross-origin requests. No file paths from clients.
    if request.headers.get("X-Starlight") != "1" or request.headers.get(
        "Origin", request.host_url.rstrip("/")
    ) != request.host_url.rstrip("/"):
        return Response("只接受同源请求", 403)
    if request.mimetype != "application/octet-stream":
        return Response("请选择 FITS 文件", 415)
    if not busy.acquire(blocking=False):
        return Response("已有导出任务，请稍后重试", 409)
    try:
        preset = request.args.get("preset", "default")
        if preset not in {"auto", "default", "m42"} or set(request.args) - KNOBS - {
            "preset",
            "view",
        }:
            return Response("未知预设或参数", 400)
        blob = request.get_data(cache=False)
        if not blob.startswith(b"SIMPLE  ="):
            return Response("需要未压缩的 RGB FITS", 400)
        image, meta = read_frame(BytesIO(blob), max_pixels=12_000_000)
        _, h, w = image.shape
        if preset == "auto":
            is_m42 = str(meta.get("OBJECT", "")).replace(" ", "").lower() == "m42"
            preset = "m42" if is_m42 and (w, h) == (2160, 3840) else "default"
        cfg = replace(
            load_settings(None if preset == "default" else preset),
            **{key: float(request.args[key]) for key in KNOBS & request.args.keys()},
        )
        if preset == "m42" and (w, h) != (2160, 3840):
            return Response("M42 预设需要 2160 × 3840 画幅", 400)
        x, y, cw, ch = cfg.crop(request.args.get("view", "full"), w, h)
        if request.path == "/inspect":
            crop = (x, y, cw, ch)
            return {
                "info": describe(meta, w, h, preset, crop),
                **inspect_frame(image, cfg, crop),
            }
        rendered = process(image, cfg)
        out = BytesIO()
        encode_png(out, rendered[:, y : y + ch, x : x + cw])
        out.seek(0)
        return send_file(
            out, mimetype="image/png", as_attachment=True, download_name="starlight.png"
        )
    except (
        ValueError,
        OSError,
        EOFError,
        TypeError,
        OverflowError,
        KeyError,
        IndexError,
    ):
        return Response("请检查 FITS 文件、画幅和处理参数", 400)
    finally:
        busy.release()


def main():
    parser = argparse.ArgumentParser(description="Local Starlight studio")
    parser.add_argument("--port", type=int, default=8765)
    app.run(host="127.0.0.1", port=parser.parse_args().port, debug=False)


if __name__ == "__main__":
    main()
