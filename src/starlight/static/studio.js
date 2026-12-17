"use strict";
const $ = (id) => document.getElementById(id);
const native = document.documentElement.dataset.native === "true";
const stageNames = ["原图预览", "背景校正", "保星降噪", "拉伸成片"];
const captions = [
  "固定显示曲线 · 未扣背景",
  "拟合天空亮度，扣除渐变",
  "平滑暗部，保留明亮星点",
  "非线性拉伸与局部对比",
];
const settings = [
  ["noise_scale", "降噪强度", 0.1, 3, 0.05],
  ["stretch", "拉伸尺度", 1, 20, 0.1],
  ["contrast", "局部对比", 0, 3, 0.05],
  ["saturation", "色彩饱和度", 0, 2, 0.05],
  ["stars", "星点亮度", 0, 2, 0.05],
];
let info,
  file,
  worker,
  revision = 0,
  timer,
  stage = 3,
  zoom = 1,
  cx = 0.5,
  cy = 0.5,
  drag,
  exporting = false,
  loading = false;
const views = stageNames.map((name, i) => {
  const button = document.createElement("button");
  button.innerHTML =
    "<canvas></canvas><span><i>0" + (i + 1) + "</i>" + name + "</span>";
  button.disabled = true;
  button.onclick = () => select(i);
  $("stages").append(button);
  const canvas = document.createElement("canvas");
  return { canvas, button, ready: false };
});
const options = () =>
  Object.fromEntries(settings.map(([key]) => [key, Number($(key).value)]));
for (const [key, title, min, max, step] of settings) {
  const label = document.createElement("label"),
    input = document.createElement("input");
  input.type = "range";
  Object.assign(input, { id: key, min, max, step, value: defaults[key] });
  label.htmlFor = key;
  label.innerHTML = title + '<output id="' + key + 'Val"></output>';
  input.oninput = adjust;
  $("sliders").append(label, input);
}
function display() {
  for (const [key, , min, max] of settings) {
    $(key + "Val").value = Number($(key).value).toFixed(
      key === "stretch" ? 1 : 2,
    );
    $(key).style.setProperty(
      "--fill",
      (100 * ($(key).value - min)) / (max - min) + "%",
    );
  }
}
function select(i) {
  stage = i;
  $("caption").textContent = captions[i];
  $("rightLabel").textContent = stageNames[i];
  views.forEach((v, j) => v.button.setAttribute("aria-pressed", i === j));
  $("split").disabled = !i || !views[0].ready;
  if (!i) $("split").setAttribute("aria-pressed", false);
  draw();
}
function draw() {
  if (!info || !views[stage].ready) return;
  const canvas = $("screen"),
    box = $("viewer"),
    ratio = Math.min(devicePixelRatio, 2);
  const w = box.clientWidth,
    h = box.clientHeight;
  canvas.width = Math.round(w * ratio);
  canvas.height = Math.round(h * ratio);
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  const width = info.width * zoom,
    height = info.height * zoom;
  const bound = (v, n, size) =>
    size <= n ? 0.5 : Math.max(n / (2 * size), Math.min(1 - n / (2 * size), v));
  cx = bound(cx, w, width);
  cy = bound(cy, h, height);
  const paint = (i) =>
    ctx.drawImage(
      views[i].canvas,
      w / 2 - cx * width,
      h / 2 - cy * height,
      width,
      height,
    );
  paint(stage);
  const compare = $("split").getAttribute("aria-pressed") === "true";
  $("divider").hidden = $("wipe").hidden = !compare;
  if (compare) {
    $("divider").style.left = $("wipe").value + "%";
    ctx.beginPath();
    ctx.rect(0, 0, (w * $("wipe").value) / 100, h);
    ctx.clip();
    paint(0);
  }
  $("scale").textContent = Math.round(zoom * 100) + "%";
}
function fit(cover = false) {
  if (!info) return;
  zoom = (cover ? Math.max : Math.min)(
    $("viewer").clientWidth / info.width,
    $("viewer").clientHeight / info.height,
  );
  if (cover && $("viewer").clientWidth < 600) zoom *= 0.7;
  cx = cover ? 0.56 : 0.5;
  cy = cover ? 0.465 : 0.5;
  draw();
}
$("fitAll").onclick = () => fit();
$("plus").onclick = () => {
  zoom = Math.min(10, zoom * 1.3);
  draw();
};
$("minus").onclick = () => {
  zoom = Math.max(0.04, zoom / 1.3);
  draw();
};
$("screen").onpointerdown = (e) => {
  if (!info) return;
  $("screen").setPointerCapture(e.pointerId);
  drag = [e.clientX, e.clientY, cx, cy];
};
$("screen").onpointermove = (e) => {
  if (!drag) return;
  cx = drag[2] - (e.clientX - drag[0]) / (zoom * info.width);
  cy = drag[3] - (e.clientY - drag[1]) / (zoom * info.height);
  draw();
};
$("screen").onlostpointercapture = () => {
  drag = null;
};
$("split").onclick = () => {
  $("split").setAttribute(
    "aria-pressed",
    $("split").getAttribute("aria-pressed") !== "true",
  );
  draw();
};
$("wipe").oninput = draw;
new ResizeObserver(draw).observe($("viewer"));

