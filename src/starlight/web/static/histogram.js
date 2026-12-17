"use strict";
function drawHistogram(stats) {
  const canvas = document.getElementById("hist");
  const ctx = canvas.getContext("2d");
  const w = canvas.width,
    h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  document.getElementById("levels").textContent = "";
  document.getElementById("endpoints").textContent = "";
  if (!stats) return;
  ctx.strokeStyle = "#303641";
  ctx.lineWidth = 1;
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
  const max = 2 ** stats.bits - 1;
  document.getElementById("levels").textContent =
    "0 – " + max.toLocaleString() + " · 对数";
  const count = (a) => a.reduce((x, y) => x + y, 0).toLocaleString();
  const ends = document.getElementById("endpoints");
  ends.textContent =
    "黑端 " +
    count(stats.low) +
    "   /   白端 " +
    count(stats.high) +
    " 个通道值";
  ends.title =
    "R / G / B 黑端 " +
    stats.low.join(" / ") +
    "，白端 " +
    stats.high.join(" / ");
}
