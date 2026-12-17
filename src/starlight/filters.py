"""All radii are measured in native pixels. Arrays use channel-first order."""

import numpy as np
from scipy.ndimage import uniform_filter1d


def luminance(rgb):
    return 0.38 * rgb[0] + 0.38 * rgb[1] + 0.24 * rgb[2]


def mix(a, b, w):
    return a + (b - a) * w


def ease(x):
    w = np.clip(x, 0, 1)
    return w * w * (3 - 2 * w)


def box(image, radius):
    """Separable box mean with clipped, renormalised windows at each edge."""
    for axis in (1, 0):
        n = image.shape[axis]
        i = np.arange(n)
        width = radius * 2 + 1
        count = np.minimum(i + radius + 1, n) - np.maximum(i - radius, 0)
        image = uniform_filter1d(image, width, axis=axis, mode="constant")
        image *= (width / count).astype(image.dtype).reshape((1, n) if axis else (n, 1))
    return image


def blur(image, radius):
    for _ in range(3):
        image = box(image, radius)
    return image


def smoother(weights, radius):
    density = blur(weights, radius)

    def smooth(plane):
        return blur(plane * weights, radius) / np.maximum(1e-7, density)

    return density, smooth


def robust_weights(residual):
    square = residual * residual
    return 1 / (1 + square * square)


def separate(rgb, noise_scale):
    """Estimate diffuse and fine structure without giving bright stars full weight."""
    light = luminance(rgb)
    surface = blur(np.minimum(light, 45), 5)
    for radius in (8, 6, 4, 3):
        threshold = (11 if radius == 8 else 9.3) * noise_scale
        weights = robust_weights((light - surface) / threshold)
        density, smooth = smoother(weights, radius)
        surface = mix(surface, smooth(light), ease(density * 5))
    weights = robust_weights((light - surface) / (10.2 * noise_scale))
    fine_density, fine = smoother(weights, 2)
    mid_density, mid = smoother(weights, 5)
    _, broad = smoother(weights, 12)
    diffuse, detail = np.empty_like(rgb), np.empty_like(rgb)
    for j, plane in enumerate(rgb):
        diffuse[j] = mix(broad(plane), mid(plane), ease(mid_density * 3.5) * 0.88)
        detail[j] = mix(diffuse[j], fine(plane), ease(fine_density * 2.5))
    return diffuse, detail
