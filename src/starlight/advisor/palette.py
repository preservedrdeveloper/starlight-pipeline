"""A bounded color-advice contract. No image, coordinates or arbitrary metadata go online."""

import re
from math import hypot, isfinite

from ..astrometry.catalog import TYPES
from ..diagnostics.palette_metrics import METRIC_KEYS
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
只推荐 profiles 中一个已在本机实际渲染的方案，target 必须等于该方案的 target。original 是普通 RGB，enhanced 仅增强亮度。
diffuse_signal 仅是弥散 RGB 线性值的红色超额支持率与中位数；内半径缺乏信号时避免强行建议中心染色。
metrics 是固定选区的 8 位显示统计（非测光）：比较 diffuse_luma_median、内区 RGB、外区红色超额、背景亮度、星点差异的第95百分位、高光比例。null 表示没有有效样本。优先保留外部红色、暗背景和星点，避免高光过曝；根据实测数值解释取舍。你没有看过图像，不能断言视觉质量或元素分布。
输出严格 JSON: {"profile":"balanced","target":"blue","summary":"建议及依据","check":"检查项","references":["hubble_filters"]}。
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
        "schema_version": 2,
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
                "target": p["parameters"]["palette_target"],
                "gain": p["parameters"].get("palette_gain", 1),
                "hue": p["parameters"].get("palette_hue", 0),
                "chroma": p["parameters"].get("palette_chroma", 0.6),
                "metrics": {
                    key: p["metrics"][key]
                    for key in METRIC_KEYS
                    if key in p.get("metrics", {})
                    and (
                        p["metrics"][key] is None
                        or (
                            type(p["metrics"][key]) in (int, float)
                            and isfinite(p["metrics"][key])
                        )
                    )
                },
            }
            for p in candidates
        ],
        "palette_targets": sorted(
            {p["parameters"]["palette_target"] for p in candidates}
        ),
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
    if not any(
        data["profile"] == p["id"] and data["target"] == p["target"]
        for p in report["profiles"]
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
