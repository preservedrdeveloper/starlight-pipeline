"""Public contracts for acquisition, integration and the renderer."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Callable

import numpy as np

Source = Path | BinaryIO
Progress = Callable[[str, int, int], None]


@dataclass(frozen=True)
class StackOptions:
    method: str = "weighted"
    sigma: float | None = 4.0
    keep: float = 1.0
    tile: int = 256

    def __post_init__(self):
        if self.method not in ("mean", "weighted"):
            raise ValueError("请选择 mean 或 weighted")
        if self.sigma is not None and not 2 <= self.sigma <= 10:
            raise ValueError("剔除阈值应在 2 到 10 之间")
        if not 0 < self.keep <= 1 or not 16 <= self.tile <= 512:
            raise ValueError("检查保留比例及分块大小")


@dataclass
class FrameMetrics:
    index: int
    stars: int
    fwhm: float
    eccentricity: float
    noise: float
    background: tuple[float, ...]
    score: float = 0.0
    reason: str = ""
    weight: float = 0.0
    matches: int = 0
    rms: float = 0.0
    rotation: float = 0.0
    shift: tuple[float, float] = (0.0, 0.0)


@dataclass
class Frame:
    source: Source
    shape: tuple[int, ...]
    offset: int
    scale: float
    zero: float
    pattern: str
    metadata: dict
    calibration: str


@dataclass
class Candidate:
    frame: Frame
    metrics: FrameMetrics
    points: np.ndarray
    # Inverse mapping, reference xy -> input xy, for sampling.
    inverse: np.ndarray = field(default_factory=lambda: np.eye(3))


@dataclass
class MasterFrame:
    image: np.ndarray
    coverage: np.ndarray
    rejection: np.ndarray
    metadata: dict
    report: dict
