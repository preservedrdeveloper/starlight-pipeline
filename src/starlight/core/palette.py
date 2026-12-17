"""Optional illustrative RGB palette, not spectral separation or signal recovery."""

import numpy as np

from .filters import ease

# Zero weighted luminance under the renderer's RGB luminance weights.
COOL_CHROMA = (-0.50, -0.10, 0.95)


def palette_weight(broad, light, stars, cfg):
    """Feather a region of existing red diffuse signal, protecting bright points.

    Coordinates are normalized to the full sensor; radius is in units of its
    shorter side. Use the same mask regardless of the eventual export crop.
    """
    h, w = light.shape
    x = np.arange(w, dtype=np.float32)[None, :] + 0.5 - cfg.palette_x * w
    y = np.arange(h, dtype=np.float32)[:, None] + 0.5 - cfg.palette_y * h
    radius = cfg.palette_radius * min(w, h)
    distance = np.hypot(x, y) / radius
    spatial = ease((1 - distance) / 0.55)
    # Require diffuse red excess, not merely an arbitrary region of black sky.
    red = broad[0] - np.maximum(broad[1], broad[2])
    signal = ease((red - 1) / 8) * ease((light - 1) / 7)
    protect = 1 - ease((stars - 2) / 20)
    return spatial * signal * protect * cfg.palette_strength
