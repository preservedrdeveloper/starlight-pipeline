"""One local multipart job. Only the last progress/report survives the request."""

from base64 import b64encode
from math import ceil
from tempfile import TemporaryFile

import numpy as np
from flask import Blueprint, Response, current_app, request, send_file

from ..diagnostics.inspection import encoded
from ..stacking import StackOptions, stack
from ..stacking.export import write_master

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


@batch.post("/stack/<uuid:token>")
def run(token):
    if request.mimetype != "multipart/form-data":
        return Response("请选择多个 FITS 单帧", 415)
    lock = current_app.extensions["render_lock"]
    if not lock.acquire(blocking=False):
        return Response("已有处理任务，请稍后重试", 409)

    def progress(stage, i, n):
        current_app.extensions["stack_status"] = (
            token,
            dict(stage=stage, done=i, total=n),
        )

    try:
        progress("upload", 0, 1)
        # Only this endpoint accepts a large batch. Werkzeug spools files to
        # temporary storage and closes all streams at request teardown.
        request.max_content_length = current_app.config["MAX_BATCH_BYTES"]
        request.max_form_parts = 512
        try:
            sigma = float(request.args.get("sigma", "4"))
            options = StackOptions(
                request.args.get("method", "weighted"),
                sigma or None,
                float(request.args.get("keep", "1")),
            )
        except ValueError:
            return Response("请检查堆叠参数", 400)
        files = request.files.getlist("frames")
        try:
            master = stack([f.stream for f in files], options, progress=progress)
        except ValueError as exc:
            progress("failed", 0, 1)
            return Response(str(exc), 400, mimetype="text/plain")
        progress("export", 0, 1)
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
    except OSError:
        return Response("读取或写入失败，请检查文件和临时磁盘空间", 400)
    finally:
        lock.release()
