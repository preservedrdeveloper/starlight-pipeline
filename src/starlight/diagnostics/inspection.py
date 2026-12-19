"""Turn a pipeline run into small diagnostic views plus the original export bytes."""

from dataclasses import asdict
from io import BytesIO
from math import ceil, isfinite

import numpy as np

from ..astrometry.identify import identify
from ..image_io import encode_png
from ..pipeline import RenderJob, StageResult
from ..profiles import available
from .analysis import detect_stars, histogram
from .halo import measure_halos
from .tone import estimate_regions, measure_tone


def encoded(rgb):
    stream = BytesIO()
    encode_png(stream, rgb)
    return stream.getvalue()


def describe(meta, width, height, preset, crop):
    def number(key):
        value = meta.get(key)
        return (
            value
            if isinstance(value, (int, float)) and isfinite(value) and value > 0
            else 0
        )

    return dict(
        w=width,
        h=height,
        crop_x=crop[0],
        crop_y=crop[1],
        width=crop[2],
        height=crop[3],
        preset=preset,
        float32=bool(meta.get("float32")),
        object=str(meta.get("OBJECT") or "未命名目标").strip()[:80],
        frames=number("STACKCNT"),
        exposure=number("EXPTIME"),
        seconds=number("TOTALEXP"),
    )


def inspect_job(job: RenderJob):
    """Keep PNG bytes for transport adapters. Avoid retaining full-sized stage arrays."""
    _, height, width = job.image.shape
    _, _, w, h = job.crop
    stride = ceil(max(w, h) / 1440)
    views = {}
    report = {
        "views": views,
        "info": describe(job.metadata, width, height, job.preset, job.crop),
    }

    report["info"]["profile"] = asdict(job.profile) if job.profile else None
    report["info"]["profiles"] = available(width, height)
    report["info"]["settings"] = asdict(job.settings)
    report["info"]["color_calibration"] = "native_rgb_unverified"
    source = job.region(job.image)[:, ::stride, ::stride]
    black = np.median(source, axis=(1, 2), keepdims=True)

    tone_regions = None

    def observe(stage: StageResult):
        nonlocal tone_regions
        data = job.region(stage.image)
        if stage.name == "final":
            # The browser displays and saves the very same RGB16 PNG.
            display = data
            stats = histogram(data, 16)
        else:
            sampled = data[:, ::stride, ::stride]
            if stage.name == "source":
                sampled = sampled - black
                report["input"] = histogram(np.clip(data, 0, 65535), 16)
            if stage.name == "corrected":
                tone_regions = estimate_regions(data)
                report["stars"] = detect_stars(data)
                report["sky"] = identify(
                    job.metadata, job.crop, report["stars"]["points"]
                )
                if job.settings.tone_model == "broadband":
                    report["info"]["halo"] = measure_halos(
                        data, report["stars"]["points"]
                    )
                # Subtraction at sampled coordinates recovers the fitted model.
                model = source - sampled
                lo, hi = np.percentile(model, [1, 99])
                sky = np.clip(
                    (model - lo) * 255 / max(1.0, float(hi - lo)), 0, 255
                ).astype("uint8")
                views["sky"] = {
                    "png": encoded(sky),
                    "stats": histogram(sky, 8),
                    "ms": 0,
                    "range": [round(float(lo), 1), round(float(hi), 1)],
                }
            display = np.clip(14 + 24 * np.arcsinh(sampled / 18), 0, 255).astype(
                "uint8"
            )
            stats = histogram(display, 8)
        views[stage.name] = {
            "png": encoded(display),
            "stats": stats,
            "ms": stage.elapsed_ms,
        }
        if stage.name == "final" and tone_regions is not None:
            views["final"]["tone"] = measure_tone(
                data, tone_regions, job.settings.black
            )

    job.render(observe=observe)
    return report
