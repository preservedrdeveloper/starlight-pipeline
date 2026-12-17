"""Rebuild the offline data from three local CSV files. See CATALOG.md."""

import csv
import gzip
import hashlib
import sys
from pathlib import Path

HASHES = {
    "NGC.csv": "e78523ee0cf278d6e6baa74ea967b2e128f5a4567912d7be56620f860b93f63c",
    "addendum.csv": "c93f983dda6780b76b7b2e9271a856a892627710148a982ee98101a54c642fdd",
    "hygdata_v41.csv": "d9f69fd86bbf90a4e4d52b4c5c53eacfa6dfc0bfdef85bfd94f095e0bebe4ebd",
}


def angle(text):
    a, b, c = map(float, text.split(":"))
    return (-1 if text.startswith("-") else 1) * (abs(a) + b / 60 + c / 3600)


def rows(directory):
    for name, checksum in HASHES.items():
        path = directory / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
            raise ValueError(f"Unexpected snapshot: {name}")
        hyg = name.startswith("hyg")
        with path.open(encoding="utf8") as stream:
            for row in csv.DictReader(stream, delimiter="," if hyg else ";"):
                if hyg:
                    if not row["hip"] or float(row["mag"]) > 8:
                        continue
                    yield (
                        15 * float(row["ra"]),
                        float(row["dec"]),
                        "star",
                        "HIP " + row["hip"],
                        row["mag"],
                    )
                else:
                    kind = row["Type"]
                    if (
                        kind in ("Dup", "NonEx", "Other", "Nova", "*", "**")
                        or not row["RA"]
                        or not row["Dec"]
                    ):
                        continue
                    code = row["Name"]
                    if row["M"]:
                        code = "M" + str(int(row["M"]))
                    elif code == "NGC2239":
                        # Alias NGC 2244 is the common designation for the Rosette cluster.
                        code = "NGC2244"
                    yield (
                        15 * angle(row["RA"]),
                        angle(row["Dec"]),
                        kind,
                        code,
                        row["V-Mag"],
                    )


if __name__ == "__main__":
    records = sorted(rows(Path(sys.argv[1])))
    data = "".join(
        f"{ra:.6f},{dec:.6f},{kind},{code},{mag}\n"
        for ra, dec, kind, code, mag in records
    )
    output = Path(__file__).resolve().parents[1] / "src/starlight/astrometry/sky.csv.gz"
    output.write_bytes(gzip.compress(data.encode("ascii"), mtime=0))
    print(len(records), output.stat().st_size)
