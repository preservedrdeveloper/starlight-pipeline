"""Compare two integrations of the same numerical light frames on this machine."""

import argparse
import json
import resource
import sys
import tempfile
from pathlib import Path

import numpy as np
from stack_fixture import lights

from starlight.stacking import StackOptions, analyze, stack_analyzed


def main():
    args = argparse.ArgumentParser()
    args.add_argument(
        "--full", action="store_true", help="six native-size portrait Bayer frames"
    )
    full = args.parse_args().full
    with tempfile.TemporaryDirectory() as root:
        files = lights(
            Path(root),
            6 if full else 12,
            shape=(3840, 2160) if full else (360, 480),
            bayer=full,
        )
        analysis = analyze(files)
        for options in (StackOptions(method="mean", sigma=None), StackOptions()):
            master = stack_analyzed(analysis, options)
            stats = master.report
            rows = [r for r in stats["frames"] if r["weight"]]
            print(
                json.dumps(
                    dict(
                        method=options.method,
                        sigma=options.sigma,
                        accepted=stats["accepted"],
                        frames=len(files),
                        max_error_px=max(r["rms"] for r in rows),
                        min_coverage=int(master.coverage.min()),
                        # Synthetic fixture places no stars in this central top strip.
                        sky_std_red=float(
                            np.std(
                                master.image[
                                    0,
                                    2:8,
                                    master.image.shape[2] // 3 : master.image.shape[2]
                                    // 2,
                                ]
                            )
                        ),
                        rejected=stats["rejected"],
                        shared_analysis_s=analysis.measure_seconds
                        + analysis.register_seconds,
                        integration_s=stats["timing"]["integrate"],
                        process_peak_mib=resource.getrusage(
                            resource.RUSAGE_SELF
                        ).ru_maxrss
                        / (1024**2 if sys.platform == "darwin" else 1024),
                    ),
                    indent=2,
                ),
                flush=True,
            )
            del master


if __name__ == "__main__":
    main()
