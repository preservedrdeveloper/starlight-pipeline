"""Exercise both modes with a numerical fixture. No private images or network services."""

import os
import tempfile
from io import BytesIO
from pathlib import Path
from threading import Thread
from unittest import TestCase, main

import numpy as np
import png
from astropy.io import fits
from flask import Flask
from playwright.sync_api import expect, sync_playwright
from stack_fixture import lights
from test_pipeline import fixture
from werkzeug.serving import make_server

from starlight.config import Settings
from starlight.pipeline import process
from starlight.web import STATIC, app


def static_site():
    server = Flask("static_test", static_folder=str(STATIC), static_url_path="")

    @server.get("/")
    def index():
        return (STATIC / "index.html").read_text(encoding="utf8")

    @server.get("/preview.bin")
    def example():
        # Flat, metadata-free stand-in for the private site's optional demo.
        return bytes([60]) * (1080 * 1920 * 3)

    return server


class Studio(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch(
            executable_path=os.environ.get("CHROME_BIN") or None
        )
        cls.addClassCleanup(cls.browser.close)

    def open_workspace(self, site, native):
        server = make_server("127.0.0.1", 0, site)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        page = self.browser.new_page(
            viewport={"width": 390 if not native else 1280, "height": 850}
        )
        self.addCleanup(page.close)
        failures = []
        requests = []
        page.on("pageerror", lambda error: failures.append(str(error)))
        page.on("request", lambda r: requests.append((r.method, r.url)))
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        expect(page).to_have_title("拾星 · Starleaf | 星空暗房")
        expect(page.locator(".brand")).to_have_text("拾星 Starleaf")
        self.assertGreater(
            page.locator(".brand img").evaluate("el => el.naturalWidth"), 0
        )
        expect(page.locator('link[rel="icon"]')).to_have_attribute(
            "href", "shixing-icon.svg"
        )
        return page, failures, requests

    def test_stack_to_develop(self):
        page, failures, requests = self.open_workspace(app, True)
        page.locator("#stackTab").click()
        with tempfile.TemporaryDirectory() as root:
            files = lights(Path(root), 7, bayer=True)
            page.locator("#frames").set_input_files(files)
            expect(page.locator("#frameRows tr")).to_have_count(7)
            page.locator("#frameRows input").first.uncheck()
            page.locator("#runStack").click()
            expect(page.locator("#stackStats")).to_contain_text("6 / 6", timeout=30000)
            expect(page.locator("#stackActions")).to_be_visible()
            for width in [1280, 360]:
                page.set_viewport_size({"width": width, "height": 850})
                self.assertFalse(
                    page.evaluate("document.documentElement.scrollWidth > innerWidth")
                )
            with page.expect_download() as event:
                page.locator("#saveMaster").click()
            self.assertEqual(fits.getheader(event.value.path())["STACKCNT"], 6)
            page.locator("#openMaster").click()
            expect(page.locator("#save")).to_be_enabled(timeout=20000)
            expect(page.locator("#metadata")).to_contain_text("6 帧")
            expect(page.locator("#metadata")).to_contain_text("32 位浮点")
            page.locator("#stackTab").click()
            page.locator("#stackMethod").select_option("mean")
            expect(page.locator("#stackActions")).to_be_hidden()
        self.assertFalse(failures)
        self.assertEqual(sum(m == "POST" and "/stack/" in u for m, u in requests), 1)

    def exercise(self, site, native):
        page, failures, requests = self.open_workspace(site, native)
        if not native:
            expect(page.locator("#stackTab")).to_be_hidden()
            expect(page.locator("#save")).to_be_enabled(timeout=45000)
        picker = page.locator("#picker")

        def upload(data):
            picker.set_input_files(
                {
                    "name": "session.fit",
                    "mimeType": "application/octet-stream",
                    "buffer": data,
                }
            )

        upload(b"invalid FITS")
        expect(page.locator("#error")).to_be_visible()
        expect(page.locator("#save")).to_be_disabled()
        buf = BytesIO()
        fits.writeto(buf, fixture(), fits.Header({"OBJECT": "Test nebula"}))
        upload(buf.getvalue())
        expect(page.locator("#save")).to_be_enabled(timeout=20000)
        expect(page.locator("#title")).to_have_text("Test nebula")
        expect(page.locator("#stages button")).to_have_count(5)
        page.locator("#stages button").nth(1).click()
        expect(page.locator("#modelNote")).to_be_visible()
        page.locator("#toggleInput").check()
        expect(page.locator("#histName")).to_have_text("输入信号")
        page.locator("#toggleInput").uncheck()
        page.locator("#stages button").last.click()
        page.locator("#split").click()
        page.locator("#wipe").fill("33")
        expect(page.locator("#divider")).to_be_visible()
        page.locator("#split").click()
        page.locator("#overlay").click()
        expect(page.locator("#overlay")).to_have_attribute("aria-pressed", "true")
        page.locator("#stars").fill("0.5")
        if native:
            expect(page.locator("#save")).to_be_disabled()
            page.locator("#apply").click()
        expect(page.locator("#save")).to_be_enabled(timeout=15000)
        with page.expect_download() as event:
            page.locator("#save").click()
        w, h, rows, meta = png.Reader(
            bytes=Path(event.value.path()).read_bytes()
        ).read()
        self.assertEqual((w, h, meta["bitdepth"]), (216, 160, 16 if native else 8))
        if native:
            self.assertEqual(sum(method == "POST" for method, _ in requests), 3)
            expected = process(fixture().astype("f"), Settings(stars=0.5))
            np.testing.assert_array_equal(
                np.array(list(rows)).reshape(h, w, 3), expected.transpose(1, 2, 0)
            )
        else:
            self.assertTrue(all(method == "GET" for method, _ in requests))
        self.assertTrue(all(url.startswith(page.url) for _, url in requests))
        self.assertFalse(
            page.evaluate("document.documentElement.scrollWidth > innerWidth")
        )
        self.assertEqual(failures, [])

    def test_python_render_and_export(self):
        self.exercise(app, True)

    def test_mobile_offline_render_and_export(self):
        self.exercise(static_site(), False)


if __name__ == "__main__":
    main(verbosity=2)
