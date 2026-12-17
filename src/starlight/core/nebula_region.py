"""Conservative geometric proposal for a dominant red diffuse region, not identification."""

from dataclasses import dataclass
from math import ceil

import numpy as np
from scipy import ndimage

from .filters import luminance


@dataclass(frozen=True)
class NebulaRegion:
    x: float  # normalized full sensor coordinates
    y: float
    radius: float  # 90th percentile distance, in short-side units
    coverage: float


def locate_nebula(diffuse):
    """Use bounded-resolution, smoothed red excess above the local background.

    Reject point-like detections, ambiguous competing structures, very broad
    components and truncated regions. A center is a geometric approximation,
    not a detection of a physical cavity or a catalog identity.
    """
    _, h, w = diffuse.shape
    stride = max(1, ceil(max(h, w) / 384))
    sample = diffuse[:, ::stride, ::stride]
    red = sample[0] - np.maximum(sample[1], sample[2])
    # Filter before thresholding so one bright red star cannot set the cutoff.
    smooth = ndimage.gaussian_filter(ndimage.median_filter(red, size=5), 1.5)
    med = float(np.median(smooth))
    noise = float(1.4826 * np.median(np.abs(smooth - med)))
    # The thresholds are in the pipeline's linear signal units. Require both
    # absolute signal and separation from the background distribution.
    peak = float(np.percentile(smooth, 99))
    threshold = max(2.0, med + 4 * noise, peak * 0.16)
    mask = (smooth > threshold) & (luminance(sample) > 1)
    labels, count = ndimage.label(mask, structure=np.ones((3, 3), dtype=bool))
    if not count:
        return None
    areas = np.bincount(labels.ravel(), minlength=count + 1)
    areas[0] = 0
    index = int(areas.argmax())
    area = int(areas[index])
    if not max(48, mask.size * 0.003) <= area <= mask.size * 0.55:
        return None
    areas[index] = 0
    if areas.max() > area * 0.55:
        return None
    yy, xx = np.nonzero(labels == index)
    sh, sw = mask.shape
    if min(xx.min(), yy.min()) <= 1 or xx.max() >= sw - 2 or yy.max() >= sh - 2:
        return None
    # A thin streak or a compact point is not an extended region.
    if min(np.ptp(xx), np.ptp(yy)) < max(8, min(sh, sw) * 0.055):
        return None
    if min(np.ptp(xx), np.ptp(yy)) < 0.35 * max(np.ptp(xx), np.ptp(yy)):
        return None
    cx, cy = float(xx.mean()), float(yy.mean())
    # Reject diagonally oriented thin trails as well as axis-aligned ones.
    eigenvalues = np.linalg.eigvalsh(np.cov(np.stack([xx, yy])))
    if eigenvalues[0] < 0.10 * eigenvalues[1]:
        return None
    r = float(np.percentile(np.hypot(xx - cx, yy - cy), 90) * stride / min(h, w))
    if r < 0.055 or r > 0.8:
        return None
    return NebulaRegion(
        (cx * stride + 0.5) / w, (cy * stride + 0.5) / h, r, area / mask.size
    )
