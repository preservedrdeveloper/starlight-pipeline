"use strict";
let displayedHistogram = null;
let histogramCursor = null;
const histogramCanvas = document.getElementById("hist");
const histElement = (id) => document.getElementById(id);
const formatCount = (n) => n.toLocaleString();
const histPercent = (fraction) =>
  fraction > 0 && fraction < 0.0001
    ? "<0.01%"
    : (100 * fraction).toFixed(2) + "%";

function paintHistogram(stats, cursor) {
  const canvas = histogramCanvas;
  const ctx = canvas.getContext("2d");
  const w = canvas.width,
    h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  if (!stats) return;
  ctx.strokeStyle = "#303641";
  for (let i = 1; i < 8; i++) {
    ctx.beginPath();
    ctx.moveTo((w * i) / 8, 0);
    ctx.lineTo((w * i) / 8, h);
    ctx.stroke();
  }
  const scale = Math.max(1, Math.log1p(Math.max(...stats.bins.flat())));
  const colors = ["#ff7b83", "#65deb1", "#72a8ff"];
  ctx.save();
  ctx.globalCompositeOperation = "screen";
  stats.bins.forEach((bins, c) => {
    ctx.beginPath();
    ctx.moveTo(0, h);
    bins.forEach((v, k) =>
      ctx.lineTo(
        ((w - 2) * k) / 255 + 1,
        h - ((h - 5) * Math.log1p(v)) / scale,
      ),
    );
    ctx.lineTo(w, h);
    ctx.fillStyle = colors[c] + "30";
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = colors[c];
    ctx.stroke();
  });
  ctx.restore();
  if (cursor !== null) {
    const x = ((w - 2) * cursor) / 255 + 1;
    ctx.strokeStyle = "#f0f2f6";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, h);
    ctx.stroke();
  }
}

function probeHistogram(index) {
  if (!displayedHistogram) return;
  histogramCursor = Math.max(0, Math.min(255, Math.round(index)));
  const bin = describeBin(displayedHistogram, histogramCursor);
  const range =
    bin.low === bin.high
      ? formatCount(bin.low)
      : formatCount(bin.low) + "–" + formatCount(bin.high);
  histElement("histProbe").textContent =
    "数值 " +
    range +
    " · " +
    bin.counts
      .map((v, c) => ["R", "G", "B"][c] + " " + formatCount(v))
      .join(" / ");
  paintHistogram(displayedHistogram, histogramCursor);
}

