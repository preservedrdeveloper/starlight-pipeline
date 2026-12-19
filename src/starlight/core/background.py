"""Robust spatial sky fit, independently per colour plane."""

import numpy as np


def basis(x, y):
    return np.stack(
        [
            np.ones_like(x),
            x,
            y,
            x * x,
            x * y,
            y * y,
            x**3,
            y**3,
            x * x * y,
            x * y * y,
            x**4,
            x**3 * y,
            x * x * y * y,
            x * y**3,
            y**4,
        ],
        axis=-1,
    )


def fit(design, sky):
    # Reweight positive residuals more aggressively to reject stars and nebulosity.
    weights = np.ones_like(sky)
    for _ in range(10):
        root = np.sqrt(weights)
        coeff, _, rank, _ = np.linalg.lstsq(
            design * root[:, None], sky * root, rcond=None
        )
        if rank < design.shape[1]:
            raise ValueError(
                "Sky samples do not constrain the gradient. Shrink the exclusion ellipse."
            )
        residual = sky - design @ coeff
        weights = 1 / (1 + (residual / np.where(residual > 0, 1.25, 2.2)) ** 2)
    return coeff


def subtract_sky(image, exclude, degree=4):
    """Return sky-subtracted float32 RGB planes. Ellipse coordinates are fractional."""
    _, h, w = image.shape
    cx, cy, rx, ry = exclude
    scale = min(1.0, min(h, w) / 2160)
    step = max(5, round(50 * scale))
    border, radius = max(6, round(65 * scale)), max(2, round(23 * scale))
    y, x = np.mgrid[
        border : h - border + step // 10 : step, border : w - border + step // 10 : step
    ]
    use = ((x / w - cx) / rx) ** 2 + ((y / h - cy) / ry) ** 2 >= 1
    x, y = x[use], y[use]
    if x.size < 40:
        raise ValueError("Not enough sky samples outside the exclusion ellipse")
    design = basis(2 * x / w - 1, 2 * y / h - 1)
    if degree == 2:
        design = design[:, :6]
    count = (2 * radius) ** 2
    lo, hi = round(count * 520 / 2116), round(count * 1550 / 2116)
    result = np.empty_like(image, dtype=np.float32)
    for src, dst in zip(image, result):
        samples = np.array(
            [
                np.sort(
                    src[j - radius : j + radius, i - radius : i + radius], axis=None
                )[lo:hi].mean(dtype=np.float64)
                for i, j in zip(x, y)
            ]
        )
        coeff = fit(design, samples)
        if degree == 2:
            coeff = np.pad(coeff, (0, 9))
        # Evaluate in strips to avoid a full 15-channel float64 tensor.
        X = np.arange(w) * 2 / w - 1
        for start in range(0, h, 128):
            end = min(start + 128, h)
            Y = (np.arange(start, end) * 2 / h - 1)[:, None]
            model = sum(
                row[None, :] * Y**k
                for k, row in enumerate(
                    [
                        coeff[0]
                        + X
                        * (coeff[1] + X * (coeff[3] + X * (coeff[6] + X * coeff[10]))),
                        coeff[2] + X * (coeff[4] + X * (coeff[8] + X * coeff[11])),
                        coeff[5] + X * (coeff[9] + X * coeff[12]),
                        coeff[7] + X * coeff[13],
                        np.full_like(X, coeff[14]),
                    ]
                )
            )
            dst[start:end] = src[start:end] - model
    return result
