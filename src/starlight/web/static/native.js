"use strict";
// Only the loopback page calls this module. Retain the PNG itself for download.
async function localRenderRequest(path, file, args) {
  if (file.size > 192 * 1024 * 1024)
    throw Error("文件超过 192 MiB，请改用命令行");
  const response = await fetch(path + "?" + new URLSearchParams(args), {
    method: "POST",
    body: file,
    headers: { "X-Starlight": "1", "Content-Type": "application/octet-stream" },
  });
  if (!response.ok)
    throw Error(
      [400, 409].includes(response.status)
        ? await response.text()
        : "本机渲染失败，请检查终端输出",
    );
  return response.json();
}
async function inspectLocal(file, args) {
  const { info, views, stars, input, sky } = await localRenderRequest(
    "/inspect",
    file,
    args,
  );
  let output;
  for (const [name, view] of Object.entries(views)) {
    const str = atob(view.png);
    const bytes = new Uint8Array(str.length);
    for (let i = 0; i < str.length; i++) bytes[i] = str.charCodeAt(i);
    const blob = new Blob([bytes], { type: "image/png" });
    if (name === "final") output = blob;
    view.bitmap = await createImageBitmap(blob);
    delete view.png;
  }
  return { info, views, stars, input, sky, output };
}
