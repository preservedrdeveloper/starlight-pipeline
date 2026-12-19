"""On-demand palette comparisons from one native-resolution preprocessing pass."""

from dataclasses import asdict, replace
from math import ceil, floor

import numpy as np

from ..advisor.palette import build_report
from ..astrometry.coordinates import sky_header
from ..astrometry.identify import identify
from ..config import PALETTE_TARGETS
from ..core.filters import luminance
from ..core.nebula_region import locate_nebula
from ..core.render import compose, prepare_layers
from ..core.stages import StageResult, background, denoise
from .analysis import detect_stars
from .inspection import encoded
from .palette_metrics import measure, proof_masks, proposed_gain

PROOF_EDGE = 768
# (id, blend strength, radius scale, hue offset in degrees, target chroma).
PROFILES = (
    ("soft", 0.65, 0.85, -8, 0.45),
    ("balanced", 0.90, 1.05, 0, 0.65),
    ("bold", 1.0, 1.10, 12, 0.9),
)
PALETTE_KEYS = (
    "palette_strength",
    "palette_x",
    "palette_y",
    "palette_radius",
    "palette_target",
    "palette_model",
    "palette_gain",
    "palette_hue",
    "palette_chroma",
)


def preview(layers, cfg, crop, stride):
    # Convert the exact sampled 16-bit pixels to 8-bit solely for comparison.
    return ((compose(layers, cfg, crop, stride).astype(np.uint32) + 128) // 257).astype(
        np.uint8
    )


def candidate(name, cfg, rgb, metrics=None, focus=None):
    result = {
        "id": name,
        "parameters": {key: getattr(cfg, key) for key in PALETTE_KEYS},
        "png": encoded(rgb),
        "metrics": metrics or {},
    }
    if focus is not None:
        x, y, w, h = focus
        result["focus_png"] = encoded(rgb[:, y : y + h, x : x + w])
    return result


def focus_crop(region, sensor, crop, stride, shape):
    """One shared detail crop in sampled pixel coordinates; never affects export."""
    h, w = sensor
    x, y, _, _ = crop
    height, width = shape
    cx, cy = (region.x * w - x) / stride, (region.y * h - y) / stride
    radius = 1.25 * region.radius * min(h, w) / stride
    left, top = max(0, floor(cx - radius)), max(0, floor(cy - radius))
    right, bottom = min(width, ceil(cx + radius)), min(height, ceil(cy + radius))
    if (right - left) * (bottom - top) >= 0.9 * width * height:
        return None
    return left, top, right - left, bottom - top


def signal_summary(diffuse, region):
    """Scalar evidence of existing red diffuse signal, not a line measurement."""
    _, h, w = diffuse.shape
    stride = max(1, ceil(max(h, w) / 384))
    sampled = diffuse[:, ::stride, ::stride]
    xx = np.arange(sampled.shape[2]) * stride + 0.5 - region.x * w
    yy = np.arange(sampled.shape[1]) * stride + 0.5 - region.y * h
    r = np.hypot(xx[None, :], yy[:, None]) / (region.radius * min(h, w))
    red = sampled[0] - np.maximum(sampled[1], sampled[2])
    eligible = (red > 1) & (luminance(sampled) > 1)

    def fraction(mask):
        count = int(np.count_nonzero(mask))
        return (
            round(float(np.count_nonzero(eligible & mask) / count), 4) if count else 0.0
        )

    inside = eligible & (r <= 1)
    return {
        "inner_red_support_fraction": fraction(r <= 0.5),
        "outer_red_support_fraction": fraction((r > 0.5) & (r <= 1)),
        "median_positive_red_excess": round(float(np.median(red[inside])), 2)
        if inside.any()
        else 0.0,
        "units": "pipeline linear values, not calibrated spectral flux",
    }


def palette_proofs(job):
    cfg = job.settings
    if cfg.tone_model == "broadband":
        stride = max(1, ceil(max(job.crop[2:]) / PROOF_EDGE))
        base = (
            (job.render()[:, ::stride, ::stride].astype(np.uint32) + 128) // 257
        ).astype(np.uint8)
        return {
            "status": "unsupported_profile",
            "region": None,
            "stride": stride,
            "candidates": [candidate("original", cfg, base)],
        }
    corrected = background(StageResult("source", job.image), cfg)
    layers = denoise(corrected, cfg)
    region = locate_nebula(layers.artifacts["diffuse"])
    render = prepare_layers(
        corrected.image, layers.artifacts["diffuse"], layers.image, cfg
    )
    stride = max(1, ceil(max(job.crop[2:]) / PROOF_EDGE))
    original = replace(cfg, palette_strength=0, palette_gain=1)
    base = preview(render, original, job.crop, stride)
    results = [candidate("original", original, base)]
    response = {
        "region": asdict(region) if region else None,
        "status": "no_region",
        "candidates": results,
        "stride": stride,
    }
    if region is None:
        return response
    _, h, w = job.image.shape
    x, y, cw, ch = job.crop
    if not (x <= region.x * w < x + cw and y <= region.y * h < y + ch):
        response["status"] = "outside_view"
        return response

    masks = proof_masks(render, region, job.crop, stride)
    gain = proposed_gain(base, masks, cfg.black)
    focus = focus_crop(region, (h, w), job.crop, stride, base.shape[1:])
    results[0] = candidate(
        "original", original, base, measure(base, base, masks), focus
    )
    response["overview_crop"] = focus
    response["auto_gain"] = gain
    center = dict(
        palette_x=round(region.x, 2),
        palette_y=round(region.y, 2),
        palette_model="display",
        palette_gain=gain,
    )
    seen = [base]

    def add(name, proposal):
        rgb = preview(render, proposal, job.crop, stride)
        # Skip visually indistinguishable proposals. Every choice is actually rendered.
        if any(
            np.count_nonzero(np.max(np.abs(rgb.astype(np.int16) - prior), axis=0) >= 4)
            < max(8, rgb.shape[1] * rgb.shape[2] * 0.0005)
            for prior in seen
        ):
            return
        results.append(candidate(name, proposal, rgb, measure(rgb, base, masks), focus))
        seen.append(rgb)

    add("enhanced", replace(original, **center))
    for name, strength, radius_scale, hue, chroma in PROFILES:
        add(
            name,
            replace(
                cfg,
                **center,
                palette_radius=round(
                    min(0.8, max(0.03, region.radius * radius_scale)), 2
                ),
                palette_strength=strength,
                palette_hue=hue,
                palette_chroma=chroma,
            ),
        )
    # Let the advisor compare real alternatives, not invent a color we haven't previewed.
    for target in PALETTE_TARGETS:
        if target != cfg.palette_target:
            add(
                target,
                replace(
                    cfg,
                    **center,
                    palette_radius=round(min(0.8, max(0.03, region.radius * 1.05)), 2),
                    palette_strength=0.90,
                    palette_target=target,
                    palette_hue=0,
                    palette_chroma=0.65,
                ),
            )
    response["status"] = "ready" if len(results) > 1 else "no_effect"
    if response["status"] == "ready":
        # Reuse the same astrometry path as the inspector. Never trust a file
        # label or a browser-provided claimed identity as a verified match.
        points = (
            detect_stars(job.region(corrected.image))["points"]
            if sky_header(job.metadata)
            else []
        )
        sky = identify(job.metadata, job.crop, points)
        response["advisor_report"] = build_report(
            job.metadata,
            sky,
            response["region"],
            job.crop,
            (h, w),
            results,
            signal=signal_summary(layers.artifacts["diffuse"], region),
        )
    return response
