"use strict";

// Values and statuses come entirely from the same plan that drives integration.
function drawQuality(report, focusFrame) {
  const plots = $("qualityPlots");
  plots.replaceChildren();
  const rows = report.frames;
  const scores = rows.filter((m) => m.available).map((m) => m.score);
  const bins = Array(12).fill(0),
    retained = bins.slice();
  const floor = Math.min(...scores);
  const span = Math.max(Math.max(...scores) - floor, Number.EPSILON);
  for (const m of rows)
    if (m.available) {
      const i = Math.min(
        bins.length - 1,
        Math.floor(((m.score - floor) / span) * bins.length),
      );
      bins[i]++;
      if (!m.reason) retained[i]++;
    }
  let seconds = 0;
  const series = [
    ["星点宽度 · px", rows.map((m) => m.fwhm || null), 2],
    [
      "背景 · ADU",
      rows.map((m) => m.background.reduce((a, b) => a + b, 0) / 3),
      0,
    ],
    ["检测星点", rows.map((m) => m.stars), 0],
    [
      "配准平移量 · px",
      rows.map((m) => (m.available ? Math.hypot(...m.shift) : null)),
      2,
    ],
    ["质量分布 · 帧", bins, 0, true],
    [
      "累计入选 · 秒",
      rows.map((m) => (seconds += m.reason ? 0 : report.exposure)),
      1,
    ],
  ];
  for (const [title, values, precision, histogram] of series) {
    const data = values.filter((v) => v !== null);
    const low = histogram ? 0 : Math.min(...data),
      high = Math.max(...data);
    const figure = document.createElement("figure"),
      caption = document.createElement("figcaption"),
      range = document.createElement("span");
    range.textContent = histogram
      ? "低分 → 高分"
      : low.toFixed(precision) + " – " + high.toFixed(precision);
    caption.append(title, range);
    const canvas = document.createElement("canvas");
    canvas.width = 560;
    canvas.height = 122;
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", caption.textContent);
    figure.append(caption, canvas);
    plots.append(figure);
    const ctx = canvas.getContext("2d");
    const dx = 540 / (values.length - (histogram ? 0 : 1));
    const y = (v) =>
      high === low ? 61 : 110 - ((v - low) / (high - low)) * 98;
    ctx.fillStyle = "#303645";
    for (const line of [12, 61, 110]) ctx.fillRect(10, line, 540, 1);
    if (histogram) {
      for (const [i, count] of bins.entries()) {
        for (const [v, color] of [
          [count, "#576070"],
          [retained[i], "#ffc124"],
        ]) {
          ctx.fillStyle = color;
          ctx.fillRect(12 + i * dx, y(v), dx - 4, 110 - y(v));
        }
      }
    } else {
      ctx.strokeStyle = "#69cbbb";
      ctx.lineWidth = 3;
      ctx.beginPath();
      values.forEach((v, i) => {
        if (v === null) return;
        if (!i || values[i - 1] === null) ctx.moveTo(10 + i * dx, y(v));
        else ctx.lineTo(10 + i * dx, y(v));
      });
      ctx.stroke();
      values.forEach((v, i) => {
        if (v === null) return;
        ctx.fillStyle = rows[i].reason
          ? "#838999"
          : report.reference === i + 1
            ? "#ffc124"
            : "#85e2d2";
        ctx.beginPath();
        ctx.arc(
          10 + i * dx,
          y(v),
          Math.min(6, Math.max(dx / 3, 2)),
          0,
          Math.PI * 2,
        );
        ctx.fill();
      });
    }
    function index(e) {
      const x = ((e.offsetX / canvas.clientWidth) * 560 - 10) / dx;
      return Math.max(
        0,
        Math.min(values.length - 1, histogram ? Math.floor(x) : Math.round(x)),
      );
    }
    canvas.onpointermove = (e) => {
      const i = index(e);
      $("plotHint").textContent = histogram
        ? "评分 " +
          (floor + (i * span) / bins.length).toFixed(3) +
          " – " +
          (floor + ((i + 1) * span) / bins.length).toFixed(3) +
          " · 入选 " +
          retained[i] +
          " / " +
          bins[i] +
          " 帧"
        : "#" +
          (i + 1) +
          " · " +
          title +
          "  " +
          (values[i]?.toFixed(precision) ?? "—") +
          " · " +
          (rows[i].reason || "入选");
    };
    if (!histogram) canvas.onclick = (e) => focusFrame(index(e));
  }
  $("plotHint").textContent =
    "青色入选 · 灰色排除 · 金点为合成参考帧 · 点趋势图定位单帧";
}
