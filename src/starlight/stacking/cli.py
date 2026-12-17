"""Batch entry point. Respect the input order or sort a single directory."""

import argparse
import json
from pathlib import Path

from . import StackOptions, save_master, stack


def main(argv):
    parser = argparse.ArgumentParser(prog="starlight stack")
    parser.add_argument(
        "inputs", type=Path, nargs="+", help="one directory or multiple light frames"
    )
    parser.add_argument("-o", "--output", required=True, type=Path)
    parser.add_argument(
        "--report", type=Path, help="save per-frame JSON metrics in input order"
    )
    parser.add_argument("--method", choices=["mean", "weighted"], default="weighted")
    parser.add_argument(
        "--sigma", type=float, default=4.0, help="2–10, or 0 to disable"
    )
    parser.add_argument("--keep", type=float, default=1.0)
    parser.add_argument("--tile", type=int, default=256)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    files = args.inputs
    extensions = {".fit", ".fits", ".fts"}
    if len(files) == 1 and files[0].is_dir():
        files = sorted(
            p
            for p in files[0].iterdir()
            if p.suffix.lower() in extensions and p.is_file()
        )
    if args.output.suffix.lower() not in extensions or (
        args.report and args.report.suffix.lower() != ".json"
    ):
        parser.error("Use a FITS output and a .json report")
    for dst in (args.output, args.report):
        if dst and (
            (dst.exists() and not args.force)
            or dst.resolve() in [p.resolve() for p in files]
        ):
            parser.error(f"Output exists or would replace an input: {dst}")

    def show(stage, i, n):
        if i == n or i % max(1, n // 10) == 0:
            print(f"{stage} {i}/{n}", flush=True)

    try:
        master = stack(
            files,
            StackOptions(args.method, args.sigma or None, args.keep, args.tile),
            progress=show,
        )
        save_master(args.output, master)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(
                json.dumps(master.report, indent=2, ensure_ascii=False), encoding="utf8"
            )
        print(
            f"{args.output}  {master.metadata['STACKCNT']}/{len(files)} frames  {master.metadata['TOTALEXP']:g}s"
        )
    except (OSError, ValueError) as e:
        parser.error(str(e))
