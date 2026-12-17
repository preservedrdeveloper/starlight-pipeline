"use strict";

function createAdvisor(endpoint, parameters, headers, apply) {
  const metrics = {
    fwhm: "星点宽度",
    stars: "星点数",
    noise: "噪声",
    background: "背景",
    eccentricity: "偏心率",
    rms: "配准 RMS",
  };
  const flags = {
    bright_sky_fewer_stars: "背景升高且星点减少",
    wide_stars: "星点变宽",
    elongated_stars: "偏心率升高",
  };
  let snapshot = null,
    generation = 0,
    waiting = false,
    locked = false;
  function controls() {
    $("localAdvice").disabled = waiting || locked;
    $("askLLM").disabled = waiting || locked || !snapshot?.configured;
    $("omitFlags").disabled = waiting || locked;
    for (const button of document.querySelectorAll(".tuningPlan button"))
      button.disabled = waiting || locked;
    for (const button of $("trials").children)
      button.disabled = waiting || locked || button.dataset.invalid === "true";
  }
  function reset() {
    generation++;
    snapshot = null;
    waiting = false;
    $("diagnosis").hidden = $("interpretation").hidden = true;
    $("payload").textContent = "";
    $("aiTrial").replaceChildren();
    $("localTrial").replaceChildren();
    $("advisorMessage").textContent =
      "本地预览参数与曝光。AI 仅接收经确认的统计报告，无法读取或修改图片。";
    controls();
  }
  $("objective").onchange = reset;
  function present(data) {
    const r = data.report,
      stats = r.statistics;
    const indices = r.anomalies.flatMap((a) => a.indices);
    $("advisorMessage").textContent =
      (r.order === "input"
        ? "缺少完整唯一的拍摄时间，按输入顺序统计"
        : "按 DATE-OBS 排序，帧号对应原文件列表") +
      " · " +
      stats.stars.n +
      " 帧可用 · " +
      r.unavailable.length +
      " 帧不可用";
    $("diagnosis").hidden = false;
    $("diagnosisTitle").textContent =
      stats.stars.n < 8
        ? "不足 8 张可用帧，仅列统计数据"
        : indices.length
          ? "建议检查 " +
            indices.length +
            " 帧" +
            (r.omitted_events
              ? "，另有 " + r.omitted_events + " 组异常见原始序列"
              : "")
          : "未触发异常规则";
    $("diagnosisStats").textContent =
      "可用帧中位数 · 星点 " +
      stats.stars.median +
      " · 背景 " +
      stats.background.median.toFixed(1) +
      " ADU · FWHM " +
      stats.fwhm.median.toFixed(2) +
      " px";
    $("findings").replaceChildren();
    for (const a of r.anomalies) {
      const line = document.createElement("p");
      const m = a.median;
      line.textContent =
        "第 " +
        a.indices.join("、") +
        " 帧 · " +
        a.flags.map((k) => flags[k]).join("、") +
        " · 星点 " +
        m.stars +
        " · 背景 " +
        m.background.toFixed(1) +
        " · 宽度 " +
        m.fwhm.toFixed(2) +
        " px · 偏心率 " +
        m.eccentricity.toFixed(2);
      $("findings").append(line);
    }
    $("omitFlags").hidden = !r.without_flagged;
    if (r.without_flagged) {
      const t = r.without_flagged;
      $("omitFlags").textContent =
        "预览排除标记帧 · " +
        t.accepted +
        " 帧 · " +
        t.seconds.toFixed(1) +
        " 秒";
      $("omitFlags").onclick = () => apply({ keep: 1 }, indices);
    }
    $("trials").replaceChildren();
    for (const t of r.selection_previews) {
      const btn = document.createElement("button");
      const title = document.createElement("strong"),
        detail = document.createElement("small");
      title.textContent =
        t.keep * 100 +
        "%" +
        (t.keep === r.local_trial_keep
          ? t.keep === 1
            ? " · 基线"
            : " · 建议对比"
          : "");
      detail.textContent =
        t.accepted +
        " 帧 · " +
        t.seconds.toFixed(1) +
        "s · " +
        (t.median_input_fwhm?.toFixed(3) ?? "—") +
        " px";
      btn.dataset.invalid = String(t.accepted < 2);
      btn.setAttribute("aria-pressed", String(t.keep === r.current.keep));
      btn.append(title, detail);
      btn.onclick = () => apply({ keep: t.keep });
      $("trials").append(btn);
    }
    trialView("localTrial", data.local_trial, "本地");
    $("payload").textContent = JSON.stringify(r, null, 2);
    updateConfig(data);
  }
  function updateConfig(status) {
    const configured = status.configured;
    if (!snapshot) return;
    snapshot.configured = configured;
    snapshot.provider_name = status.provider_name;
    $("askLLM").textContent = "向 " + status.provider_name + " 请求调参建议";
    controls();
    $("remoteNote").textContent = configured
      ? "点击发送将通过本机服务调用 " +
        status.provider_name +
        " · " +
        status.model +
        "，按量计费。观测数据仅含上方报告，不含照片、坐标、文件名或原始时间。"
      : "请在顶部 AI 设置配置 API Key。仍可下载报告和比较选帧。";
  }
  window.addEventListener("llm-config-changed", (event) =>
    updateConfig(event.detail),
  );
  const fieldNames = {
    keep: "保留比例",
    method: "合成方式",
    sigma: "异常值剔除",
    iterations: "迭代上限",
    max_fwhm: "最大 FWHM",
    max_eccentricity: "最大偏心率",
    min_stars: "最少星点数",
    max_rms: "最大 RMS",
  };
  function displayValue(key, v) {
    if (key === "method") return v === "mean" ? "等权平均" : "逆方差加权";
    if (key === "keep") return v * 100 + "%";
    if (key === "sigma") return v ? v + " σ" : "关闭";
    if (v === 0) return "不限";
    return v + (key === "max_fwhm" || key === "max_rms" ? " px" : "");
  }
  function trialView(id, trial, origin) {
    const box = $(id);
    box.replaceChildren();
    box.hidden = !trial;
    if (!trial) return;
    const { configuration, current } = snapshot.report;
    const { after, changes } = trial;
    const heading = document.createElement("strong");
    heading.textContent = origin + "方案 · 参数预览";
    box.append(heading);
    if (trial.reason) {
      const reason = document.createElement("p");
      reason.textContent = trial.reason;
      box.append(reason);
    }
    const dl = document.createElement("dl");
    function row(label, oldValue, newValue) {
      const title = document.createElement("dt"),
        before = document.createElement("dd"),
        next = document.createElement("dd");
      title.textContent = label;
      before.textContent = oldValue;
      next.textContent = "→ " + newValue;
      dl.append(title, before, next);
    }
    for (const [key, value] of Object.entries(changes))
      row(
        fieldNames[key],
        displayValue(key, configuration[key]),
        displayValue(key, value),
      );
    row("入选帧数", current.accepted, after.accepted);
    row(
      "累计曝光",
      current.seconds.toFixed(1) + " 秒",
      after.seconds.toFixed(1) + " 秒",
    );
    row(
      "单帧宽度中位数",
      current.median_input_fwhm?.toFixed(3) ?? "—",
      after.median_input_fwhm.toFixed(3) + " px",
    );
    if (current.reference !== after.reference)
      row(
        "合成参考帧",
        current.reference ? "#" + current.reference : "—",
        "#" + after.reference,
      );
    if (current.clipping_active !== after.clipping_active)
      row(
        "像素剔除",
        current.clipping_active ? "启用" : "未启用",
        after.clipping_active ? "启用" : "未启用",
      );
    const btn = document.createElement("button"),
      note = document.createElement("small");
    btn.textContent = "采用" + origin + "参数";
    btn.onclick = () => apply(changes, [], origin);
    note.textContent = "仅填入参数，可撤销。已有合成结果会清除，请先保存。";
    box.append(dl, btn, note);
  }
  function showAdvice({ advice, trial }) {
    $("interpretation").hidden = false;
    $("explanation").textContent = advice.summary;
    $("evidence").textContent = advice.evidence
      .map((k) => metrics[k] + "中位数 " + snapshot.report.statistics[k].median)
      .join(" · ");
    $("nextCheck").textContent = advice.check;
    trialView("aiTrial", trial, "AI");
    if (!trial) $("nextCheck").textContent += " 保持当前参数。";
    $("remoteNote").textContent =
      "本次只发送了预览报告。建议需用实际合成图验证。";
  }
  async function request(remote) {
    if (waiting || locked || !endpoint() || (remote && !snapshot?.configured))
      return;
    if (!remote) reset();
    const id = generation;
    waiting = true;
    controls();
    $("interpretation").hidden = true;
    const note = remote ? $("remoteNote") : $("advisorMessage");
    note.textContent = remote
      ? "正在请求 " + snapshot.provider_name + " 调参建议…"
      : "正在本地比较选帧方案…";
    const body = { ...parameters(), objective: $("objective").value };
    if (remote) body.confirm = snapshot.confirmation;
    try {
      const response = await fetch(endpoint() + "/advisor", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!response.ok)
        throw Error(
          response.status === 500 ? "服务暂不可用" : await response.text(),
        );
      const data = await response.json();
      if (generation !== id) return;
      if (remote) showAdvice(data);
      else {
        snapshot = data;
        present(data);
      }
    } catch (e) {
      if (generation === id) note.textContent = e.message;
    } finally {
      if (generation === id) {
        waiting = false;
        controls();
      }
    }
  }
  $("localAdvice").onclick = () => request(false);
  $("askLLM").onclick = () => request(true);
  $("exportObservation").onclick = () =>
    download(
      new Blob([$("payload").textContent], { type: "application/json" }),
      "observation.json",
    );
  reset();
  return {
    sync(ready, busy) {
      locked = busy;
      $("advisor").hidden = !ready;
      if (!ready && (snapshot || waiting)) reset();
      controls();
    },
  };
}
