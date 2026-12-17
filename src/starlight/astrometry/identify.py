"""Use the measured image to check the header. No network or pixel changes."""

from math import ceil, pi, sqrt

import numpy as np
from astropy.wcs import WCS
from scipy.spatial import cKDTree

from .catalog import NAMES, TYPES, nearby
from .coordinates import sky_header

TOLERANCE = 2.0


def _project(header, crop):
    x, y, w, h = crop
    wcs = WCS(header, naxis=2, fix=False)
    scale = np.linalg.svd(wcs.pixel_scale_matrix, compute_uv=False)
    if scale.min() <= 0 or scale.max() > scale.min() * 10:
        raise ValueError("Invalid WCS scale")
    corners = np.array([[0.5, 0.5], [0, 0], [1, 0], [0, 1], [1, 1]]) * [w, h] + [
        x - 0.5,
        y - 0.5,
    ]
    sky = wcs.all_pix2world(corners, 0)
    if not np.isfinite(sky).all():
        raise ValueError("Invalid footprint")
    rows, coords = nearby(sky)
    if not rows:
        return []
    xy = wcs.all_world2pix(coords, 0, quiet=True)
    # SIP inversions may return a finite but divergent last iterate.
    back = wcs.all_pix2world(xy, 0)
    error = np.abs((back - coords + 180) % 360 - 180)
    valid = np.all(error < 1e-6, axis=1)
    xy -= [x, y]
    valid &= np.all((xy >= -0.5) & (xy < [w - 0.5, h - 0.5]), axis=1)
    result = []
    for i in np.flatnonzero(valid):
        ra, dec, kind, code, mag = rows[i]
        result.append(
            dict(
                id=code,
                name=NAMES.get(code, ""),
                kind=TYPES[kind],
                ra=float(ra),
                dec=float(dec),
                mag=float(mag) if mag else None,
                x=round(float(xy[i, 0]), 3),
                y=round(float(xy[i, 1]), 3),
            )
        )
    return result


def _match(stars, points):
    """Skip ambiguous associations in both directions, including unresolved pairs."""
    if not stars or not points:
        return []
    tree = cKDTree(points)
    candidates = tree.query_ball_point([(s["x"], s["y"]) for s in stars], TOLERANCE)
    counts = np.bincount(
        [n for group in candidates for n in group], minlength=len(points)
    )
    result = []
    for item, group in zip(stars, candidates):
        if len(group) != 1 or counts[group[0]] != 1:
            continue
        x, y = points[group[0]]
        delta = np.hypot(item["x"] - x, item["y"] - y)
        result.append(dict(item, x=x, y=y, residual=round(float(delta), 3)))
    return result


def identify(metadata, crop, points):
    """Project only catalog centers. Never infer a detection from OBJECT."""
    empty = dict(objects=[], matched=0)
    header = sky_header(metadata)
    if not header:
        return dict(empty, status="invalid" if "CTYPE1" in metadata else "missing")
    try:
        with np.errstate(all="ignore"):
            objects = _project(header, crop)
    except (ValueError, TypeError, OverflowError, RuntimeError, np.linalg.LinAlgError):
        return dict(empty, status="invalid")
    stars = [o for o in objects if o["kind"] == "恒星"]
    matched = _match(stars, points)
    # Require independent support above expected accidental overlaps.
    expected = len(stars) * len(points) * pi * TOLERANCE**2 / (crop[2] * crop[3])
    minimum = max(3, ceil(expected + 4 * sqrt(expected)))
    if len(matched) < minimum:
        return dict(status="unverified", objects=[], matched=len(matched))
    deep = [o for o in objects if o["kind"] != "恒星"]

    def priority(o):
        return (not o["name"], o["mag"] if o["mag"] is not None else 99, o["id"])

    deep.sort(key=priority)
    matched.sort(key=priority)
    return dict(
        status="verified",
        matched=len(matched),
        deep=len(deep),
        median=round(float(np.median([o["residual"] for o in matched])), 3),
        objects=deep[:80] + matched[:80],
    )
