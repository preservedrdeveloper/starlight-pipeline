"""Orchestrate one homogeneous observing session. No web or display dependencies."""

from dataclasses import asdict
from time import perf_counter

from .integration import integrate
from .models import MasterFrame, Progress, Source, StackOptions
from .quality import measure, select
from .registration import register
from .session import session


def stack(
    sources: list[Source],
    options: StackOptions = StackOptions(),
    *,
    progress: Progress | None = None,
) -> MasterFrame:
    notify = progress or (lambda *args: None)
    start = perf_counter()
    frames = session(sources)
    candidates = []
    for i, frame in enumerate(frames, 1):
        candidates.append(measure(frame, i))
        notify("measure", i, len(frames))
    measured = perf_counter()
    selected = select(candidates, options.keep)
    aligned = register(selected, notify)
    registered = perf_counter()
    image, coverage, rejection = integrate(aligned, options, notify)
    end = perf_counter()
    ref = aligned[0]
    meta = {
        k: ref.frame.metadata[k]
        for k in ("OBJECT", "FILTER", "EXPTIME")
        if ref.frame.metadata[k] is not None
    }
    meta.update(STACKCNT=len(aligned), TOTALEXP=len(aligned) * meta["EXPTIME"])
    report = dict(
        reference=ref.metrics.index,
        accepted=len(aligned),
        seconds=meta["TOTALEXP"],
        format=ref.frame.pattern or "RGB",
        calibration_tagged=bool(ref.frame.calibration),
        options=asdict(options),
        clipping_active=options.sigma is not None and len(aligned) >= 5,
        coverage=[int(coverage.min()), int(coverage.max())],
        rejected=int(rejection.sum()),
        timing=dict(
            measure=measured - start,
            register=registered - measured,
            integrate=end - registered,
        ),
        frames=[asdict(c.metrics) for c in candidates],
    )
    return MasterFrame(image, coverage, rejection, meta, report)
