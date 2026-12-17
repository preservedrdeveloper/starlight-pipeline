// Preview only. The Python pipeline is the reference for full-resolution exports.
"use strict";
const defaults = {
  noise_scale: 1,
  stretch: 7.2,
  contrast: 1,
  saturation: 1,
  stars: 1,
};
const maxBytes = 96 * 1024 * 1024;

function readFits(buffer) {
  if (buffer.byteLength > maxBytes)
    throw Error("文件过大，网页支持 96 MiB 以内的 FITS");
  const reader = new DataView(buffer);
  const decoder = new TextDecoder("ascii");
  const meta = Object.create(null);
  let offset;
  for (let i = 0; i + 80 <= Math.min(buffer.byteLength, 1024 * 1024); i += 80) {
    const card = decoder.decode(new Uint8Array(buffer, i, 80));
    const k = card.slice(0, 8).trim();
    if (!i && !card.startsWith("SIMPLE  ="))
      throw Error("请选择未压缩的 FITS 堆栈文件");
    if (k === "END") {
      offset = Math.ceil((i + 80) / 2880) * 2880;
      break;
    }
    if (card[8] !== "=") continue;
    const value = card.slice(10).trim();
    meta[k] = value.startsWith("'")
      ? value.slice(1).split("'")[0].trim()
      : value.split("/")[0].trim();
  }
  if (!offset || meta.SIMPLE !== "T") throw Error("FITS 文件头不完整");
  const w = Number(meta.NAXIS1),
    h = Number(meta.NAXIS2);
  if (
    +meta.BITPIX !== 16 ||
    +meta.NAXIS !== 3 ||
    +meta.NAXIS3 !== 3 ||
    meta.BLANK !== undefined
  )
    throw Error("需要 RGB 三通道的 16 位堆栈 FITS，不支持单帧或空值掩码");
  if (
    ![w, h].every(Number.isSafeInteger) ||
    Math.min(w, h) < 128 ||
    w * h > 12000000
  )
    throw Error("请使用宽高至少 128 像素、总计不超过 1200 万像素的图像");
  if (offset + w * h * 6 > buffer.byteLength)
    throw Error("文件缺少图像数据，请重新导出");
  const scale = Number((meta.BSCALE ?? "1").replace("D", "E"));
  const zero = Number((meta.BZERO ?? "0").replace("D", "E"));
  if (
    !Number.isFinite(scale + zero) ||
    !scale ||
    Math.abs(scale) > 1e10 ||
    Math.abs(zero) > 1e15
  )
    throw Error("无法读取 FITS 的像素缩放参数");
  const factor = Math.ceil(Math.max(w, h) / 1920);
  const width = Math.floor(w / factor),
    height = Math.floor(h / factor);
  const pixels = new Float32Array(width * height * 3);
  for (let c = 0; c < 3; c++)
    for (let y = 0; y < height; y++)
      for (let x = 0; x < width; x++) {
        let sum = 0;
        for (let j = 0; j < factor; j++)
          for (let k = 0; k < factor; k++)
            sum += reader.getInt16(
              offset + 2 * ((c * h + y * factor + j) * w + x * factor + k),
            );
        pixels[3 * (y * width + x) + c] =
          (sum * scale) / (factor * factor) + zero;
      }
  return {
    width,
    height,
    pixels,
    w,
    h,
    object: meta.OBJECT || "未命名目标",
    frames: +meta.STACKCNT || 0,
    seconds: +meta.TOTALEXP || 0,
    exposure: +meta.EXPTIME || 0,
  };
}

// Optional private example: three 8-bit, asinh-encoded channels without FITS headers.
function previewSample(buffer) {
  const width = 1080,
    height = 1920;
  if (buffer.byteLength !== width * height * 3)
    throw Error("示例未载入，请选择本机 FITS");
  const pixels = Float32Array.from(
    new Uint8Array(buffer),
    (v) => 1400 + 20 * Math.sinh((v - 60) / 22),
  );
  return {
    width,
    height,
    w: width,
    h: height,
    pixels,
    object: "M42 · 猎户座大星云",
    sample: true,
  };
}

// Reweighted quadratic fit to grid medians. Inputs are centered for conditioning.
function fitSurface(samples, channel) {
  const coeff = new Float64Array(6);
  for (let iteration = 0; iteration < 5; iteration++) {
    const rows = Array.from({ length: 6 }, () => new Float64Array(7));
    for (const { basis, medians } of samples) {
      const value = medians[channel];
      const delta = value - basis.reduce((sum, x, i) => sum + x * coeff[i], 0);
      const weight =
        iteration === 0 ? 1 : 1 / (1 + (delta / (delta > 0 ? 2 : 4)) ** 2);
      for (let j = 0; j < 6; j++) {
        const f = weight * basis[j];
        for (let k = 0; k < 6; k++) rows[j][k] += f * basis[k];
        rows[j][6] += f * value;
      }
    }
    for (let j = 0; j < 6; j++) {
      const d = rows[j][j];
      if (Math.abs(d) < 1e-14) return coeff;
      for (let k = j; k < 7; k++) rows[j][k] /= d;
      for (let n = 0; n < 6; n++)
        if (n !== j) {
          const f = rows[n][j];
          for (let k = j; k < 7; k++) rows[n][k] -= f * rows[j][k];
        }
    }
    rows.forEach((row, j) => (coeff[j] = row[6]));
  }
  return coeff;
}
function skyModel({ pixels, width: w, height: h }) {
  const samples = [];
  const dx = Math.max(1, Math.floor(w / 30)),
    dy = Math.max(1, Math.floor(h / 30));
  for (let y = dy >> 1; y < h; y += dy)
    for (let x = dx >> 1; x < w; x += dx) {
      const u = (2 * x) / w - 1,
        v = (2 * y) / h - 1;
      if ((u / 0.65) ** 2 + (v / 0.56) ** 2 < 1) continue;
      const rgb = [[], [], []];
      const rx = Math.min(x, w - 1 - x, dx >> 1),
        ry = Math.min(y, h - 1 - y, dy >> 1);
      for (let a = y - ry; a <= y + ry; a += Math.max(1, Math.floor(ry / 5)))
        for (let b = x - rx; b <= x + rx; b += Math.max(1, Math.floor(rx / 5)))
          for (let c = 0; c < 3; c++) rgb[c].push(pixels[3 * (a * w + b) + c]);
      samples.push({
        basis: [1, u, v, u * u, u * v, v * v],
        medians: rgb.map(
          (plane) => plane.sort((a, b) => a - b)[plane.length >> 1],
        ),
      });
    }
  const result = new Float32Array(pixels.length);
  for (let c = 0; c < 3; c++) {
    const [a, b, d, e, f, g] = fitSurface(samples, c);
    for (let y = 0; y < h; y++) {
      const v = (2 * y) / h - 1;
      for (let x = 0; x < w; x++) {
        const u = (2 * x) / w - 1;
        const i = 3 * (y * w + x) + c;
        result[i] = pixels[i] - (a + u * (b + u * e + v * f) + v * (d + v * g));
      }
    }
  }
  return { corrected: result, black: samples[0].medians };
}

