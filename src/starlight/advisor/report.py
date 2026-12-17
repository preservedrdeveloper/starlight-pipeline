"""Construct the entire outbound payload by allowlist. Never serialize a Frame."""

import re
from dataclasses import replace
from statistics import median

from ..stacking import StackOptions, preview
from .statistics import correlations, events, samples, statistics, windows

OBJECTIVES = ("balanced", "faint_nebula", "sharp_stars")
KEEPS = (1.0, 0.9, 0.8, 0.5)


def context(analysis):
    frame = analysis.candidates[0].frame
    meta = frame.metadata
    target = str(meta.get("OBJECT")).upper().strip().replace(" ", "")
    band = str(meta.get("FILTER")).upper().strip()
    instrument = str(meta.get("INSTRUME")).upper().strip()
    return dict(
        target=target if re.fullmatch(r"(?:M|NGC|IC)[0-9]{1,5}", target) else None,
        filter=band
        if band in ("LP", "IR-CUT", "IRCUT", "CLEAR", "UVIR", "HA", "OIII")
        else None,
        device=instrument
        if instrument in ("SEESTAR S30 PRO", "SEESTAR S30", "SEESTAR S50")
        else None,
        exposure_seconds=meta["EXPTIME"],
        format=frame.pattern or "RGB",
        frames=len(analysis.candidates),
    )


def candidate(plan):
    used = [m for m in plan["frames"] if not m["reason"]]
    return dict(
        keep=plan["options"]["keep"],
        accepted=len(used),
        seconds=plan["seconds"],
        median_input_fwhm=round(median(m["fwhm"] for m in used), 4) if used else None,
        clipping_active=plan["clipping_active"],
    )


def build_report(
    analysis, options=StackOptions(), *, indices=None, objective="balanced"
):
    """Pure metadata operation. No disk reads, pixel operations or HTTP calls."""
    if objective not in OBJECTIVES:
        raise ValueError("未知观测目标")
    plan = preview(analysis, options, indices=indices)
    basis, rows = samples(analysis, plan)
    stats = statistics(rows)
    alerts = events(rows, stats)
    trials = [
        candidate(preview(analysis, replace(options, keep=k), indices=indices))
        for k in KEEPS
    ]
    eligible = [t for t in trials if t["accepted"] >= 2]
    baseline = candidate(plan)
    # At keep < 100%, removing one light can bring a different light into the
    # top fraction. Offer a pure exclusion comparison only at 100%.
    excluded = None
    flagged = {i for alert in alerts for i in alert["indices"]}
    retained = [r["index"] for r in rows if r["selected"] and r["index"] not in flagged]
    if (
        options.keep == 1
        and len(alerts) <= 24
        and options.reference not in flagged
        and 2 <= len(retained) < baseline["accepted"]
    ):
        excluded = candidate(preview(analysis, options, indices=retained))
    suggestion = None
    if eligible and stats["stars"]["n"] >= 8:
        # Compare the least costly keep setting that yields a material improvement
        # in the median *input* width. Never predict the integrated image's SNR.
        minimum_gain, retention = {
            "balanced": (0.05, 0.8),
            "sharp_stars": (0.03, 0.5),
            "faint_nebula": (0.1, 0.9),
        }[objective]
        full = eligible[0]
        suggestion = next(
            (
                t["keep"]
                for t in eligible
                if t["accepted"] >= retention * full["accepted"]
                and t["median_input_fwhm"]
                <= (1 - minimum_gain) * full["median_input_fwhm"]
            ),
            full["keep"],
        )
    return dict(
        schema_version=1,
        observation=context(analysis),
        objective=objective,
        order=basis,
        statistics_scope="available_before_selection",
        statistics=stats,
        spearman=correlations(rows),
        without_flagged=excluded,
        unavailable=[r["index"] for r in rows if not r["available"]],
        time_series=list(windows(rows)),
        anomalies=alerts[:24],
        omitted_events=max(0, len(alerts) - 24),
        configuration=plan["options"],
        current=baseline,
        capabilities={"adjustable": ["keep"], "keep": list(KEEPS)},
        selection_previews=trials,
        local_trial_keep=suggestion,
        experiments=[],
    )
