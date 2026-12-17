"""Only uncompressed primary images. Open one raw window at a time."""

from contextlib import nullcontext
from hashlib import sha256
from io import BytesIO
from math import isfinite, prod
from pathlib import Path

import numpy as np
from astropy.io import fits

from ..astrometry.coordinates import sky_header
from .models import Frame, Source

PATTERNS = {"RGGB", "GRBG", "GBRG", "BGGR"}
KEYS = ("OBJECT", "FILTER", "EXPTIME", "GAIN", "XBINNING", "YBINNING", "INSTRUME")


def inspect_frame(source: Source) -> Frame:
    # Reading just the header avoids scaling or loading an entire RGB cube per tile.
    with source.open("rb") if isinstance(source, Path) else nullcontext(source) as f:
        f.seek(0)
        if f.read(9) != b"SIMPLE  =":
            raise ValueError("需要未压缩的 FITS")
        f.seek(0)
        hdr = fits.Header.fromfile(f)
        offset = f.tell()
        size = f.seek(0, 2)
    if (
        hdr.get("BITPIX") != 16
        or hdr.get("NAXIS") not in (2, 3)
        or "BLANK" in hdr
        or hdr.get("SIMPLE") is not True
    ):
        raise ValueError("仅接收 16 位 RGB 或带 BAYERPAT 的单帧")
    shape = tuple(int(hdr[f"NAXIS{i}"]) for i in range(hdr["NAXIS"], 0, -1))
    h, w = shape[-2:]
    if min(h, w) < 128 or h * w > 12_000_000 or shape[:-2] not in ((), (3,)):
        raise ValueError("尺寸超限或通道数不支持")
    if offset + prod(shape) * 2 > size:
        raise ValueError("FITS 数据不完整")
    kind = str(hdr.get("IMAGETYP", "LIGHT")).upper()
    if int(hdr.get("STACKCNT", 1)) > 1 or any(
        s in kind for s in ("DARK", "FLAT", "BIAS", "STACK")
    ):
        raise ValueError("请选择单张亮场，不要混入合成图或校准帧")
    pattern = ""
    if len(shape) == 2:
        pattern = str(hdr.get("BAYERPAT", "")).upper().strip()
        if pattern not in PATTERNS:
            raise ValueError("缺少或未知 BAYERPAT，无法判断拜耳排列")
        y, x = int(hdr.get("YBAYROFF", 0)), int(hdr.get("XBAYROFF", 0))
        pattern = "".join(
            pattern[2 * ((j + y) % 2) + (i + x) % 2] for j in range(2) for i in range(2)
        )
    meta = {k: hdr.get(k) for k in KEYS}
    exp = float(meta["EXPTIME"] or 0)
    scale, zero = float(hdr.get("BSCALE", 1)), float(hdr.get("BZERO", 0))
    if not (
        0 < exp <= 86400 and 0 < scale <= 65536 and isfinite(zero) and abs(zero) < 1e10
    ):
        raise ValueError("请检查曝光秒数、BZERO 与 BSCALE")
    meta["EXPTIME"] = exp
    # Calibration markers vary with firmware. Never infer dark subtraction from a file name.
    calibration = str(hdr.get("CALSTAT", "")).strip().upper()
    if "DARKCOR" in hdr:
        calibration += "/" + str(hdr["DARKCOR"]).upper()
    return Frame(
        source,
        shape,
        offset,
        scale,
        zero,
        pattern,
        meta,
        calibration,
        date_obs=str(hdr.get("DATE-OBS", "")),
        wcs=sky_header(hdr),
    )


def raw_array(frame: Frame):
    """Map unscaled big-endian FITS pixels. Only materialize requested windows."""
    if isinstance(frame.source, BytesIO):
        return np.ndarray(
            frame.shape,
            dtype=">i2",
            buffer=frame.source.getbuffer(),
            offset=frame.offset,
        )
    return np.memmap(
        frame.source, mode="r", dtype=">i2", offset=frame.offset, shape=frame.shape
    )


def session(sources):
    if not 2 <= len(sources) <= 65535:
        raise ValueError("请至少选择两张单帧")
    frames = []
    fingerprints = set()
    for i, source in enumerate(sources, 1):
        try:
            frame = inspect_frame(source)
        except (ValueError, OSError, KeyError, TypeError, OverflowError, EOFError) as e:
            reason = (
                str(e)
                if isinstance(e, ValueError) and not str(e).isascii()
                else "FITS 文件头或数据无效"
            )
            raise ValueError(f"第 {i} 帧 · {reason}") from e
        if frames:
            ref = frames[0]
            if (
                frame.shape,
                frame.pattern,
                frame.scale,
                frame.zero,
                frame.calibration,
            ) != (ref.shape, ref.pattern, ref.scale, ref.zero, ref.calibration):
                raise ValueError(f"第 {i} 帧 · 尺寸、采样格式或校准标记不一致")
            for key in KEYS:
                if frame.metadata[key] != ref.metadata[key]:
                    raise ValueError(f"第 {i} 帧 · {key} 不一致，请分组堆叠")
        # A renamed copy of an exposure must not inflate time or coverage.
        fingerprint = sha256(raw_array(frame)).digest()
        if fingerprint in fingerprints:
            raise ValueError(f"第 {i} 帧 · 像素与之前的单帧完全重复")
        frame.fingerprint = fingerprint
        fingerprints.add(fingerprint)
        frames.append(frame)
    return frames


def pixels(frame: Frame, y: slice = slice(None), x: slice = slice(None)):
    raw = raw_array(frame)
    data = np.array(raw[..., y, x], dtype=np.float32)
    data *= frame.scale
    data += frame.zero
    if not frame.pattern:
        return data
    return debayer(data, frame.pattern, y.start or 0, x.start or 0)


def debayer(mosaic, pattern, y, x):
    """Bilinear interpolation via normalized convolution, including sensor edges."""
    from scipy.ndimage import convolve

    kernel = np.outer([1, 2, 1], [1, 2, 1])
    rgb = np.empty((3, *mosaic.shape), dtype=np.float32)
    for channel, plane in zip("RGB", rgb):
        mask = np.zeros_like(mosaic)
        for k, c in enumerate(pattern):
            if c == channel:
                mask[(k // 2 - y) % 2 :: 2, (k % 2 - x) % 2 :: 2] = 1
        convolve(mask * mosaic, kernel, output=plane, mode="constant")
        plane /= convolve(mask, kernel, mode="constant")
        plane[mask > 0] = mosaic[mask > 0]
    return rgb
