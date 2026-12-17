"""Validated stack settings shared by HTTP selection and TOML replay."""

import tomllib
from dataclasses import dataclass

from ..config import Settings
from .models import StackOptions


def parameters(data):
    if not isinstance(data, dict) or set(data) - {"stack", "indices"}:
        raise ValueError("未知堆叠参数")
    raw = data.get("stack", {})
    if not isinstance(raw, dict):
        raise ValueError("无效堆叠参数")
    if type(raw.get("sigma")) in (int, float) and raw["sigma"] == 0:
        raw = dict(raw, sigma=None)
    try:
        return StackOptions(**raw), data.get("indices")
    except TypeError as exc:
        raise ValueError("无效堆叠参数") from exc


@dataclass(frozen=True)
class Recipe:
    digest: str
    options: StackOptions
    indices: list[int]
    rendering: dict

    @classmethod
    def load(cls, path):
        with path.open("rb") as stream:
            data = tomllib.load(stream)
        if (
            type(data.get("version")) is not int
            or data.pop("version") != 1
            or set(data) - {"digest", "indices", "stack", "render"}
            or not {"digest", "indices", "stack"} <= data.keys()
        ):
            raise ValueError("无效配方或版本")
        digest = data.pop("digest")
        render = data.pop("render", {})
        if not isinstance(render, dict):
            raise ValueError("无效暗房参数")
        preset = render.pop("preset", "auto")
        view = render.pop("view", "full")
        if (
            preset not in ("auto", "default", "m42")
            or view not in ("full", "detail", "wide")
            or set(render)
            - {"noise_scale", "stretch", "contrast", "saturation", "stars"}
        ):
            raise ValueError("请检查暗房预设、裁剪与参数")
        Settings(**render)
        options, indices = parameters(data)
        return cls(
            digest, options, indices, dict(preset=preset, view=view, overrides=render)
        )
