"use strict";

// Shared settings for both advisors. Never retain the credential in browser storage.
const llmSettingsUI = (() => {
  const dialog = $("llmSettings");
  const input = $("llmKey");
  let pending = false;
  function present(status) {
    $("llmProvider").textContent =
      status.provider_name + " · " + status.model + " · 堆叠与配色建议共用";
    input.placeholder = "粘贴 " + status.provider_name + " API Key";
    $("llmStorage").textContent =
      "密钥保存在本机 " +
      status.key_file +
      "（已加入 Git 忽略及打包排除列表），重启仍有效，不写入浏览器存储。清除后仍可使用环境变量 " +
      status.key_env +
      "。仅确认发送报告时调用 AI（按量计费）。";
    $("llmKeyLink").href = status.key_url;
    $("llmKeyLink").hidden = false;
    $("llmStatus").textContent =
      status.source === "file"
        ? "已配置 · 本机配置文件（尚未验证密钥有效性）"
        : status.source === "environment"
          ? "已配置 · 环境变量（尚未验证密钥有效性）"
          : "未配置 · 本地功能仍可使用";
    $("llmClear").disabled = status.source !== "file";
    window.dispatchEvent(
      new CustomEvent("llm-config-changed", { detail: status }),
    );
  }
  async function update(body) {
    if (pending) return;
    pending = true;
    $("llmSave").disabled = $("llmClear").disabled = true;
    $("llmMessage").textContent = "";
    try {
      const response = await fetch(
        "/llm-config",
        body
          ? {
              method: "POST",
              headers: {
                "Content-Type": "application/json",
                "X-Starlight": "1",
              },
              body: JSON.stringify(body),
            }
          : { cache: "no-store" },
      );
      if (!response.ok) throw Error();
      present(await response.json());
      if (body)
        $("llmMessage").textContent =
          body.action === "set"
            ? "已保存到本机，重启后仍有效。不会自动发送报告。"
            : "已删除本机密钥。";
    } catch {
      $("llmMessage").textContent = "配置请求失败，请重新打开设置确认状态。";
    } finally {
      pending = false;
      $("llmSave").disabled = false;
    }
  }
  function open() {
    if (dialog.open) return;
    input.value = "";
    $("llmStatus").textContent = "正在读取配置…";
    $("llmMessage").textContent = "";
    dialog.showModal();
    update();
  }
  $("llmConfig").hidden = document.documentElement.dataset.native !== "true";
  $("llmConfig").onclick = open;
  $("llmClose").onclick = () => dialog.close();
  dialog.addEventListener("close", () => {
    input.value = "";
  });
  $("llmForm").onsubmit = (event) => {
    event.preventDefault();
    if (pending) return;
    const key = input.value;
    input.value = "";
    update({ action: "set", key });
  };
  $("llmClear").onclick = () => {
    input.value = "";
    update({ action: "clear" });
  };
  return { open };
})();
