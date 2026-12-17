"""Sample input-derived regions and measure display tone without changing pixels.

These are approximate spatial diagnostics, not a sky/nebula identification or
scientific photometry. Masks depend on the sky-corrected input, not the stretch,
palette or denoising, so adjustments can be compared on the same samples.
"""

from dataclasses import dataclass
from math import ceil

import numpy as np
from scipy.ndimage import median_filter

from ..core.filters import luminance

TONE_EDGE = 768
MIN_SAMPLES = 64


def mad_sigma(values):
    return float(1.4826 * np.median(np.abs(values - np.median(values))))


@dataclass(frozen=True)
class ToneRegions:
    stride: int
    sky: np.ndarray
    diffuse: np.ndarray


def estimate_regions(corrected):
    """Reject point-like outliers and separate near-zero from extended signal."""
    stride = max(1, ceil(max(corrected.shape[1:]) / TONE_EDGE))
    light = luminance(corrected[:, ::stride, ::stride])
    # Median filtering suppresses isolated stars; sampling keeps memory bounded.
    surface = median_filter(light, size=5, mode="nearest")
    residual = light - surface
    sigma = max(0.5, mad_sigma(residual))
    sky = (np.abs(surface) <= 2.5 * sigma) & (np.abs(residual) <= 3 * sigma)
    diffuse = (surface > 4 * sigma) & (
        np.abs(residual) <= np.maximum(3 * sigma, 0.25 * surface)
    )
    return ToneRegions(stride, sky, diffuse)


def measure_tone(rgb, regions, black):
    """Measure RGB16 display values on a fixed crop, scaled to 0–255."""
    rgb8 = rgb[:, :: regions.stride, :: regions.stride].astype(np.float32) / 257
    light = luminance(rgb8)
    total = light.size

    def summarize(mask):
        count = int(np.count_nonzero(mask))
        # No region-specific advice on small or poorly supported patches.
        if count < max(MIN_SAMPLES, ceil(total * 0.02)):
            return None
        return {
            "samples": count,
            "fraction": round(count / total, 4),
            "luma": round(float(np.median(light[mask])), 2),
        }

    sky, diffuse = summarize(regions.sky), summarize(regions.diffuse)
    if sky is not None:
        residual = light - median_filter(light, size=5, mode="nearest")
        sky.update(
            rgb=[round(float(np.median(p[regions.sky])), 2) for p in rgb8],
            noise=round(mad_sigma(residual[regions.sky]), 2),
        )
    return {
        "sample_stride": regions.stride,
        "sample_count": total,
        "black_target": list(black),
        "sky": sky,
        "diffuse": diffuse,
    }
