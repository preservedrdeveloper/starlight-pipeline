"""Optional Chinese annotation for the original M42 detail framing."""

import argparse
import math
import subprocess
import tempfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

import png
from astropy.io import fits
from astropy.wcs import WCS

from starlight.config import load_settings

# J2000 HMS / negative DMS. Positions checked against the brightest nearby pixels.
# Diffuse features have hand-placed anchors, valid only for this composition.
STARS = {
    "HD 37018": (23.16465, 4, 50, 18.06),
    "HD 37061": (31.365, 5, 16, 2.58),
    "trapezium": (16.46, 5, 23, 23),
    "HD 37041": (22.9, 5, 24, 57.8),
    "HD 37043": (25.98, 5, 54, 35.65),
}


def positions(source):
    h = fits.getheader(source)
    wcs = WCS(h, naxis=2).celestial
    if not wcs.has_celestial:
        raise ValueError("Missing celestial WCS")
    x, y, width, height = load_settings("m42").crop("detail", h["NAXIS1"], h["NAXIS2"])
    result = {}
    for name, (sec, d, m, s) in STARS.items():
        ra = 15 * (5 + 35 / 60 + sec / 3600)
        dec = -(d + m / 60 + s / 3600)
        u, v = wcs.all_world2pix(ra, dec, 0)
        result[name] = (
            (float(u) - x + 0.5) * 1088 / width,
            (float(v) - y + 0.5) * 1360 / height,
        )
    return result


def overlay(points, when):
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1360" height="1700" viewBox="0 0 1088 1360"><g font-family="Noto Sans CJK SC" stroke-linejoin="round" stroke-linecap="round">'
    ]

    def text(
        x, y, label, size, color, anchor="start", weight=400, spacing=0, serif=False
    ):
        key = f'x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" letter-spacing="{spacing}" font-weight="{weight}"'
        if serif:
            key += ' font-family="Noto Serif CJK SC"'
        parts.append(
            f'<text {key} stroke="#020814" stroke-width="4" stroke-opacity=".88">{escape(label)}</text><text {key} fill="{color}">{escape(label)}</text>'
        )

    def mark(x, y, anchor, head, body, color, line, ref, r, key=None):
        tx, ty = points[key] if key else ref
        if not math.dist([tx, ty], ref) < 10:
            raise ValueError(
                "M42 framing differs. Adapt the labels and diffuse anchors first."
            )
        (ax, ay), (bx, by) = line
        factor = r / math.hypot(bx - tx, by - ty)
        end = f"{tx + (bx - tx) * factor},{ty + (by - ty) * factor}"
        for stroke, width, opacity in [("#030e1b", 2.9, 0.6), (color, 1.2, 0.9)]:
            parts.append(
                f'<g fill="none" stroke="{stroke}" stroke-width="{width}" opacity="{opacity}"><path d="M{ax},{ay} L{bx},{by} L{end}"/><circle cx="{tx}" cy="{ty}" r="{r}"/></g>'
            )
        text(x, y, head, 27, color, anchor, 700, 0.85)
        text(x, y + 30, body, 19, "#f1f5fc", anchor, 400, 0.5)

    c, g, t, m = "#a9eaff", "#ffdbab", "#ffbba8", "#fff7ed"
    text(550, 117, "猎户座大星云", 55, m, "middle", 700, 10, True)
    text(545, 169, "M42   ·   距地球约 1300 光年", 21, "#e2ecf8", "middle", 400, 1.9)
    mark(
        578,
        267,
        "start",
        "奔跑者星云",
        "反射星云群中的 NGC 1977",
        t,
        [[835, 315], [447, 315]],
        [283, 348],
        12,
    )
    mark(
        578,
        357,
        "start",
        "伐一  ·  HD 37018",
        "猎户之剑的剑柄",
        c,
        [[809, 407], [403, 407]],
        [248, 385],
        14,
        "HD 37018",
    )
    mark(
        49,
        545,
        "start",
        "M43  ·  德梅兰星云",
        "中心亮星 HD 37061",
        t,
        [[50, 594], [277, 594]],
        [419, 674],
        21,
        "HD 37061",
    )
    mark(
        47,
        707,
        "start",
        "暗尘带",
        "将 M42 和 M43 隔开",
        g,
        [[48, 755], [276, 755]],
        [414, 725],
        11,
    )
    mark(
        1034,
        475,
        "end",
        "梯形星团",
        "照亮星云的年轻恒星",
        g,
        [[1033, 523], [789, 523]],
        [514, 724],
        15,
        "trapezium",
    )
    mark(
        45,
        912,
        "start",
        "伐二  ·  HD 37041",
        "藏在明亮的云气中",
        c,
        [[46, 961], [245, 961]],
        [509, 752],
        7.4,
        "HD 37041",
    )
    mark(
        1027,
        936,
        "end",
        "外围弧状云气",
        "沿着暗带延伸的微光",
        t,
        [[1025, 985], [836, 985]],
        [797, 932],
        13,
    )
    mark(
        417,
        1132,
        "start",
        "伐三  ·  HD 37043",
        "猎户之剑的剑尖",
        c,
        [[418, 1180], [608, 1180]],
        [723.5, 1074],
        22,
        "HD 37043",
    )
    if when:
        text(544, 1280, when.strftime("%Y年%m月%d日"), 22, "#e6ebf5", "middle", 400, 2)
    return "".join(parts) + "</g></svg>"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("detail", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--date", type=date.fromisoformat, help="Local shooting date YYYY-MM-DD"
    )
    args = parser.parse_args()
    if args.output.suffix.lower() != ".png" or args.output.exists():
        parser.error("Choose a new PNG path")
    with args.detail.open("rb") as f:
        if png.Reader(file=f).read()[:2] != (1360, 1700):
            parser.error("Expected the unscaled M42 detail view")
    content = overlay(positions(args.source), args.date)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "marks.svg"
        labels = Path(tmp) / "marks.png"
        src.write_text(content, encoding="utf-8")
        subprocess.run(
            ["inkscape", src, "--export-width=2720", "-o", labels], check=True
        )
        subprocess.run(
            [
                "magick",
                args.detail.resolve(),
                "(",
                labels,
                "-filter",
                "Lanczos",
                "-resize",
                "1360x1700",
                ")",
                "-compose",
                "over",
                "-composite",
                "-strip",
                f"PNG48:{args.output.resolve()}",
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
