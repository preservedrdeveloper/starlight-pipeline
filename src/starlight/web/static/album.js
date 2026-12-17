"use strict";

// Only this projection of the local catalogue can enter a layout prompt.
// No file metadata, user text, pixel data or canvas references.
const Album = (() => {
  const options = {
    title: { bottom: "左下", top: "左上" },
    tone: { ivory: "暖白", silver: "冷灰" },
    font: { serif: "宋体", sans: "黑体" },
  };
  const positions = { off: "隐藏", left: "左侧", right: "右侧", low: "右下" };

  function scene(objects, selected, width, height) {
    if (!objects.includes(selected)) throw Error("请先选择主角");
    const targets = [
      selected,
      ...objects.filter((o) => o !== selected && o.name),
      ...objects.filter((o) => o !== selected && !o.name),
    ]
      .slice(0, 3)
      .map(({ id, name, x, y, residual }) => ({
        id,
        name,
        x: +((x + 0.5) / width).toFixed(4),
        y: +((y + 0.5) / height).toFixed(4),
        source: residual === undefined ? "星表中心" : "实测匹配",
      }));
    // A mix-up guard for copied replies, not an authentication token.
    let hash = 0;
    for (const ch of JSON.stringify([width, height, targets]))
      hash = (Math.imul(31, hash) + ch.charCodeAt(0)) >>> 0;
    return {
      frame: "s" + hash.toString(36),
      aspect: +(width / height).toFixed(3),
      targets,
    };
  }

  function preset(scene, style) {
    const plan = {
      frame: scene.frame,
      title: "bottom",
      tone: "ivory",
      font: "serif",
      caption: "",
    };
    scene.targets.forEach(({ id, x }, i) => {
      const hide = style === "minimal" || (style === "album" && i === 0);
      plan[id] = hide ? "off" : x < 0.5 ? "left" : "right";
    });
    return plan;
  }

  function prompt(scene) {
    const targets = scene.targets.map(({ id, name, source, x, y }, i) =>
      [i === 0 ? "主角" : "配角", id, name, source, "(" + x + ", " + y + ")"]
        .filter(Boolean)
        .join(" · "),
    );
    return [
      "请为我的中文星空相册设计一版排版，只回复一个 JSON 对象。不要生成图像、坐标、代码、解释或新的天文事实。",
      "画幅宽高比 " +
        scene.aspect +
        "，左上为 (0,0)，右下为 (1,1)。以下位置和名称锁定。星表中心不代表实际检出。",
      ...targets,
      "只给少量目标加引线，尽量避开中央和其他目标。主角始终出现在标题中，可以隐藏它的引线。具体避让由本地程序完成。",
      "保留模板的全部键和 frame 值。title 选 top 左上或 bottom 左下，tone 选 ivory 暖白或 silver 冷灰，font 选 serif 宋体或 sans 黑体。",
      "caption 留空或写一句不超过 24 个字的中文短句，只用汉字和常用中文标点。每个天体编号选 off 隐藏、left 左侧、right 右侧或 low 右下。",
      JSON.stringify(preset(scene, "album")),
    ].join("\n");
  }

  function validateCaption(value) {
    if (
      typeof value !== "string" ||
      !/^[\p{Script=Han} ，。！？、：；「」『』“”《》…—·]{0,24}$/u.test(value)
    )
      throw Error("题记限 24 个汉字、空格或中文标点");
  }

  function parse(scene, raw) {
    if (raw.length > 2048) throw Error("方案过长，请只粘贴 JSON");
    const body = raw.trim().replace(/^```(?:json)?\s*([\s\S]*?)\s*```$/i, "$1");
    let plan;
    try {
      plan = JSON.parse(body);
    } catch {
      throw Error("请只粘贴完整的 JSON 对象");
    }
    if (!plan || plan.frame !== scene.frame)
      throw Error("方案与当前画幅或主角不符，请重新复制提示词");
    const keys = Object.keys(preset(scene, "album"));
    if (
      Object.keys(plan).length !== keys.length ||
      !keys.every((k) => Object.hasOwn(plan, k))
    )
      throw Error("字段或天体编号有误，请保留模板的全部键");
    validateCaption(plan.caption);
    for (const key of keys) {
      if (key === "frame" || key === "caption") continue;
      const choices = options[key] ?? positions;
      if (typeof plan[key] !== "string" || !Object.hasOwn(choices, plan[key]))
        throw Error(key + " 只能选 " + Object.keys(choices).join("、"));
    }
    return plan;
  }
  return { scene, preset, prompt, parse, options, positions };
})();
if (typeof module !== "undefined") module.exports = Album;
