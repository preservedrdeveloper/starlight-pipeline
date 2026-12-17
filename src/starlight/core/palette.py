"""Optional illustrative RGB palette, not spectral separation or signal recovery."""

from colorsys import hsv_to_rgb

import numpy as np

from .filters import ease, luminance

# Zero weighted luminance under the renderer's RGB luminance weights.
COOL_CHROMA = (-0.50, -0.10, 0.95)
# All targets are approximately zero weighted luminance, not measured spectra.
TARGET_CHROMA = {
    "blue": COOL_CHROMA,
    "cyan": (-0.75, 0.45, 0.475),
    "violet": (0.20, -0.65, 0.7125),
    "gold": (0.35, 0.10, -0.7125),
}


DISPLAY_HUES = {"blue": 210.0, "cyan": 185.0, "violet": 265.0, "gold": 42.0}


def diffuse_support(broad, light, stars):
    """Existing diffuse red signal with soft noise and bright-point protection."""
    red = broad[0] - np.maximum(broad[1], broad[2])
    signal = ease((red - 1) / 8) * ease((light - 1) / 7)
    protect = 1 - ease((stars - 2) / 20)
    return signal * protect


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
    # Legacy recipes retain floating point evaluation order exactly.
    if cfg.palette_model == "legacy":
        red = broad[0] - np.maximum(broad[1], broad[2])
        signal = ease((red - 1) / 8) * ease((light - 1) / 7)
        protect = 1 - ease((stars - 2) / 20)
        return spatial * signal * protect * cfg.palette_strength
    # A softer transition across the existing signal rather than painting a disk.
    spatial = ease((1 - distance) / 0.72)
    return spatial * diffuse_support(broad, light, stars) * cfg.palette_strength


def display_palette(cloud, mask, cfg):
    """Mix towards a controllable hue after tone compression, at fixed display luma.

    The direction comes from a hue wheel, not from measured spectral lines.
    Reduce chroma near the RGB gamut boundary rather than clipping channels
    independently. The star layer has not yet been composited.
    """
    hue = (DISPLAY_HUES[cfg.palette_target] + cfg.palette_hue) % 360
    direction = np.array(hsv_to_rgb(hue / 360, 1, 1), dtype=np.float32)
    direction -= luminance(direction)
    level = luminance(cloud)
    # Base saturation is independent of mapping strength and existing tone.
    amount = np.maximum(level - luminance(cfg.black), 0) * cfg.palette_chroma
    for component in direction:
        if component > 1e-6:
            amount = np.minimum(amount, (255 - level) / component)
        elif component < -1e-6:
            amount = np.minimum(amount, (level - 3) / -component)
    amount = np.maximum(amount, 0)
    for j, component in enumerate(direction):
        cloud[j] += mask * (level + amount * component - cloud[j])
    return cloud
