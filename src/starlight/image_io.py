"""FITS input with an explicit metadata allowlist and atomic RGB PNG output."""

from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import png
from astropy.io import fits

from .astrometry.coordinates import sky_header


def read_frame(path, *, max_pixels=None):
    with fits.open(path, memmap=False) as hdus:
        hdu = hdus[0]
        if (
            hdu.header.get("BITPIX") not in (16, -32)
            or len(hdu.shape) != 3
            or hdu.shape[0] != 3
        ):
            raise ValueError(
                "Expected stacked 16-bit or float32 FITS with three RGB planes (3,H,W)"
            )
        if min(hdu.shape[1:]) < 128:
            raise ValueError("Image too small for sky estimation")
        if max_pixels is not None and hdu.shape[1] * hdu.shape[2] > max_pixels:
            raise ValueError("Image too large for browser export")
        # Only forward the fields used by the inspector, never location or device ID.
        meta = {
            k: hdu.header.get(k)
            for k in ("OBJECT", "EXPTIME", "TOTALEXP", "STACKCNT", "FILTER")
        }
        if "CTYPE1" in hdu.header:
            meta.update(sky_header(hdu.header) or {"CTYPE1": None})
        if hdu.header["BITPIX"] == -32:
            meta["float32"] = True
        image = hdu.data.astype(np.float32)
    if not np.isfinite(image).all():
        raise ValueError("Non-finite sample in RGB FITS")
    return image, meta


def read_rgb(path, *, max_pixels=None):
    return read_frame(path, max_pixels=max_pixels)[0]


def encode_png(stream, rgb):
    _, height, width = rgb.shape
    png.Writer(
        width, height, greyscale=False, bitdepth=rgb.dtype.itemsize * 8, compression=4
    ).write(stream, (row.ravel() for row in rgb.transpose(1, 2, 0)))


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
