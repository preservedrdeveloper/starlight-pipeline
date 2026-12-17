import test from "node:test";
import assert from "node:assert/strict";
import guide from "../src/starlight/web/static/histogram-guide.js";
const { HISTOGRAM_STAGES, summarizeHistogram, describeBin, toneTips } = guide;

test("global histogram counts channel values, not spatial pixels", () => {
  const bins = Array.from({ length: 3 }, () => Array(256).fill(0));
  bins[0][0] = 5;
  bins[0][31] = 5;
  bins[1][32] = 10;
  bins[2][255] = 10;
  const stats = { bits: 16, bins, low: [1, 0, 0], high: [0, 0, 2] };
  const s = summarizeHistogram(stats);
  assert.equal(s.count, 30);
  assert.equal(s.dark, 1 / 3);
  assert.equal(s.black, 1 / 30);
  assert.equal(s.white, 2 / 30);
  assert.deepEqual(describeBin(stats, 255), {
    low: 65280,
    high: 65535,
    counts: [0, 0, 10],
  });
  assert.deepEqual(describeBin({ ...stats, bits: 8 }, 0), {
    low: 0,
    high: 0,
    counts: [5, 0, 0],
  });
  assert.equal(summarizeHistogram(null), null);
});

test("stage interpretation differentiates input/model/preview from final", () => {
  assert.equal(Object.keys(HISTOGRAM_STAGES).length, 6);
  assert.match(HISTOGRAM_STAGES.sky, /不代表原图欠曝或过曝/);
  assert.match(HISTOGRAM_STAGES.denoised, /不是最终亮度/);
  assert.match(HISTOGRAM_STAGES.input, /不等于传感器/);
});

test("dark sky alone never causes an exposure recommendation", () => {
  const dark = { dark: 0.99, white: 0, black: 0 };
  assert.equal(toneTips(dark, null)[0].parameter, null);
  assert.equal(
    toneTips(dark, { sky: { luma: 14, noise: 1 }, diffuse: null })[0].parameter,
    null,
  );
  assert.equal(
    toneTips(dark, { sky: { luma: 14, noise: 1 }, diffuse: { luma: 90 } })[0]
      .parameter,
    null,
  );
  const dim = toneTips(dark, {
    sky: { luma: 14, noise: 1 },
    diffuse: { luma: 30 },
  });
  assert.match(dim[0].text, /减小拉伸尺度/);
  assert.equal(dim[0].parameter, "stretch");
  const real = toneTips(dark, {
    sky: { luma: 13.8, noise: 0.41 },
    diffuse: { luma: 48.7 },
  });
  assert.match(real[0].text, /如果想突出星云/);
  const clipped = toneTips(
    { ...dark, white: 0.01 },
    { sky: { luma: 14, noise: 1 }, diffuse: { luma: 30 } },
  );
  assert.match(clipped[0].text, /白端/);
  assert.ok(!clipped.some((t) => t.text.includes("与天空反差小")));
  assert.equal(
    toneTips(dark, { sky: { luma: 14, noise: 5 }, diffuse: null })[0].parameter,
    "noise_scale",
  );
});
