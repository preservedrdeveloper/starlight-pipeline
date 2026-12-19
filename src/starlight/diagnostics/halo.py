"""Descriptive stellar-halo measurements, never automatic dust removal."""

import numpy as np

from ..core.filters import luminance


def measure_halos(corrected, points):
    """Measure normalized outer-wing flux for isolated usable stars.

    Annulus measurements can include real reflection dust, optical scatter or
    neighboring nebulosity. This is a diagnostic, not a physical classifier.
    """
    light = luminance(corrected)
    height, width = light.shape
    xy = np.asarray(points, dtype=float).reshape(-1, 2)
    yy, xx = np.mgrid[-14:15, -14:15]
    r = np.hypot(xx, yy)
    core = r <= 2
    wing = (r >= 5) & (r <= 9)
    sky = (r >= 11) & (r <= 14)
    results = []
    for x, y in xy[:80]:
        ix, iy = round(x), round(y)
        if not (14 <= ix < width - 14 and 14 <= iy < height - 14):
            continue
        # A close neighbor invalidates this radial measurement.
        distances = np.hypot(xy[:, 0] - x, xy[:, 1] - y)
        if np.count_nonzero(distances < 20) != 1:
            continue
        patch = light[iy - 14 : iy + 15, ix - 14 : ix + 15]
        baseline = float(np.median(patch[sky]))
        peak = float(np.max(patch[core]) - baseline)
        noise = 1.4826 * float(np.median(np.abs(patch[sky] - baseline)))
        if peak <= max(1e-5, 20 * noise):
            continue
        ratio = max(0.0, float(np.median(patch[wing]) - baseline)) / peak
        results.append(
            {"x": float(x), "y": float(y), "wing_peak_ratio": round(ratio, 5)}
        )
    return {
        "sample_count": len(results),
        "median_wing_peak_ratio": round(
            float(np.median([s["wing_peak_ratio"] for s in results])), 5
        )
        if results
        else None,
        "stars": sorted(results, key=lambda s: -s["wing_peak_ratio"])[:5],
        "method": "median 5–9 px wing / core peak; local 11–14 px sky",
        "warning": "May contain real reflection dust; no halo subtraction applied.",
    }
