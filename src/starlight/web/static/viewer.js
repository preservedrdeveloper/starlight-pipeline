"use strict";
const $ = (id) => document.getElementById(id);
const order = ["source", "sky", "corrected", "denoised", "final"];
const stageNames = ["原图", "背景模型", "背景校正", "降噪层", "拉伸成片"];
const captions = [
  "固定显示曲线",
  "实际扣除量 · 单独拉伸显示",
  "扣除天空亮度渐变",
  document.documentElement.dataset.native === "true"
    ? "降噪细节层 · 星点在成片合并"
    : "平滑暗部，保留亮点",
  "拉伸与局部对比",
];
let info,
  stars,
  rawStats,
  stage = 4,
  zoom = 1,
  cx = 0.5,
  cy = 0.5,
  drag;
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

function clearViews() {
  info = stars = rawStats = null;
  showSky(null);
  $("toggleInput").checked = false;
  $("toggleInput").disabled = true;
  $("overlay").disabled = true;
  $("overlay").setAttribute("aria-pressed", false);
  $("count").textContent = "—";
  $("method").textContent = "选择文件后自动检测";
  $("split").setAttribute("aria-pressed", false);
  $("divider").hidden = $("wipe").hidden = true;
  $("screen").width = 1;
  for (const v of views) {
    v.ready = false;
    v.canvas.width = 1;
    v.button.disabled = true;
    v.button.firstChild.width = 1;
    v.stats = null;
    v.range = null;
    v.ms = 0;
  }
  select(4);
}
function setFrame(data) {
  info = data.info;
  showSky(data.sky);
  stars = data.stars;
  rawStats = data.input;
  $("toggleInput").disabled = !rawStats;
  $("count").textContent = stars.count.toLocaleString();
  $("overlay").disabled = !stars.points.length;
  $("method").textContent =
    stars.method + " · 标记前 " + stars.points.length + " 个亮点";
  $("method").title =
    "基于校正后亮度图，阈值 5σ，残差 σ ≈ " + stars.sigma.toFixed(2);
}
function setView(name, data) {
  const v = views[order.indexOf(name)];
  const { canvas, button } = v;
  canvas.width = data.bitmap?.width ?? info.width;
  canvas.height = data.bitmap?.height ?? info.height;
  const ctx = canvas.getContext("2d");
  if (data.bitmap) {
    ctx.drawImage(data.bitmap, 0, 0);
    data.bitmap.close();
  } else
    ctx.putImageData(new ImageData(data.pixels, info.width, info.height), 0, 0);
  const thumb = button.firstChild;
  thumb.width = 420;
  thumb.height = 200;
  const scale = Math.max(420 / canvas.width, 200 / canvas.height);
  thumb
    .getContext("2d")
    .drawImage(
      canvas,
      210 - canvas.width * scale * 0.5,
      100 - canvas.height * scale * (info.sample ? 0.465 : 0.5),
      canvas.width * scale,
      canvas.height * scale,
    );
  Object.assign(v, {
    ready: true,
    skyLight: null,
    stats: data.stats,
    ms: data.ms,
    range: data.range,
  });
  button.disabled = false;
  $("empty").hidden = true;
}
function select(i) {
  stage = i;
  const v = views[i];
  $("caption").textContent =
    captions[i] +
    (v.ms
      ? " · " +
        (v.ms >= 1000
          ? (v.ms / 1000).toFixed(1) + " s"
          : Math.round(v.ms) + " ms")
      : "");
  $("rightLabel").textContent = stageNames[i];
  views.forEach((v, j) => v.button.setAttribute("aria-pressed", i === j));
  $("split").disabled = !i || !views[0].ready;
  if (!i) $("split").setAttribute("aria-pressed", false);
  $("overlay").disabled = !stars?.points.length || i === 1;
  $("modelNote").hidden = !v.range;
  if (v.range)
    $("modelNote").textContent =
      "背景模型 · 1–99% 范围 " + v.range.join(" – ") + "，颜色已拉伸";
  $("histName").textContent = $("toggleInput").checked
    ? "输入信号"
    : stageNames[i];
  drawHistogram($("toggleInput").checked ? rawStats : v.stats);
  draw();
}
$("toggleInput").onchange = () => select(stage);
$("overlay").onclick = () => {
  $("overlay").setAttribute(
    "aria-pressed",
    $("overlay").getAttribute("aria-pressed") !== "true",
  );
  draw();
};
$("actual").onclick = () => {
  zoom = 1;
  draw();
};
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
    ctx.save();
    ctx.beginPath();
    ctx.rect(0, 0, (w * $("wipe").value) / 100, h);
    ctx.clip();
    paint(0);
    ctx.restore();
  }
  if ($("overlay").getAttribute("aria-pressed") === "true" && stage !== 1) {
    ctx.strokeStyle = "#7de5cc";
    ctx.lineWidth = 1.2;
    for (const [x, y] of stars.points) {
      const u = w / 2 - cx * width + (x + 0.5) * zoom,
        v = h / 2 - cy * height + (y + 0.5) * zoom;
      if (u < 0 || u > w || v < 0 || v > h) continue;
      ctx.beginPath();
      ctx.arc(u, v, Math.max(4, Math.min(15, zoom * 6)), 0, Math.PI * 2);
      ctx.stroke();
    }
  }
  if (
    !compare &&
    stage !== 1 &&
    $("skyToggle").getAttribute("aria-pressed") === "true"
  )
    paintSky(ctx, w, h, w / 2 - cx * width, h / 2 - cy * height, zoom, false);
  $("scale").textContent = Math.round(zoom * 100) + "%";
}
function fit(cover = false) {
  if (!info) return;
  zoom = (cover ? Math.max : Math.min)(
    $("viewer").clientWidth / info.width,
    $("viewer").clientHeight / info.height,
  );
  if (cover && $("viewer").clientWidth < 600) zoom = Math.max(zoom * 0.7, 0.42);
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
