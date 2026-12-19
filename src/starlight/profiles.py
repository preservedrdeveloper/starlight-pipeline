"""Target-aware rendering policies. Catalog identity and header labels are distinct."""

import re
from dataclasses import asdict, dataclass

from .config import Settings, load_settings

M42_SIZE = (2160, 3840)
PROFILES = {
    "default": Settings(),
    "emission": Settings(background_degree=2, exclude=(0.5, 0.5, 0.34, 0.34)),
    "reflection": Settings(
        background_degree=2,
        tone_model="broadband",
        stretch=4.5,
        contrast=0.7,
        saturation=1.1,
        stars=0.8,
        noise_scale=1.15,
        black=(10, 10, 10),
        exclude=(0.5, 0.5, 0.44, 0.42),
    ),
    "galaxy": Settings(
        background_degree=2,
        tone_model="broadband",
        stretch=6.0,
        contrast=1.2,
        saturation=1.0,
        stars=0.85,
        noise_scale=1.0,
        black=(10, 10, 10),
        exclude=(0.5, 0.5, 0.36, 0.38),
    ),
    "cluster": Settings(
        background_degree=2,
        tone_model="broadband",
        stretch=9.0,
        contrast=0.3,
        saturation=1.0,
        stars=1.0,
        noise_scale=1.0,
        black=(10, 10, 10),
        exclude=(0.5, 0.5, 0.3, 0.3),
    ),
}
BUILTIN_PRESETS = frozenset({"auto", "m42", *PROFILES})

# Catalog classifications describe objects, not necessarily the surrounding cloud.
# M45 and the Rosette's central cluster are deliberate field-level overrides.
TARGETS = {
    **dict.fromkeys(
        ("M45", "NGC1432", "NGC1435", "M78", "NGC2068", "NGC1977", "IC2118", "NGC2245"),
        "reflection",
    ),
    **dict.fromkeys(
        (
            "M42",
            "M43",
            "M8",
            "M16",
            "M17",
            "M20",
            "M27",
            "M57",
            "M1",
            "NGC2237",
            "NGC2238",
            "NGC2239",
            "NGC2244",
            "NGC2246",
            "NGC7000",
            "NGC2024",
            "IC434",
            "IC1805",
            "IC1848",
            "IC5070",
        ),
        "emission",
    ),
    **dict.fromkeys(
        ("M31", "M33", "M51", "M81", "M82", "M101", "M104", "M32", "M110"), "galaxy"
    ),
    **dict.fromkeys(("M13", "M44", "M3", "M5", "M35", "M36", "M37", "M38"), "cluster"),
}
KINDS = {
    "反射星云": "reflection",
    "发射星云": "emission",
    "电离氢区": "emission",
    "行星状星云": "emission",
    "超新星遗迹": "emission",
    "星系": "galaxy",
    "星系群": "galaxy",
    "星系对": "galaxy",
    "三重星系": "galaxy",
    "疏散星团": "cluster",
    "球状星团": "cluster",
    "星协": "cluster",
}
ALIASES = {
    "PLEIADES": "M45",
    "昴星团": "M45",
    "ORIONNEBULA": "M42",
    "ROSETTENEBULA": "NGC2244",
    "ANDROMEDAGALAXY": "M31",
}


def canonical(value):
    key = re.sub(r"[\s_-]+", "", str(value or "").upper())
    key = ALIASES.get(key, key)
    match = re.fullmatch(r"(M|NGC|IC)0*(\d+)", key)
    return match[1] + str(int(match[2])) if match else key


@dataclass(frozen=True)
class Selection:
    requested: str
    effective: str
    source: str
    target: str = ""
    wcs_status: str = "not_checked"


def settings_for(name):
    return load_settings("m42") if name == "m42" else PROFILES[name]


def available(width, height):
    names = list(PROFILES)
    if (width, height) == M42_SIZE:
        names.append("m42")
    return {name: asdict(settings_for(name)) for name in names}


def choose(metadata, image, identified=None):
    """Prefer a verified, central catalog object. Header-only is a labeled fallback."""
    _, height, width = image.shape
    label = canonical(metadata.get("OBJECT"))
    if identified is None:
        # Keep the optional diagnostic dependencies out of basic CLI imports.
        from .astrometry.coordinates import sky_header

        if sky_header(metadata):
            from .astrometry.identify import identify
            from .diagnostics.analysis import detect_stars

            identified = identify(
                metadata, (0, 0, width, height), detect_stars(image)["points"]
            )
        else:
            identified = {"status": "invalid" if "CTYPE1" in metadata else "missing"}
    status = identified["status"]

    def selected(profile, target, source):
        if target == "M42" and (width, height) == M42_SIZE:
            profile = "m42"
        return Selection("auto", profile, source, target, status)

    if status == "verified":
        candidates = []
        for obj in identified.get("objects", []):
            key = canonical(obj["id"])
            if obj["kind"] == "恒星":
                continue
            profile = TARGETS.get(key) or KINDS.get(obj["kind"])
            distance = (
                ((obj["x"] + 0.5) / width - 0.5) ** 2
                + ((obj["y"] + 0.5) / height - 0.5) ** 2
            ) ** 0.5
            if profile and distance <= 0.28:
                candidates.append((key, profile, distance))
        if candidates:
            # An explicit label is accepted only if present centrally in the verified field.
            match = next((c for c in candidates if c[0] == label), None)
            key, profile, _ = match or min(candidates, key=lambda c: (c[2], c[0]))
            return selected(profile, key, "verified_catalog")
        return selected("default", "", "fallback")
    if label in TARGETS:
        return selected(TARGETS[label], label, "header_label")
    return selected("default", "", "fallback")
