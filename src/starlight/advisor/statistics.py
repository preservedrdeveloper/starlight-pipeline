"""Robust summaries of the available lights, independent of the keep slider."""

from datetime import datetime, timezone
from statistics import median

import numpy as np
from scipy.stats import spearmanr


def acquisition_order(analysis):
    times = []
    for c in analysis.candidates:
        raw = c.frame.date_obs.strip()
        if len(raw) < 19 or raw[10] != "T":
            return "input", list(range(len(analysis.candidates)))
        try:
            t = datetime.fromisoformat(raw)
            times.append(t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t)
        except ValueError:
            return "input", list(range(len(analysis.candidates)))
    if len(set(times)) != len(times):
        return "input", list(range(len(times)))
    return "DATE-OBS", sorted(range(len(times)), key=times.__getitem__)


def samples(analysis, plan):
    basis, order = acquisition_order(analysis)
    rows = []
    for i in order:
        m = plan["frames"][i]
        point = dict(index=i + 1, available=m["available"], selected=not m["reason"])
        if m["available"]:
            point.update(
                fwhm=m["fwhm"],
                stars=m["stars"],
                noise=m["noise"],
                background=sum(m["background"]) / 3,
                eccentricity=m["eccentricity"],
            )
            if i + 1 != analysis.reference:
                point["rms"] = m["rms"]
        rows.append(point)
    return basis, rows


def summarize(values):
    if not values:
        return {"n": 0}
    lo, center, hi = map(float, np.percentile(values, [10, 50, 90]))
    mad = median(abs(v - center) for v in values)
    width = len(values) // 4
    trend = None
    if width >= 2:
        first = median(values[:width])
        if first > 0:
            trend = round((median(values[-width:]) / first - 1) * 100, 2)
    return dict(
        n=len(values),
        p10=round(lo, 5),
        median=round(center, 5),
        p90=round(hi, 5),
        mad=round(mad, 5),
        end_vs_start_pct=trend,
    )


METRICS = ("fwhm", "stars", "noise", "background", "eccentricity", "rms")


def statistics(rows):
    return {k: summarize([r[k] for r in rows if k in r]) for k in METRICS}


def windows(rows):
    for start in range(0, len(rows), 10):
        group = rows[start : start + 10]
        medians = {}
        for key in METRICS:
            values = [r[key] for r in group if key in r]
            if values:
                medians[key] = round(median(values), 4)
        yield dict(
            indices=[r["index"] for r in group],
            available=sum(r["available"] for r in group),
            selected=sum(r["selected"] for r in group),
            median=medians,
        )


def events(rows, stats):
    """Flag for inspection only. Require an effect size as well as robust deviation."""
    if stats["stars"]["n"] < 8:
        return []

    def changed(r, key, direction, minimum):
        s = stats[key]
        delta = direction * (r[key] - s["median"])
        return delta >= max(minimum, 3 * 1.4826 * s["mad"]) and delta > 0

    events = []
    for i, r in enumerate(rows):
        if not r["available"]:
            continue
        flags = []
        if changed(
            r,
            "background",
            1,
            max(5 * stats["noise"]["median"], 0.2 * abs(stats["background"]["median"])),
        ) and changed(r, "stars", -1, 0.25 * stats["stars"]["median"]):
            flags.append("bright_sky_fewer_stars")
        if changed(r, "fwhm", 1, 0.2 * stats["fwhm"]["median"]):
            flags.append("wide_stars")
        if changed(r, "eccentricity", 1, 0.15):
            flags.append("elongated_stars")
        if not flags:
            continue
        if events and events[-1]["end"] == i and events[-1]["flags"] == flags:
            events[-1]["end"] = i + 1
        else:
            events.append(dict(start=i + 1, end=i + 1, flags=flags))
    for event in events:
        group = rows[event["start"] - 1 : event["end"]]
        event["indices"] = [r["index"] for r in group]
        event["selected"] = sum(r["selected"] for r in group)
        event["median"] = {
            key: round(median(r[key] for r in group), 4)
            for key in ("background", "stars", "fwhm", "eccentricity")
        }
    return events


def correlations(rows):
    valid = [r for r in rows if r["available"]]
    result = {}
    for a, b in (
        ("stars", "background"),
        ("fwhm", "eccentricity"),
        ("noise", "background"),
    ):
        x, y = [r[a] for r in valid], [r[b] for r in valid]
        if len(x) >= 8 and len(set(x)) > 1 and len(set(y)) > 1:
            result[a + "_" + b] = round(float(spearmanr(x, y).statistic), 4)
    return result
