"""Batch entry point. Respect the input order or sort a single directory."""

import argparse
import json
from pathlib import Path

from ..image_io import write_png
from ..pipeline import prepare_rgb
from . import StackOptions, analyze, save_master, stack_analyzed
from .recipe import Recipe


def main(argv):
    parser = argparse.ArgumentParser(prog="starlight stack")
    parser.add_argument(
        "inputs", type=Path, nargs="+", help="one directory or multiple light frames"
    )
    parser.add_argument("-o", "--output", required=True, type=Path)
    parser.add_argument(
        "--report", type=Path, help="save per-frame JSON metrics in input order"
    )
    parser.add_argument("--method", choices=["mean", "weighted"], default=None)
    parser.add_argument(
        "--sigma", type=float, default=None, help="2–10, or 0 to disable"
    )
    parser.add_argument("--keep", type=float, default=None)
    parser.add_argument("--tile", type=int, default=None)
    parser.add_argument("--recipe", type=Path, help="replay an exported Starleaf TOML")
    parser.add_argument("--png", type=Path, help="also develop and save RGB16 PNG")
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
    if args.png and args.png.suffix.lower() != ".png":
        parser.error("Use .png for the developed image")
    changes = {
        k: v
        for k, v in vars(args).items()
        if k in ("method", "keep", "tile", "sigma") and v is not None
    }
    if args.recipe and changes:
        parser.error("Edit the recipe or use individual stack flags")
    if changes.get("sigma") == 0:
        changes["sigma"] = None
    for dst in (args.output, args.report, args.png):
        if dst and (
            (dst.exists() and not args.force)
            or dst.resolve() in [p.resolve() for p in files]
            or (args.recipe and dst.resolve() == args.recipe.resolve())
        ):
            parser.error(f"Output exists or would replace an input: {dst}")

    def show(stage, i, n):
        if i == n or i % max(1, n // 10) == 0:
            print(f"{stage} {i}/{n}", flush=True)

    try:
        recipe = Recipe.load(args.recipe) if args.recipe else None
        options = recipe.options if recipe else StackOptions(**changes)
        analysis = analyze(files, progress=show)
        if recipe and recipe.digest != analysis.digest:
            raise ValueError("配方与观测序列不符，请检查单帧内容和排列顺序")
        master = stack_analyzed(
            analysis, options, indices=recipe.indices if recipe else None, progress=show
        )
        if args.png:
            job = prepare_rgb(
                master.image,
                master.metadata,
                **(recipe.rendering if recipe else {"preset": "auto"}),
            )
            write_png(args.png, job.render())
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
