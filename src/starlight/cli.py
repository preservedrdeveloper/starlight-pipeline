import argparse
import sys
from pathlib import Path

from .image_io import read_rgb, write_png
from .pipeline import BUILTIN_PRESETS, prepare, process

# Keep imports used by earlier notebooks working.
__all__ = ["main", "process", "read_rgb", "write_png"]


def main():
    if sys.argv[1:2] == ["stack"]:
        from .stacking.cli import main as stack_main

        return stack_main(sys.argv[2:])
    p = argparse.ArgumentParser(
        description="Render stacked RGB FITS to 16-bit PNG",
        epilog="Use starlight stack --help for single exposures.",
    )
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument(
        "--preset",
        default="default",
        help="auto, default, m42, reflection, emission, galaxy, cluster, or a TOML path",
    )
    p.add_argument(
        "--view", default="full", help="full, or a named crop from the preset"
    )
    p.add_argument("--force", action="store_true", help="Replace an existing PNG")
    args = p.parse_args()
    try:
        if (
            args.output.suffix.lower() != ".png"
            or args.output.resolve() == args.input.resolve()
        ):
            raise ValueError("Choose a separate .png output")
        if args.output.exists() and not args.force:
            raise ValueError("Output exists. Use --force to replace it.")
        preset = args.preset if args.preset in BUILTIN_PRESETS else Path(args.preset)
        job = prepare(args.input, preset=preset, view=args.view)
        write_png(args.output, job.render())
        _, _, cw, ch = job.crop
        print(f"{args.output} ({cw} x {ch}, RGB16)")
    except (ValueError, OSError, EOFError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
