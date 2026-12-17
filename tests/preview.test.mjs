import assert from "node:assert/strict";
import test from "node:test";
import engine from "../src/starlight/web/static/engine.js";
const { readFits, prepare, render, defaults, smooth, previewSample } = engine;

function stack(extra = {}, w = 128, h = 128) {
  const header = {
    SIMPLE: "T",
    BITPIX: 16,
    NAXIS: 3,
    NAXIS1: w,
    NAXIS2: h,
    NAXIS3: 3,
    BZERO: 32768,
    OBJECT: "'M 42'",
    STACKCNT: 54,
    EXPTIME: 10,
    TOTALEXP: 540,
    SITELAT: 99,
    ...extra,
  };
  const a = new ArrayBuffer(2880 + 6 * w * h);
  const cards =
    Object.entries(header)
      .map(([k, v]) => (k.padEnd(8) + "= " + v).padEnd(80))
      .join("") + "END".padEnd(80);
  new Uint8Array(a).set(new TextEncoder().encode(cards));
  const data = new DataView(a);
  for (let i = 0; i < w * h * 3; i++)
    data.setInt16(
      2880 + i * 2,
      -32768 + 1000 + (i % w) + 20 * Math.floor(i / (w * h)),
    );
  return a;
}
test("Reads big-endian planar FITS, honors scale and keeps metadata private", () => {
  const f = readFits(stack({ BSCALE: "2.0D+0", BZERO: 65536 }));
  assert.deepEqual([...f.pixels.slice(0, 3)], [2000, 2040, 2080]);
  assert.equal(f.object, "M 42");
  assert.equal(f.frames * f.exposure, f.seconds);
  assert.equal(f.SITELAT, undefined);
});
test("Rejects mono, float, truncated, oversized and invalid files", () => {
  for (const opts of [
    { NAXIS3: 1 },
    { BITPIX: -32 },
    { NAXIS1: 1000000 },
    { BSCALE: "NaN" },
    { SIMPLE: "F" },
  ])
    assert.throws(() => readFits(stack(opts)));
  assert.throws(() => readFits(stack().slice(0, -1)));
  assert.throws(() => readFits(new ArrayBuffer(16)));
  assert.throws(() => previewSample(new ArrayBuffer(100)));
});
test("Area bins large frames and keeps RGB order", () => {
  const f = readFits(stack({}, 1924, 128));
  assert.equal(f.width, 962);
  assert.deepEqual([...f.pixels.slice(0, 3)], [1000.5, 1020.5, 1040.5]);
});
test("Running sum preserves a constant plane including edges", () => {
  const values = new Float32Array(27).fill(3);
  assert.deepEqual(smooth(values, 3, 3, 4), values);
});
test("Gradient suppression, peak retention and predictable parameter changes", () => {
  const f = readFits(stack());
  const center = 64 * 128 + 64;
  f.pixels[3 * center] += 1400;
  const input = f.pixels.slice();
  const p = prepare(f);
  assert.ok(Math.abs(p.corrected[0]) < 2);
  const result = render(p);
  assert.ok(result[4 * center] > result[0] + 90);
  assert.deepEqual(result, render(p));
  assert.notDeepEqual(result, render(p, { ...defaults, stars: 0 }));
  assert.notDeepEqual(render(p, defaults, 0), render(p, defaults, 1));
  assert.deepEqual(f.pixels, input);
});
