"""Exercise both modes with a numerical fixture. No private images or network services."""

import json
import os
import tempfile
import tomllib
from io import BytesIO
from pathlib import Path
from threading import Thread
from unittest import TestCase, main
from unittest.mock import patch

import numpy as np
import png
from astropy.io import fits
from demo_advisor import sequence
from flask import Flask
from playwright.sync_api import expect, sync_playwright
from stack_fixture import lights
from test_palette import rose_fixture
from test_pipeline import fixture
from test_sky import field
from werkzeug.serving import make_server

from starlight.config import Settings
from starlight.pipeline import process
from starlight.publishing import auth, drive
from starlight.stacking.cli import main as stack_cli
from starlight.web import STATIC, app, create_app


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

    @patch.dict(os.environ, DEEPSEEK_API_KEY="fixture-key")
    @patch("starlight.web.advisor.interpret")
    def test_advisor(self, remote):
        remote.return_value = dict(
            summary="检查星点。",
            check="比较保留比例。",
            evidence=["stars"],
            changes={"keep": 0.8, "sigma": 5, "iterations": 4, "method": "mean"},
        )
        config = tempfile.TemporaryDirectory()
        self.addCleanup(config.cleanup)
        page, failures, requests = self.open_workspace(
            create_app(config_dir=Path(config.name)), True
        )
        page.locator("#stackTab").click()
        with tempfile.TemporaryDirectory() as root:
            files = sequence(Path(root))
            source_bytes = [path.read_bytes() for path in files]
            page.locator("#frames").set_input_files(files)
            page.locator("#analyzeFrames").click()
            expect(page.locator("#localAdvice")).to_be_visible(timeout=45000)
            page.locator("#localAdvice").click()
            expect(page.locator("#diagnosis")).to_be_visible()
            remote.assert_not_called()
            for width in [1280, 360]:
                page.set_viewport_size({"width": width, "height": 880})
                self.assertFalse(
                    page.evaluate("document.documentElement.scrollWidth > innerWidth")
                )
            with page.expect_download() as event:
                page.locator("#exportObservation").click()
            data = json.loads(event.value.path().read_text())
            self.assertEqual(data["order"], "DATE-OBS")
            self.assertNotIn("fixture-key", page.content())
            page.locator("#llmConfig").click()
            expect(page.locator("#llmStatus")).to_contain_text("环境变量")
            page.locator("#llmKey").fill("stack-ui-fixture-key")
            page.locator("#llmSave").click()
            expect(page.locator("#llmStatus")).to_contain_text("本机配置文件")
            page.locator("#llmClose").click()
            remote.assert_not_called()
            page.locator("#askLLM").click()
            expect(page.locator("#explanation")).to_have_text("检查星点。")
            remote.assert_called_once()
            self.assertEqual(remote.call_args.args[0], data)
            self.assertEqual(remote.call_args.args[1]._key, "stack-ui-fixture-key")
            expect(page.locator("#aiTrial")).to_contain_text("等权平均")
            expect(page.locator("#stackMethod")).to_have_value("weighted")
            expect(page.locator("#stackSigma")).to_have_value("4")
            expect(page.locator("#stackKeep")).to_have_value("1")
            page.locator("#aiTrial button").click()
            expect(page.locator("#stackMethod")).to_have_value("mean")
            expect(page.locator("#stackSigma")).to_have_value("5")
            expect(page.locator("#iterations")).to_have_value("4")
            expect(page.locator("#diagnosis")).to_be_hidden()
            expect(page.locator("#stackKeep")).to_have_value(".8")
            expect(page.locator("#runStack")).to_be_enabled()
            self.assertFalse(
                any(
                    u.endswith(("/integrate", "/render", "/inspect"))
                    for _, u in requests
                )
            )
            self.assertEqual([path.read_bytes() for path in files], source_bytes)
            page.locator("#undoTuning").click()
            expect(page.locator("#stackKeep")).to_have_value("1")
            expect(page.locator("#stackMethod")).to_have_value("weighted")
            expect(page.locator("#stackSigma")).to_have_value("4")
            expect(page.locator("#iterations")).to_have_value("3")
            page.locator("#localAdvice").click()
            page.locator("#omitFlags").click()
            expect(page.locator("#forecast")).to_contain_text(
                str(data["without_flagged"]["accepted"]) + " / 30"
            )
            page.locator("#clearFrames").click()
        self.assertFalse(failures)

    @patch.object(auth, "TOKEN", Path(__file__))
    @patch.object(auth, "service")
    @patch.object(drive, "account", return_value="test@example.org")
    @patch.object(drive, "archive")
    def test_drive_review_and_confirm(self, archive, account, service):
        page, failures, requests = self.open_workspace(app, True)
        buf = BytesIO()
        fits.writeto(buf, fixture(), fits.Header({"OBJECT": "M42", "SITELAT": 45}))
        page.locator("#picker").set_input_files(
            {
                "name": "private.fit",
                "mimeType": "application/octet-stream",
                "buffer": buf.getvalue(),
            }
        )
        expect(page.locator("#developDrive")).to_be_enabled(timeout=15000)
        service.assert_not_called()
        with page.expect_download() as event:
            page.locator("#save").click()
        expected = event.value.path().read_bytes()
        page.locator("#developDrive").click()
        expect(page.locator("#driveAccount")).to_have_text("test@example.org")
        expect(page.locator("#driveAssets label")).to_have_count(2)
        expect(page.locator("#driveAssets input:checked")).to_have_count(1)
        self.assertNotIn("private.fit", page.locator("#driveDialog").inner_text())
        self.assertNotIn("private.fit", page.locator("#driveFolder").input_value())
        page.locator("#driveFolder").fill("../test")
        expect(page.locator("#driveConfirm")).to_be_disabled()
        page.locator("#driveFolder").fill("猎户座 2026")
        for width in [1280, 360]:
            page.set_viewport_size({"width": width, "height": 820})
            self.assertTrue(
                page.locator("#driveDialog").evaluate(
                    "el => el.scrollWidth <= el.clientWidth"
                )
            )
        archive.assert_not_called()
        sent = []

        def record(api, folder, name, mime, stream):
            sent.append((folder, name, stream.read()))
            return {"folderId": "my-folder", "skipped": False}

        archive.side_effect = record
        page.locator("#driveConfirm").click()
        expect(page.locator("#driveStatus")).to_contain_text("新增 1")
        expect(page.locator("#driveLink")).to_have_attribute(
            "href", "https://drive.google.com/drive/folders/my-folder"
        )
        self.assertEqual(sent, [("猎户座 2026", "processed.png", expected)])
        page.locator("#driveClose").click()
        page.locator("#stars").fill("0.5")
        expect(page.locator("#developDrive")).to_be_disabled()
        self.assertFalse(failures)

    def test_label_placement_avoids_nebula(self):
        page, errors, _ = self.open_workspace(app, True)
        results = page.evaluate("""() => {
          const c = document.createElement("canvas");
          c.width = c.height = 1000;
          const ctx = c.getContext("2d");
          ctx.fillStyle = "#0a0a0a";
          ctx.fillRect(0,0,1000,1000);
          ctx.fillStyle = "#ff5588";
          ctx.fillRect(240,0,760,1000);
          const light = skyBackground(c);
          const layout = (w,x,span,unit=1) => skyLabel({
            x, y:500, w, h:1000, unit, span, r:7, occupied:[], light
          }).rect;
          return [layout(1000,530,108),layout(1000,530,135,1.25),
                  layout(320,160,110),layout(320,5,110)];
        }""")
        for left, _, right, _ in results[:2]:
            self.assertGreaterEqual(left, 0)
            self.assertLessEqual(right, 240)
        for left, _, right, _ in results[2:]:
            self.assertGreaterEqual(left, 0)
            self.assertLessEqual(right, 320)
        self.assertFalse(errors)

    def test_album_layout_stays_offline_and_leaves_output_unchanged(self):
        page, errors, requests = self.open_workspace(app, True)
        page.locator("#picker").set_input_files(
            dict(
                name="private.fit", mimeType="application/octet-stream", buffer=field()
            )
        )
        expect(page.locator("#albumOpen")).to_be_enabled(timeout=25000)

        def save(selector):
            with page.expect_download() as download:
                page.locator(selector).click()
            return download.value.path().read_bytes()

        clean = save("#save")
        start = len(requests)
        page.locator("#albumOpen").click()
        page.locator("#albumAI summary").click()
        prompt = page.locator("#albumPrompt").input_value()
        for excluded in (
            "PRIVATE",
            "SITELAT",
            "private.fit",
            "base64",
            "data:",
            "TELESCOP",
        ):
            self.assertNotIn(excluded, prompt)
        page.evaluate("""() => Object.defineProperty(navigator,"clipboard", {
            value: {writeText: async text => {window.copied=text}}
        })""")
        page.locator("#albumCopy").click()
        self.assertEqual(page.evaluate("window.copied"), prompt)
        proposal = json.loads(prompt.splitlines()[-1])
        self.assertEqual(proposal["M42"], "off")
        self.assertEqual(page.locator("#albumSkipped").inner_text(), "")
        original = save("#albumSave")
        w, h, _, meta = png.Reader(bytes=original).read()
        self.assertEqual((w, h, meta["bitdepth"]), (640, 800, 8))
        proposal.update(caption="星光入梦。", title="top", tone="silver")
        text = json.dumps(proposal)
        page.locator("#albumReply").fill(text)
        page.locator("#albumApply").click()
        expect(page.locator("#albumCaption")).to_have_value("星光入梦。")
        revised = save("#albumSave")
        self.assertNotEqual(revised, original)
        page.locator("#albumReply").fill(json.dumps(dict(proposal, run="stack")))
        page.locator("#albumApply").click()
        expect(page.locator("#albumStatus")).to_contain_text("保留原排版")
        self.assertEqual(save("#albumSave"), revised)
        page.locator("#albumUndo").click()
        self.assertEqual(save("#albumSave"), original)
        page.locator("#albumBare").click()
        expect(page.locator("#albumSave")).to_be_disabled()
        page.locator("#albumBare").click()
        page.locator("#albumManual summary").click()
        page.locator("#layout-M42").select_option("right")
        page.locator("#albumCaption").fill("仅本地")
        page.locator("#albumCaption").press("Tab")
        self.assertEqual(page.locator("#albumPrompt").input_value(), prompt)
        page.set_viewport_size({"width": 360, "height": 770})
        page.locator("#albumZoom").click()
        self.assertTrue(
            page.locator("#albumDialog").evaluate("e => e.scrollWidth <= e.clientWidth")
        )
        page.locator("#albumClose").click()
        page.locator("#skyKind").select_option("stars")
        page.locator("#albumOpen").click()
        expect(page.locator("#albumReply")).to_have_value("")
        page.locator("#albumAI summary").click()
        page.locator("#albumReply").fill(text)
        page.locator("#albumApply").click()
        expect(page.locator("#albumStatus")).to_contain_text("画幅")
        page.keyboard.press("Escape")
        self.assertEqual(save("#save"), clean)
        self.assertFalse(
            [url for _, url in requests[start:] if not url.startswith("blob:")]
        )
        page.locator("#reset").click()
        expect(page.locator("#albumOpen")).to_be_disabled()
        self.assertFalse(errors)

    def test_identify_offline_and_export(self):
        page, errors, requests = self.open_workspace(app, True)
        picker = page.locator("#picker")
        picker.set_input_files(
            {
                "name": "test.fit",
                "mimeType": "application/octet-stream",
                "buffer": field(),
            }
        )
        expect(page.locator("#skySave")).to_be_enabled(timeout=25000)
        expect(page.locator("#skySummary")).to_contain_text("中位偏差")
        expect(page.locator("#skyObject")).to_contain_text("猎户座大星云")
        original = page.locator("#screen").evaluate("e => e.toDataURL()")
        page.locator("#skyToggle").click()
        self.assertNotEqual(
            original, page.locator("#screen").evaluate("e => e.toDataURL()")
        )
        page.locator("#skyKind").select_option("stars")
        expect(page.locator("#skyDetail")).to_contain_text("匹配偏差")
        page.locator("#skyFocus").click()
        expect(page.locator("#skyToggle")).to_have_attribute("aria-pressed", "true")
        page.locator("#skyKind").select_option("deep")
        expect(page.locator("#skyDetail")).to_contain_text("星表中心")
        for button, depth in [("#skySave", 8), ("#save", 16)]:
            with page.expect_download() as file:
                page.locator(button).click()
            w, h, _, meta = png.Reader(bytes=file.value.path().read_bytes()).read()
            self.assertEqual((w, h, meta["bitdepth"]), (640, 800, depth))
        page.set_viewport_size({"width": 360, "height": 780})
        self.assertFalse(
            page.evaluate("document.documentElement.scrollWidth > innerWidth")
        )
        buf = BytesIO()
        fits.writeto(buf, fixture(), fits.Header({"OBJECT": "M42"}))
        picker.set_input_files(
            {
                "name": "m42.fit",
                "mimeType": "application/octet-stream",
                "buffer": buf.getvalue(),
            }
        )
        expect(page.locator("#skySummary")).to_contain_text("未找到 WCS", timeout=15000)
        expect(page.locator("#skyTools")).to_be_hidden()
        expect(page.locator("#skyObject option")).to_have_count(0)
        self.assertFalse(errors)
        self.assertEqual(
            [u[len(page.url) :].split("?")[0] for m, u in requests if m == "POST"],
            ["inspect", "inspect"],
        )
        self.assertTrue(all(u.startswith(page.url) for m, u in requests))

    def test_stack_to_develop(self):
        page, failures, requests = self.open_workspace(app, True)
        page.locator("#stackTab").click()
        with tempfile.TemporaryDirectory() as root:
            files = lights(Path(root), 7, bayer=True)
            page.locator("#frames").set_input_files(files[::-1])
            expect(page.locator("#frameRows tr")).to_have_count(7)
            expect(page.locator("#frameRows input").first).to_be_disabled()
            page.locator("#analyzeFrames").click()
            expect(page.locator("#forecast")).to_contain_text("7 / 7", timeout=30000)
            expect(page.locator("#qualityPlots canvas")).to_have_count(6)
            expect(page.locator("#stackResult")).to_be_hidden()
            page.locator("#frameRows input").first.uncheck()
            expect(page.locator("#forecast")).to_contain_text("60.0 秒")
            page.locator("#stackKeep").select_option(".5")
            expect(page.locator("#forecast")).to_contain_text("3 / 7")
            expect(page.locator("#clipping")).to_contain_text("不足 5 帧")
            page.locator("#stackKeep").select_option("1")
            page.locator("#stackSettings summary").click()
            page.locator("#minStars").fill("99999")
            expect(page.locator("#forecast")).to_contain_text("0 / 7")
            expect(page.locator("#runStack")).to_be_disabled()
            page.locator("#minStars").fill("0")
            page.locator("#reference").select_option("3")
            expect(page.locator("#registered")).to_contain_text("合成参考 #3")
            expect(page.locator("#forecast")).to_contain_text("6 / 7")
            page.locator("#runStack").click()
            expect(page.locator("#stackStats")).to_contain_text("6 / 7", timeout=30000)
            expect(page.locator("#stackActions")).to_be_visible()
            for width in [1280, 360]:
                page.set_viewport_size({"width": width, "height": 850})
                self.assertFalse(
                    page.evaluate("document.documentElement.scrollWidth > innerWidth")
                )
            with page.expect_download() as event:
                page.locator("#saveMaster").click()
            self.assertEqual(fits.getheader(event.value.path())["STACKCNT"], 6)
            master = fits.getdata(event.value.path())
            with (
                patch.object(auth, "TOKEN", Path(__file__)),
                patch.object(auth, "service"),
                patch.object(drive, "account", return_value="test@example.org"),
                patch.object(drive, "archive") as archive,
            ):
                sent = []

                def save(api, folder, name, mime, stream):
                    sent.append((name, stream.read()))
                    return {"folderId": "abc", "skipped": False}

                archive.side_effect = save
                page.locator("#stackDrive").click()
                expect(page.locator("#driveAssets label")).to_have_count(3)
                expect(page.locator("#driveAssets input").first).not_to_be_checked()
                page.locator("#driveAssets input").first.check()
                page.locator("#driveConfirm").click()
                expect(page.locator("#driveStatus")).to_contain_text("新增 3")
                self.assertEqual(
                    [r[0] for r in sent], ["master.fits", "stack.toml", "report.json"]
                )
                self.assertEqual(sent[0][1], event.value.path().read_bytes())
                page.locator("#driveClose").click()
            page.locator("#openMaster").click()
            expect(page.locator("#save")).to_be_enabled(timeout=20000)
            with patch.object(auth, "TOKEN", Path(root) / "none"):
                page.locator("#developDrive").click()
                expect(page.locator("#driveSetup")).to_be_visible()
                expect(page.locator("#driveAssets label")).to_have_count(4)
                expect(page.locator("#driveConfirm")).to_be_disabled()
                page.locator("#driveClose").click()
            expect(page.locator("#metadata")).to_contain_text("6 帧")
            expect(page.locator("#metadata")).to_contain_text("32 位浮点")
            page.locator("#stars").fill("0.5")
            page.locator("#palettePanel > summary").click()
            page.locator("#paletteManual > summary").click()
            page.locator("#palette_strength").fill("0.5")
            expect(page.locator("#fullRecipe")).to_be_disabled()
            page.locator("#apply").click()
            expect(page.locator("#fullRecipe")).to_be_enabled(timeout=15000)
            with page.expect_download() as event:
                page.locator("#fullRecipe").click()
            recipe = event.value.path()
            with page.expect_download() as event:
                page.locator("#save").click()
            png_path = Path(root) / "out" / "replay.png"
            path = png_path.with_suffix(".fits")
            stack_cli(
                [root, "-o", str(path), "--recipe", str(recipe), "--png", str(png_path)]
            )
            np.testing.assert_array_equal(fits.getdata(path), master)
            self.assertEqual(png_path.read_bytes(), event.value.path().read_bytes())
            page.locator("#stackTab").click()
            page.locator("#stackMethod").select_option("mean")
            expect(page.locator("#stackActions")).to_be_hidden()
            page.locator("#runStack").click()
            expect(page.locator("#stackActions")).to_be_visible(timeout=15000)
            cache = app.extensions["stack_cache"]
            cache.timer.function()
            page.locator("#stackMethod").select_option("weighted")
            expect(page.locator("#analyzeFrames")).to_be_visible()
            page.locator("#analyzeFrames").click()
            expect(page.locator("#forecast")).to_contain_text("6 / 7", timeout=20000)
            expect(page.locator("#registered")).to_contain_text("合成参考 #3")
            page.locator("#clearFrames").click()
            expect(page.locator("#batchDrop")).to_be_visible()
        self.assertFalse(failures)
        self.assertEqual(sum(u.endswith("/analyze") for m, u in requests), 2)
        self.assertEqual(sum(u.endswith("/integrate") for m, u in requests), 2)

    def exercise(self, site, native):
        page, failures, requests = self.open_workspace(site, native)
        if not native:
            expect(page.locator("#palettePanel")).to_be_hidden()
            expect(page.locator("#stackTab")).to_be_hidden()
            expect(page.locator("#developDrive")).to_be_hidden()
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
        expect(page.locator("#toneGuide")).to_be_visible()
        expect(page.locator("#histDark")).to_contain_text("%")
        if native:
            expect(page.locator("#toneMetrics")).to_contain_text("天空亮度")
            expect(page.locator("#toneMetrics")).to_contain_text("弥散亮度")
            expect(page.locator("#toneMetrics")).to_contain_text("背景起伏")
        else:
            expect(page.locator("#toneRegionNote")).to_contain_text("浏览器简化预览")
        page.locator("#hist").focus()
        page.keyboard.press("End")
        expect(page.locator("#histProbe")).to_contain_text("R ")
        expect(page.locator("#histProbe")).to_contain_text("G ")
        expect(page.locator("#histProbe")).to_contain_text("B ")
        page.locator("#stages button").nth(1).click()
        expect(page.locator("#modelNote")).to_be_visible()
        expect(page.locator("#toneGuide")).to_be_hidden()
        expect(page.locator("#histExplanation")).to_contain_text("不代表原图欠曝或过曝")
        page.locator("#toggleInput").check()
        expect(page.locator("#histName")).to_have_text("输入信号")
        expect(page.locator("#histExplanation")).to_contain_text("不等于传感器")
        page.locator("#histFinal").click()
        expect(page.locator("#toggleInput")).not_to_be_checked()
        expect(page.locator("#toneGuide")).to_be_visible()
        page.locator("#split").click()
        page.locator("#wipe").fill("33")
        expect(page.locator("#divider")).to_be_visible()
        page.locator("#split").click()
        page.locator("#overlay").click()
        expect(page.locator("#overlay")).to_have_attribute("aria-pressed", "true")
        page.locator("#stars").fill("0.5")
        if native:
            expect(page.locator("#save")).to_be_disabled()
            expect(page.locator("#tonePending")).to_contain_text("参数未应用")
            page.locator("#apply").click()
        expect(page.locator("#save")).to_be_enabled(timeout=15000)
        if native:
            expect(page.locator("#tonePending")).to_have_text("本地统计 · 不是测光")
            expect(page.locator("#toneMetrics")).to_contain_text("较上次")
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

    def test_histogram_guide_locates_control_without_rendering(self):
        page, failures, requests = self.open_workspace(app, True)
        raw = (rose_fixture() - 1000) * 0.15 + 1000
        buffer = BytesIO()
        fits.writeto(buffer, raw)
        file = {
            "name": "faint-rose.fit",
            "mimeType": "application/octet-stream",
            "buffer": buffer.getvalue(),
        }
        page.locator("#picker").set_input_files(file)
        expect(page.locator("#save")).to_be_enabled(timeout=20000)
        expect(page.locator("#toneTips")).to_contain_text("如果想突出星云")
        original = page.locator("#stretch").input_value()
        page.get_by_role("button", name="查看拉伸尺度").click()
        expect(page.locator("#stretch")).to_be_focused()
        expect(page.locator("#stretch")).to_have_value(original)
        expect(page.locator("#save")).to_be_enabled()
        self.assertEqual(sum("/inspect?" in url for _, url in requests), 1)

        page.locator("#stretch").fill("4")
        expect(page.locator("#tonePending")).to_contain_text("参数未应用")
        page.locator("#apply").click()
        expect(page.locator("#save")).to_be_enabled(timeout=15000)
        expect(page.locator("#toneMetrics")).to_contain_text("较上次 +")
        page.locator("#picker").set_input_files(dict(file, name="new-rose.fit"))
        expect(page.locator("#save")).to_be_enabled(timeout=15000)
        expect(page.locator("#toneMetrics")).not_to_contain_text("较上次")
        self.assertEqual(sum("/inspect?" in url for _, url in requests), 3)
        self.assertTrue(all(url.startswith(page.url) for _, url in requests))
        self.assertFalse(failures)

    def test_portrait_framing_and_local_palette(self):
        import tomllib

        page, failures, _ = self.open_workspace(app, True)
        raw = rose_fixture()[:, :, 30:210]
        buf = BytesIO()
        fits.writeto(buf, raw, fits.Header({"OBJECT": "Synthetic rose"}))
        page.locator("#picker").set_input_files(
            {
                "name": "rose.fit",
                "mimeType": "application/octet-stream",
                "buffer": buf.getvalue(),
            }
        )
        expect(page.locator("#save")).to_be_enabled(timeout=20000)
        expect(page.locator("#drop")).to_contain_text("更换 FITS")
        expect(page.locator("main aside #picker")).to_have_count(0)
        expect(page.locator("main #picker")).to_have_count(1)
        viewer = page.locator("#viewer")
        fitted = viewer.bounding_box()
        self.assertAlmostEqual(
            fitted["width"] / fitted["height"], 180 / 320, delta=0.003
        )
        self.assertGreater(fitted["height"], 600)
        self.assertLess(fitted["y"] + fitted["height"], 850 + 8)
        page.locator("#fillFrame").click()
        self.assertGreater(viewer.bounding_box()["width"], fitted["width"] * 1.5)
        page.locator("#fitAll").click()
        page.locator("#expandView").click()
        self.assertAlmostEqual(viewer.bounding_box()["height"], 850, delta=3)
        page.keyboard.press("Escape")
        expect(page.locator("#expandView")).to_have_attribute("aria-pressed", "false")
        self.assertAlmostEqual(viewer.bounding_box()["width"], fitted["width"], delta=2)
        page.set_viewport_size({"width": 390, "height": 750})
        portrait = viewer.bounding_box()
        self.assertAlmostEqual(
            portrait["width"] / portrait["height"], 180 / 320, delta=0.004
        )
        self.assertFalse(
            page.evaluate("document.documentElement.scrollWidth > innerWidth")
        )
        page.set_viewport_size({"width": 1280, "height": 850})
        page.locator("#palettePanel > summary").click()
        page.locator("#paletteManual > summary").click()
        expect(page.locator("#palette_strength")).to_have_value("0")
        page.locator("#palettePick").click()
        frame = page.locator("#screen").bounding_box()
        page.mouse.click(
            frame["x"] + frame["width"] * 0.6, frame["y"] + frame["height"] * 0.45
        )
        expect(page.locator("#palette_x")).to_have_value("0.6")
        expect(page.locator("#palette_y")).to_have_value("0.45")
        expect(page.locator("#palette_strength")).to_have_value("0.75")
        expect(page.locator("#save")).to_be_disabled()
        page.locator("#apply").click()
        expect(page.locator("#save")).to_be_enabled(timeout=15000)
        with page.expect_download() as event:
            page.locator("#config").click()
        settings = Settings(**tomllib.loads(event.value.path().read_text()))
        self.assertEqual(settings.palette_strength, 0.75)
        with page.expect_download() as event:
            page.locator("#save").click()
        w, h, rows, meta = png.Reader(bytes=event.value.path().read_bytes()).read()
        self.assertEqual((w, h, meta["bitdepth"]), (180, 320, 16))
        np.testing.assert_array_equal(
            np.array(list(rows)).reshape(h, w, 3),
            process(raw, settings).transpose(1, 2, 0),
        )
        page.locator("#reset").click()
        expect(page.locator("#palette_strength")).to_have_value("0")
        self.assertFalse(failures)

    def test_auto_palette_proofs_and_selection(self):
        import tomllib

        page, failures, requests = self.open_workspace(app, True)
        raw = rose_fixture()
        buf = BytesIO()
        fits.writeto(buf, raw, fits.Header({"OBJECT": "Synthetic rose"}))
        page.locator("#picker").set_input_files(
            {
                "name": "rose.fit",
                "mimeType": "application/octet-stream",
                "buffer": buf.getvalue(),
            }
        )
        expect(page.locator("#save")).to_be_enabled(timeout=15000)
        page.locator("#palettePanel > summary").click()
        page.locator("#paletteAuto").click()
        cards = page.locator("#paletteProofs button")
        expect(cards).to_have_count(8, timeout=15000)
        expect(page.locator("#paletteFocus")).to_be_visible()
        preview = cards.first.locator("img")
        focus = preview.get_attribute("src")
        page.locator("#paletteFocus").click()
        self.assertNotEqual(preview.get_attribute("src"), focus)
        page.locator("#paletteFocus").click()
        self.assertEqual(preview.get_attribute("src"), focus)
        for card in cards.all():
            expect(card.locator("img")).to_be_visible()
            self.assertTrue(
                card.locator("img").evaluate(
                    "img => img.complete && img.naturalWidth > 0"
                )
            )
        expect(page.locator("#palette_strength")).to_have_value("0")
        page.locator("#paletteProofClose").click()
        expect(page.locator("#save")).to_be_enabled()
        # Opening/closing a comparison must not render or change any settings.
        self.assertEqual(sum("/inspect?" in u for _, u in requests), 1)
        page.locator("#paletteAuto").click()
        expect(cards).to_have_count(8, timeout=15000)
        page.set_viewport_size({"width": 390, "height": 750})
        self.assertFalse(
            page.locator("#paletteProofDialog").evaluate(
                "el => el.scrollWidth > el.clientWidth"
            )
        )
        page.locator('[data-profile="balanced"]').click()
        expect(page.locator("#paletteProofDialog")).to_be_hidden()
        expect(page.locator("#save")).to_be_enabled(timeout=15000)
        expect(page.locator("#palette_strength")).to_have_value("0.9")
        with page.expect_download() as event:
            page.locator("#config").click()
        cfg = Settings(**tomllib.loads(event.value.path().read_text()))
        with page.expect_download() as event:
            page.locator("#save").click()
        w, h, rows, meta = png.Reader(bytes=event.value.path().read_bytes()).read()
        self.assertEqual((w, h, meta["bitdepth"]), (240, 320, 16))
        np.testing.assert_array_equal(
            np.array(list(rows)).reshape(h, w, 3), process(raw, cfg).transpose(1, 2, 0)
        )
        self.assertEqual(sum("/inspect?" in u for _, u in requests), 2)
        self.assertEqual(sum("/palettes?" in u for _, u in requests), 2)
        self.assertTrue(all(u.startswith(page.url) for _, u in requests))
        self.assertFalse(failures)

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": ""})
    @patch("starlight.web.palette_advisor.interpret_palette")
    def test_palette_advice_requires_review_then_explicit_apply(self, remote):
        import tomllib

        remote.return_value = {
            "profile": "violet",
            "target": "violet",
            "summary": "建议试紫色模拟配色，不是测量结果。",
            "check": "检查星点和背景。",
            "references": ["hubble_filters"],
        }
        config = tempfile.TemporaryDirectory()
        self.addCleanup(config.cleanup)
        page, failures, requests = self.open_workspace(
            create_app(config_dir=Path(config.name)), True
        )
        raw = rose_fixture()
        buf = BytesIO()
        fits.writeto(buf, raw, fits.Header({"OBJECT": "NGC2244", "FILTER": "LP"}))
        page.locator("#picker").set_input_files(
            {
                "name": "rose-private.fit",
                "mimeType": "application/octet-stream",
                "buffer": buf.getvalue(),
            }
        )
        expect(page.locator("#save")).to_be_enabled(timeout=15000)
        page.locator("#palettePanel > summary").click()
        page.locator("#paletteAuto").click()
        expect(page.locator("#paletteProofs button")).to_have_count(8, timeout=15000)
        remote.assert_not_called()
        page.locator("#paletteAdvisorPanel > summary").click()
        report = json.loads(page.locator("#paletteAdvisorPayload").text_content())
        self.assertEqual(report["observation"]["header_target"], "NGC2244")
        self.assertEqual(report["observation"]["wcs_status"], "missing")
        self.assertEqual(report["schema_version"], 2)
        selected = next(p for p in report["profiles"] if p["id"] == "violet")
        self.assertIn("diffuse_luma_median", selected["metrics"])
        self.assertNotIn("rose-private", json.dumps(report))
        self.assertNotIn("test-palette-secret", page.content())
        expect(page.locator("#paletteAsk")).to_be_disabled()
        page.locator("#paletteKeySetup").click()
        expect(page.locator("#llmStatus")).to_contain_text("未配置")
        expect(page.locator("#llmKey")).to_have_attribute("type", "password")
        page.locator("#llmKey").fill("test-palette-secret")
        page.locator("#llmSave").click()
        expect(page.locator("#llmStatus")).to_contain_text("已配置")
        expect(page.locator("#llmKey")).to_have_value("")
        self.assertNotIn("test-palette-secret", page.content())
        remote.assert_not_called()
        page.locator("#llmClose").click()
        expect(page.locator("#paletteAsk")).to_be_enabled()
        page.locator("#paletteAsk").click()
        expect(page.locator("#paletteAdviceChoice")).to_contain_text("紫色")
        remote.assert_called_once()
        self.assertEqual(remote.call_args.args[0], report)
        self.assertEqual(remote.call_args.args[1]._key, "test-palette-secret")
        expect(page.locator("#palette_strength")).to_have_value("0")
        self.assertEqual(sum("/inspect?" in u for _, u in requests), 1)
        page.locator("#paletteAdopt").click()
        expect(page.locator("#paletteProofDialog")).to_be_hidden()
        expect(page.locator("#palette_target")).to_have_value("violet")
        expect(page.locator("#palette_strength")).to_have_value("0.9")
        expect(page.locator("#save")).to_be_disabled()
        self.assertEqual(sum("/inspect?" in u for _, u in requests), 1)
        page.locator("#apply").click()
        expect(page.locator("#save")).to_be_enabled(timeout=15000)
        with page.expect_download() as event:
            page.locator("#config").click()
        cfg = Settings(**tomllib.loads(event.value.path().read_text()))
        self.assertEqual(cfg.palette_target, "violet")
        self.assertEqual(cfg.palette_model, "display")
        self.assertEqual(cfg.palette_gain, selected["gain"])
        self.assertEqual(cfg.palette_hue, selected["hue"])
        self.assertEqual(cfg.palette_chroma, selected["chroma"])
        with page.expect_download() as event:
            page.locator("#save").click()
        w, h, rows, meta = png.Reader(bytes=event.value.path().read_bytes()).read()
        self.assertEqual((w, h, meta["bitdepth"]), (240, 320, 16))
        np.testing.assert_array_equal(
            np.array(list(rows)).reshape(h, w, 3), process(raw, cfg).transpose(1, 2, 0)
        )
        self.assertEqual(sum("/inspect?" in u for _, u in requests), 2)
        self.assertFalse(failures)

    def test_auto_profile_manual_override_and_return_to_auto(self):
        page, errors, requests = self.open_workspace(app, True)
        from test_profiles import fixture as reflection_fixture

        raw = reflection_fixture()
        buf = BytesIO()
        fits.writeto(buf, raw, fits.Header({"OBJECT": "M 45"}))
        page.locator("#picker").set_input_files(
            {
                "name": "m45.fit",
                "mimeType": "application/octet-stream",
                "buffer": buf.getvalue(),
            }
        )
        expect(page.locator("#save")).to_be_enabled(timeout=25000)
        expect(page.locator("#preset")).to_have_value("auto")
        expect(page.locator("#profileSummary")).to_contain_text("反射星云")
        expect(page.locator("#profileSummary")).to_contain_text("未核验")
        expect(page.locator("#stretch")).to_have_value("4.5")
        expect(page.locator("#palettePanel")).to_be_hidden()
        expect(page.locator("#profileHalo")).to_contain_text("星晕诊断")
        page.locator("#preset").select_option("galaxy")
        expect(page.locator("#stretch")).to_have_value("6")
        expect(page.locator("#save")).to_be_disabled()
        expect(page.locator("#config")).to_be_disabled()
        page.locator("#apply").click()
        expect(page.locator("#save")).to_be_enabled(timeout=25000)
        expect(page.locator("#profileSummary")).to_contain_text("手动选择")
        page.locator("#preset").select_option("auto")
        expect(page.locator("#stretch")).to_have_value("4.5")
        page.locator("#apply").click()
        expect(page.locator("#save")).to_be_enabled(timeout=25000)
        expect(page.locator("#profileSummary")).to_contain_text("反射星云")
        with page.expect_download() as event:
            page.locator("#config").click()
        cfg = Settings(**tomllib.loads(event.value.path().read_text()))
        self.assertEqual((cfg.background_degree, cfg.tone_model), (2, "broadband"))
        with page.expect_download() as event:
            page.locator("#save").click()
        w, h, rows, meta = png.Reader(bytes=event.value.path().read_bytes()).read()
        self.assertEqual(meta["bitdepth"], 16)
        np.testing.assert_array_equal(
            np.array(list(rows)).reshape(h, w, 3), process(raw, cfg).transpose(1, 2, 0)
        )
        self.assertEqual(sum("/inspect?" in u for _, u in requests), 3)
        self.assertFalse(errors)

    def test_python_render_and_export(self):
        self.exercise(app, True)

    def test_mobile_offline_render_and_export(self):
        self.exercise(static_site(), False)


if __name__ == "__main__":
    main(verbosity=2)
