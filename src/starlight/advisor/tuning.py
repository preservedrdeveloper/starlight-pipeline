"""Parameter suggestions only. No pixel access or integration in this module."""

from dataclasses import replace
from math import ceil, floor
from statistics import median

from ..stacking import preview

KEEPS = (1.0, 0.9, 0.8, 0.5)


def capabilities(stats):
    """Use observed percentiles as conservative, reproducible filter choices."""
    choices = dict(
        keep=list(KEEPS),
        method=["weighted", "mean"],
        sigma=[0, 3, 4, 5],
        iterations=[1, 2, 3, 4, 5],
    )
    if stats["stars"]["n"] >= 8:
        choices["min_stars"] = [0, floor(stats["stars"]["p10"])]
        for name, metric, limit in (
            ("max_fwhm", "fwhm", 100),
            ("max_eccentricity", "eccentricity", 1),
            ("max_rms", "rms", 0.8),
        ):
            value = ceil(stats[metric]["p90"] * 1000) / 1000
            if 0 < value <= limit:
                choices[name] = [0, value]
    return choices


def validate_changes(changes, report):
    """Never forward arbitrary model output to StackOptions or to the UI."""
    allowed = report["capabilities"]
    if not isinstance(changes, dict) or set(changes) - allowed.keys():
        raise ValueError("未知调参字段")
    for name, value in changes.items():
        if (
            type(value) not in (int, float, str)
            or value not in allowed[name]
            or (name in ("iterations", "min_stars") and type(value) is not int)
        ):
            raise ValueError("建议超出本次可选范围")


def summary(plan):
    used = [m for m in plan["frames"] if not m["reason"]]
    return dict(
        keep=plan["options"]["keep"],
        accepted=len(used),
        seconds=plan["seconds"],
        median_input_fwhm=round(median(m["fwhm"] for m in used), 4) if used else None,
        clipping_active=plan["clipping_active"],
        reference=plan["reference"],
    )


def evaluate(analysis, options, indices, report, changes):
    """Re-run the real selector, preserving manual exclusions, tile and reference."""
    validate_changes(changes, report)
    patch = {k: v for k, v in changes.items() if v != report["configuration"][k]}
    if not patch:
        return None
    normalized = patch.copy()
    if normalized.get("sigma") == 0:
        # The UI uses 0 for off, whereas StackOptions represents off as None.
        normalized["sigma"] = None
    updated = replace(options, **normalized)
    plan = preview(analysis, updated, indices=indices)
    if plan["accepted"] < 2:
        raise ValueError("建议组合仅剩不到两帧，已保留原设置")
    if not plan["clipping_active"] and (
        "iterations" in patch or ("sigma" in patch and updated.sigma is not None)
    ):
        raise ValueError("该组合无法执行剔除，请检查帧数和剔除开关")
    return dict(changes=patch, after=summary(plan))


def local_trial(analysis, options, indices, report):
    """One small offline comparison, separate from the optional model."""
    stats = report["statistics"]
    if stats["stars"]["n"] < 8 or report["current"]["accepted"] < 2:
        return None
    target = report["objective"]
    if target != "faint_nebula" and options.keep == 1:
        flags = {flag for a in report["anomalies"] for flag in a["flags"]}
        for flag, key in (
            ("wide_stars", "max_fwhm"),
            ("elongated_stars", "max_eccentricity"),
            ("bright_sky_fewer_stars", "min_stars"),
        ):
            if (
                flag not in flags
                or getattr(options, key)
                or key not in report["capabilities"]
            ):
                continue
            limit = report["capabilities"][key][-1]
            try:
                trial = evaluate(analysis, options, indices, report, {key: limit})
            except ValueError:
                continue
            count = report["current"]["accepted"]
            if trial and 0.8 * count <= trial["after"]["accepted"] < count:
                return dict(
                    **trial,
                    reason="检测到异常帧。用本批次分位数设置一道筛选条件，比较星点形状和曝光损失。",
                )
    if options.method == "mean" and stats["noise"]["p90"] > 1.3 * stats["noise"]["p10"]:
        return dict(
            **evaluate(analysis, options, indices, report, {"method": "weighted"}),
            reason="帧间噪声差异较大，可对比逆方差加权对暗部的影响。",
        )
    return None
