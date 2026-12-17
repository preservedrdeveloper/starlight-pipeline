"use strict";
// Separate from the numerical pipeline. All points use zero-based pixel centers.
let catalogObjects = [],
  visibleObjects = [];
function showSky(sky) {
  albumStudio.reset();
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

// Score label footprints on a small copy of the finished frame. Keep this
// in image coordinates so panning and zooming never require a new readback.
function skyBackground(canvas) {
  const thumb = document.createElement("canvas");
  const w = (thumb.width = 192),
    h = (thumb.height = 192);
  const ctx = thumb.getContext("2d");
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(canvas, 0, 0, w, h);
  const pixels = ctx.getImageData(0, 0, w, h).data;
  return (x, y) => {
    const i = Math.floor((x * w) / canvas.width),
      j = Math.floor((y * h) / canvas.height);
    if (i < 0 || j < 0 || i >= w || j >= h) return 0;
    const k = 4 * (j * w + i);
    const r = pixels[k],
      g = pixels[k + 1],
      b = pixels[k + 2];
    const peak = Math.max(r, g, b);
    return Math.max(0, peak - 26) + (peak - Math.min(r, g, b));
  };
}

function skyLabel({ x, y, span, unit, w, h, occupied, light, r }) {
  const overlaps = ([a, b, c, d]) =>
    occupied.some(([x0, y0, x1, y1]) => a < x1 && b < y1 && c > x0 && d > y0);
  const dot = [x - r, y - r, x + r, y + r];
  if (overlaps(dot)) return null;
  const reach = Math.min(w, h);
  let best = null;
  // Seek dark space on the nearest side. Keep short options for narrow
  // previews, crowded fields and objects near the edge.
  const outward = x < w / 2 ? -1 : 1;
  for (const side of [outward, -outward]) {
    const available = (side === 1 ? w - x : x) - span - 10 * unit;
    if (available < 22 * unit) continue;
    const central = Math.abs(x / w - 0.5) < 0.15;
    const target = Math.min(
      available,
      Math.max(48 * unit, reach * (central ? 0.27 : 0.15)),
    );
    for (const dx of [
      target,
      reach * 0.21,
      reach * (central ? 0.15 : 0.27),
      reach * 0.34,
      available,
      35 * unit,
      22 * unit,
    ]) {
      if (dx < 22 * unit || dx > available) continue;
      const tx = x + side * dx;
      const l = tx - (side === 1 ? 0 : span);
      for (const dy of [-25, 25, -55, 55, -90, 90]) {
        const ty = y + dy * unit;
        const rect = [
          l - 5 * unit,
          ty - 11 * unit,
          l + span + 5 * unit,
          ty + 11 * unit,
        ];
        if (rect[1] < 0 || rect[3] > h || overlaps(rect)) continue;
        const leader = [
          Math.min(x, tx),
          Math.min(y, ty),
          Math.max(x, tx),
          Math.max(y, ty),
        ];
        if (overlaps(leader)) continue;
        const inward = Math.max(0, 0.25 - Math.abs((l + span / 2) / w - 0.5));
        const cost =
          Math.abs(dx - target) / unit +
          Math.abs(dy) * 0.5 +
          inward * 500 +
          (side === outward ? 0 : 25);
        if (best && cost >= best.score) continue;
        let sum = 0;
        for (let row = -1; row <= 1; row++)
          for (let col = 0; col <= 8; col++)
            sum += light(l + (span * col) / 8, ty + row * 10 * unit);
        const score = cost + sum * 0.45;
        if (!best || score < best.score)
          best = { score, l, ty, tx, side, rect, dot, leader };
      }
    }
  }
  return best;
}

function paintSky(ctx, w, h, left, top, scale, saving) {
  if (!visibleObjects.length) return;
  const final = views[4];
  if (final.ready) final.skyLight ??= skyBackground(final.canvas);
  const light = (x, y) =>
    final.skyLight?.((x - left) / scale, (y - top) / scale) ?? 0;
  const selected = visibleObjects[$("skyObject").selectedIndex];
  const unit = saving ? Math.max(1, Math.min(w, h) / 820) : 1;
  const occupied = [];
  if (!saving) {
    const toolbar = $("zoom");
    occupied.push([toolbar.offsetLeft - 4, toolbar.offsetTop - 4, w, h]);
  }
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
    const r = (o === selected ? 7 : 4) * unit;
    const label = skyLabel({ x, y, span, unit, w, h, occupied, light, r });
    if (!label) continue;
    const { l, tx, ty, side, rect, dot, leader } = label;
    occupied.push(rect, dot, leader);
    ctx.strokeStyle = color;
    ctx.lineWidth = unit * (o === selected ? 1.4 : 1);
    ctx.beginPath();
    ctx.arc(x, y, r, 0, 2 * Math.PI);
    ctx.stroke();
    const elbow = tx - side * Math.min(22 * unit, Math.abs(tx - x) * 0.4);
    const angle = Math.atan2(ty - y, elbow - x);
    ctx.globalAlpha = o === selected ? 0.8 : 0.62;
    ctx.lineWidth = unit * (o === selected ? 1 : 0.8);
    ctx.beginPath();
    ctx.moveTo(x + Math.cos(angle) * r, y + Math.sin(angle) * r);
    ctx.lineTo(elbow, ty);
    ctx.lineTo(tx - side * 4 * unit, ty);
    ctx.stroke();
    ctx.globalAlpha = 1;
    ctx.lineWidth = 3 * unit;
    ctx.strokeStyle = "#050811dc";
    ctx.strokeText(text, l, ty);
    ctx.fillStyle = color;
    ctx.fillText(text, l, ty);
    count++;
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
    manualZoom = true;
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
