"""One rendering path for command line, local preview and 16-bit export."""

from collections.abc import Callable
from dataclasses import dataclass, field
from time import perf_counter

import numpy as np

from ..config import Settings
from .background import subtract_sky
from .filters import separate
from .render import render


@dataclass
class StageResult:
    """Borrowed arrays. Observers should consume them immediately, without edits."""

    name: str
    image: np.ndarray
    artifacts: dict[str, np.ndarray] = field(default_factory=dict)
    elapsed_ms: float = 0.0


def background(source: StageResult, cfg: Settings) -> StageResult:
    corrected = subtract_sky(source.image, cfg.exclude, cfg.background_degree)
    return StageResult("corrected", corrected)


def denoise(sky: StageResult, cfg: Settings) -> StageResult:
    diffuse, detail = separate(sky.image, cfg.noise_scale)
    return StageResult("denoised", detail, {"diffuse": diffuse, "corrected": sky.image})


def finish(layers: StageResult, cfg: Settings) -> StageResult:
    rgb = render(
        layers.artifacts["corrected"], layers.artifacts["diffuse"], layers.image, cfg
    )
    return StageResult("final", rgb)


Stage = Callable[[StageResult, Settings], StageResult]
STAGES: tuple[Stage, ...] = (background, denoise, finish)


def process(
    image: np.ndarray,
    settings: Settings,
    *,
    observe: Callable[[StageResult], None] | None = None,
) -> np.ndarray:
    """Run stages at sensor resolution. Do not keep a history of full-sized arrays."""
    current = StageResult("source", image)
    if observe:
        observe(current)
    for step in STAGES:
        start = perf_counter()
        current = step(current, settings)
        current.elapsed_ms = round((perf_counter() - start) * 1000, 2)
        if observe:
            observe(current)
    return current.image
