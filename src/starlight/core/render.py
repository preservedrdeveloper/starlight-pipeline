"""Compress the core and stretch faint wings independently, then combine the stars."""

from dataclasses import dataclass

import numpy as np

from .broadband import render_broadband
from .filters import blur, box, ease, luminance, mix, robust_weights, smoother
from .palette import TARGET_CHROMA, diffuse_support, display_palette, palette_weight


@dataclass
class RenderLayers:
    """Palette-independent intermediates shared by full renders and proofs."""

    rgb: np.ndarray
    detail: np.ndarray
    broad: np.ndarray
    color_light: np.ndarray
    stars: np.ndarray
    core: np.ndarray
    tone: np.ndarray
    saturation: np.ndarray
    star_luma: np.ndarray
    star_tone: np.ndarray


def prepare_layers(rgb, diffuse, detail, cfg):
    """Compute native-scale tone, chroma and stellar layers once."""
    light = luminance(rgb)
    sky = luminance(diffuse)
    residual = light - luminance(detail)
    avg = blur(sky, 7)
    # A broad bright region needs a different tone curve from an isolated star.
    core = ease((blur(ease((light - 24) / 62), 7) - 0.08) / 0.82)
    local = blur(light, 1)
    thick = mix(
        mix(local, box(light, 1), 0.14 + 0.86 * ease((local - 110) / 240)),
        light,
        0.07 + 0.82 * ease((local - 100) / 580),
    )
    density, smooth = smoother(robust_weights(residual / (11 * cfg.noise_scale)), 10)
    broad = np.stack(
        [
            mix(plane, smooth(raw), ease(density * 3.8))
            for plane, raw in zip(diffuse, rgb)
        ]
    )
    nebula = mix(
        mix(luminance(broad), sky, 0.48 + 0.52 * ease((avg - 0.2) / 10)),
        luminance(detail),
        0.09 + 0.79 * ease((avg - 0.5) / 30),
    )
    excess = light - nebula
    low = blur(residual, 1)
    confidence = ease((low - 0.35) / 7.4) * ease((box(residual, 2) + 0.3) / 5)
    stars = np.maximum(0, mix(excess, low, 0.34)) * (0.03 + 0.97 * confidence)
    value = mix(nebula + np.minimum(0, excess) * 0.07, thick, core)
    del local, thick, excess, confidence, residual, low, nebula, smooth, density, sky

    # Keep the stretch monotone before adding bounded multiscale contrast.
    t = np.arcsinh(np.maximum(value, 0) / cfg.stretch)
    context = blur(np.arcsinh(np.maximum(light, 0) / cfg.stretch), 12)
    contrast = np.zeros_like(t)
    previous = t
    for radius, gain in [(2, 0.72), (9, 0.60), (36, 0.48), (104, 0.24)]:
        band = blur(t, radius)
        contrast += (previous - band) * gain
        previous = band
    strength = ease((avg - 0.5) / 12)
    q = t + np.clip(contrast, -0.93, 1.15) * strength * cfg.contrast
    tone = (q * 32.6 - np.maximum(0, t - 4.05) * 12.2) * (
        0.55 + 0.45 * strength
    ) + np.minimum(0, value) * 2.3
    tone += core * (
        13 * np.clip(t - context, -0.8, 1.7) * cfg.contrast
        - 22 * ease((context - 4.7) / 2.8) * cfg.highlights
    )
    del contrast, band, previous, context, strength, t, q

    # More chroma smoothing in faint areas. White balance affects diffuse light only.
    for j, plane in enumerate(rgb):
        part = mix(
            mix(broad[j], diffuse[j], 0.14 + 0.86 * ease((avg - 10) / 30)),
            detail[j],
            0.74 * ease((avg - 12) / 66),
        )
        broad[j] = (
            mix(
                part,
                mix(blur(plane, 1), plane, 0.52 * ease((value - 270) / 1100)),
                0.01 + 0.91 * ease((value - 25) / 145),
            )
            * cfg.balance[j]
        )
    color_light = luminance(broad)
    saturation = (
        cfg.saturation
        * ease((avg - 0.65) / 8)
        * (0.96 - 0.32 * ease((tone - 90) / 144))
    )
    star_luma = light - luminance(detail)
    star_tone = cfg.stars * 64 * np.arcsinh(stars / 22)
    return RenderLayers(
        rgb,
        detail,
        broad,
        color_light,
        stars,
        core,
        tone,
        saturation,
        star_luma,
        star_tone,
    )


def compose(layers, cfg, crop=None, stride=1):
    """Render the final pixels; proofs sample the SAME full-resolution layers.

    Coordinates refer to the original sensor, even in a cropped/sampled proof.
    """
    _, height, width = layers.rgb.shape
    x, y, w, h = crop or (0, 0, width, height)
    region = (slice(y, y + h, stride), slice(x, x + w, stride))
    rgb, detail, broad = (
        plane[(slice(None), *region)]
        for plane in (layers.rgb, layers.detail, layers.broad)
    )
    color_light, stars, core, tone, saturation, star_luma, star_tone = (
        plane[region]
        for plane in (
            layers.color_light,
            layers.stars,
            layers.core,
            layers.tone,
            layers.saturation,
            layers.star_luma,
            layers.star_tone,
        )
    )
    palette = (
        palette_weight(
            broad,
            color_light,
            stars,
            cfg,
            sensor=(height, width),
            origin=(x, y),
            stride=stride,
        )
        if cfg.palette_strength
        else None
    )
    if cfg.palette_gain != 1:
        # Only the existing red diffuse signal is enhanced: neither sky nor the
        # protected star cores get an artificial brightness boost.
        tone = tone * (
            1 + (cfg.palette_gain - 1) * diffuse_support(broad, color_light, stars)
        )

    def cloud_plane(j):
        ratio = (broad[j] - color_light) / np.maximum(6, color_light)
        if palette is not None and cfg.palette_model == "legacy":
            ratio = mix(ratio, TARGET_CHROMA[cfg.palette_target][j], palette)
        cloud = cfg.black[j] + tone * (1 + saturation * np.clip(ratio, -0.78, 1.15))
        return np.maximum(
            3, np.where(cloud > 188, 188 + 66 * np.tanh((cloud - 188) / 76), cloud)
        )

    # Only the new color-mapping path needs three diffuse planes at once.
    clouds = (
        display_palette(np.stack([cloud_plane(j) for j in range(3)]), palette, cfg)
        if palette is not None and cfg.palette_model == "display"
        else None
    )
    out = np.empty(rgb.shape, dtype=np.uint16)
    for j, plane in enumerate(rgb):
        cloud = clouds[j] if clouds is not None else cloud_plane(j)
        star_color = 1 + 0.77 * np.clip(
            (plane - detail[j] - star_luma) / np.maximum(40, star_luma), -0.58, 0.85
        )
        peak = star_tone * star_color
        peak = np.where(peak > 144, 144 + 111 * np.tanh((peak - 144) / 130), peak)
        combined = cloud + (255 - cloud) * peak / 255 * (1 - core)
        out[j] = np.clip(combined, 0, 255) * 257 + 0.5
    return out


def render(rgb, diffuse, detail, cfg):
    if cfg.tone_model == "broadband":
        return render_broadband(rgb, diffuse, detail, cfg)
    return compose(prepare_layers(rgb, diffuse, detail, cfg), cfg)
