"""Local analysis, selection and integration with a compatible one-shot endpoint."""

from base64 import b64encode
from math import ceil
from tempfile import TemporaryFile

import numpy as np
from flask import Blueprint, Response, current_app, request, send_file

from ..diagnostics.inspection import encoded
from ..stacking import StackOptions, preview, stack, stack_analyzed
from ..stacking.export import write_master
from ..stacking.recipe import parameters

batch = Blueprint("batch", __name__)


def map_preview(data, coverage):
    """Pool on the count maps so isolated defects survive downsampling."""
    stride = ceil(max(data.shape) / 480)
    pool = np.minimum if coverage else np.maximum
    for axis in (0, 1):
        data = pool.reduceat(data, np.arange(0, data.shape[axis], stride), axis=axis)
    low, high = int(data.min()), int(data.max())
    level = (data.astype(float) - low) / max(1, high - low)
    if coverage and high == low:
        level.fill(1)
    color = [74, 205, 184] if coverage else [255, 183, 58]
    rgb = np.array([14, 19, 29])[:, None, None] + level * np.array(color)[:, None, None]
    return dict(
        png=b64encode(encoded(rgb.clip(0, 255).astype("uint8"))).decode("ascii"),
        low=low,
        high=high,
    )


@batch.get("/stack/<uuid:token>")
def status(token):
    active, data = current_app.extensions.get("stack_status", (None, None))
    if active != token:
        return {"stage": "waiting"}
    return data


def export(master, token):
    output = TemporaryFile()
    try:
        write_master(output, master)
        output.seek(0)
        report = dict(
            stage="complete",
            report=master.report,
            maps=[
                map_preview(master.coverage, True),
                map_preview(master.rejection, False),
            ],
        )
        current_app.extensions["stack_status"] = (token, report)
        return send_file(
            output,
            mimetype="application/fits",
            as_attachment=True,
            download_name="starleaf-master.fits",
        )
    except BaseException:
        output.close()
        raise


@batch.delete("/stack/<uuid:token>", defaults={"action": "clear"})
@batch.post("/stack/<uuid:token>", defaults={"action": "oneshot"})
@batch.post("/stack/<uuid:token>/<any(analyze,preview,integrate):action>")
def run(token, action):
    lock = current_app.extensions["render_lock"]
    cache = current_app.extensions["stack_cache"]
    if not lock.acquire(blocking=False):
        return Response("已有处理任务，请稍后重试", 409)

    def progress(stage, i, n):
        current_app.extensions["stack_status"] = (
            token,
            dict(stage=stage, done=i, total=n),
        )

    try:
        if action in ("oneshot", "analyze"):
            if request.mimetype != "multipart/form-data":
                return Response("请选择多个 FITS 单帧", 415)
            progress("upload", 0, 1)
            request.max_content_length = current_app.config["MAX_BATCH_BYTES"]
            request.max_form_parts = 512
            files = request.files.getlist("frames")
            if action == "analyze":
                analysis = cache.create(token, files, progress)
                progress("ready", 1, 1)
                return preview(analysis)
            try:
                sigma = float(request.args.get("sigma", "4"))
                options = StackOptions(
                    request.args.get("method", "weighted"),
                    sigma or None,
                    float(request.args.get("keep", "1")),
                )
            except ValueError:
                return Response("请检查堆叠参数", 400)
            master = stack([f.stream for f in files], options, progress=progress)
        else:
            if cache.token != token:
                return Response("分析已过期或已被替换，请重新分析", 410)
            if action == "clear":
                cache.clear()
                if current_app.extensions.get("stack_status", (None,))[0] == token:
                    current_app.extensions.pop("stack_status")
                return "", 204
            request.max_content_length = 64 * 1024
            options, indices = parameters(request.get_json(silent=True))
            if action == "preview":
                cache.refresh()
                return preview(cache.analysis, options, indices=indices)
            master = stack_analyzed(
                cache.analysis, options, indices=indices, progress=progress
            )
        progress("export", 0, 1)
        result = export(master, token)
        if action == "integrate":
            cache.refresh()
        return result
    except ValueError as exc:
        if action != "preview":
            progress("failed", 0, 1)
        return Response(str(exc), 400, mimetype="text/plain")
    except OSError:
        progress("failed", 0, 1)
        return Response("读取或写入失败，请检查文件和临时磁盘空间", 400)
    finally:
        lock.release()
