"use strict";
importScripts("engine.js", "diagnostics.js");
let frame;
onmessage = async ({ data }) => {
  const { file, sample, opts, revision } = data;
  try {
    const first = !!(file || sample);
    let skyMs;
    if (first) {
      if (file && file.size > maxBytes)
        throw Error("文件超过 96 MiB，请改用命令行");
      const source = file
        ? readFits(await file.arrayBuffer())
        : previewSample(await (await fetch("preview.bin")).arrayBuffer());
      const { pixels, ...info } = source;
      const start = performance.now();
      frame = prepare(source);
      skyMs = performance.now() - start;
      info.preset =
        sample ||
        (/^M\s*42$/i.test(frame.object) && frame.w === 2160 && frame.h === 3840)
          ? "m42"
          : "default";
      postMessage({
        revision,
        info,
        stars: findPeaks(frame),
        input: sample ? null : measureRGB(pixels, 3, 16),
      });
    }
    const m42 =
      data.m42 ??
      (frame.sample ||
        (/^M\s*42$/i.test(frame.object) &&
          frame.w === 2160 &&
          frame.h === 3840));
    const stages = { source: 0, corrected: 1, denoised: 2, final: 3 };
    for (const name of first
      ? ["final", "source", "corrected", "sky", "denoised"]
      : ["final", "denoised"]) {
      const start = performance.now();
      const sky = name === "sky" ? skyView(frame) : null;
      const pixels = sky ? sky.rgba : render(frame, opts, stages[name], m42);
      const ms = performance.now() - start + (name === "corrected" ? skyMs : 0);
      postMessage(
        {
          revision,
          name,
          pixels,
          ms,
          range: sky?.range,
          stats: measureRGB(pixels),
        },
        [pixels.buffer],
      );
    }
    postMessage({ revision, done: true });
  } catch (e) {
    postMessage({ revision, error: e.message });
  }
};
