"""Measure and register once. Preview and integrate share the same selection."""

from dataclasses import asdict
from hashlib import sha256
from time import perf_counter

from .integration import integrate
from .models import Analysis, MasterFrame, Progress, Source, StackOptions
from .quality import measure
from .registration import register
from .selection import select
from .session import session


def analyze(sources: list[Source], *, progress: Progress | None = None) -> Analysis:
    """Keep sources available and unchanged for the lifetime of this analysis."""
    notify = progress or (lambda *args: None)
    start = perf_counter()
    frames = session(sources)
    candidates = []
    first = frames[0]
    signature = (
        first.shape,
        first.pattern,
        first.scale,
        first.zero,
        first.metadata,
        first.calibration,
    )
    digest = sha256(repr(signature).encode())
    for i, frame in enumerate(frames, 1):
        digest.update(frame.fingerprint)
        candidates.append(measure(frame, i))
        notify("measure", i, len(frames))
    measured = perf_counter()
    valid = sorted(
        (c for c in candidates if not c.metrics.reason), key=lambda c: -c.metrics.score
    )
    if len(valid) < 2:
        raise ValueError("可用帧不足两张，请检查星点数量、对焦及噪声")
    register(valid, notify)
    return Analysis(
        tuple(candidates),
        valid[0].metrics.index,
        digest.hexdigest(),
        measured - start,
        perf_counter() - measured,
    )


def _plan(analysis, options, indices):
    rows, aligned = select(analysis, options, indices)
    frame = rows[0].frame
    report = dict(
        digest=analysis.digest,
        registration_reference=analysis.reference,
        reference=aligned[0].metrics.index if aligned else None,
        accepted=len(aligned),
        exposure=frame.metadata["EXPTIME"],
        seconds=len(aligned) * frame.metadata["EXPTIME"],
        format=frame.pattern or "RGB",
        calibration_tagged=bool(frame.calibration),
        options=asdict(options),
        clipping_active=options.sigma is not None and len(aligned) >= 5,
        timing=dict(
            measure=analysis.measure_seconds, register=analysis.register_seconds
        ),
        frames=[
            dict(asdict(c.metrics), available=not original.metrics.reason)
            for c, original in zip(rows, analysis.candidates)
        ],
    )
    return report, aligned


def preview(
    analysis: Analysis, options: StackOptions = StackOptions(), *, indices=None
):
    return _plan(analysis, options, indices)[0]


def stack_analyzed(
    analysis: Analysis,
    options: StackOptions = StackOptions(),
    *,
    indices=None,
    progress: Progress | None = None,
) -> MasterFrame:
    report, aligned = _plan(analysis, options, indices)
    if len(aligned) < 2:
        raise ValueError("筛选后至少需要两张可用单帧")
    start = perf_counter()
    image, coverage, rejection = integrate(
        aligned, options, progress or (lambda *args: None)
    )
    report["timing"]["integrate"] = perf_counter() - start
    report.update(
        coverage=[int(coverage.min()), int(coverage.max())],
        rejected=int(rejection.sum()),
    )
    header = aligned[0].frame.metadata
    meta = {
        k: header[k] for k in ("OBJECT", "FILTER", "EXPTIME") if header[k] is not None
    }
    meta.update(STACKCNT=len(aligned), TOTALEXP=report["seconds"])
    # Output pixels are on the selected reference grid, even after rebasing.
    meta.update(aligned[0].frame.wcs)
    return MasterFrame(image, coverage, rejection, meta, report)


def stack(
    sources: list[Source],
    options: StackOptions = StackOptions(),
    *,
    progress: Progress | None = None,
) -> MasterFrame:
    return stack_analyzed(
        analyze(sources, progress=progress), options, progress=progress
    )
