"""On-demand palette comparisons from one native-resolution preprocessing pass."""

from dataclasses import asdict, replace
from math import ceil

import numpy as np

from ..core.nebula_region import locate_nebula
from ..core.render import compose, prepare_layers
from ..core.stages import StageResult, background, denoise
from .inspection import encoded

PROOF_EDGE = 768
PROFILES = (
    ("soft", 0.45, 0.65),
    ("balanced", 0.75, 0.85),
    ("bold", 1.0, 1.05),
)
PALETTE_KEYS = ("palette_strength", "palette_x", "palette_y", "palette_radius")


def preview(layers, cfg, crop, stride):
    # Convert the exact sampled 16-bit pixels to 8-bit solely for comparison.
    return ((compose(layers, cfg, crop, stride).astype(np.uint32) + 128) // 257).astype(
        np.uint8
    )


def candidate(name, cfg, rgb):
    return {
        "id": name,
        "parameters": {key: getattr(cfg, key) for key in PALETTE_KEYS},
        "png": encoded(rgb),
    }


def palette_proofs(job):
    cfg = job.settings
    corrected = background(StageResult("source", job.image), cfg)
    layers = denoise(corrected, cfg)
    region = locate_nebula(layers.artifacts["diffuse"])
    render = prepare_layers(
        corrected.image, layers.artifacts["diffuse"], layers.image, cfg
    )
    stride = max(1, ceil(max(job.crop[2:]) / PROOF_EDGE))
    original = replace(cfg, palette_strength=0)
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

    # Round to the UI's slider steps, so selecting a proof can replay exactly.
    last = base
    for name, strength, radius_scale in PROFILES:
        proposal = replace(
            cfg,
            palette_x=round(region.x, 2),
            palette_y=round(region.y, 2),
            palette_radius=round(min(0.8, max(0.03, region.radius * radius_scale)), 2),
            palette_strength=strength,
        )
        rgb = preview(render, proposal, job.crop, stride)
        # Skip visually indistinguishable proposals rather than offering fake variety.
        changed = np.max(np.abs(rgb.astype(np.int16) - last), axis=0) >= 4
        if np.count_nonzero(changed) < max(8, changed.size * 0.0005):
            continue
        results.append(candidate(name, proposal, rgb))
        last = rgb
    response["status"] = "ready" if len(results) > 1 else "no_effect"
    return response
