"""Produce a reproducible offline exercise from synthetic lights, no network or API key."""

import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from astropy.io import fits
from stack_fixture import lights

from starlight.advisor import build_report
from starlight.diagnostics.analysis import detect_stars
from starlight.stacking import analyze, stack_analyzed


def sequence(root):
    files = lights(root, 30, moving=False)
    for index, path in enumerate(files, 1):
        with fits.open(path, mode="update") as hdus:
            hdu = hdus[0]
            hdu.header["DATE-OBS"] = (
                datetime(2026, 1, 1) + timedelta(seconds=10 * index)
            ).isoformat()
            # Suppress the fainter synthetic stars and raise the sky in four frames.
            if 13 <= index <= 16:
                signal = hdu.data.astype(float) - (1200 + 15 * (index - 1))
                rng = np.random.default_rng(index)
                hdu.data = np.clip(
                    2400 + 0.040 * signal + rng.normal(0, 6, signal.shape), 0, 65535
                ).astype("uint16")
    return files


def main():
    Path("out").mkdir(exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="simulated-", dir="out"))
    analysis = analyze(sequence(root))
    report = build_report(analysis)
    flagged = {i for a in report["anomalies"] for i in a["indices"]}
    plans = {"all_available": None}
    if report["without_flagged"]:
        plans["without_flagged"] = [
            c.metrics.index
            for c in analysis.candidates
            if c.metrics.index not in flagged
        ]
    for name, indices in plans.items():
        master = stack_analyzed(analysis, indices=indices)
        # This strip is known to be clear only for this synthetic star field.
        report["experiments"].append(
            dict(
                plan=name,
                seconds=master.report["seconds"],
                reference=master.report["reference"],
                stars=detect_stars(master.image)["count"],
                sky_red_std_adu=round(float(np.std(master.image[0, 2:9, 10:-10])), 4),
            )
        )
    (root / "observation.json").write_text(
        json.dumps(report, indent=2), encoding="utf8"
    )
    print(f"模拟观测 · 在单帧堆叠中打开 {root} 下的 30 个 .fit 文件")
    print("可用帧", report["statistics"]["stars"]["n"], "异常", report["anomalies"])
    print("未配准", report["unavailable"])
    print("合成实测", report["experiments"])


if __name__ == "__main__":
    main()
