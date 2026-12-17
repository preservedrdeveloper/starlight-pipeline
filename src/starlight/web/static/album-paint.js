"use strict";

// Work on a separate full-size canvas so export exactly matches the proof.
// The original catalogue objects, not rounded prompt coordinates, set anchors.
function paintAlbum(canvas, final, objects, plan) {
  const w = final.canvas.width,
    h = final.canvas.height;
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  const ctx = canvas.getContext("2d");
  ctx.drawImage(final.canvas, 0, 0);
  if (!plan) return [];
  const u = Math.min(w, h) / 1000,
    margin = 56 * u;
  const face =
    plan.font === "serif"
      ? '"Songti SC","Noto Serif CJK SC",SimSun,serif'
      : '"PingFang SC","Microsoft YaHei",sans-serif';
  const ink = plan.tone === "ivory" ? "#f4e6cb" : "#d9e7f2";
  const main = objects[0];
  const ty =
    plan.title === "top"
      ? margin + 43 * u
      : h - margin - (plan.caption ? 97 : 52) * u;
  ctx.save();
  ctx.fillStyle = ctx.strokeStyle = ink;
  ctx.shadowColor = "#050711";
  ctx.shadowBlur = 4 * u;
  ctx.font = 44 * u + "px " + face;
  ctx.fillText(main.name || main.id, margin, ty, w - 2 * margin);
  ctx.font = 23 * u + "px Georgia,serif";
  if (main.name) ctx.fillText(main.id, margin, ty + 41 * u);
  if (plan.caption) {
    ctx.font = 24 * u + "px " + face;
    ctx.fillText(
      plan.caption,
      margin,
      ty + (main.name ? 89 : 45) * u,
      w - 2 * margin,
    );
  }

  final.skyLight ??= skyBackground(final.canvas);
  const occupied = [[0, ty - 51 * u, w, ty + (plan.caption ? 101 : 55) * u]];
  const skipped = [];
  for (const o of objects) {
    const pos = plan[o.id];
    if (pos === "off") continue;
    const x = o.x + 0.5,
      y = o.y + 0.5;
    const label = o.name || o.id;
    ctx.font = 26 * u + "px " + face;
    const span = ctx.measureText(label).width;
    const side = pos === "left" ? -1 : 1;
    const tx = side < 0 ? margin : w - margin;
    const end = tx - side * (span + 17 * u);
    const elbow = end - side * 32 * u;
    // The side is chosen by the user. Search above and below the anchor
    // within that margin, preferring dark strips and short, distinct lines.
    let best = null;
    for (const shift of pos === "low"
      ? [180, 250, 110, 320]
      : [-54, 54, -124, 124, -206, 206, -288, 288]) {
      const cy = y + shift * u;
      const rect = [
        Math.min(end, tx),
        cy - 29 * u,
        Math.max(end, tx),
        cy + 43 * u,
      ];
      if (rect[1] < margin || rect[3] > h - margin) continue;
      if (
        occupied.some(
          ([a, b, c, d]) =>
            a < rect[2] && c > rect[0] && b < rect[3] && d > rect[1],
        )
      )
        continue;
      if (
        objects.some(
          (t) =>
            t.x >= rect[0] - 10 * u &&
            t.x <= rect[2] + 10 * u &&
            t.y >= rect[1] - 10 * u &&
            t.y <= rect[3] + 10 * u,
        )
      )
        continue;
      let score = Math.abs(shift) * 0.15;
      for (let i = 0; i < 8; i++)
        score += final.skyLight(tx - (side * span * i) / 8, cy);
      if (!best || score < best.score) best = { cy, rect, score };
    }
    if (!best) {
      skipped.push(o.id);
      continue;
    }
    const { cy, rect } = best;
    occupied.push(rect);
    const angle = Math.atan2(cy - y, elbow - x);
    ctx.beginPath();
    ctx.moveTo(x + 12 * u * Math.cos(angle), y + 12 * u * Math.sin(angle));
    ctx.lineTo(elbow, cy);
    ctx.lineTo(end, cy);
    ctx.globalAlpha = 0.68;
    ctx.lineWidth = 1.45 * u;
    ctx.stroke();
    ctx.textAlign = side < 0 ? "left" : "right";
    ctx.globalAlpha = 1;
    ctx.fillText(label, tx, cy + 6 * u);
    if (o.name) {
      ctx.font = 19 * u + "px Georgia,serif";
      ctx.globalAlpha = 0.82;
      ctx.fillText(o.id, tx, cy + 36 * u);
      ctx.globalAlpha = 1;
    }
  }
  ctx.restore();
  return skipped;
}
