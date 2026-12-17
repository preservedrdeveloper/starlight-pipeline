"use strict";
const native = document.documentElement.dataset.native === "true";
let file,
  worker,
  revision = 0,
  timer,
  loading = false,
  dirty = false,
  output = null;
const settings = [
  ["noise_scale", "降噪强度", 0.1, 3, 0.05],
  ["stretch", "拉伸尺度", 1, 20, 0.1],
  ["contrast", "局部对比", 0, 3, 0.05],
  ["saturation", "色彩饱和度", 0, 2, 0.05],
  ["stars", "星点亮度", 0, 2, 0.05],
];
const sliderDefaults = native
  ? { ...defaults, ...paletteUI.defaults }
  : defaults;
if (native) settings.push(...paletteUI.settings);
$("palettePanel").hidden = !native;
const options = () => {
  const result = Object.fromEntries(
    settings.map(([key]) => [key, Number($(key).value)]),
  );
  if (native) {
    result.palette_target = $("palette_target").value;
    result.palette_model = $("palette_model").value;
  }
  return result;
};
for (const [key, title, min, max, step] of settings) {
  const label = document.createElement("label"),
    input = document.createElement("input");
  input.type = "range";
  Object.assign(input, { id: key, min, max, step, value: sliderDefaults[key] });
  label.htmlFor = key;
  label.innerHTML = title + '<output id="' + key + 'Val"></output>';
  input.oninput = adjust;
  $(
    ["palette_x", "palette_y"].includes(key)
      ? "paletteCenterSliders"
      : key.startsWith("palette_")
        ? "paletteSliders"
        : "sliders",
  ).append(label, input);
}
function display() {
  if (native)
    $("paletteState").textContent = Number($("palette_strength").value)
      ? "模拟" + paletteUI.colors[$("palette_target").value]
      : Number($("palette_gain").value) !== 1
        ? "亮度增强 ×" + $("palette_gain").value
        : "关闭";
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
function alertUser(message = "") {
  $("error").hidden = !message;
  $("error").textContent = message;
}
function controls() {
  const disabled = !info || loading;
  $("fullRecipe").hidden = !native || !file?.recipe || !info;
  $("fullRecipe").disabled = disabled || dirty || !output;
  for (const [key] of settings) $(key).disabled = disabled;
  for (const key of ["config", "preset", "crop", "reset"])
    $(key).disabled = disabled;
  $("drop").disabled = native && loading;
  $("palettePick").disabled =
    $("paletteAuto").disabled =
    $("palette_target").disabled =
    $("palette_model").disabled =
      disabled;
  if (native && $("palette_model").value === "legacy") {
    $("palette_hue").disabled = $("palette_chroma").disabled = true;
  }
  for (const key of [
    "actual",
    "fitAll",
    "fillFrame",
    "expandView",
    "plus",
    "minus",
  ])
    $(key).disabled = !info;
  $("stackTab").disabled = loading;
  $("save").disabled = $("quick").disabled =
    disabled || dirty || !views[4].ready || (native && !output);
  $("save").querySelector("span").textContent = native
    ? "导出 16 位 PNG"
    : "导出预览 PNG";
  $("quick").hidden = $("developDrive").hidden = !native;
  for (const key of ["albumOpen", "skySave", "developDrive"])
    $(key).disabled = $("save").disabled;
  $("apply").hidden = !native || !dirty;
  $("apply").disabled = loading;
  $("cropRow").hidden = !native || $("preset").value !== "m42" || !info;
  $("note").textContent = info
    ? (native ? "本机 RGB16" : "浏览器 RGB8") +
      " · " +
      info.width +
      " × " +
      info.height
    : "";
}
function reset() {
  for (const [key] of settings) $(key).value = sliderDefaults[key];
  $("palette_target").value = "blue";
  $("palette_model").value = "display";
  paletteUI.stop();
  display();
}
function metadata(data) {
  const previous = info;
  setFrame(data);
  $("title").textContent = info.object;
  $("badge").hidden = !info.sample;
  $("info").hidden = false;
  $("filename").textContent = file ? file.name : "M42 · 缩小示例";
  $("filename").title = $("filename").textContent;
  $("drop").querySelector("span").textContent = "更换 FITS";
  const rows = [
    info.w + " × " + info.h,
    info.sample ? "RGB 8 位" : info.float32 ? "RGB 32 位浮点" : "RGB 16 位",
  ];
  if (file) rows.push((file.size / 1048576).toFixed(1) + " MiB");
  if (info.frames) rows.push(info.frames + " 帧");
  if (info.exposure) rows.push("单帧 " + info.exposure + " 秒");
  if (info.seconds) rows.push("总计 " + info.seconds + " 秒");
  $("metadata").textContent = rows.join(" · ");
  $("presetRow").hidden = info.w !== 2160 || info.h !== 3840;
  $("preset").value = info.preset;
  if (
    !previous ||
    previous.width !== info.width ||
    previous.height !== info.height
  )
    fit();
}
function complete() {
  loading = dirty = false;
  $("busy").textContent = "";
  select(stage);
  controls();
}
function fail(message) {
  loading = false;
  $("busy").textContent = "";
  if (!info) $("empty").textContent = "选择一张 RGB FITS 开始处理";
  alertUser(message);
  controls();
}
async function nativeRun() {
  if (loading || !file) return;
  loading = true;
  paletteUI.stop();
  alertUser();
  controls();
  $("busy").textContent = "本机渲染中…";
  try {
    const result = await inspectLocal(file, {
      ...options(),
      preset: info ? $("preset").value : "auto",
      view: $("crop").value,
    });
    metadata(result);
    for (const [name, data] of Object.entries(result.views))
      setView(name, data);
    output = result.output;
    select(4);
    complete();
  } catch (e) {
    fail(e.message);
  }
}
function adjust() {
  if (!info || loading) return;
  display();
  dirty = true;
  $("busy").textContent = native ? "参数已改 · 待渲染" : "更新中…";
  $("toggleInput").checked = false;
  select(4);
  controls();
  if (native) return;
  const id = ++revision;
  clearTimeout(timer);
  timer = setTimeout(
    () =>
      worker.postMessage({
        revision: id,
        opts: options(),
        m42: $("preset").value === "m42",
      }),
    180,
  );
}
$("apply").onclick = nativeRun;
$("palette_target").onchange = adjust;
$("palette_model").onchange = adjust;
$("reset").onclick = () => {
  reset();
  adjust();
};
$("preset").onchange = () => {
  $("crop").value = "full";
  adjust();
};
$("crop").onchange = adjust;
function load(input) {
  if (native && (loading || stackWorkspace.busy)) return;
  clearTimeout(timer);
  worker?.terminate();
  revision++;
  file = input;
  output = null;
  dirty = false;
  alertUser();
  reset();
  clearViews();
  $("info").hidden = $("presetRow").hidden = true;
  $("title").textContent = "星图预览";
  $("drop").querySelector("span").textContent = "打开 FITS";
  $("badge").hidden = true;
  $("crop").value = "full";
  $("preset").value = "default";
  $("empty").hidden = false;
  $("empty").textContent = input ? "正在解析 FITS…" : "正在打开示例…";
  $("busy").textContent = "";
  if (native) {
    nativeRun();
    return;
  }
  loading = true;
  controls();
  worker = new Worker("worker.js");
  worker.onerror = () => fail("预览模块无法启动，请刷新后重试");
  worker.onmessage = ({ data }) => {
    if (data.revision !== revision) return;
    if (data.error) {
      fail(data.error);
      return;
    }
    if (data.info) {
      metadata(data);
      return;
    }
    if (data.done) {
      complete();
      return;
    }
    setView(data.name, data);
    if (order[stage] === data.name) select(stage);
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
  if (
    $("llmSettings").open ||
    $("driveDialog").open ||
    $("albumDialog").open ||
    $("paletteProofDialog").open
  )
    return;
  if (native && (!$("stackPanel").hidden || e.dataTransfer.files.length > 1)) {
    stackWorkspace.importFiles(e.dataTransfer.files);
  } else if (e.dataTransfer.files[0]) load(e.dataTransfer.files[0]);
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
  views[4].canvas.toBlob((b) => download(b, "starlight-preview.png"));
function settingsBlob() {
  let text =
    Object.entries(options())
      .map(([k, v]) => k + " = " + JSON.stringify(v))
      .join("\n") + "\n";
  if ($("preset").value === "m42")
    text +=
      "balance = [1, 1.145, 1.25]\nexclude = [0.5462962962962963, 0.4635416666666667, 0.3226851851851852, 0.18411458333333333]\n[views]\ndetail = [495, 995, 1360, 1700]\nwide = [120, 200, 1926, 3424]\n";
  return new Blob([text], { type: "application/toml" });
}
$("config").onclick = () => download(settingsBlob(), "starlight.toml");
$("developDrive").onclick = () => {
  if (!native || !output || dirty || loading) return;
  const assets = { "processed.png": output };
  if (file.recipe)
    Object.assign(
      assets,
      stackWorkspace.artifacts(file, {
        preset: $("preset").value,
        view: $("crop").value,
        ...options(),
      }),
    );
  else assets["settings.toml"] = settingsBlob();
  openDrive(assets, info.object);
};
$("save").onclick = () =>
  native ? download(output, "starlight-16.png") : $("quick").onclick();
$("help").onclick = () => $("guide").showModal();
$("close").onclick = () => $("guide").close();
$("drop").title = native
  ? "选择或拖入 RGB 16 位 / 32 位浮点 FITS · 最大 192 MiB"
  : "选择或拖入 RGB 16 位 FITS · 最大 96 MiB";
reset();
clearViews();
controls();
if (native) $("empty").textContent = "选择或拖入一张 FITS 开始处理";
else load(null);
