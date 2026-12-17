"""One explicit request per artifact. Drive authorization is never sent to JS."""

import re
from contextlib import closing

from flask import Blueprint, current_app, request

from ..publishing import auth, drive

cloud = Blueprint("cloud", __name__, url_prefix="/drive")

TYPES = {
    "processed.png": "image/png",
    "settings.toml": "application/toml",
    "stack.toml": "application/toml",
    "recipe.toml": "application/toml",
    "report.json": "application/json",
    "master.fits": "application/fits",
}


def execute(action):
    if not auth.TOKEN.is_file():
        return {"error": "请先在本机运行 make drive-auth 完成授权。"}, 503
    lock = current_app.extensions["drive_lock"]
    if not lock.acquire(blocking=False):
        return {"error": "另一个 Drive 请求正在进行，请稍后重试。"}, 409
    try:
        with closing(auth.service()) as service:
            return action(service, drive.account(service))
    except drive.ArchiveError as e:
        return {"error": str(e)}, 409
    except Exception:
        # Upstream errors may include OAuth details or resumable upload URLs.
        return {"error": "Drive 请求失败，请检查网络、可用空间和授权后重试。"}, 502
    finally:
        lock.release()


@cloud.post("/account")
def account():
    return execute(lambda _, email: {"email": email})


@cloud.post("/upload")
def upload():
    request.max_form_parts = 5
    if request.mimetype != "multipart/form-data":
        return {"error": "请选择归档文件。"}, 400
    folder = request.form.get("folder", "")
    asset = request.files.get("asset")
    email = request.form.get("account")
    if (
        request.form.get("confirm") != "upload"
        or not email
        or not re.fullmatch(r"[\w -]{1,80}", folder)
        or not folder.strip()
        or not asset
        or asset.filename not in TYPES
        or len(list(request.files.items(multi=True))) != 1
    ):
        return {"error": "请确认账号、目录名和导出文件。"}, 400
    name = asset.filename
    stream = asset.stream
    size = stream.seek(0, 2)
    stream.seek(0)
    if not size or (name.endswith((".toml", ".json")) and size > 2 * 1024**2):
        return {"error": "文件为空或报告过大。"}, 400
    if name == "processed.png" and stream.read(8) != b"\x89PNG\r\n\x1a\n":
        return {"error": "无效的 PNG。"}, 400
    if name == "master.fits":
        header = stream.read(2880)
        if not header.startswith(b"SIMPLE  =") or b"STACKALG=" not in header:
            return {"error": "仅支持拾星生成的 Master FITS。"}, 400
    stream.seek(0)

    def send(service, current):
        if email != current:
            raise drive.ArchiveError("Google 账号已改变，请关闭并重新打开归档窗口。")
        return drive.archive(service, folder, name, TYPES[name], stream)

    return execute(send)
