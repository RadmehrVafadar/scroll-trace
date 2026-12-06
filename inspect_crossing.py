"""Render two H audit examples from the pinned CT and labels into offline HTML."""

import argparse
import csv
import struct
from pathlib import Path

from build import png
from ridge_percentile import FRESH_H
from scan_data import ROOT, SIZE, atomic_write, cube_bytes, unpack_nrrd


def panels(title, row, ct, mask):
    z, x, a, b, before, after = (
        int(row[k])
        for k in (
            "section",
            "column",
            "row_before",
            "row_after",
            "sheet_before",
            "sheet_after",
        )
    )
    side = 48
    left = max(0, min(SIZE - side, x - side // 2))
    top = max(0, min(SIZE - side, (a + b) // 2 - side // 2))
    ids = struct.unpack_from(f"<{SIZE**2}H", mask, 2 * z * SIZE**2)
    if (ids[a * SIZE + x - 1], ids[b * SIZE + x]) != (before, after):
        raise ValueError("The recorded endpoints disagree with the source mask.")
    raw, colors = [], []
    for y in range(top, top + side):
        i = (z * SIZE + y) * SIZE + left
        raw.append(ct[i : i + side])
        colors.append(
            bytes(
                1 if v == before else 2 if v == after else 0
                for v in ids[y * SIZE + left : y * SIZE + left + side]
            )
        )
    gray = png(raw)
    overlay = png(
        colors,
        palette=bytes.fromhex("000000 49dcbd a594ff"),
        alpha=bytes((0, 124, 135)),
    )
    markers = "".join(
        f'<i style="left:{(col - left) * 100 / side}%;top:{(y - top) * 100 / side}%;width:{100 / side}%;height:{100 / side}%"></i>'
        for col, y in ((x - 1, a), (x, b))
    )
    label = f"Sheet {before} (teal)" + (
        f" and sheet {after} (violet)" if before != after else " at both endpoints"
    )
    return f"""<section><h2>{title}</h2>
<p>Section {z}, column {x - 1} to {x}, row {a} to {b}. Ridge {float(row["ridge_percent"]):.2f}%, texture {float(row["texture_score"]):.2f}.</p>
<div class="pair"><figure><div class="crop"><img src="{gray}" alt="CT at the original 8-bit intensity"></div><figcaption>CT, 48 × 48 voxels</figcaption></figure>
<figure><div class="crop"><img src="{gray}" alt=""><img src="{overlay}" alt="Reference sheet IDs">{markers}</div>
<figcaption>{label}. White outlines mark the two tested voxels.</figcaption></figure></div></section>"""


def render(cache, output, offline):
    with (ROOT / "docs/h-ridge-ranks.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    (hit,) = [
        r
        for r in rows
        if r["event"] == "crossing" and r["continuation_route"] != "none"
    ]
    false = min(
        (r for r in rows if r["event"] == "false_alarm"),
        key=lambda r: int(r["ridge_rank_last"]),
    )
    ct, mask = (
        unpack_nrrd(cube_bytes(cache, kind, offline, FRESH_H), kind)
        for kind in ("volume", "mask")
    )
    page = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Scroll Trace | H crossing inspection</title><style>
*{box-sizing:border-box}body{max-width:54rem;margin:2rem auto;padding:0 1rem;color:#182526;font:16px/1.5 system-ui}h1,h2{line-height:1.2}section{margin:2rem 0}.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}figure{margin:0}.crop{position:relative;aspect-ratio:1;background:#222}.crop img{image-rendering:pixelated;width:100%;height:100%;position:absolute;inset:0}.crop i{position:absolute;border:1px solid white}figcaption{margin-top:.35rem}@media(max-width:550px){.pair{grid-template-columns:1fr}}</style>
<h1>Region H, two tracked steps</h1><p>PHerc. Paris 4, cube 01024_02152_04048. Columns increase to the right and rows downward. The manual sheet IDs provide the reference.</p>"""
    page += panels("One-pixel sheet crossing", hit, ct, mask)
    page += panels("Highest-ranked ridge false alarm", false, ct, mask)
    page += '<p>CT and instance labels from EduceLab and the Vesuvius Challenge. <a href="https://dl.ash2txt.org/full-scrolls/Scroll1/PHercParis4.volpkg/volumetric-instance-labels/instance-labels-harmonized/01024_02152_04048/">Source cube</a></p></html>'
    atomic_write(output, page.encode("utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT / ".scan-cache")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/h-crossing.html")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    render(args.cache, args.output, args.offline)
