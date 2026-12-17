"use strict";

const albumStudio = (() => {
  const dialog = $("albumDialog"),
    canvas = $("albumCanvas"),
    status = $("albumStatus");
  let scene, objects, plan, previous;
  const presets = Array.from(dialog.querySelectorAll("[data-layout]"));
  const controls = new Map();

  function zoomProof(active) {
    $("albumZoom").setAttribute("aria-pressed", active);
    $("albumZoom").textContent = active ? "适应画面" : "原尺寸";
    const view = $("albumView");
    view.classList.toggle("actual", active);
    if (active) {
      view.scrollLeft = objects[0].x - view.clientWidth / 2;
      view.scrollTop = objects[0].y - view.clientHeight / 2;
    }
  }

  $("albumZoom").onclick = () =>
    zoomProof(!$("albumView").classList.contains("actual"));

  function reset() {
    if (dialog.open) dialog.close();
    scene = objects = plan = previous = null;
    controls.clear();
    $("albumFields").replaceChildren();
    for (const id of ["albumPrompt", "albumReply", "albumCaption"])
      $(id).value = "";
    $("albumAI").open = false;
    $("albumManual").open = false;
    canvas.width = canvas.height = 1;
    status.textContent = $("albumSkipped").textContent = "";
  }

  function render() {
    const bare = $("albumBare").getAttribute("aria-pressed") === "true";
    const skipped = paintAlbum(canvas, views[4], objects, bare ? null : plan);
    $("albumSkipped").textContent = skipped.length
      ? "位置不足，未显示 " + skipped.join("、") + "。可换一侧再试。"
      : "";
    $("albumSave").disabled = bare;
    $("albumBare").textContent = bare ? "返回排版" : "看底图";
  }

  function display(next, message = "") {
    previous = plan;
    plan = next;
    $("albumUndo").disabled = !previous;
    $("albumBare").setAttribute("aria-pressed", "false");
    for (const [key, select] of controls) select.value = plan[key];
    $("albumCaption").value = plan.caption;
    for (const btn of presets) {
      const template = Album.preset(scene, btn.dataset.layout);
      btn.setAttribute(
        "aria-pressed",
        Object.keys(template).every((k) => plan[k] === template[k]),
      );
    }
    status.textContent = message;
    render();
  }

  function field(key, label, values) {
    const wrap = document.createElement("label");
    const select = document.createElement("select");
    wrap.append(label, select);
    select.id = "layout-" + key.replaceAll(" ", "-");
    for (const [value, title] of Object.entries(values))
      select.add(new Option(title, value));
    select.onchange = () => display({ ...plan, [key]: select.value });
    controls.set(key, select);
    $("albumFields").append(wrap);
  }

  $("albumOpen").onclick = () => {
    if (loading || dirty || !output || !visibleObjects.length) return;
    const selected = visibleObjects[$("skyObject").selectedIndex];
    const next = Album.scene(visibleObjects, selected, info.width, info.height);
    if (next.frame !== scene?.frame) {
      reset();
      scene = next;
      objects = scene.targets.map((t) =>
        visibleObjects.find((o) => o.id === t.id),
      );
      $("albumSubject").textContent =
        (selected.name || selected.id) +
        " · " +
        info.width +
        " × " +
        info.height;
      $("albumPrompt").value = Album.prompt(scene);
      $("albumFull").textContent = objects.length + " 处标注";
      for (const [key, label] of Object.entries({
        title: "标题位置",
        tone: "文字色调",
        font: "字体",
      }))
        field(key, label, Album.options[key]);
      for (const o of objects) field(o.id, o.name || o.id, Album.positions);
      display(Album.preset(scene, "album"));
    } else {
      render();
    }
    dialog.showModal();
    zoomProof(false);
  };
  $("albumClose").onclick = () => dialog.close();
  dialog.onclose = () => {
    if (!dialog.open) canvas.width = canvas.height = 1;
  };
  for (const btn of presets)
    btn.onclick = () => display(Album.preset(scene, btn.dataset.layout));
  $("albumUndo").onclick = () => {
    if (previous) display(previous, "已切换到上一个方案");
  };
  $("albumBare").onclick = () => {
    const btn = $("albumBare");
    btn.setAttribute(
      "aria-pressed",
      btn.getAttribute("aria-pressed") !== "true",
    );
    render();
  };
  $("albumCaption").onchange = () => {
    try {
      display(
        Album.parse(
          scene,
          JSON.stringify({ ...plan, caption: $("albumCaption").value }),
        ),
      );
    } catch (e) {
      $("albumCaption").value = plan.caption;
      status.textContent = e.message;
    }
  };
  $("albumCopy").onclick = async () => {
    try {
      await navigator.clipboard.writeText($("albumPrompt").value);
      status.textContent = "提示词已复制，可粘贴到 ChatGPT。";
    } catch {
      $("albumPrompt").focus();
      $("albumPrompt").select();
      status.textContent = "浏览器无法复制，已选中提示词，请手动复制。";
    }
  };
  $("albumApply").onclick = () => {
    try {
      const next = Album.parse(scene, $("albumReply").value);
      display(next, "已在本机预览，可微调或撤销。");
    } catch (e) {
      status.textContent = e.message + "。已保留原排版。";
    }
  };
  $("albumSave").onclick = () => {
    if (!plan || dirty || loading || $("albumSave").disabled) return;
    canvas.toBlob((blob) => download(blob, "starleaf-album.png"));
  };
  return { reset };
})();
