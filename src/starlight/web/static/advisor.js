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
    $("askDeepSeek").disabled = waiting || locked || !snapshot?.configured;
    $("omitFlags").disabled = waiting || locked;
    $("tryKeep").disabled = waiting || locked;
    for (const button of $("trials").children)
      button.disabled = waiting || locked || button.dataset.invalid === "true";
  }
  function reset() {
    generation++;
    snapshot = null;
    waiting = false;
    $("diagnosis").hidden = $("interpretation").hidden = true;
    $("payload").textContent = "";
    $("advisorMessage").textContent =
      "本地比较四种保留比例，未经点击发送不会联网。";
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
      $("omitFlags").onclick = () => apply(1, indices);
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
      btn.onclick = () => apply(t.keep);
      $("trials").append(btn);
    }
    $("payload").textContent = JSON.stringify(r, null, 2);
    $("remoteNote").textContent = data.configured
      ? "点击发送将通过本机服务调用 DeepSeek Flash，按量计费。观测数据仅含上方报告，不含照片、坐标、文件名或原始时间。"
      : "未配置 DEEPSEEK_API_KEY。仍可下载报告和比较选帧。";
  }
  function showAdvice(advice) {
    $("interpretation").hidden = false;
    $("explanation").textContent = advice.summary;
    $("evidence").textContent = advice.evidence
      .map((k) => metrics[k] + "中位数 " + snapshot.report.statistics[k].median)
      .join(" · ");
    $("nextCheck").textContent = advice.check;
    $("tryKeep").hidden =
      advice.keep === null || advice.keep === snapshot.report.current.keep;
    $("tryKeep").textContent = "预览保留 " + advice.keep * 100 + "%";
    $("tryKeep").onclick = () => apply(advice.keep);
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
      ? "正在等待 DeepSeek 解读…"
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
      if (remote) showAdvice(data.advice);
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
  $("askDeepSeek").onclick = () => request(true);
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
