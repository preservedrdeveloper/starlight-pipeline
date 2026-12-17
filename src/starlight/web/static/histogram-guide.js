"use strict";
// Educational display heuristics. Never treat histogram counts as photometry,
// or infer spatial sky/nebula regions from a global color distribution alone.
const HISTOGRAM_STAGES = {
  source:
    "这是原始图的固定显示曲线。背景偏亮或有渐变时，切换到「背景校正」对照；暗部靠左很正常。",
  sky: "这是实际扣除的天空背景模型，单独拉伸显示。颜色和黑白端不代表原图欠曝或过曝。重点看是否有光害渐变。",
  corrected:
    "天空渐变扣除后的固定显示预览。对照原图检查背景是否更均匀，而不是追求曲线居中。",
  denoised:
    "这是降噪细节层的固定显示预览，不是最终亮度。放大检查背景颗粒和星云纹理是否得到保留。",
  input:
    "这是导入 FITS 的数值分布，按 0–65535 范围统计；不等于传感器原始饱和度。线性信号通常很靠左。",
  final:
    "这是当前已渲染成片的分布。暗夜大多靠左，先检查黑白端，再看估计的天空与弥散亮度。",
};

function summarizeHistogram(stats) {
  if (!stats) return null;
  const sum = (values) => values.reduce((a, b) => a + b, 0);
  const count = sum(stats.bins.map(sum));
  if (!count) return null;
  return {
    count,
    blackCount: sum(stats.low),
    whiteCount: sum(stats.high),
    black: sum(stats.low) / count,
    white: sum(stats.high) / count,
    dark: sum(stats.bins.map((b) => sum(b.slice(0, 32)))) / count,
  };
}

function describeBin(stats, index) {
  const k = Math.max(0, Math.min(255, Math.round(index)));
  const step = 2 ** stats.bits / 256;
  return {
    low: k * step,
    high: (k + 1) * step - 1,
    counts: stats.bins.map((channel) => channel[k]),
  };
}

function toneTips(summary, tone) {
  if (!summary) return [];
  const tips = [];
  if (summary.white >= 0.001)
    tips.push({
      text: "白端值较多：放大检查亮星和星云核心。如果细节被压白，可增大拉伸尺度；若只有星点过亮，降低星点亮度。",
      parameter: "stretch",
    });
  if (summary.black >= 0.005)
    tips.push({
      text: "黑端值较多：检查暗弱星云是否被压黑。先对照背景校正图，尝试调整拉伸尺度。",
      parameter: "stretch",
    });
  const sky = tone?.sky;
  const diffuse = tone?.diffuse;
  if (sky && sky.luma > 32)
    tips.push({
      text: "估计天空较亮：先检查背景校正是否充分，再尝试增大拉伸尺度压低曝光感。",
      parameter: "stretch",
    });
  if (sky && sky.noise > 3)
    tips.push({
      text: "估计天空起伏较大：放大检查颗粒，可小幅增加降噪强度，留意微弱结构是否被抹平。",
      parameter: "noise_scale",
    });
  if (
    sky &&
    diffuse &&
    (diffuse.luma < 60 || diffuse.luma - sky.luma < 25) &&
    sky.luma <= 32 &&
    summary.white < 0.001 &&
    summary.black < 0.005
  )
    tips.push({
      text: "已有弥散结构，显示较暗或与天空反差小。如果想突出星云，试着减小拉伸尺度（更亮）；红色弥散信号也可单独提高弥散亮度。",
      parameter: "stretch",
    });
  if (!tips.length)
    tips.push({
      text:
        sky && diffuse
          ? "当前未发现明显的端点、天空亮度、背景起伏或弥散亮度提醒。不必让曲线居中；放大检查亮星和星云细节即可。"
          : "当前未发现明显的可用统计提醒；缺少部分区域证据，仍需观察星云和背景，不必让曲线居中。",
      parameter: null,
    });
  return tips;
}

if (typeof module !== "undefined")
  module.exports = {
    HISTOGRAM_STAGES,
    summarizeHistogram,
    describeBin,
    toneTips,
  };
