"""A bounded color-advice contract. No image, coordinates or arbitrary metadata go online."""

import re
from math import hypot, isfinite

from ..astrometry.catalog import TYPES
from ..config import PALETTE_TARGETS
from ..llm import LLMProvider
from .response import validated_json

REFERENCES = {
    "hubble_filters": {
        "url": "https://science.nasa.gov/mission/hubble/overview/faqs/",
        "fact": "不同滤镜实测曝光可合成为彩色图，也可为特定波段指定显示颜色。",
    },
    "orion_sho": {
        "url": "https://science.nasa.gov/image-article/apod-2004-march-25-an-orion-of-a-different-color/",
        "fact": "猎户座星云参考图分别用三个滤镜记录硫、氧、氢的发射，再赋色为 SHO；与肉眼颜色不同。",
    },
    "rosette_sho": {
        "url": "https://science.nasa.gov/image-article/apod-2024-february-9-when-roses-arent-red/",
        "fact": "玫瑰星云的 Hα 发射位于红光；该参考图以独立窄带曝光作 SHO 映射（硫红、氢绿、氧蓝）。",
    },
}
ROSETTE = {"NGC2237", "NGC2238", "NGC2244", "NGC2246"}
FILTERS = {"LP", "IR-CUT", "IRCUT", "CLEAR", "UVIR", "HA", "OIII", "DUAL BAND"}
PROMPT = """你是拾星的科学参考与艺术配色助手。你不能看到照片、调用工具、执行代码或测量光谱。
输入是本地统计与经过星点匹配核验的 WCS 星表附近天体（星表中心落在区域附近不等于检测到元素）。
header_target 仅为设备标签，未核验时不能声称已识别。RGB 三通道混合了信号; 不能从 RGB 断言空间中的 Hα、O III 或 S II 分布、浓度或光谱强度。
references 是本次仅可引用的资料，须区分外部科学知识和当前观测。不要编造资料、测量值或坐标。
只推荐一次模拟配色对照：选择 profiles 中存在的 id 和 palette_targets 中的目标色。original 表示不进行模拟配色。
diffuse_signal 仅是弥散 RGB 线性值的红色超额支持率与中位数；内半径缺乏信号时避免强行建议中心染色。
解释为何推荐该配色并建议用户检查星点、背景和星云结构; 无法知道何者最好看。不得声称更换目标色后已产生或评估了图像。
输出严格 JSON: {"profile":"balanced","target":"cyan","summary":"建议及依据","check":"检查项","references":["hubble_filters"]}。
summary、check 各 1–240 字，references 必须是输入 references 中的 1–2 个 key。禁止其他字段。"""


def catalog_id(value):
    target = str(value or "").upper().replace(" ", "")
    if re.fullmatch(r"(?:M|NGC|IC)[0-9]{1,5}", target):
        return target
    return None


def build_report(meta, sky, region, crop, sensor, candidates, *, signal=None):
    """Send only enum-like IDs and types, scalar summaries and fixed references.

    The WCS-derived pixel coordinates are used to select nearby catalog centers
    locally; never serialize them or the star list.
    """
    h, w = sensor
    cx, cy, _, _ = crop
    nearby = []
    if sky["status"] == "verified":
        for item in sky["objects"]:
            code = catalog_id(item["id"])
            if not code or item["kind"] not in TYPES.values() or item["kind"] == "恒星":
                continue
            distance = hypot(
                cx + item["x"] - region["x"] * w, cy + item["y"] - region["y"] * h
            )
            if distance <= region["radius"] * min(h, w) * 1.25:
                nearby.append((distance, {"id": code, "kind": item["kind"]}))
    nearby = [item for _, item in sorted(nearby, key=lambda pair: pair[0])[:8]]
    band = str(meta.get("FILTER") or "").upper().strip()
    refs = {"hubble_filters": REFERENCES["hubble_filters"]}
    if any(item["id"] in ROSETTE for item in nearby):
        refs["rosette_sho"] = REFERENCES["rosette_sho"]
    if any(item["id"] == "M42" for item in nearby):
        refs["orion_sho"] = REFERENCES["orion_sho"]
    # Even if a future caller supplies other diagnostic artifacts, the report
    # admits only known finite scalar metrics.
    summary = {
        key: float(signal[key])
        for key in (
            "inner_red_support_fraction",
            "outer_red_support_fraction",
            "median_positive_red_excess",
        )
        if signal and type(signal.get(key)) in (int, float) and isfinite(signal[key])
    }
    if summary:
        summary["units"] = "pipeline linear values, not calibrated spectral flux"
    return {
        "schema_version": 1,
        "observation": {
            "header_target": catalog_id(meta.get("OBJECT")),
            "filter": band if band in FILTERS else None,
            "data_type": "RGB (no separate spectral line measurements)",
            "wcs_status": sky["status"],
            "matched_stars": sky.get("matched", 0),
            "near_region_catalog_centers": nearby,
        },
        "region": {
            "coverage": round(region["coverage"], 4),
            "radius_short_side": round(region["radius"], 3),
            "basis": "dominant red diffuse excess, geometric approximation",
        },
        "diffuse_signal": summary,
        "profiles": [
            {
                "id": p["id"],
                "strength": p["parameters"]["palette_strength"],
                "radius": p["parameters"]["palette_radius"],
            }
            for p in candidates
        ],
        "palette_targets": list(PALETTE_TARGETS),
        "preview_target": candidates[0]["parameters"]["palette_target"],
        "references": refs,
    }


def validate(data, report):
    if not isinstance(data, dict) or set(data) != {
        "profile",
        "target",
        "summary",
        "check",
        "references",
    }:
        raise ValueError
    if (
        data["profile"] not in [p["id"] for p in report["profiles"]]
        or data["target"] not in report["palette_targets"]
    ):
        raise ValueError
    for key in ("summary", "check"):
        if not isinstance(data[key], str) or not 1 <= len(data[key].strip()) <= 240:
            raise ValueError
    refs = data["references"]
    if (
        not isinstance(refs, list)
        or not 1 <= len(refs) <= 2
        or not all(isinstance(r, str) and r in report["references"] for r in refs)
    ):
        raise ValueError
    return data


def interpret_palette(report, provider: LLMProvider):
    return validated_json(report, provider, PROMPT, validate)
