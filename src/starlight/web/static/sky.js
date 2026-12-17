"use strict";
// Separate from the numerical pipeline. All points use zero-based pixel centers.
let catalogObjects = [],
  visibleObjects = [];
function showSky(sky) {
  catalogObjects = sky?.objects ?? [];
  visibleObjects = [];
  const panel = $("skyPanel");
  panel.hidden = !sky;
  $("skyObject").replaceChildren();
  $("skyDetail").textContent = "";
  if (!sky) return;
  const verified = sky.status === "verified";
  $("skyToggle").hidden = $("skyTools").hidden = !verified;
  $("skySummary").textContent = {
    missing: "未找到 WCS · 请导入带天球坐标的 FITS",
    invalid: "坐标无效或投影暂不支持",
    unverified: "星点匹配不足，无法验证坐标",
    verified: `${sky.matched} 颗恒星 · ${sky.deep} 个深空目标 · 中位偏差 ${sky.median} px`,
  }[sky.status];
  if (verified) {
    $("skyKind").value = "all";
    $("skyKind").options[1].disabled = !sky.deep;
    skyFilter();
  }
}
function skyFilter() {
  const kind = $("skyKind").value;
  visibleObjects = catalogObjects.filter(
    (o) => kind === "all" || (kind === "stars") === (o.residual !== undefined),
  );
  const picker = $("skyObject");
  picker.replaceChildren(
    ...visibleObjects.map(
      (o, i) => new Option([o.name, o.id].filter(Boolean).join(" · "), i),
    ),
  );
  skyDetails();
}
function skyDetails() {
  const item = visibleObjects[$("skyObject").selectedIndex];
  if (!item) return;
  const origin =
    item.residual === undefined
      ? "星表中心"
      : "匹配偏差 " + item.residual.toFixed(2) + " px";
  $("skyDetail").textContent = [
    item.kind,
    origin,
    item.mag === null ? "" : item.mag + " 等",
    "赤经 " + item.ra.toFixed(4) + "°",
    "赤纬 " + item.dec.toFixed(4) + "°",
  ]
    .filter(Boolean)
    .join(" · ");
}

function paintSky(ctx, w, h, left, top, scale, saving) {
  if (!visibleObjects.length) return;
  const selected = visibleObjects[$("skyObject").selectedIndex];
  const unit = saving ? Math.max(1, Math.min(w, h) / 820) : 1;
  const occupied = saving ? [] : [[w - 184, h - 60, w, h]];
  const limit = Math.min(
    16,
    Math.max(4, Math.floor((w * h) / (27000 * unit * unit))),
  );
  let count = 0;
  ctx.save();
  ctx.font = `500 ${13 * unit}px -apple-system, "PingFang SC", "Microsoft Yahei", sans-serif`;
  ctx.textBaseline = "middle";
  ctx.lineJoin = "round";
  const items = [
    selected,
    ...visibleObjects.filter((o) => o !== selected && o.name),
    ...visibleObjects.filter((o) => o !== selected && !o.name),
  ];
  for (const o of items) {
    if (!o || count >= limit) break;
    const x = left + (o.x + 0.5) * scale,
      y = top + (o.y + 0.5) * scale;
    if (x < 0 || y < 0 || x >= w || y >= h) continue;
    const color = o.residual === undefined ? "#ffda92" : "#98e4ff";
    const text =
      o.name && /^M[0-9]/.test(o.id) ? o.id + " " + o.name : o.name || o.id;
    const span = ctx.measureText(text).width;
    for (const [side, dy] of [
      [1, -22],
      [-1, -22],
      [1, 25],
      [-1, 25],
      [1, -51],
      [-1, 51],
      [1, 54],
      [-1, -54],
    ]) {
      const tx = x + side * 35 * unit,
        ty = y + dy * unit;
      const l = tx - (side === 1 ? 0 : span);
      const rect = [
        l - 5 * unit,
        ty - 11 * unit,
        l + span + 5 * unit,
        ty + 11 * unit,
      ];
      if (rect[0] < 0 || rect[1] < 0 || rect[2] > w || rect[3] > h) continue;
      const r = (o === selected ? 7 : 4) * unit;
      const dot = [x - r, y - r, x + r, y + r];
      const overlaps = ([a, b, c, d]) =>
        occupied.some(
          ([x0, y0, x1, y1]) => a < x1 && b < y1 && c > x0 && d > y0,
        );
      const leader = [
        Math.min(x, tx),
        Math.min(y, ty),
        Math.max(x, tx),
        Math.max(y, ty),
      ];
      if (overlaps(rect) || overlaps(dot) || overlaps(leader)) continue;
      occupied.push(rect, dot, leader);
      ctx.strokeStyle = color;
      ctx.lineWidth = unit * (o === selected ? 1.6 : 1);
      ctx.beginPath();
      ctx.arc(x, y, r, 0, 2 * Math.PI);
      ctx.stroke();
      const angle = Math.atan2(dy, side * 23);
      ctx.beginPath();
      ctx.moveTo(x + Math.cos(angle) * r, y + Math.sin(angle) * r);
      ctx.lineTo(x + side * 23 * unit, ty);
      ctx.lineTo(tx - side * 4 * unit, ty);
      ctx.stroke();
      ctx.lineWidth = 3 * unit;
      ctx.strokeStyle = "#050811dc";
      ctx.strokeText(text, l, ty);
      ctx.fillStyle = color;
      ctx.fillText(text, l, ty);
      count++;
      break;
    }
  }
  ctx.restore();
}

function bindSky() {
  $("skyKind").onchange = () => {
    skyFilter();
    draw();
  };
  $("skyObject").onchange = () => {
    skyDetails();
    draw();
  };
  $("skyToggle").onclick = () => {
    const btn = $("skyToggle");
    btn.setAttribute(
      "aria-pressed",
      btn.getAttribute("aria-pressed") !== "true",
    );
    if (btn.getAttribute("aria-pressed") === "true") {
      $("split").setAttribute("aria-pressed", false);
      if (stage === 1) select(4);
    }
    draw();
  };
  $("skyFocus").onclick = () => {
    const item = visibleObjects[$("skyObject").selectedIndex];
    if (!info || !item) return;
    $("split").setAttribute("aria-pressed", false);
    $("skyToggle").setAttribute("aria-pressed", true);
    zoom = Math.max(zoom, 1);
    cx = (item.x + 0.5) / info.width;
    cy = (item.y + 0.5) / info.height;
    select(stage === 1 ? 4 : stage);
  };
  $("skySave").onclick = () => {
    if (!output || dirty || loading || !visibleObjects.length) return;
    const canvas = document.createElement("canvas");
    canvas.width = info.width;
    canvas.height = info.height;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(views[4].canvas, 0, 0);
    paintSky(ctx, canvas.width, canvas.height, 0, 0, 1, true);
    canvas.toBlob((blob) => download(blob, "starleaf-annotated.png"));
  };
}
bindSky();
