"use strict";

// A dialog owns a snapshot of completed blobs. No file paths, raw uploads or credentials.
async function driveRequest(path, body) {
  const response = await fetch("/drive/" + path, {
    method: "POST",
    headers: { "X-Starlight": "1" },
    body,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Error(data.error || "归档请求失败，请检查本机服务。");
  return data;
}

function openDrive(assets, object) {
  const dialog = $("driveDialog"),
    folder = $("driveFolder"),
    confirm = $("driveConfirm"),
    account = $("driveAccount"),
    status = $("driveStatus"),
    link = $("driveLink");
  const labels = {
    "processed.png": "16 位成片",
    "settings.toml": "调色参数",
    "master.fits": "拾星合成图",
    "stack.toml": "堆叠配方",
    "recipe.toml": "堆叠与调色配方",
    "report.json": "质量报告",
  };
  const date = new Date();
  const stamp = new Date(date.getTime() - date.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 10);
  folder.value =
    stamp +
    " " +
    (String(object || "")
      .replace(/[^\w\u4e00-\u9fff -]/g, "")
      .trim()
      .slice(0, 54) || "Starleaf");
  $("driveAssets").replaceChildren();
  const rows = Object.entries(assets).map(([name, blob]) => {
    const label = document.createElement("label"),
      check = document.createElement("input"),
      text = document.createElement("span"),
      detail = document.createElement("small");
    check.type = "checkbox";
    check.checked =
      name === "processed.png" ||
      (!assets["processed.png"] && name !== "master.fits");
    text.textContent = labels[name] + " · " + name;
    detail.textContent =
      blob.size >= 1048576
        ? (blob.size / 1048576).toFixed(1) + " MiB"
        : Math.ceil(blob.size / 1024) + " KiB";
    label.append(check, text, detail);
    $("driveAssets").append(label);
    return { check, blob, name, detail, size: detail.textContent };
  });
  let email = "",
    busy = false,
    closed = false;
  account.textContent = "正在核对 Google 账号…";
  $("driveSetup").hidden = link.hidden = true;
  status.textContent = "";
  function sync() {
    const valid = /^[\w\u4e00-\u9fff -]{1,80}$/.test(folder.value.trim());
    const selected = rows.filter((r) => r.check.checked);
    confirm.disabled = busy || !email || !selected.length || !valid;
    $("driveClose").disabled = busy;
    folder.disabled = busy;
    for (const row of rows) row.check.disabled = busy;
    if (!busy)
      confirm.textContent = "确认上传 · " + selected.length + " 个文件";
    folder.setCustomValidity(
      valid ? "" : "请使用中文、字母、数字、空格、短横线或下划线",
    );
  }
  function edit() {
    sync();
    status.textContent = folder.validationMessage;
    link.hidden = true;
    for (const row of rows) row.detail.textContent = row.size;
  }
  for (const row of rows) {
    row.check.onchange = edit;
  }
  folder.oninput = edit;
  dialog.oncancel = (event) => {
    if (busy) event.preventDefault();
  };
  $("driveClose").onclick = () => dialog.close();
  dialog.onclose = () => {
    closed = true;
    $("driveAssets").replaceChildren();
    confirm.onclick = folder.oninput = dialog.oncancel = dialog.onclose = null;
    account.textContent = "";
    link.removeAttribute("href");
  };
  confirm.onclick = async () => {
    if (confirm.disabled || busy) return;
    busy = true;
    sync();
    const selected = rows.filter((r) => r.check.checked);
    let done = 0,
      skipped = 0;
    const target = folder.value.trim();
    try {
      for (const { name, blob, detail } of selected) {
        confirm.textContent =
          "归档中 · " + (done + 1) + " / " + selected.length;
        status.textContent = "正在核对并上传 " + name;
        const body = new FormData();
        body.append("folder", target);
        body.append("account", email);
        body.append("confirm", "upload");
        body.append("asset", blob, name);
        const result = await driveRequest("upload", body);
        detail.textContent = result.skipped ? "已存在" : "已校验";
        if (result.skipped) skipped++;
        done++;
        link.href =
          "https://drive.google.com/drive/folders/" +
          encodeURIComponent(result.folderId);
        link.hidden = false;
      }
      status.textContent =
        "归档完成 · 新增 " +
        (done - skipped) +
        " 个，跳过 " +
        skipped +
        " 个相同文件。";
    } catch (e) {
      status.textContent =
        "已完成 " + done + " / " + selected.length + "。" + e.message;
    } finally {
      busy = false;
      sync();
    }
  };
  sync();
  dialog.showModal();
  driveRequest("account")
    .then((data) => {
      if (closed) return;
      email = data.email;
      account.textContent = email;
      sync();
    })
    .catch((e) => {
      if (closed) return;
      account.textContent = e.message;
      $("driveSetup").hidden = false;
    });
}