function smooth(pixels, w, h, radius) {
  // Separable running sums. Extend borders by replicating the last available pixel.
  function pass(src, count, length, step, stride) {
    const out = new Float32Array(src.length);
    for (let line = 0; line < count; line++)
      for (let c = 0; c < 3; c++) {
        const base = line * stride + c;
        let sum = src[base] * (radius + 1);
        for (let k = 1; k <= radius; k++)
          sum += src[base + Math.min(length - 1, k) * step];
        for (let j = 0; j < length; j++) {
          out[base + j * step] = sum / (2 * radius + 1);
          sum +=
            src[base + Math.min(length - 1, j + radius + 1) * step] -
            src[base + Math.max(0, j - radius) * step];
        }
      }
    return out;
  }
  return pass(pass(pixels, h, w, 3, 3 * w), w, h, 3 * w, 3);
}

function prepare(frame) {
  const { corrected, black } = skyModel(frame);
  // Clip stellar cores only in the smoothing guide to avoid rectangular halos.
  const guide = corrected.map((v) => Math.min(55, v));
  const blur = (src, r) =>
    smooth(
      smooth(src, frame.width, frame.height, r),
      frame.width,
      frame.height,
      r,
    );
  const soft = blur(guide, 3);
  const base = blur(soft, 8);
  return { ...frame, corrected, black, soft, base };
}

function render(frame, opts = defaults, stage = 3, m42 = false) {
  const { corrected, black, soft, base, pixels } = frame;
  const out = new Uint8ClampedArray((pixels.length / 3) * 4);
  const gains = m42 ? [1, 1.145, 1.25] : [1, 1, 1],
    floor = [10, 13, 20];
  const values = [0, 0, 0];
  for (let i = 0, j = 0; i < pixels.length; i += 3, j += 4) {
    out[j + 3] = 255;
    const peak = Math.max(
      corrected[i] - soft[i],
      corrected[i + 1] - soft[i + 1],
      corrected[i + 2] - soft[i + 2],
    );
    const background = 0.25 * base[i] + 0.6 * base[i + 1] + 0.15 * base[i + 2];
    const strength = Math.max(0, Math.min(1, (background - 2) / 20));
    const keep = Math.max(
      0,
      Math.min(1, (peak - 18 * opts.noise_scale) / (55 * opts.noise_scale)),
    );
    for (let c = 0; c < 3; c++) {
      const k = i + c;
      // A strong red emission peak should not bypass smoothing in weak channels.
      const delta = corrected[k] - soft[k];
      const clean =
        soft[k] +
        delta *
          keep *
          Math.min(1, Math.max(0, delta / (44 * opts.noise_scale)));
      if (stage < 3) {
        // Common, fixed display curve for the three linear inspection stages.
        const v =
          stage === 0
            ? pixels[k] - black[c]
            : stage === 1
              ? corrected[k]
              : clean;
        out[j + c] = floor[c] + 24 * Math.asinh(v / 18);
      } else {
        const signal =
          clean +
          (opts.stars - 1) *
            Math.max(0, clean - soft[k]) *
            Math.max(0, 1 - base[k] / 45);

        const local =
          Math.asinh(signal / opts.stretch) -
          Math.asinh(base[k] / opts.stretch);
        const t = Math.asinh((signal * gains[c]) / opts.stretch);
        values[c] =
          t * (22 + Math.max(keep, strength) * 12) -
          13 * Math.max(0, t - 4) +
          strength * opts.contrast * 13 * Math.max(-1, Math.min(1, local));
      }
    }
    if (stage === 3) {
      const light = 0.25 * values[0] + 0.6 * values[1] + 0.15 * values[2];
      const sat =
        opts.saturation *
        Math.max(
          0.13,
          Math.min(1.75, light / 35, 0.25 + keep + 1.55 * strength),
        );
      for (let c = 0; c < 3; c++) {
        const t = light + (values[c] - light) * sat;
        out[j + c] =
          floor[c] +
          Math.max(-6, t > 185 ? 185 + 50 * Math.tanh((t - 185) / 55) : t);
      }
    }
  }
  return out;
}

if (typeof module !== "undefined")
  module.exports = {
    readFits,
    prepare,
    render,
    defaults,
    smooth,
    previewSample,
  };
