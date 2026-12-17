"""Create-only Drive adapter. Accept seekable streams, never local path names."""

from hashlib import file_digest
from typing import BinaryIO

FOLDER = "application/vnd.google-apps.folder"
FIELDS = "id,name,mimeType,shared,ownedByMe,sha256Checksum"
MARKER = {"starleaf": "archive-v1"}


class ArchiveError(Exception):
    """Safe to display. Never pass through errors from Google's HTTP client."""


def account(service):
    user = service.about().get(fields="user(emailAddress)").execute()["user"]
    if not user.get("emailAddress"):
        raise ArchiveError("无法确认 Google 账号，请重新授权。")
    return user["emailAddress"]


def _find(files, parent, name):
    # Both names come from a strict allowlist at the HTTP boundary.
    query = (
        f"'{parent}' in parents and trashed = false and name = '{name}' and "
        "appProperties has { key='starleaf' and value='archive-v1' }"
    )
    page = files.list(
        q=query, spaces="drive", fields=f"nextPageToken,files({FIELDS})", pageSize=100
    ).execute()
    items = page.get("files", [])
    if len(items) > 1 or page.get("nextPageToken"):
        raise ArchiveError("拾星归档中存在多个同名项目，请核对后更换目录名。")
    if not items:
        return None
    item = items[0]
    _private(item)
    return item


def _private(item):
    if item.get("shared") is not False or not item.get("ownedByMe"):
        raise ArchiveError(
            "归档位置已共享或不属于当前账号，已停止。请检查 Drive 权限。"
        )


def _folder(files, parent, name):
    item = _find(files, parent, name)
    if not item:
        item = files.create(
            body=dict(
                name=name, mimeType=FOLDER, parents=[parent], appProperties=MARKER
            ),
            fields=FIELDS,
        ).execute()
        _private(item)
    if item["mimeType"] != FOLDER:
        raise ArchiveError("目录名与已有文件冲突，请改名。")
    return item["id"]


def archive(service, folder: str, name: str, mime: str, stream: BinaryIO):
    from googleapiclient.http import MediaIoBaseUpload

    files = service.files()
    root = _folder(files, "root", "Starleaf")
    parent = _folder(files, root, folder)
    digest = file_digest(stream, "sha256").hexdigest()
    stream.seek(0)
    existing = _find(files, parent, name)
    if existing:
        if existing.get("sha256Checksum") != digest:
            raise ArchiveError("同名文件内容不同，未覆盖。请另取目录名保存这一版。")
        return dict(folderId=parent, skipped=True)

    media = MediaIoBaseUpload(
        stream, mimetype=mime, chunksize=8 * 1024**2, resumable=True
    )
    upload = files.create(
        body=dict(name=name, parents=[parent], appProperties=MARKER),
        media_body=media,
        fields=FIELDS,
    )
    result = None
    while result is None:
        _, result = upload.next_chunk(num_retries=3)
    _private(result)
    if result.get("sha256Checksum") != digest:
        raise ArchiveError("上传后无法确认校验值，请到 Drive 检查文件。")
    return dict(folderId=parent, skipped=False)
