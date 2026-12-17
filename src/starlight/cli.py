import argparse
from pathlib import Path

from .config import load_settings
from .image_io import read_rgb, write_png
from .pipeline import process


def main():
    p = argparse.ArgumentParser(description="Render stacked RGB FITS to 16-bit PNG")
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--preset", help="m42 or path to a TOML configuration")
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
        cfg = load_settings(args.preset)
        rgb = read_rgb(args.input)
        _, h, w = rgb.shape
        if args.preset == "m42" and (w, h) != (2160, 3840):
            raise ValueError(
                "m42 expects 2160 x 3840. Use a custom TOML or omit --preset."
            )
        x, y, cw, ch = cfg.crop(args.view, w, h)
        output = process(rgb, cfg)
        write_png(args.output, output[:, y : y + ch, x : x + cw])
        print(f"{args.output} ({cw} x {ch}, RGB16)")
    except (ValueError, OSError, EOFError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
