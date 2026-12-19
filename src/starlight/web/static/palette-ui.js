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
  $("paletteManual").ontoggle = () => {
    if (!$("paletteManual").open) stop();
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
  const colors = { blue: "冷蓝", cyan: "青蓝", violet: "紫色", gold: "金色" };
  const names = {
    original: "普通 RGB",
    enhanced: "亮度增强 · 保留原色",
    soft: "柔和",
    balanced: "平衡",
    bold: "浓郁",
  };
  function nameFor(proof) {
    if (["original", "enhanced"].includes(proof.id)) return names[proof.id];
    return (
      (names[proof.id] || "平衡") + colors[proof.parameters.palette_target]
    );
  }
  function setParameters(params) {
    for (const [key] of paletteUI.settings) $(key).value = params[key];
    $("palette_target").value = params.palette_target;
    $("palette_model").value = params.palette_model;
  }
  const messages = {
    unsupported_profile: "当前宽带原色 profile 不使用发射星云模拟配色。",
    no_region: "未找到可靠的主要红色星云区域。可返回手动选择中心。",
    outside_view: "主要红色区域不在当前画幅内，请选择完整画幅后再试。",
    no_effect: "选区内可映射的红色信号较少，无法生成有明显区别的方案。",
  };
  const dialog = $("paletteProofDialog");
  const grid = $("paletteProofs");
  const focusToggle = $("paletteFocus");
  let focusMode = true;
  function updateFocus() {
    focusToggle.setAttribute("aria-pressed", focusMode);
    focusToggle.textContent = focusMode ? "显示全幅" : "显示星云特写";
    for (const img of grid.querySelectorAll("img"))
      img.src =
        focusMode && img.dataset.focus ? img.dataset.focus : img.dataset.full;
  }
  focusToggle.onclick = () => {
    focusMode = !focusMode;
    updateFocus();
  };
  $("paletteProofClose").onclick = () => dialog.close();
  dialog.addEventListener("close", () => {
    grid.replaceChildren();
    focusToggle.hidden = true;
    paletteAdvisorUI.clear();
  });
  function showProofs(report) {
    const options = report.candidates;
    $("paletteProofStatus").textContent =
      report.status === "ready"
        ? "实际渲染 · 自动弥散亮度 ×" +
          report.auto_gain.toFixed(2) +
          " · 任选或比较配色"
        : messages[report.status] || "未生成自动配色方案。";
    for (const proof of options) {
      const card = document.createElement("button");
      card.className = "paletteProofCard";
      card.dataset.profile = proof.id;
      const image = document.createElement("img");
      image.dataset.full = "data:image/png;base64," + proof.png;
      if (proof.focus_png)
        image.dataset.focus = "data:image/png;base64," + proof.focus_png;
      const name = nameFor(proof);
      image.alt = name + "预览";
      const title = document.createElement("strong");
      title.textContent = name;
      card.append(image, title);
      const metric = proof.metrics?.diffuse_luma_median;
      if (metric != null) {
        const detail = document.createElement("small");
        detail.textContent = "弥散亮度 " + metric.toFixed(1) + " / 255";
        card.append(detail);
      }
      card.onclick = () => {
        if (loading || !info) return;
        setParameters(proof.parameters);
        dialog.close();
        adjust();
        nativeRun();
      };
      grid.append(card);
    }
    focusMode = Boolean(report.overview_crop);
    focusToggle.hidden = !focusMode;
    updateFocus();
    $("paletteProofHint").hidden = !options.length;
    paletteAdvisorUI.present(report.advisor, options);
  }
  $("paletteAuto").onclick = async () => {
    if (!native || loading || !file || !info) return;
    stop();
    grid.replaceChildren();
    focusToggle.hidden = true;
    paletteAdvisorUI.clear();
    $("paletteProofHint").hidden = true;
    $("paletteProofStatus").textContent = "正在检测红色弥散区域并渲染候选方案…";
    dialog.showModal();
    loading = true;
    controls();
    $("busy").textContent = "正在生成配色预览…";
    try {
      const report = await localRenderRequest("/palettes", file, {
        ...options(),
        preset: $("preset").value,
        view: $("crop").value,
      });
      if (dialog.open) showProofs(report);
    } catch (e) {
      if (dialog.open) $("paletteProofStatus").textContent = e.message;
      else alertUser(e.message);
    } finally {
      loading = false;
      $("busy").textContent = dirty ? "参数已改 · 待渲染" : "";
      controls();
    }
  };
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && pickingPalette) stop();
  });
  return {
    defaults: {
      palette_strength: 0,
      palette_gain: 1,
      palette_hue: 0,
      palette_chroma: 0.6,
      palette_x: 0.5,
      palette_y: 0.5,
      palette_radius: 0.18,
    },
    settings: [
      ["palette_gain", "弥散亮度倍率", 1, 3.5, 0.05],
      ["palette_strength", "映射强度", 0, 1, 0.01],
      ["palette_hue", "色相微调（°）", -35, 35, 1],
      ["palette_chroma", "目标色浓度", 0, 1.2, 0.05],
      ["palette_radius", "半径 · 短边比例", 0.03, 0.8, 0.01],
      ["palette_x", "中心 X", 0, 1, 0.01],
      ["palette_y", "中心 Y", 0, 1, 0.01],
    ],
    colors,
    nameFor,
    setParameters,
    stop,
    pick,
    guide,
  };
})();
