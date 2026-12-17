"""Fit a rigid transform to independently verified, one-to-one star pairs."""

import astroalign
import numpy as np
from scipy.spatial import cKDTree

from .models import Candidate


def rigid(source, target):
    center = source.mean(axis=0)
    dest = target.mean(axis=0)
    u, _, vh = np.linalg.svd((source - center).T @ (target - dest))
    rotation = vh.T @ u.T
    if np.linalg.det(rotation) < 0:
        raise ValueError("反射变换无效")
    matrix = np.eye(3)
    matrix[:2, :2] = rotation
    matrix[:2, 2] = dest - rotation @ center
    return matrix


def match(source, target):
    guess, _ = astroalign.find_transform(source, target, max_control_points=80)
    if not 0.98 < guess.scale < 1.02:
        raise ValueError("图像比例不一致")
    matrix = guess.params
    tree = cKDTree(target)
    required = max(6, int(np.ceil(0.2 * min(len(source), len(target)))))
    for tolerance in (3, 1.5, 1):
        projected = source @ matrix[:2, :2].T + matrix[:2, 2]
        distance, idx = tree.query(projected)
        mutual = cKDTree(projected).query(target)[1][idx] == np.arange(len(source))
        use = mutual & (distance < tolerance)
        if use.sum() < required:
            raise ValueError("可靠匹配不足")
        src, dst = source[use], target[idx[use]]
        matrix = rigid(src, dst)
    errors = src @ matrix[:2, :2].T + matrix[:2, 2] - dst
    rms = float(np.sqrt(np.mean(np.sum(errors**2, axis=1))))
    if not rms < 0.8:
        raise ValueError("配准误差过高")
    return matrix, len(src), rms


def register(selected: list[Candidate], progress):
    reference = selected[0]
    reference.metrics.matches = len(reference.points)
    aligned = [reference]
    progress("register", 1, len(selected))
    for i, c in enumerate(selected[1:], 2):
        m = c.metrics
        try:
            matrix, m.matches, m.rms = match(c.points, reference.points)
            c.inverse = np.linalg.inv(matrix)
            m.rotation = float(np.degrees(np.arctan2(matrix[1, 0], matrix[0, 0])))
            m.shift = tuple(map(float, matrix[:2, 2]))
            aligned.append(c)
        except (astroalign.MaxIterError, ValueError, np.linalg.LinAlgError, IndexError):
            m.reason = "配准失败或匹配不可靠"
        progress("register", i, len(selected))
    if len(aligned) < 2:
        raise ValueError("成功配准的单帧不足两张，请检查目标和取景范围")
    return aligned
