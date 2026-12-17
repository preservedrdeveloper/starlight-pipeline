"""Optional illustrative RGB palette, not spectral separation or signal recovery."""

import numpy as np

from .filters import ease

# Zero weighted luminance under the renderer's RGB luminance weights.
COOL_CHROMA = (-0.50, -0.10, 0.95)
# All targets are approximately zero weighted luminance, not measured spectra.
TARGET_CHROMA = {
    "blue": COOL_CHROMA,
    "cyan": (-0.75, 0.45, 0.475),
    "violet": (0.20, -0.65, 0.7125),
    "gold": (0.35, 0.10, -0.7125),
}


def palette_weight(broad, light, stars, cfg, *, sensor=None, origin=(0, 0), stride=1):
    """Feather a region of existing red diffuse signal, protecting bright points.

    Coordinates are normalized to the full sensor; radius is in units of its
    shorter side. Use the same mask regardless of the eventual export crop.
    """
    h, w = light.shape
    full_h, full_w = sensor or (h, w)
    x = (
        np.arange(w, dtype=np.float32)[None, :] * stride
        + origin[0]
        + 0.5
        - cfg.palette_x * full_w
    )
    y = (
        np.arange(h, dtype=np.float32)[:, None] * stride
        + origin[1]
        + 0.5
        - cfg.palette_y * full_h
    )
    radius = cfg.palette_radius * min(full_w, full_h)
    distance = np.hypot(x, y) / radius
    spatial = ease((1 - distance) / 0.55)
    # Require diffuse red excess, not merely an arbitrary region of black sky.
    red = broad[0] - np.maximum(broad[1], broad[2])
    signal = ease((red - 1) / 8) * ease((light - 1) / 7)
    protect = 1 - ease((stars - 2) / 20)
    return spatial * signal * protect * cfg.palette_strength
