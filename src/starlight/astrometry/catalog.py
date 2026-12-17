"""J2000 catalog subset. See CATALOG.md for sources and data license."""

import csv
import gzip
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

TYPES = {
    "star": "恒星",
    "G": "星系",
    "GGroup": "星系群",
    "GPair": "星系对",
    "GTrpl": "三重星系",
    "GCl": "球状星团",
    "OCl": "疏散星团",
    "*Ass": "星协",
    "Cl+N": "星团与星云",
    "Neb": "星云",
    "HII": "电离氢区",
    "DrkN": "暗星云",
    "EmN": "发射星云",
    "RfN": "反射星云",
    "SNR": "超新星遗迹",
    "PN": "行星状星云",
}
NAMES = {
    "M1": "蟹状星云",
    "M8": "礁湖星云",
    "M13": "武仙座球状星团",
    "M16": "鹰状星云",
    "M17": "欧米伽星云",
    "M20": "三叶星云",
    "M27": "哑铃星云",
    "M31": "仙女座星系",
    "M33": "三角座星系",
    "M42": "猎户座大星云",
    "M43": "德梅兰星云",
    "M44": "蜂巢星团",
    "M45": "昴星团",
    "M51": "涡状星系",
    "M57": "环状星云",
    "M81": "波德星系",
    "M82": "雪茄星系",
    "M97": "猫头鹰星云",
    "M101": "风车星系",
    "M104": "草帽星系",
    "NGC1977": "奔跑者星云",
    "NGC2024": "火焰星云",
    "B033": "马头星云",
    "NGC2237": "玫瑰星云西部",
    "NGC2238": "玫瑰星云",
    "NGC2244": "玫瑰星云中心星团",
    "NGC2246": "玫瑰星云东部",
    "NGC7000": "北美洲星云",
    "IC0434": "马头星云背景",
    "IC1805": "心脏星云",
    "IC1848": "灵魂星云",
    "IC5070": "鹈鹕星云",
    "HIP 11767": "北极星",
    "HIP 21421": "毕宿五",
    "HIP 24436": "参宿七",
    "HIP 24608": "五车二",
    "HIP 25336": "参宿五",
    "HIP 25930": "参宿三",
    "HIP 26311": "参宿二",
    "HIP 26727": "参宿一",
    "HIP 27366": "参宿六",
    "HIP 27989": "参宿四",
    "HIP 32349": "天狼星",
    "HIP 37279": "南河三",
    "HIP 69673": "大角星",
    "HIP 91262": "织女星",
    "HIP 97649": "牛郎星",
    "HIP 102098": "天津四",
    "HIP 26237": "猎户座 42",
    "HIP 26241": "猎户座 ι",
    "HIP 26235": "猎户座 θ²",
    "HIP 26221": "猎户座 θ¹ C",
    "HIP 26268": "猎户座 45",
}


def vectors(coords):
    ra, dec = np.deg2rad(coords).T
    return np.stack(
        [np.cos(ra) * np.cos(dec), np.sin(ra) * np.cos(dec), np.sin(dec)], axis=-1
    )


@lru_cache(maxsize=1)
def load():
    with gzip.open(Path(__file__).with_name("sky.csv.gz"), "rt", encoding="ascii") as f:
        rows = list(csv.reader(f))
    coords = np.array([(float(row[0]), float(row[1])) for row in rows])
    return rows, coords, cKDTree(vectors(coords))


def nearby(footprint):
    """Bound the four corners by a cone in 3-D, including RA wrap and poles."""
    center, *corners = vectors(np.asarray(footprint))
    radius = max(np.linalg.norm(c - center) for c in corners)
    if not 0 < radius < 0.35:
        raise ValueError("Unsupported field size")
    rows, coords, index = load()
    ids = sorted(index.query_ball_point(center, 1.1 * radius))
    return [rows[i] for i in ids], coords[ids]
