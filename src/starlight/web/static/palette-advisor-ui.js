"use strict";
// The model never receives the proof images. Only the signed, reviewable scalar report.
const paletteAdvisorUI = (() => {
  let snapshot = null,
    generation = 0,
    waiting = false;
  const panel = $("paletteAdvisorPanel");
  function clear() {
    generation++;
    snapshot = null;
    waiting = false;
    panel.hidden = true;
    panel.open = false;
    $("paletteAdvisorPayload").textContent = "";
    $("paletteAdviceResult").hidden = true;
    $("paletteAdviceRefs").replaceChildren();
    $("paletteAdvisorStatus").textContent = "";
    $("paletteAsk").disabled = true;
    $("paletteAdopt").disabled = true;
  }
  function present(review, candidates) {
    clear();
    if (!review) return;
    snapshot = {
      review,
      candidates: candidates.map((p) => ({
        id: p.id,
        parameters: p.parameters,
      })),
    };
    panel.hidden = false;
    $("paletteAdvisorPayload").textContent = JSON.stringify(
      review.report,
      null,
      2,
    );
    updateConfig(review);
  }
  function updateConfig(status) {
    const configured = status.configured;
    if (!snapshot) return;
    snapshot.review.configured = configured;
    $("paletteAsk").textContent = "确认发送给 " + status.provider_name;
    $("paletteKeySetup").textContent = "配置 " + status.provider_name;
    $("paletteKeySetup").hidden = configured;
    $("paletteAsk").disabled = waiting || !configured;
    if (!waiting)
      $("paletteAdvisorStatus").textContent = configured
        ? "确认后才会调用 " +
          status.provider_name +
          " · " +
          status.model +
          "（按量计费）。"
        : "请先配置 " + status.provider_name + "，也可继续使用本地配色方案。";
  }
  $("paletteKeySetup").onclick = llmSettingsUI.open;
  window.addEventListener("llm-config-changed", (event) =>
    updateConfig(event.detail),
  );
  $("paletteAsk").onclick = async () => {
    if (waiting || !snapshot || !snapshot.review.configured) return;
    waiting = true;
    const id = ++generation;
    const selected = snapshot;
    $("paletteAsk").disabled = true;
    $("paletteAdopt").disabled = true;
    $("paletteAdviceResult").hidden = true;
    $("paletteAdvisorStatus").textContent = "正在请求科学参考与配色建议…";
    try {
      const response = await fetch("/palette-advice", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Starlight": "1" },
        body: JSON.stringify({ confirm: selected.review.confirmation }),
      });
      if (!response.ok) throw Error(await response.text());
      const { advice } = await response.json();
      if (generation !== id) return;
      const proof = selected.candidates.find((p) => p.id === advice.profile);
      if (!proof || !Object.hasOwn(paletteUI.colors, advice.target))
        throw Error("建议不符合当前方案。");
      const params = { ...proof.parameters, palette_target: advice.target };
      $("paletteAdviceChoice").textContent =
        advice.profile === "original"
          ? "AI 建议 · 普通 RGB"
          : "AI 建议 · " +
            paletteUI.names[advice.profile] +
            paletteUI.colors[advice.target] +
            " · 强度 " +
            params.palette_strength +
            " · 半径 " +
            params.palette_radius;
      $("paletteAdviceSummary").textContent = advice.summary;
      $("paletteAdviceCheck").textContent = advice.check;
      $("paletteAdviceRefs").replaceChildren();
      for (const key of advice.references) {
        const source = selected.review.report.references[key];
        const link = document.createElement("a");
        link.href = source.url;
        link.rel = "noopener noreferrer";
        link.target = "_blank";
        link.textContent = {
          rosette_sho: "NASA · 玫瑰星云配色参考",
          orion_sho: "NASA · 猎户座星云配色参考",
          hubble_filters: "NASA · 哈勃滤镜说明",
        }[key];
        $("paletteAdviceRefs").append(link);
      }
      $("paletteAdvisorStatus").textContent =
        "以下为待验证的模拟配色建议，不代表测得的元素分布。";
      $("paletteAdviceResult").hidden = false;
      $("paletteAdopt").disabled = false;
      $("paletteAdopt").onclick = () => {
        if (generation !== id || loading || !info) return;
        paletteUI.setParameters(params);
        $("paletteProofDialog").close();
        $("paletteManual").open = true;
        adjust(); // No render request until explicit Apply.
      };
    } catch (error) {
      if (generation === id)
        $("paletteAdvisorStatus").textContent = error.message;
    } finally {
      if (generation === id) {
        waiting = false;
        $("paletteAsk").disabled = !snapshot.review.configured;
      }
    }
  };
  return { clear, present };
})();
