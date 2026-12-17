"use strict";
importScripts("engine.js");
let frame;
onmessage = async ({ data }) => {
  try {
    const { file, sample, opts, revision } = data;
    if (file && file.size > maxBytes)
      throw Error("文件超过 96 MiB，请改用命令行");
    if (file || sample) {
      const source = file
        ? readFits(await file.arrayBuffer())
        : previewSample(await (await fetch("preview.bin")).arrayBuffer());
      const { pixels, ...info } = source;
      frame = prepare(source);
      postMessage({ info, revision });
    }
    const m42 =
      data.m42 ??
      (frame.sample ||
        (/^M\s*42$/i.test(frame.object) &&
          frame.w === 2160 &&
          frame.h === 3840));
    for (const stage of file || sample ? [3, 0, 1, 2] : [3, 2]) {
      const pixels = render(frame, opts, stage, m42);
      postMessage({ stage, pixels, revision }, [pixels.buffer]);
    }
  } catch (error) {
    postMessage({ error: error.message, revision: data.revision });
  }
};
