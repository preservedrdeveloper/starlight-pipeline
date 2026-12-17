"""Diagnostics only. No measurement here changes rendered pixels."""

import warnings

import numpy as np
from astropy.stats import mad_std
from photutils.detection import DAOStarFinder
from photutils.utils.exceptions import NoDetectionsWarning

from ..core.filters import box, luminance


def histogram(rgb, bits):
    """256 bins per channel. Count endpoints exactly, not entire end bins."""
    limit = 2**bits - 1
    return {
        "bits": bits,
        "bins": [
            np.histogram(plane, bins=256, range=(0, limit + 1))[0].tolist()
            for plane in rgb
        ],
        "low": [int(np.count_nonzero(p <= 0)) for p in rgb],
        "high": [int(np.count_nonzero(p >= limit)) for p in rgb],
    }


def detect_stars(corrected, *, fwhm=3.0, threshold_sigma=5.0, limit=250):
    """Find candidate centroids on native, sky-subtracted luminance (x,y in pixels)."""
    light = luminance(corrected)
    residual = light - box(light, 5)
    sigma = float(mad_std(residual[::2, ::2]))
    result = {
        "count": 0,
        "points": [],
        "sigma": round(sigma, 3),
        "method": "DAOStarFinder",
        "fwhm": fwhm,
        "threshold": threshold_sigma,
    }
    threshold = threshold_sigma * max(sigma, 1e-5)
    if residual.max() <= threshold:
        return result
    finder = DAOStarFinder(threshold=threshold, fwhm=fwhm, exclude_border=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NoDetectionsWarning)
        stars = finder(residual)
    if stars is None:
        return result

    # Photutils 3 added underscores to the centroid column names.
    def column(axis):
        key = axis + "_centroid"
        return np.asarray(stars[key if key in stars.colnames else axis + "centroid"])

    points = np.column_stack((column("x"), column("y"), stars["peak"]))
    points = points[np.isfinite(points).all(axis=1)]
    result["count"] = len(points)
    brightest = np.argsort(-points[:, 2])[:limit]
    result["points"] = points[brightest, :2].round(2).tolist()
    return result
