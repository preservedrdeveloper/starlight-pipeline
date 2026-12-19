import tomllib
from dataclasses import dataclass, field
from math import isfinite
from pathlib import Path

PALETTE_TARGETS = ("blue", "cyan", "violet", "gold")
PALETTE_MODELS = ("legacy", "display")
STRING_KNOBS = frozenset({"palette_target", "palette_model"})

RENDER_KNOBS = frozenset(
    {
        "stretch",
        "contrast",
        "noise_scale",
        "saturation",
        "stars",
        "palette_strength",
        "palette_x",
        "palette_y",
        "palette_radius",
        "palette_target",
        "palette_model",
        "palette_gain",
        "palette_hue",
        "palette_chroma",
    }
)


def valid(x, lo, hi):
    return type(x) in (int, float) and isfinite(x) and lo <= x <= hi


@dataclass(frozen=True)
class Settings:
    background_degree: int = 4
    tone_model: str = "legacy"
    exclude: tuple = (0.5, 0.5, 0.32, 0.28)
    stretch: float = 7.2
    contrast: float = 1.0
    highlights: float = 1.0
    stars: float = 1.0
    noise_scale: float = 1.0
    saturation: float = 1.0
    balance: tuple = (1.0, 1.0, 1.0)
    black: tuple = (10, 13, 20)
    views: dict = field(default_factory=dict)
    palette_strength: float = 0.0
    palette_x: float = 0.5
    palette_y: float = 0.5
    palette_radius: float = 0.18
    palette_target: str = "blue"
    # The default preserves existing recipes; new web proofs explicitly use display.
    palette_model: str = "legacy"
    palette_gain: float = 1.0
    palette_hue: float = 0.0
    palette_chroma: float = 0.6

    def __post_init__(self):
        if type(self.background_degree) is not int or self.background_degree not in (
            2,
            4,
        ):
            raise ValueError("background_degree must be 2 or 4")
        if self.tone_model not in ("legacy", "broadband"):
            raise ValueError("Unknown tone_model")
        if self.tone_model == "broadband" and (
            self.palette_strength or self.palette_gain != 1
        ):
            raise ValueError(
                "Simulated emission palette requires an emission or generic profile"
            )
        if self.palette_model not in PALETTE_MODELS:
            raise ValueError("Unknown palette_model")
        if self.palette_target not in PALETTE_TARGETS:
            raise ValueError("Unknown palette_target")
        for name, lo, hi in [
            ("stretch", 0.1, 1000),
            ("contrast", 0, 3),
            ("highlights", 0, 2),
            ("stars", 0, 3),
            ("noise_scale", 0.1, 10),
            ("saturation", 0, 2),
            ("palette_strength", 0, 1),
            ("palette_gain", 1, 3.5),
            ("palette_hue", -35, 35),
            ("palette_chroma", 0, 1.2),
            ("palette_x", 0, 1),
            ("palette_y", 0, 1),
            ("palette_radius", 0.03, 0.8),
        ]:
            if not valid(getattr(self, name), lo, hi):
                raise ValueError(f"{name} must be in [{lo}, {hi}]")
        for name, n, lo, hi in [
            ("balance", 3, 0.01, 5),
            ("black", 3, 0, 255),
            ("exclude", 4, 0, 1),
        ]:
            v = getattr(self, name)
            if (
                not isinstance(v, (list, tuple))
                or len(v) != n
                or not all(valid(i, lo, hi) for i in v)
            ):
                raise ValueError(f"Invalid {name} array")
        if min(self.exclude[2:]) <= 0 or not isinstance(self.views, dict):
            raise ValueError("Expected positive ellipse radii and a views table")

    def crop(self, view, width, height):
        if view == "full":
            return 0, 0, width, height
        v = self.views.get(view)
        if (
            not isinstance(v, (tuple, list))
            or len(v) != 4
            or not all(type(i) is int for i in v)
        ):
            raise ValueError(f"Unknown or invalid view {view!r}")
        x, y, w, h = v
        if min(x, y) < 0 or min(w, h) < 1 or x + w > width or y + h > height:
            raise ValueError("Crop outside the image. Use full or edit the view.")
        return tuple(v)


def load_settings(name):
    if name is None:
        return Settings()
    path = Path(__file__).with_name("m42.toml") if name == "m42" else Path(name)
    with path.open("rb") as stream:
        args = tomllib.load(stream)
    try:
        return Settings(**args)
    except TypeError as e:
        raise ValueError(f"Invalid config: {e}") from e
