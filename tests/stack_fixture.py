"""Known positions and flux. No real observations in tests."""

import numpy as np
from astropy.io import fits
from scipy.ndimage import gaussian_filter


def lights(root, n=8, *, bayer=False, shape=(180, 224), moving=True, noise=6):
    rng = np.random.default_rng(1404)
    h, w = shape
    pts = rng.uniform([16, 16], [w - 16, h - 16], size=(max(45, h * w // 12000), 2))
    flux = rng.uniform(3500, 19500, len(pts))
    files = []
    for k in range(n):
        theta = np.deg2rad(k * 0.52) if moving else 0.0
        c, s = np.cos(theta), np.sin(theta)
        xy = pts @ [[c, s], [-s, c]] + ([k * 0.3, k * 0.15] if moving else [0, 0])
        data = np.zeros(shape, np.float32)
        i, j = xy.astype(int).T
        for dx in (0, 1):
            for dy in (0, 1):
                v = flux * (1 - abs(xy[:, 0] - i - dx)) * (1 - abs(xy[:, 1] - j - dy))
                ok = (i >= 0) & (i + 1 < w) & (j >= 0) & (j + 1 < h)
                np.add.at(data, (j[ok] + dy, i[ok] + dx), v[ok])
        data = gaussian_filter(data, 1.45)
        rgb = (
            1200
            + k * 15
            + np.stack([data * 0.8, data, data * 0.6])
            + rng.normal(0, noise, (3, h, w))
        )
        hdr = fits.Header(dict(OBJECT="Test", EXPTIME=10, FILTER="LP", SITELAT=42.0))
        if bayer:
            hdr["BAYERPAT"] = "RGGB"
            a = rgb[1].copy()
            a[::2, ::2] = rgb[0, ::2, ::2]
            a[1::2, 1::2] = rgb[2, 1::2, 1::2]
            rgb = a
        path = root / f"light-{k:03d}.fit"
        fits.writeto(path, rgb.round().astype("uint16"), hdr)
        files.append(path)
    return files
