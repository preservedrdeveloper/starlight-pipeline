"""The public rendering entry point used by both CLI and HTTP clients."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import BinaryIO

import numpy as np

from .config import Settings, load_settings
from .core import STAGES, Stage, StageResult, process
from .image_io import read_frame
from .profiles import BUILTIN_PRESETS, M42_SIZE, Selection, choose, settings_for

__all__ = [
    "BUILTIN_PRESETS",
    "STAGES",
    "Stage",
    "StageResult",
    "process",
    "RenderJob",
    "prepare",
    "prepare_rgb",
]

Crop = tuple[int, int, int, int]


@dataclass(frozen=True)
class RenderJob:
    """One validated input and view. Always fit the sky on the full sensor."""

    image: np.ndarray
    metadata: dict
    preset: str
    settings: Settings
    crop: Crop
    profile: Selection | None = None

    def region(self, rgb: np.ndarray) -> np.ndarray:
        x, y, width, height = self.crop
        return rgb[:, y : y + height, x : x + width]

    def render(
        self, *, observe: Callable[[StageResult], None] | None = None
    ) -> np.ndarray:
        return self.region(process(self.image, self.settings, observe=observe))


def prepare(
    source: Path | BinaryIO,
    *,
    preset: str | Path = "default",
    view: str = "full",
    overrides: Mapping[str, float | str] | None = None,
    max_pixels: int | None = None,
) -> RenderJob:
    """Only a trusted caller (CLI) may explicitly pass a Path for a custom preset."""
    image, metadata = read_frame(source, max_pixels=max_pixels)
    return prepare_rgb(image, metadata, preset=preset, view=view, overrides=overrides)


def prepare_rgb(
    image: np.ndarray,
    metadata: dict,
    *,
    preset: str | Path = "default",
    view: str = "full",
    overrides: Mapping[str, float | str] | None = None,
) -> RenderJob:
    """Accept a linear MasterFrame directly without a FITS write/read cycle."""
    if (
        image.ndim != 3
        or image.shape[0] != 3
        or image.dtype != np.float32
        or not np.isfinite(image).all()
    ):
        raise ValueError("Expected finite channel-first float32 RGB")
    _, height, width = image.shape
    if isinstance(preset, Path):
        settings = load_settings(preset)
        selection = Selection("custom", "custom", "manual")
    elif preset in BUILTIN_PRESETS:
        selection = (
            choose(metadata, image)
            if preset == "auto"
            else Selection(preset, preset, "manual")
        )
        if selection.effective == "m42" and (width, height) != M42_SIZE:
            raise ValueError(
                "m42 expects 2160 x 3840. Use a custom TOML or omit --preset."
            )
        settings = settings_for(selection.effective)
    else:
        raise ValueError("Unknown preset")
    if overrides:
        settings = replace(settings, **overrides)
    crop = settings.crop(view, width, height)
    return RenderJob(image, metadata, selection.effective, settings, crop, selection)
