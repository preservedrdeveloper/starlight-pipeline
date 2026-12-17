"""Plan a stack from measured frames without touching pixels or changing the cache."""

from dataclasses import replace
from math import ceil

import numpy as np

from .models import Analysis, StackOptions


def reason(m, opts, selected):
    if m.reason:
        return m.reason
    if selected is not None and m.index not in selected:
        return "手动排除"
    if m.stars < opts.min_stars:
        return "星点过少"
    if opts.max_fwhm and m.fwhm > opts.max_fwhm:
        return "星点过宽"
    if opts.max_eccentricity and m.eccentricity > opts.max_eccentricity:
        return "偏心率过高"
    if opts.max_rms and m.rms > opts.max_rms:
        return "配准误差过高"
    return ""


def select(analysis: Analysis, opts: StackOptions, indices):
    if indices is not None and (
        not isinstance(indices, (tuple, list))
        or any(
            type(i) is not int or not 1 <= i <= len(analysis.candidates)
            for i in indices
        )
        or len(set(indices)) != len(indices)
    ):
        raise ValueError("单帧编号无效或重复")
    selected = None if indices is None else set(indices)
    rows = []
    for c in analysis.candidates:
        m = c.metrics
        metrics = replace(m, reason=reason(m, opts, selected), weight=0.0)
        rows.append(replace(c, metrics=metrics))

    ranked = sorted(
        (c for c in rows if not c.metrics.reason),
        key=lambda c: (c.metrics.index != opts.reference, -c.metrics.score),
    )
    if opts.reference and (not ranked or ranked[0].metrics.index != opts.reference):
        raise ValueError("指定的参考帧未通过筛选，请切回自动或调整条件")
    n = max(2, ceil(opts.keep * len(ranked)))
    for c in ranked[n:]:
        c.metrics.reason = "未入选质量排名"
    used = ranked[:n]
    if used:
        # inverse maps registration coordinates to source coordinates. Rebase
        # the grid onto a retained frame, with only one resampling per light.
        ref = used[0]
        if ref.metrics.index != analysis.reference:
            to_original = np.linalg.inv(ref.inverse)
            for c in used[1:]:
                c.inverse = c.inverse @ to_original
            ref.inverse = np.eye(3)
        weights = [
            c.metrics.noise**-2 if opts.method == "weighted" else 1.0 for c in used
        ]
        total = sum(weights)
        for c, weight in zip(used, weights):
            c.metrics.weight = weight / total
    return rows, used
