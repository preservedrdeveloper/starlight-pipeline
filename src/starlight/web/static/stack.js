"use strict";

function createStackWorkspace() {
  const headers = { "X-Starlight": "1" };
  let frames = [],
    master = null,
    report = null,
    busy = false;
  const controls = [
    "chooseFrames",
    "batchDrop",
    "frames",
    "allFrames",
    "stackMethod",
    "stackKeep",
    "stackSigma",
  ];
  const progress = $("stackProgress"),
    message = $("stackMessage");
  const stages = {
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
    const checked = frames.filter((f) => f.check.checked);
    $("batchSize").textContent = frames.length
      ? checked.length +
        " / " +
        frames.length +
        " 帧 · " +
        (checked.reduce((n, f) => n + f.file.size, 0) / 1048576).toFixed(1) +
        " MiB"
      : "尚未导入";
    $("allFrames").checked = checked.length === frames.length;
    $("allFrames").indeterminate =
      checked.length > 0 && checked.length < frames.length;
    $("runStack").disabled = busy || checked.length < 2;
    for (const key of controls) $(key).disabled = busy;
    for (const row of frames) row.check.disabled = busy;
    $("developTab").disabled = busy;
    $("drop").disabled = busy || loading;
    progress.hidden = !busy;
    $("stackActions").hidden = !master;
    $("stackResult").hidden = !report;
    $("saveReport").disabled = !report;
  }
  function clearResult() {
    master = report = null;
    for (const f of frames)
      for (const cell of f.cells) {
        cell.textContent = "—";
        cell.className = "";
      }
    update();
    status("请勾选至少两帧，确认参数后开始堆叠。");
  }
  function importFiles(files) {
    if (busy || loading) return;
    show(true);
    if (
      files.length < 2 ||
      files.length > 512 ||
      Array.from(files).reduce((s, f) => s + f.size, 0) >= 12 * 1024 ** 3
    ) {
      status("请选择 2 至 512 张单帧，合计小于 12 GiB。", true);
      return;
    }
    const rows = $("frameRows");
    rows.replaceChildren();
    frames = Array.from(files, (file) => {
      const row = rows.insertRow(),
        check = document.createElement("input");
      check.type = "checkbox";
      check.checked = true;
      check.onchange = clearResult;
      check.setAttribute("aria-label", file.name);
      row.insertCell().append(check);
      const name = row.insertCell();
      name.textContent = file.name;
      name.title = file.name;
      return {
        file,
        check,
        cells: Array.from({ length: 6 }, () => row.insertCell()),
      };
    });
    $("batchDrop").hidden = true;
    $("frameList").hidden = false;
    clearResult();
  }
  function present(data, selected) {
    report = data.report;
    for (const m of report.frames) {
      const row = selected[m.index - 1];
      const reference = m.index === report.reference;
      const values = [
        m.stars,
        m.fwhm.toFixed(2),
        m.noise.toFixed(2),
        reference || m.reason ? "—" : m.rms.toFixed(3),
        (100 * m.weight).toFixed(2) + "%",
        m.reason || (reference ? "参考帧" : "纳入"),
      ];
      row.cells.forEach((c, i) => (c.textContent = values[i]));
      row.cells[5].className = m.reason ? "skip" : "ok";
    }
    $("stackStats").textContent =
      `已合成 ${report.accepted} / ${selected.length} 帧 · ${report.seconds.toFixed(1)} 秒 · ${report.format}`;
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
  async function run() {
    if (loading || busy) return;
    const selected = frames.filter((f) => f.check.checked);
    const url = "/stack/" + crypto.randomUUID();
    const getStatus = async () => (await fetch(url, { headers })).json();
    const form = new FormData();
    for (const item of selected) form.append("frames", item.file);
    const args = new URLSearchParams({
      method: $("stackMethod").value,
      sigma: $("stackSigma").value,
      keep: $("stackKeep").value,
    });
    busy = true;
    clearResult();
    progress.removeAttribute("value");
    status("正在导入…");
    let stopped = false;
    async function poll() {
      try {
        const p = await getStatus();
        if (stopped) return;
        status(
          stages[p.stage] + (p.total ? " · " + p.done + " / " + p.total : ""),
        );
        if (p.total) progress.value = p.done / p.total;
        else progress.removeAttribute("value");
      } catch {
        /* The upload response is authoritative. */
      }
      if (!stopped) setTimeout(poll, 600);
    }
    setTimeout(() => {
      if (!stopped) poll();
    }, 350);
    try {
      const response = await fetch(url + "?" + args, {
        method: "POST",
        headers,
        body: form,
      });
      if (!response.ok)
        throw Error(
          response.status === 413
            ? "文件数量或容量超限"
            : response.status >= 500
              ? "本机堆叠失败，请查看终端"
              : await response.text(),
        );
      master = new File([await response.blob()], "starleaf-master.fits", {
        type: "application/fits",
      });
      stopped = true;
      const result = await getStatus();
      if (!result.report) throw Error("合成图已就绪，质量报告不可用。");
      present(result, selected);
    } catch (e) {
      status(e.message, true);
    } finally {
      stopped = true;
      busy = false;
      update();
    }
  }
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
    frames.forEach((f) => (f.check.checked = e.target.checked));
    clearResult();
  };
  for (const key of ["stackKeep", "stackMethod", "stackSigma"])
    $(key).onchange = clearResult;
  $("runStack").onclick = run;
  $("saveMaster").onclick = () => download(master, master.name);
  $("saveReport").onclick = () =>
    download(
      new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
      "starleaf-report.json",
    );
  $("openMaster").onclick = () => {
    show(false);
    load(master);
  };
  return {
    importFiles,
    get busy() {
      return busy;
    },
  };
}
const stackWorkspace = native ? createStackWorkspace() : null;