function alertUser(message = "") {
  $("error").hidden = !message;
  $("error").textContent = message;
}
function controls() {
  const full = native && !!file;
  const disabled = !info || loading || exporting;
  for (const [key] of settings) $(key).disabled = disabled;
  for (const key of ["config", "preset", "crop", "reset"])
    $(key).disabled = disabled;
  $("drop").disabled = exporting;
  $("save").disabled = $("quick").disabled =
    disabled || $("busy").textContent !== "";
  $("save").querySelector("span").textContent = exporting
    ? "正在渲染…"
    : full
      ? "导出 16 位 PNG"
      : "导出预览 PNG";
  $("quick").hidden = !full;
  $("cropRow").hidden = !full || $("preset").value !== "m42";
  $("note").textContent = full
    ? "原始分辨率 · 本机 Python 渲染"
    : info
      ? "8 位预览 · " + info.width + " × " + info.height
      : "";
}
function reset() {
  for (const [key] of settings) $(key).value = defaults[key];
  display();
}
function adjust() {
  if (!info || loading || exporting) return;
  display();
  select(3);
  $("busy").textContent = "更新中…";
  controls();
  const id = ++revision;
  clearTimeout(timer);
  timer = setTimeout(
    () =>
      worker.postMessage({
        revision: id,
        opts: options(),
        m42: $("preset").value === "m42",
      }),
    160,
  );
}
$("reset").onclick = () => {
  reset();
  adjust();
};
$("preset").onchange = () => {
  $("crop").value = "full";
  adjust();
};
function load(input) {
  if (exporting) return;
  clearTimeout(timer);
  if (worker) worker.terminate();
  revision++;
  loading = true;
  file = input;
  info = null;
  alertUser();
  reset();
  $("info").hidden = $("presetRow").hidden = true;
  $("title").textContent = "星图预览";
  $("badge").hidden = true;
  $("split").setAttribute("aria-pressed", false);
  $("divider").hidden = $("wipe").hidden = true;
  $("empty").hidden = false;
  $("empty").textContent = input ? "正在解析 FITS…" : "正在打开示例…";
  $("screen").width = 1;
  for (const v of views) {
    v.ready = false;
    v.button.disabled = true;
    v.button.firstChild.width = 1;
  }
  select(3);
  $("busy").textContent = "";
  controls();
  function fail(msg) {
    loading = false;
    $("busy").textContent = "";
    $("empty").textContent = "选择一张 RGB FITS 开始处理";
    alertUser(msg);
    controls();
  }
  worker = new Worker("worker.js");
  worker.onerror = () => fail("预览模块无法启动，请刷新后重试");
  worker.onmessage = ({ data }) => {
    if (data.revision !== revision) return;
    if (data.error) {
      fail(data.error);
      return;
    }
    if (data.info) {
      info = data.info;
      $("title").textContent = info.object;
      $("badge").hidden = !info.sample;
      $("info").hidden = false;
      $("filename").textContent = input ? input.name : "M42 · 缩小示例";
      $("filename").title = $("filename").textContent;
      const rows = [
        info.w + " × " + info.h,
        info.sample ? "RGB 8 位" : "RGB 16 位",
      ];
      if (input) rows.push((input.size / 1048576).toFixed(1) + " MiB");
      if (info.frames) rows.push(info.frames + " 帧");
      if (info.exposure) rows.push("单帧 " + info.exposure + " 秒");
      if (info.seconds) rows.push("总计 " + info.seconds + " 秒");
      $("metadata").textContent = rows.join("  ·  ");
      const compatible = info.w === 2160 && info.h === 3840;
      $("presetRow").hidden = !compatible;
      $("preset").value =
        info.sample || (compatible && /^M\s*42$/i.test(info.object))
          ? "m42"
          : "default";
      $("crop").value = "full";
      fit(!!info.sample);
      return;
    }
    const v = views[data.stage],
      thumb = v.button.firstChild;
    v.canvas.width = info.width;
    v.canvas.height = info.height;
    v.canvas
      .getContext("2d")
      .putImageData(new ImageData(data.pixels, info.width, info.height), 0, 0);
    thumb.width = 420;
    thumb.height = 200;
    const scale = Math.max(
      thumb.width / info.width,
      thumb.height / info.height,
    );
    thumb
      .getContext("2d")
      .drawImage(
        v.canvas,
        210 - info.width * scale * 0.5,
        100 - info.height * scale * (info.sample ? 0.465 : 0.5),
        info.width * scale,
        info.height * scale,
      );
    v.ready = true;
    v.button.disabled = false;
    $("empty").hidden = true;
    if (data.stage === 2) {
      loading = false;
      $("busy").textContent = "";
    }
    select(stage);
    controls();
  };
  worker.postMessage({
    revision,
    file: input,
    sample: !input,
    opts: options(),
  });
}
$("drop").onclick = () => $("picker").click();
$("picker").onchange = (e) => {
  if (e.target.files[0]) load(e.target.files[0]);
  e.target.value = "";
};
window.ondragover = (e) => {
  e.preventDefault();
  $("drop").classList.add("over");
};
window.ondragleave = () => $("drop").classList.remove("over");
window.ondrop = (e) => {
  e.preventDefault();
  window.ondragleave();
  if (e.dataTransfer.files[0]) load(e.dataTransfer.files[0]);
};
function download(blob, name) {
  if (!blob) {
    alertUser("导出失败，请重试");
    return;
  }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}
