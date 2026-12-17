"""Compare two RGB16 renders in native code values. Never read the input FITS."""

import argparse

import numpy as np
import png


def pixels(path):
    with open(path, "rb") as stream:
        w, h, rows, info = png.Reader(file=stream).read()
        if info["bitdepth"] != 16 or info["planes"] != 3:
            raise ValueError("Expected RGB16")
        return np.array(list(rows), dtype=np.int32).reshape(h, w, 3)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("reference")
    p.add_argument("actual")
    p.add_argument("--tolerance", type=int, default=1)
    args = p.parse_args()
    a, b = pixels(args.reference), pixels(args.actual)
    if a.shape != b.shape:
        p.error("Image sizes differ")
    delta = np.abs(a - b)
    print(
        f"Identical samples: {np.mean(delta == 0):.6%}, max delta: {delta.max()}/65535"
    )
    if delta.max() > args.tolerance:
        raise SystemExit(1)
