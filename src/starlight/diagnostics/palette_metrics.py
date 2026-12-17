"""Measured display-space preview statistics, with no image data in the report."""

from dataclasses import dataclass

import numpy as np

from ..core.filters import luminance
from ..core.palette import diffuse_support

METRIC_KEYS = (
    "diffuse_luma_median",
    "inner_r_median",
    "inner_g_median",
    "inner_b_median",
    "outer_red_excess_median",
    "background_luma_median",
    "star_change_p95",
    "highlight_fraction",
)
TARGET_LUMA = 80.0  # display-only midtone goal, not a scientific calibration


@dataclass(frozen=True)
class ProofMasks:
    diffuse: np.ndarray
    inner: np.ndarray
    outer: np.ndarray
    sky: np.ndarray
    stars: np.ndarray


def proof_masks(layers, region, crop, stride):
    """Use identical input-derived masks for every candidate."""
    x, y, w, h = crop
    selection = (slice(y, y + h, stride), slice(x, x + w, stride))
    _, height, width = layers.rgb.shape
    xx = np.arange(x, x + w, stride) + 0.5 - region.x * width
    yy = np.arange(y, y + h, stride) + 0.5 - region.y * height
    distance = np.hypot(xx[None, :], yy[:, None]) / (region.radius * min(height, width))
    broad = layers.broad[(slice(None), *selection)]
    light = layers.color_light[selection]
    stars = layers.stars[selection]
    support = diffuse_support(broad, light, stars)
    diffuse = (distance <= 1.1) & (support > 0.4) & (stars < 2)
    return ProofMasks(
        diffuse,
        diffuse & (distance < 0.63),
        diffuse & (distance >= 0.78),
        (distance > 1.2) & (support == 0) & (stars < 2) & (light < 2),
        stars >= 22,
    )


def _median(array, mask):
    return round(float(np.median(array[mask])), 2) if mask.any() else None


def proposed_gain(base, masks, black):
    """Aim for a visible diffuse midtone, but never dim an already bright object."""
    if np.count_nonzero(masks.diffuse) < 32:
        return 1.0
    median = _median(luminance(base), masks.diffuse)
    floor = luminance(black)
    # Refuse to amplify a near-zero/poorly supported signal. Bound the gain.
    if median is None or median < floor + 8 or median >= TARGET_LUMA:
        return 1.0
    factor = np.clip((TARGET_LUMA - floor) / (median - floor), 1, 3.5)
    return round(float(factor) * 20) / 20


def measure(rgb, base, masks):
    """8-bit display measurements, not photometric/spectral estimates."""
    value = rgb.astype(np.float32)
    diff = np.max(np.abs(value - base), axis=0)
    return {
        "diffuse_luma_median": _median(luminance(value), masks.diffuse),
        "inner_r_median": _median(value[0], masks.inner),
        "inner_g_median": _median(value[1], masks.inner),
        "inner_b_median": _median(value[2], masks.inner),
        "outer_red_excess_median": _median(
            value[0] - np.maximum(value[1], value[2]), masks.outer
        ),
        "background_luma_median": _median(luminance(value), masks.sky),
        "star_change_p95": round(float(np.percentile(diff[masks.stars], 95)), 2)
        if masks.stars.any()
        else None,
        "highlight_fraction": round(
            float(np.mean(np.max(value, axis=0)[masks.diffuse] >= 250)), 4
        )
        if masks.diffuse.any()
        else None,
    }