$("quick").onclick = () =>
  views[3].canvas.toBlob((b) => download(b, "starlight-preview.png"));
$("config").onclick = () => {
  let text =
    Object.entries(options())
      .map(([k, v]) => k + " = " + v)
      .join("\n") + "\n";
  if ($("preset").value === "m42")
    text +=
      "balance = [1, 1.145, 1.25]\nexclude = [0.5462962962962963, 0.4635416666666667, 0.3226851851851852, 0.18411458333333333]\n[views]\ndetail = [495, 995, 1360, 1700]\nwide = [120, 200, 1926, 3424]\n";
  download(new Blob([text], { type: "application/toml" }), "starlight.toml");
};
$("save").onclick = async () => {
  if (!native || !file) {
    $("quick").onclick();
    return;
  }
  exporting = true;
  alertUser();
  controls();
  try {
    const args = new URLSearchParams({
      ...options(),
      preset: $("preset").value,
      view: $("crop").value,
    });
    const result = await fetch("/render?" + args, {
      method: "POST",
      body: file,
      headers: {
        "X-Starlight": "1",
        "Content-Type": "application/octet-stream",
      },
    });
    if (!result.ok)
      throw Error(
        result.status === 400
          ? await result.text()
          : "无法完成渲染，请检查本机服务",
      );
    download(await result.blob(), "starlight-16.png");
  } catch (e) {
    alertUser(e.message);
  } finally {
    exporting = false;
    controls();
  }
};
$("help").onclick = () => $("guide").showModal();
$("close").onclick = () => $("guide").close();
reset();
select(3);
controls();
if (native) $("empty").textContent = "选择或拖入一张 FITS 开始处理";
else load(null);
