"""Only one tile spans the time axis. Outside the sensor means missing, never zero."""

from math import ceil, isqrt

import numpy as np
from astropy.stats import sigma_clip
from scipy.ndimage import affine_transform

from .models import StackOptions
from .session import pixels


def sample(candidate, x, y, w, h):
    frame = candidate.frame
    height, width = frame.shape[-2:]
    matrix = candidate.inverse
    # Interpolation support plus a one-pixel Bayer halo, in source coordinates.
    corners = (
        np.array(
            [[x, y, 1], [x + w - 1, y, 1], [x, y + h - 1, 1], [x + w - 1, y + h - 1, 1]]
        )
        @ matrix.T
    )
    left, top = np.maximum(0, np.floor(corners[:, :2].min(0)).astype(int) - 2)
    right, bottom = np.minimum(
        [width, height], np.ceil(corners[:, :2].max(0)).astype(int) + 3
    )
    if right <= left + 1 or bottom <= top + 1:
        return np.full((3, h, w), np.nan, np.float32)
    data = pixels(frame, slice(top, bottom), slice(left, right))
    offset = matrix[:2] @ [x, y, 1] - [left, top]
    # SciPy coordinates are (row, column).
    return np.stack(
        [
            affine_transform(
                p,
                matrix[:2, :2][::-1, ::-1],
                offset[::-1],
                output_shape=(h, w),
                order=1,
                cval=np.nan,
                prefilter=False,
            )
            for p in data
        ]
    )


def combine(tile, weights, sigma, noise_floor=0.0):
    """Clip across time. Reject all three channels for a contaminated sample."""
    valid = np.isfinite(tile[:, 0])
    before = valid.sum(axis=0, dtype=np.uint16)
    if sigma is not None and len(tile) >= 5:
        keep = valid.copy()
        for plane in range(3):
            series = np.ma.array(tile[:, plane], mask=~valid)
            # A short series often underestimates the dispersion, even to zero.
            # Bound the rejection interval below by the spatial noise estimate.
            _, lo, hi = sigma_clip(
                series,
                sigma=sigma,
                axis=0,
                maxiters=3,
                stdfunc="mad_std",
                return_bounds=True,
            )
            center = (lo + hi) * 0.5
            radius = np.maximum((hi - lo) * 0.5, sigma * noise_floor)
            keep &= np.abs(tile[:, plane] - center) <= radius
        # Preserve thin edges and avoid holes when per-channel masks disagree.
        valid = np.where((before >= 5) & keep.any(axis=0), keep, valid)
    count = valid.sum(axis=0, dtype=np.uint16)
    total = np.einsum("i,ijk->jk", weights, valid)
    tile.transpose(0, 2, 3, 1)[~valid] = 0
    out = np.einsum("i,ijkl->jkl", weights, tile) / total
    return out, count, before - count


def integrate(aligned, opts: StackOptions, progress):
    ref = aligned[0]
    h, w = ref.frame.shape[-2:]
    output = np.empty((3, h, w), dtype=np.float32)
    coverage = np.empty((h, w), dtype=np.uint16)
    rejected = np.empty_like(coverage)
    weights = np.ones(len(aligned), dtype=float)
    if opts.method == "weighted":
        weights = np.array([c.metrics.noise**-2 for c in aligned])
    weights /= weights.sum()
    # Luma residuals average three channels. Use a conservative RGB floor.
    noise_floor = 1.7 * np.median([c.metrics.noise for c in aligned])
    offsets = []
    for c, weight in zip(aligned, weights):
        c.metrics.weight = float(weight)
        offsets.append(
            (np.array(ref.metrics.background) - c.metrics.background).astype("f")
        )
    # At most 64 MiB for the RGB time cube. Statistics need additional scratch space.
    edge = min(opts.tile, isqrt(64 * 1024**2 // (12 * len(aligned))))
    total = ceil(h / edge) * ceil(w / edge)
    done = 0
    for y in range(0, h, edge):
        for x in range(0, w, edge):
            th, tw = min(h - y, edge), min(w - x, edge)
            tile = np.empty((len(aligned), 3, th, tw), dtype=np.float32)
            for i, c in enumerate(aligned):
                tile[i] = sample(c, x, y, tw, th) + offsets[i][:, None, None]
            rows, cols = np.s_[y : y + th, x : x + tw]
            rgb, used, clipped = combine(tile, weights, opts.sigma, noise_floor)
            output[:, rows, cols] = rgb
            coverage[rows, cols] = used
            rejected[rows, cols] = clipped
            del tile
            done += 1
            progress("integrate", done, total)
    return output, coverage, rejected
