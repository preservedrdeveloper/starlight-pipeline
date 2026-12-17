"use strict";
const paletteUI = (() => {
  // Only the native darkroom exposes the palette. Picking and guide are display-only.
  let pickingPalette = false;
  function stop() {
    pickingPalette = false;
    $("viewer").classList.remove("picking");
    $("palettePick").setAttribute("aria-pressed", false);
    $("palettePick").textContent = "在图上选择中心";
  }
  $("palettePick").onclick = () => {
    if (pickingPalette) {
      stop();
      return;
    }
    pickingPalette = true;
    $("palettePick").setAttribute("aria-pressed", true);
    $("palettePick").textContent = "点击星图 · 取消";
    $("viewer").classList.add("picking");
    $("split").setAttribute("aria-pressed", false);
    select(4);
    $("viewer").scrollIntoView({ block: "nearest" });
  };
  $("palettePanel").ontoggle = () => {
    if (!$("palettePanel").open) stop();
    draw();
  };
  function pick(event) {
    if (!pickingPalette || loading) return false;
    const box = $("screen").getBoundingClientRect();
    const x =
      (event.clientX - box.left - box.width / 2) / zoom + cx * info.width;
    const y =
      (event.clientY - box.top - box.height / 2) / zoom + cy * info.height;
    if (x < 0 || y < 0 || x >= info.width || y >= info.height) return true;
    $("palette_x").value = ((x + info.crop_x) / info.w).toFixed(2);
    $("palette_y").value = ((y + info.crop_y) / info.h).toFixed(2);
    if (!Number($("palette_strength").value))
      $("palette_strength").value = 0.75;
    stop();
    adjust();
    return true;
  }
  function guide(ctx, left, top, scale) {
    if (
      !native ||
      !$("palettePanel").open ||
      !dirty ||
      !Number($("palette_strength").value)
    )
      return;
    const x = Number($("palette_x").value) * info.w - info.crop_x;
    const y = Number($("palette_y").value) * info.h - info.crop_y;
    const r = Number($("palette_radius").value) * Math.min(info.w, info.h);
    ctx.save();
    ctx.strokeStyle = "#84d6ff";
    ctx.lineWidth = 1.4;
    ctx.setLineDash([5, 5]);
    ctx.beginPath();
    ctx.arc(left + x * scale, top + y * scale, r * scale, 0, 2 * Math.PI);
    ctx.stroke();
    ctx.restore();
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && pickingPalette) stop();
  });
  return {
    defaults: {
      palette_strength: 0,
      palette_x: 0.5,
      palette_y: 0.5,
      palette_radius: 0.18,
    },
    settings: [
      ["palette_strength", "映射强度", 0, 1, 0.01],
      ["palette_radius", "半径 · 短边比例", 0.03, 0.8, 0.01],
      ["palette_x", "中心 X", 0, 1, 0.01],
      ["palette_y", "中心 Y", 0, 1, 0.01],
    ],
    stop,
    pick,
    guide,
  };
})();
