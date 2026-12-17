"""Export a linear RGB primary image and two per-pixel count maps."""

from pathlib import Path
from tempfile import NamedTemporaryFile

from astropy.io import fits

from .models import MasterFrame


def write_master(stream, master: MasterFrame):
    hdr = fits.Header(master.metadata)
    hdr["STACKALG"] = master.report["options"]["method"]
    hdr["REFINDEX"] = master.report["reference"]
    hdr["CLIPSIG"] = (
        master.report["options"]["sigma"] if master.report["clipping_active"] else 0.0
    )
    fits.HDUList(
        [
            fits.PrimaryHDU(master.image, header=hdr),
            fits.ImageHDU(master.coverage, name="COVERAGE"),
            fits.ImageHDU(master.rejection, name="REJECTED"),
        ]
    ).writeto(stream)


def save_master(path: Path, master: MasterFrame):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        with tmp.open("wb") as stream:
            write_master(stream, master)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
