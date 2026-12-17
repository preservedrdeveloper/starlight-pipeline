"""Measure raw signal quality, independently of display curves."""

import numpy as np

from ..core.filters import luminance
from ..diagnostics.analysis import detect_stars
from .models import Candidate, FrameMetrics
from .session import pixels


def shape_metrics(light, points, noise):
    """Robust aggregate of local positive second moments. Width in native pixels."""
    y, x = np.mgrid[-5:6, -5:6]
    estimates = []
    for cx, cy in points[:100]:
        i, j = round(cx), round(cy)
        if not (5 <= i < light.shape[1] - 5 and 5 <= j < light.shape[0] - 5):
            continue
        patch = light[j - 5 : j + 6, i - 5 : i + 6]
        floor = np.median(patch[x * x + y * y >= 25])
        signal = patch - floor
        if signal[5, 5] < 5 * noise or patch.max() >= 65535:
            continue
        mass = np.where(signal > 1.5 * noise, signal, 0).astype(float)
        if mass.sum() <= 0:
            continue
        mass /= mass.sum()
        dx = x - (x * mass).sum()
        dy = y - (y * mass).sum()
        cross = (dx * dy * mass).sum()
        minor, major = np.linalg.eigvalsh(
            [[(dx * dx * mass).sum(), cross], [cross, (dy * dy * mass).sum()]]
        )
        if minor > 0 and major > 0:
            estimates.append(
                (2.355 * np.sqrt((minor + major) / 2), np.sqrt(1 - minor / major))
            )
    if not estimates:
        return 0.0, 0.0
    return tuple(map(float, np.median(estimates, axis=0)))


def measure(frame, index):
    rgb = pixels(frame)
    background = tuple(map(float, np.median(rgb[:, ::5, ::5], axis=(1, 2))))
    catalog = detect_stars(rgb, limit=150)
    points = np.asarray(catalog["points"], dtype=float).reshape(-1, 2)
    noise = catalog["sigma"]
    fwhm, ecc = shape_metrics(luminance(rgb), points, noise)
    metrics = FrameMetrics(index, catalog["count"], fwhm, ecc, noise, background)
    if len(points) < 6 or not fwhm or noise <= 0:
        metrics.reason = "有效星点不足或无法测量噪声"
    else:
        # Ranking, not an absolute percentage. Do not reward thousands of false detections.
        metrics.score = float(
            np.sqrt(min(100, metrics.stars)) * (1 - ecc**2) / (max(fwhm, 1) * noise)
        )
    return Candidate(frame, metrics, points)


def select(candidates, keep):
    ranked = sorted(
        (c for c in candidates if not c.metrics.reason), key=lambda c: -c.metrics.score
    )
    if len(ranked) < 2:
        raise ValueError("可用帧不足两张，请检查星点数量、对焦及噪声")
    n = max(2, int(np.ceil(keep * len(ranked))))
    for candidate in ranked[n:]:
        candidate.metrics.reason = "未入选质量排名"
    return ranked[:n]
