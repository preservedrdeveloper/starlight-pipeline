import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import png
from astropy.io import fits

from .background import subtract_sky
from .config import load_settings
from .filters import separate
from .render import render


def read_rgb(path, *, max_pixels=None):
    with fits.open(path, memmap=False) as hdus:
        hdu = hdus[0]
        if hdu.header.get("BITPIX") != 16 or len(hdu.shape) != 3 or hdu.shape[0] != 3:
            raise ValueError(
                "Expected stacked 16-bit FITS with three RGB planes (3,H,W)"
            )
        if min(hdu.shape[1:]) < 128:
            raise ValueError("Image too small for sky estimation")
        if max_pixels is not None and hdu.shape[1] * hdu.shape[2] > max_pixels:
            raise ValueError("Image too large for browser export")
        image = hdu.data.astype(np.float32)
    if not np.isfinite(image).all():
        raise ValueError("Non-finite sample in RGB FITS")
    return image


def process(image, settings):
    corrected = subtract_sky(image, settings.exclude)
    diffuse, detail = separate(corrected, settings.noise_scale)
    return render(corrected, diffuse, detail, settings)


def encode_png(stream, rgb):
    _, height, width = rgb.shape
    png.Writer(width, height, greyscale=False, bitdepth=16, compression=4).write(
        stream, (row.ravel() for row in rgb.transpose(1, 2, 0))
    )


def write_png(path, rgb):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        with tmp.open("wb") as stream:
            encode_png(stream, rgb)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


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