histogramCanvas.addEventListener("pointermove", (e) => {
  if (e.pointerType === "touch") return;
  const rect = histogramCanvas.getBoundingClientRect();
  probeHistogram(((e.clientX - rect.left) / rect.width) * 255);
});
histogramCanvas.addEventListener("click", (e) => {
  const rect = histogramCanvas.getBoundingClientRect();
  probeHistogram(((e.clientX - rect.left) / rect.width) * 255);
});
histogramCanvas.addEventListener("keydown", (e) => {
  if (
    !displayedHistogram ||
    !["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)
  )
    return;
  e.preventDefault();
  probeHistogram(
    e.key === "Home"
      ? 0
      : e.key === "End"
        ? 255
        : (histogramCursor ?? 0) + (e.key === "ArrowLeft" ? -1 : 1),
  );
});

function toneMetric(name, value, previous, precision = 1) {
  const item = document.createElement("div");
  const label = document.createElement("small");
  label.textContent = name;
  const amount = document.createElement("strong");
  amount.textContent = value == null ? "—" : value.toFixed(precision);
  item.append(label, amount);
  if (value != null && previous != null) {
    const change = document.createElement("small");
    const delta = Number((value - previous).toFixed(precision));
    change.textContent =
      "较上次 " + (delta > 0 ? "+" : "") + delta.toFixed(precision);
    item.append(change);
  }
  return item;
}

function renderToneGuide(summary, tone, previous, pending) {
  const area = histElement("toneGuide");
  area.hidden = false;
  histElement("tonePending").textContent = pending
    ? "参数未应用 · 仍显示上次结果"
    : "本地统计 · 不是测光";
  const metrics = histElement("toneMetrics");
  metrics.replaceChildren();
  const region = histElement("toneRegionNote");
  if (tone) {
    metrics.append(
      toneMetric("天空亮度", tone.sky?.luma, previous?.sky?.luma),
      toneMetric("弥散亮度", tone.diffuse?.luma, previous?.diffuse?.luma),
      toneMetric("背景起伏", tone.sky?.noise, previous?.sky?.noise, 2),
    );
    const bg = tone.sky
      ? "天空 RGB " +
        tone.sky.rgb.map((v) => v.toFixed(1)).join(" / ") +
        "（设定底色 " +
        tone.black_target.join(" / ") +
        "；不必三色相等） · 天空样本 " +
        (100 * tone.sky.fraction).toFixed(1) +
        "%"
      : "没有足够可靠的天空样本";
    const diff = tone.diffuse
      ? "弥散样本 " + (100 * tone.diffuse.fraction).toFixed(1) + "%"
      : "未找到足够的弥散样本，不推断星云亮度";
    region.textContent =
      bg +
      " · " +
      diff +
      "。亮度与背景起伏为 0–255 显示单位，依据校正图估计区域；不是实际光谱或传感器噪声。";
  } else {
    region.textContent =
      "浏览器简化预览仅提供全图端点诊断；本机模式还可估计天空和弥散区域。";
  }
  const list = histElement("toneTips");
  list.replaceChildren();
  for (const tip of toneTips(summary, tone)) {
    const li = document.createElement("li");
    li.textContent = tip.text;
    if (tip.parameter) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent =
        tip.parameter === "noise_scale" ? "查看降噪强度" : "查看拉伸尺度";
      button.onclick = () => {
        const control = histElement(tip.parameter);
        control.scrollIntoView({ block: "center" });
        control.focus({ preventScroll: true });
      };
      li.append(button);
    }
    list.append(li);
  }
}

function drawHistogram(stats, { kind, tone, previous, pending } = {}) {
  displayedHistogram = stats || null;
  histogramCursor = null;
  paintHistogram(stats, null);
  histElement("levels").textContent = "";
  histElement("endpoints").textContent = "";
  histElement("histProbe").textContent = "移动指针或按左右键查看各通道数量";
  histElement("histGuide").hidden = !stats;
  histElement("histStats").hidden = !stats;
  histElement("toneGuide").hidden = true;
  if (!stats) {
    histElement("histMin").textContent = "0 · 暗";
    histElement("histMid").textContent = "中间调";
    histElement("histMax").textContent = "亮";
    return;
  }

  const max = 2 ** stats.bits - 1;
  histElement("levels").textContent = stats.bits + " 位 · 纵轴对数";
  histElement("histMin").textContent = "0 · 暗";
  histElement("histMid").textContent =
    formatCount(Math.round(max / 2)) + " · 中间调";
  histElement("histMax").textContent = formatCount(max) + " · 亮";
  histElement("histExplanation").textContent = HISTOGRAM_STAGES[kind] || "";
  histElement("histFinal").hidden = kind === "final";
  const summary = summarizeHistogram(stats);
  if (!summary) {
    histElement("histStats").hidden = true;
    return;
  }
  histElement("histDark").textContent = histPercent(summary.dark);
  histElement("histBlack").textContent = histPercent(summary.black);
  histElement("histWhite").textContent = histPercent(summary.white);
  const ends = histElement("endpoints");
  ends.textContent =
    "黑端 " +
    formatCount(summary.blackCount) +
    " / 白端 " +
    formatCount(summary.whiteCount) +
    " 个通道值" +
    (kind === "final" ? "" : " · 仅当前显示/输入范围");
  ends.title =
    "R / G / B 黑端 " +
    stats.low.join(" / ") +
    "，白端 " +
    stats.high.join(" / ");
  if (kind === "final") renderToneGuide(summary, tone, previous, pending);
}
