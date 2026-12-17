"use strict";
// Browser-only quick measurements on the binned frame. Native uses Photutils.
function measureRGB(values, stride = 4, bits = 8) {
  const bins = Array.from({ length: 3 }, () => Array(256).fill(0));
  const low = [0, 0, 0],
    high = [0, 0, 0],
    max = 2 ** bits - 1;
  for (let i = 0; i < values.length; i += stride)
    for (let c = 0; c < 3; c++) {
      const v = values[i + c];
      bins[c][Math.min(255, Math.max(0, Math.floor((v * 256) / (max + 1))))]++;
      if (v <= 0) low[c]++;
      if (v >= max) high[c]++;
    }
  return { bits, bins, low, high };
}

function skyView({ pixels, corrected }) {
  const samples = [];
  const step = 3 * Math.max(1, Math.floor(pixels.length / 80000));
  for (let i = 0; i < pixels.length; i += step)
    for (let c = 0; c < 3; c++) samples.push(pixels[i + c] - corrected[i + c]);
  samples.sort((a, b) => a - b);
  const lo = samples[Math.floor(samples.length * 0.01)],
    hi = samples[Math.floor(samples.length * 0.99)];
  const rgba = new Uint8ClampedArray((pixels.length / 3) * 4);
  for (let i = 0, j = 0; i < pixels.length; i += 3, j += 4) {
    for (let c = 0; c < 3; c++)
      rgba[j + c] =
        ((pixels[i + c] - corrected[i + c] - lo) * 255) / Math.max(1, hi - lo);
    rgba[j + 3] = 255;
  }
  return { rgba, range: [lo, hi].map((v) => Math.round(v * 10) / 10) };
}

function findPeaks({ width: w, height: h, corrected, soft }) {
  const residual = new Float32Array(w * h);
  const samples = [];
  for (let j = 0, i = 0; j < residual.length; j++, i += 3) {
    residual[j] =
      0.38 * (corrected[i] - soft[i]) +
      0.38 * (corrected[i + 1] - soft[i + 1]) +
      0.24 * (corrected[i + 2] - soft[i + 2]);
    if (j % 31 === 0) samples.push(Math.abs(residual[j]));
  }
  samples.sort((a, b) => a - b);
  const sigma = samples[samples.length >> 1] * 1.4826;
  const threshold = Math.max(1e-5, 5 * sigma);
  const peaks = [];
  const offsets = [-w - 1, -w, -w + 1, -1, 1, w - 1, w, w + 1];
  for (let y = 2; y < h - 2; y++)
    for (let x = 2; x < w - 2; x++) {
      const i = y * w + x,
        v = residual[i];
      if (v <= threshold) continue;
      let neighbors = 0,
        local = true;
      for (const delta of offsets) {
        if (residual[i + delta] >= v) {
          local = false;
          break;
        }
        if (residual[i + delta] > threshold * 0.4) neighbors++;
      }
      if (!local || neighbors < 2) continue;
      // Suppress ripples on extended bright clouds that exceed the global threshold.
      const ring =
        (residual[i - 2] +
          residual[i + 2] +
          residual[i - 2 * w] +
          residual[i + 2 * w]) /
        4;
      if (v - ring > Math.max(3 * sigma, 0.2 * v)) peaks.push([x, y, v - ring]);
    }
  peaks.sort((a, b) => b[2] - a[2]);
  return {
    points: peaks.slice(0, 250).map(([x, y]) => [x, y]),
    count: peaks.length,
    sigma,
    method: "局部峰值",
  };
}
if (typeof module !== "undefined")
  module.exports = { measureRGB, skyView, findPeaks };
