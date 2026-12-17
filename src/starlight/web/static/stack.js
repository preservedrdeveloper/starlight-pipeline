"use strict";

function createStackWorkspace() {
  const headers = { "X-Starlight": "1" };
  let frames = [],
    url = null,
    master = null,
    report = null,
    busy = false,
    analyzed = false;
  let revision = 0,
    pending,
    previews = Promise.resolve();
  const fields = {
    method: "stackMethod",
    keep: "stackKeep",
    sigma: "stackSigma",
    tile: "stackTile",
    min_stars: "minStars",
    max_fwhm: "maxFwhm",
    max_eccentricity: "maxEcc",
    max_rms: "maxRms",
    reference: "reference",
    iterations: "iterations",
  };
  // Only form values can cross this boundary. Integration has a separate button.
  let undoPatch = null;
  function writeFields(changes) {
    for (const [key, value] of Object.entries(changes)) {
      const el = $(fields[key]);
      if (el.tagName === "SELECT") {
        const option = Array.from(el.options).find((o) =>
          key === "method" ? o.value === value : Number(o.value) === value,
        );
        el.value = option.value;
      } else el.value = value;
    }
  }
  function apply(changes, exclude = [], origin = "") {
    if (busy || !report) return;
    const before = parameters().stack;
    if (
      !exclude.length &&
      Object.entries(changes).every(([k, v]) => before[k] === v)
    )
      return;
    const saved = origin
      ? Object.fromEntries(Object.keys(changes).map((k) => [k, before[k]]))
      : null;
    for (const i of exclude) frames[i - 1].check.checked = false;
    writeFields(changes);
    changed();
    if (saved) {
      undoPatch = saved;
      $("pendingTuning").hidden = false;
      $("tuningStatus").textContent = origin + "参数已填入，尚未开始堆叠。";
    }
  }
  $("undoTuning").onclick = () => {
    if (!undoPatch || busy) return;
    writeFields(undoPatch);
    changed();
    status("已恢复调参前的设置。");
  };
  const advisor = createAdvisor(() => url, parameters, headers, apply);
  const progress = $("stackProgress"),
    message = $("stackMessage");
  const stages = {
    ready: "已完成测量",
    waiting: "等待本机接收",
    failed: "处理失败",
    upload: "正在读取单帧",
    measure: "测量星点与噪声",
    register: "对齐星场",
    integrate: "分块合成",
    export: "写入 FITS",
    complete: "正在接收合成图",
  };
  function show(stacking) {
    $("stackPanel").hidden = !stacking;
    document.querySelector("main").hidden = stacking;
    $("developTab").setAttribute("aria-pressed", String(!stacking));
    $("stackTab").setAttribute("aria-pressed", String(stacking));
  }
  function status(text, error = false) {
    message.textContent = text;
    message.classList.toggle("error", error);
  }
  function update() {
    const usable = frames.filter((f) => f.available);
    const count = usable.filter((f) => f.check.checked).length;
    $("batchSize").textContent = frames.length
      ? frames.length +
        " 帧 · " +
        (frames.reduce((s, f) => s + f.file.size, 0) / 1048576).toFixed(1) +
        " MiB"
      : "尚未导入";
    $("batchDrop").hidden = frames.length > 0;
    $("frameList").hidden = $("clearFrames").hidden = !frames.length;
    $("allFrames").checked = count === usable.length;
    $("allFrames").indeterminate = count > 0 && count < usable.length;
    $("runStack").disabled = busy || !report || report.accepted < 2;
    $("analyzeFrames").hidden = analyzed;
    $("analyzeFrames").disabled = busy || !frames.length;
    $("stackSettings").hidden = !analyzed;
    $("quality").hidden = !analyzed;
    advisor.sync(!!report, busy);
    $("qualityPlots").inert = !report;
    $("qualityPlots").style.opacity = report ? "1" : "0.32";
    for (const key of [
      "chooseFrames",
      "clearFrames",
      "batchDrop",
      "frames",
      "developTab",
      ...Object.values(fields),
    ])
      $(key).disabled = busy;
    $("undoTuning").disabled = busy;
    $("iterations").disabled = busy || $("stackSigma").value === "0";
    $("allFrames").disabled = busy || !analyzed;
    for (const row of frames)
      row.check.disabled = busy || !analyzed || !row.available;
    $("drop").disabled = busy || loading;
    progress.hidden = !busy;
    $("stackActions").hidden = $("stackResult").hidden = !master;
  }
  function release() {
    if (url)
      fetch(url, { method: "DELETE", headers, keepalive: true }).catch(
        () => {},
      );
    url = null;
  }
  function reset() {
    undoPatch = null;
    $("pendingTuning").hidden = true;
    revision++;
    clearTimeout(pending);
    release();
    frames = [];
    report = master = null;
    analyzed = false;
    $("frameRows").replaceChildren();
    $("reference").length = 1;
    for (const id of Object.values(fields)) {
      const el = $(id);
      if (el.tagName === "SELECT")
        el.selectedIndex = Math.max(
          0,
          Array.from(el.options).findIndex((o) => o.defaultSelected),
        );
      else el.value = el.defaultValue;
    }
    status("选择 2 至 512 张，合计小于 12 GiB。仅在本机临时处理。");
    update();
  }
  function importFiles(files) {
    if (busy || loading) return;
    show(true);
    const list = Array.from(files);
    if (
      list.length < 2 ||
      list.length > 512 ||
      list.reduce((s, f) => s + f.size, 0) >= 12 * 1024 ** 3
    ) {
      status("请选择 2 至 512 张单帧，合计小于 12 GiB。", true);
      return;
    }
    reset();
    list.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
    frames = list.map((file, i) => {
      const row = $("frameRows").insertRow(),
        check = document.createElement("input");
      check.type = "checkbox";
      check.checked = true;
      check.onchange = changed;
      check.setAttribute("aria-label", file.name);
      row.insertCell().append(check);
      const name = row.insertCell();
      name.textContent = i + 1 + " · " + file.name;
      name.title = file.name;
      return {
        file,
        check,
        available: true,
        cells: Array.from({ length: 8 }, () => row.insertCell()),
      };
    });
    status("先分析全部单帧，再按质量挑选。本机缓存闲置 30 分钟自动清理。");
    update();
  }
  function showPlan(data) {
    report = data;
    for (const m of data.frames) {
      const row = frames[m.index - 1];
      const values = [
        m.reason || (m.index === data.reference ? "合成参考" : "入选"),
        m.score.toFixed(3),
        m.stars,
        m.fwhm.toFixed(2),
        m.eccentricity.toFixed(3),
        m.noise.toFixed(2),
        !m.available
          ? "—"
          : m.index === data.registration_reference
            ? "基准"
            : m.rms.toFixed(3),
        (100 * m.weight).toFixed(2) + "%",
      ];
      row.cells.forEach((c, i) => (c.textContent = values[i]));
      row.cells[0].className = m.reason ? "skip" : "ok";
    }
    $("forecast").textContent =
      "入选 " +
      data.accepted +
      " / " +
      frames.length +
      " 帧 · " +
      data.seconds.toFixed(1) +
      " 秒";
    $("registered").textContent =
      "配准基准 #" +
      data.registration_reference +
      " · 合成参考 " +
      (data.reference ? "#" + data.reference : "—");
    $("clipping").textContent = !data.options.sigma
      ? "已关闭异常值剔除。"
      : data.clipping_active
        ? "每个位置至少 5 帧才执行剔除。"
        : "不足 5 帧，本次不执行异常值剔除。";
    drawQuality(data, (i) => {
      const row = frames[i].check.closest("tr");
      row.tabIndex = -1;
      row.focus({ preventScroll: true });
      row.scrollIntoView({ block: "nearest" });
    });
    status(
      data.accepted < 2
        ? "请保留至少两帧。"
        : "可调整选帧和权重，无需重复上传。",
      data.accepted < 2,
    );
  }
  function present(data) {
    if (undoPatch)
      $("tuningStatus").textContent =
        "已完成堆叠。撤销调参会清除当前结果，请先保存。";
    showPlan(data.report);
    $("stackStats").textContent =
      `已合成 ${report.accepted} / ${frames.length} 帧 · ${report.seconds.toFixed(1)} 秒 · ${report.format}`;
    const t = report.timing;
    $("stackTiming").textContent =
      `测量 ${t.measure.toFixed(1)}s · 配准 ${t.register.toFixed(1)}s · 合成 ${t.integrate.toFixed(1)}s · ${report.clipping_active ? "剔除 " + report.rejected.toLocaleString() + " 个样本" : "未执行剔除"}`;
    document.querySelectorAll(".stackMaps figure").forEach((fig, i) => {
      const map = data.maps[i];
      fig.querySelector("img").src = "data:image/png;base64," + map.png;
      fig.querySelector("figcaption").textContent =
        (i ? "异常剔除 · " : "有效覆盖 · ") +
        map.low +
        " – " +
        map.high +
        " 帧";
    });
    status(
      (report.calibration_tagged ? "检测到校准标记。" : "校准状态未知。") +
        "未额外扣暗场。请保存合成图或进入暗房。",
    );
  }
  function parameters() {
    return {
      indices: frames.flatMap((f, i) => (f.check.checked ? [i + 1] : [])),
      stack: Object.fromEntries(
        Object.entries(fields).map(([key, id]) => [
          key,
          key === "method" ? $(id).value : Number($(id).value),
        ]),
      ),
    };
  }
  async function submit(action, form) {
    const response = await fetch(url + "/" + action, {
      method: "POST",
      headers: form
        ? headers
        : { ...headers, "Content-Type": "application/json" },
      body: form || JSON.stringify(parameters()),
    });
    if (!response.ok) {
      const message =
        response.status === 413
          ? "文件数量或容量超限"
          : response.status >= 500
            ? "本机处理失败，请查看终端"
            : await response.text();
      throw Object.assign(new Error(message), {
        expired: response.status === 410,
      });
    }
    return response;
  }
  function failure(e) {
    if (e.expired) {
      analyzed = false;
      report = null;
      for (const f of frames)
        for (const cell of f.cells) cell.textContent = "—";
    }
    status(e.message, true);
  }
  function changed() {
    undoPatch = null;
    $("pendingTuning").hidden = true;
    master = report = null;
    const ticket = ++revision;
    clearTimeout(pending);
    update();
    $("forecast").textContent = "等待确认筛选条件";
    $("registered").textContent =
      $("plotHint").textContent =
      $("clipping").textContent =
        "";
    for (const f of frames) {
      f.cells[0].textContent = f.cells[7].textContent = "—";
      f.cells[0].className = "";
    }
    if (Object.values(fields).some((id) => !$(id).validity.valid)) {
      status("请检查高级筛选中的数字范围。", true);
      return;
    }
    status("正在更新选帧…");
    pending = setTimeout(() => {
      previews = previews.then(async () => {
        if (ticket !== revision) return;
        try {
          const data = await (await submit("preview")).json();
          if (ticket === revision) showPlan(data);
        } catch (e) {
          if (ticket === revision) failure(e);
        }
        if (ticket === revision) update();
      });
    }, 100);
  }
  async function run() {
    if (loading || busy) return;
    busy = true;
    master = null;
    update();
    progress.removeAttribute("value");
    let form;
    if (!analyzed) {
      url = "/stack/" + crypto.randomUUID();
      form = new FormData();
      for (const f of frames) form.append("frames", f.file);
    }
    status(form ? "正在读取单帧…" : "正在合成…");
    const endpoint = url;
    const getStatus = async () => (await fetch(endpoint, { headers })).json();
    let stopped = false;
    async function poll() {
      if (stopped) return;
      try {
        const p = await getStatus();
        if (stopped) return;
        status(
          stages[p.stage] + (p.total ? " · " + p.done + " / " + p.total : ""),
        );
        if (p.total) progress.value = p.done / p.total;
      } catch {
        /* The final response is authoritative. */
      }
      if (!stopped) setTimeout(poll, 600);
    }
    setTimeout(poll, 350);
    try {
      const response = await submit(form ? "analyze" : "integrate", form);
      if (form) {
        const data = await response.json();
        analyzed = true;
        const previousReference = $("reference").value;
        $("reference").length = 1;
        for (const m of data.frames) {
          const f = frames[m.index - 1];
          f.available = m.available;
          if (!m.available) f.check.checked = false;
          else
            $("reference").add(
              new Option("#" + m.index + " · " + f.file.name, m.index),
            );
        }
        if (previousReference !== "0") {
          if (!data.frames[Number(previousReference) - 1]?.available) {
            $("reference").add(
              new Option(
                "#" + previousReference + " · 已失效",
                previousReference,
              ),
            );
          }
          $("reference").value = previousReference;
        }
        showPlan(data);
        // An expired session can be rebuilt with the current filters.
        if (
          parameters().indices.length !==
            data.frames.filter((m) => m.available).length ||
          Object.entries(parameters().stack).some(
            ([k, v]) => v !== (data.options[k] ?? 0),
          )
        )
          changed();
      } else {
        const blob = await response.blob();
        const result = await getStatus();
        if (!result.report) throw Error("未获取到匹配的合成报告，请重试。");
        master = new File([blob], "starleaf-master.fits", {
          type: "application/fits",
        });
        master.reportBlob = new Blob([JSON.stringify(result.report, null, 2)], {
          type: "application/json",
        });
        master.recipe = {
          version: 1,
          digest: result.report.digest,
          ...parameters(),
        };
        present(result);
      }
    } catch (e) {
      failure(e);
    } finally {
      stopped = true;
      busy = false;
      update();
    }
  }
  function recipeBlob(input, render) {
    const { version, digest, indices, stack } = input.recipe;
    const lines = (obj) =>
      Object.entries(obj).map(([k, v]) => k + " = " + JSON.stringify(v));
    const text = [
      ...lines({ version, digest, indices }),
      "",
      "[stack]",
      ...lines(stack),
    ];
    if (render) text.push("", "[render]", ...lines(render));
    return new Blob([text.join("\n") + "\n"], { type: "application/toml" });
  }
  function saveRecipe(input, render) {
    download(recipeBlob(input, render), "starleaf-recipe.toml");
  }
  function artifacts(input, render) {
    return {
      "master.fits": input,
      [render ? "recipe.toml" : "stack.toml"]: recipeBlob(input, render),
      "report.json": input.reportBlob,
    };
  }
  $("stackDrive").onclick = () => {
    if (!busy && master)
      openDrive(artifacts(master), "Stack-" + master.recipe.digest.slice(0, 8));
  };
  $("workspaces").hidden = $("batchGuide").hidden = false;
  $("fileHint").textContent = "RGB 16 位或浮点 32 位 · 最大 192 MiB";
  $("stackTab").onclick = () => {
    if (!loading) show(true);
  };
  $("developTab").onclick = () => show(false);
  $("chooseFrames").onclick = $("batchDrop").onclick = () =>
    $("frames").click();
  $("frames").onchange = (e) => {
    importFiles(e.target.files);
    e.target.value = "";
  };
  $("allFrames").onchange = (e) => {
    for (const f of frames) f.check.checked = f.available && e.target.checked;
    changed();
  };
  for (const id of Object.values(fields)) $(id).oninput = changed;
  $("analyzeFrames").onclick = $("runStack").onclick = run;
  $("clearFrames").onclick = reset;
  $("saveMaster").onclick = () => download(master, master.name);
  $("saveReport").onclick = () =>
    download(master.reportBlob, "starleaf-report.json");
  $("saveRecipe").onclick = () => saveRecipe(master);
  $("fullRecipe").onclick = () =>
    saveRecipe(file, {
      preset: $("preset").value,
      view: $("crop").value,
      ...options(),
    });
  $("openMaster").onclick = () => {
    show(false);
    load(master);
  };
  window.addEventListener("pagehide", (e) => {
    if (!e.persisted) release();
  });
  return {
    importFiles,
    artifacts,
    get busy() {
      return busy;
    },
  };
}
const stackWorkspace = native ? createStackWorkspace() : null;
