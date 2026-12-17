import test from "node:test";
import assert from "node:assert/strict";
import Album from "../src/starlight/web/static/album.js";

const rows = [
  {
    id: "M31",
    name: "仙女座星系",
    x: 499.5,
    y: 299.5,
    ra: 10.5678,
    header: "PRIVATE",
    pixels: "PRIVATE",
  },
  { id: "IC0420", name: "", x: 120, y: 400 },
  { id: "HIP 32349", name: "天狼星", x: 685, y: 174, residual: 0.183 },
  { id: "M33", name: "三角座星系", x: 58, y: 205 },
];
const scene = Album.scene(rows, rows[0], 1000, 600);
const plan = Album.preset(scene, "album");
test("album prompts expose only the selected, normalized catalogue subset", () => {
  assert.deepEqual(
    scene.targets.map((t) => t.id),
    ["M31", "HIP 32349", "M33"],
  );
  const text = Album.prompt(scene);
  assert.doesNotMatch(text, /PRIVATE|10\.5678|0\.183|IC0420/);
  assert.match(text, /星表中心 · \(0.5, 0.5\)/);
  assert.match(text, /实测匹配/);
  assert.deepEqual(Album.parse(scene, text.split("\n").at(-1)), plan);
  assert.equal(plan.M31, "off");
  assert.equal(plan["HIP 32349"], "right");
  assert.equal(plan.M33, "left");
});
test("layouts work for a single unnamed object and fenced proposals", () => {
  const one = Album.scene([rows[1]], rows[1], 1000, 600);
  const p = Album.preset(one, "full");
  assert.equal(p.IC0420, "left");
  assert.equal(Album.preset(one, "minimal").IC0420, "off");
  p.caption = "拾起来自过去的光。";
  const fence = String.fromCharCode(96).repeat(3);
  assert.deepEqual(
    Album.parse(one, fence + "json\n" + JSON.stringify(p) + "\n" + fence),
    p,
  );
});
test("do not apply replies for a different selected subject, crop or position", () => {
  for (const other of [
    Album.scene(rows, rows[2], 1000, 600),
    Album.scene(rows, rows[0], 800, 600),
    Album.scene([rows[0], { ...rows[2], x: 650 }, rows[3]], rows[0], 1000, 600),
  ])
    assert.throws(() => Album.parse(other, JSON.stringify(plan)), /画幅/);
});
test("reject untrusted fields, coordinates, captions and non-JSON responses", () => {
  for (const update of [
    { x: 2 },
    { M42: "off" },
    { M31: "auto" },
    { font: "constructor" },
    { tone: ["silver"] },
    { caption: "星".repeat(25) },
    { caption: "<img src=x>" },
    { caption: "两行\n文字" },
    { caption: null },
    { title: undefined },
    { upload: true },
    { M33: { x: 2, y: 2 } },
    { ["__proto__"]: { data: 3 } },
  ]) {
    assert.throws(() =>
      Album.parse(scene, JSON.stringify({ ...plan, ...update })),
    );
  }
  for (const raw of [
    "",
    "null",
    "[]",
    "文字" + JSON.stringify(plan),
    " ".repeat(2049) + JSON.stringify(plan),
  ])
    assert.throws(() => Album.parse(scene, raw));
});
