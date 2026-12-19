"""Native RGB continuum rendering: no synthetic colour or spectral inference."""

import numpy as np

from .filters import blur, box, ease, luminance


def render_broadband(rgb, diffuse, detail, cfg):
    """Use a common, noise-scaled hyperbolic shoulder for all colour channels.

    The same luminance gain is applied to R/G/B; highlight gamut compression
    scales all channels together. Broad positive structure is kept separate
    from compact significant residuals, with no hue targets or painted masks.
    """
    light = luminance(rgb)
    fine = luminance(detail)
    residual = light - fine
    sample = residual[::2, ::2]
    sigma = max(0.05, float(1.4826 * np.median(np.abs(sample - np.median(sample)))))
    knee = max(0.3, cfg.stretch * sigma)
    # Avoid amplifying chromatic noise in the faintest sky, while retaining blue dust.
    confidence = ease((box(residual, 1) / sigma - 1) / 4)
    confidence *= ease((residual / sigma - 2) / 5)
    # Soft positive floor avoids turning negative sky-subtraction noise into colour.
    cloud = np.maximum(0, 0.75 * detail + 0.25 * diffuse - 0.25 * sigma)
    signal = cloud + cfg.stars * confidence * np.maximum(0, rgb - detail)
    signal *= np.asarray(cfg.balance, dtype=np.float32)[:, None, None]
    value = luminance(signal)
    # Bounded, monotone hyperbolic stretch; a shared gain preserves channel ratios.
    gain = 245 / (knee + value)
    tone = signal * gain
    # Mild local contrast only on supported diffuse structure (not star cores).
    local = luminance(tone)
    contrast = np.clip((local - blur(local, 8)) * 0.16 * cfg.contrast, -12, 18)
    factor = 1 + contrast * ease(value / (3 * sigma)) * (1 - confidence) / np.maximum(
        local, 15
    )
    tone *= factor
    mean = luminance(tone)
    chroma = cfg.saturation * ease(value / (3 * sigma))
    tone = np.maximum(0, mean + (tone - mean) * chroma)
    black = np.asarray(cfg.black, dtype=np.float32)[:, None, None]
    # Joint gamut compression rather than per-channel clipping.
    ratio = np.max(tone / np.maximum(1, 255 - black), axis=0)
    tone /= np.maximum(1, ratio)
    return (np.clip(tone + black, 0, 255) * 257 + 0.5).astype(np.uint16)
