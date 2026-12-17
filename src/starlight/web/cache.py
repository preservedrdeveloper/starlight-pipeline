"""One loopback-only batch. All mutations take place under the render lock."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Timer

from ..stacking import analyze


class BatchCache:
    def __init__(self, lock, ttl=1800):
        self.lock = lock
        self.ttl = ttl
        self.token = self.analysis = self.folder = self.timer = None

    def clear(self):
        if self.timer:
            self.timer.cancel()
        if self.folder:
            self.folder.cleanup()
        self.token = self.analysis = self.folder = self.timer = None

    def refresh(self):
        if self.timer:
            self.timer.cancel()

        def expire():
            with self.lock:
                if self.timer is timer:
                    self.clear()

        timer = self.timer = Timer(self.ttl, expire)
        timer.daemon = True
        timer.start()

    def create(self, token, uploads, progress):
        if not 2 <= len(uploads) <= 512:
            raise ValueError("请选择 2 至 512 张单帧")
        self.clear()
        self.folder = TemporaryDirectory(prefix="starleaf-")
        try:
            paths = []
            for i, upload in enumerate(uploads, 1):
                path = Path(self.folder.name) / f"{i}.fit"
                upload.save(path)
                upload.close()
                paths.append(path)
                progress("upload", i, len(uploads))
            self.analysis = analyze(paths, progress=progress)
            self.token = token
            self.refresh()
            return self.analysis
        except BaseException:
            self.clear()
            raise
