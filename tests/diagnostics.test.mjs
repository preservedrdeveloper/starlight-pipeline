import test from "node:test";
import assert from "node:assert/strict";
import diagnostics from "../src/starlight/web/static/diagnostics.js";
const { skyView, findPeaks, measureRGB } = diagnostics;
test("histograms distinguish clipped samples from nearby values", () => {
  const h = measureRGB([0, 1, 65535, 255, 256, 65534], 3, 16);
  assert.deepEqual(h.low, [1, 0, 0]);
  assert.deepEqual(h.high, [0, 0, 1]);
  assert.equal(h.bins[0][0], 2);
  assert.equal(h.bins[2][255], 2);
  const rgba = measureRGB([10, 11, 12, 255]);
  assert.deepEqual(rgba.high, [0, 0, 0]);
});
test("sky display recovers the background, ignoring source peaks", () => {
  const background = Float32Array.from({ length: 900 }, (_, i) =>
    Math.floor(i / 3),
  );
  const corrected = new Float32Array(900);
  corrected[22] = 600;
  const pixels = background.map((x, i) => x + corrected[i]);
  const sky = skyView({ pixels, corrected });
  assert.equal(sky.rgba[29], sky.rgba[28]);
  assert.ok(sky.rgba[0] < sky.rgba[1000]);
  assert.deepEqual(sky.range, [3, 297]);
});
test("static peak detector ignores isolated pixels and flat input", () => {
  const corrected = new Float32Array(20 * 20 * 3);
  const frame = { width: 20, height: 20, corrected, soft: corrected.slice() };
  assert.equal(findPeaks(frame).count, 0);
  for (const [x, y, v] of [
    [10, 8, 300],
    [10, 9, 90],
    [11, 8, 60],
    [6, 4, 900],
  ])
    corrected[3 * (y * 20 + x)] = v;
  assert.deepEqual(findPeaks(frame).points, [[10, 8]]);
});
