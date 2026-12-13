"""Summarize the frozen comparisons and reproduce a successful and a failed cross-section."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from scan_data import atomic_write
from surface_benchmark import METHODS, WIDTH, labels_at, load_pair, optical_flow
from surface_grow import grow, sample


def totals(rows, counts, methods):
    total = {"charts": len(rows), **{k: sum(r[k] for r in rows) for k in counts}}
    for method in methods:
        tally = Counter()
        for row in rows:
            tally.update(row[method])
        total[method] = dict(tally)
    return total


def summary(report, counts, methods):
    regions = {k: totals(rows, counts, methods) for k, rows in report["regions"].items()}
    all_rows = [r for rows in report["regions"].values() for r in rows]
    return {"overall": totals(all_rows, counts, methods), "regions": regions}


def extremes(report):
    choices = []
    for region, rows in report["regions"].items():
        for index, row in enumerate(rows):
            n = row["eligible"]
            if n:
                difference = (row["grown"]["target"] - row["farneback"]["target"]) / n
                choices.append((difference, region, index))
    return max(choices), min(choices)


def illustrations(report, cases, destination, offline):
    """Choose the column with the greatest signed difference within each extreme chart."""
    bg, ink, guide, trace = "#f5f5f1", "#1c2525", "#ffc445", "#63ead6"
    page = Image.new("RGB", (1020, 698), bg)
    pen = ImageDraw.Draw(page)

    def label(x, y, value, size):
        pen.text((x, y), value, fill=ink, font=ImageFont.load_default(size=size))

    label(30, 14, "Scroll 1 | Where surface growth helps and where it fails", 30)
    label(31, 56, "Each row shows the same CT cut four times. The gold outline is the manually labeled sheet.", 17)
    size = 210
    xs = (30, 280, 530, 780)
    for x, title in zip(xs, ("Original CT", "Manual sheet", "Optical flow", "Four-mark grower")):
        label(x, 92, title, 19)
    for number, (delta, region, index) in enumerate(cases):
        row = report["regions"][region][index]
        ct, labels = load_pair(region, offline)
        rail = np.array(row["seed_xyz"])
        sheet = row["sheet"]
        grown, base, _, normal = grow(ct, rail, WIDTH, report["step_voxels"], comparisons=True)
        flow = optical_flow(ct, base, normal)
        offsets = np.arange(-WIDTH, WIDTH + 1)
        rays = base[:, :, None] + offsets[None, None, :, None] * normal
        eligible = (labels_at(labels, rays) == sheet).any(axis=-1)
        eligible[len(base) // 2] = False
        gain = (labels_at(labels, grown) == sheet).astype(int) - (labels_at(labels, flow) == sheet)
        by_column = (gain * eligible).sum(axis=0)
        col = int(by_column.argmax() if number == 0 else by_column.argmin())
        title = "Largest gain" if number == 0 else "Largest loss"
        top = 152 + number * 266
        label(30, top - 31, f"{title}   |   cube {region}   |   chart {index}, column {col}   |   "
              f"{100 * delta:+.1f} percentage points over the whole chart", 16)
        u = np.linspace(0, len(base) - 1, size)
        baseline = np.stack([np.interp(u, np.arange(len(base)), base[:, col, a]) for a in range(3)], axis=-1)
        h = np.linspace(WIDTH, -WIDTH, size)
        xyz = baseline[None] + h[:, None, None] * normal
        gray = sample(ct, xyz)
        low, high = np.nanpercentile(gray, (2, 98))
        gray = np.clip((np.nan_to_num(gray) - low) * 255 / max(high - low, 1), 0, 255).astype("u1")
        raw = Image.fromarray(gray).convert("RGB")
        mask = Image.fromarray((labels_at(labels, xyz) == sheet).astype("u1") * 255)
        boundary = Image.fromarray(np.asarray(mask) - np.asarray(mask.filter(ImageFilter.MinFilter(3))))
        truth = raw.copy()
        truth.paste(guide, mask=boundary)
        page.paste(raw, (xs[0], top))
        page.paste(truth, (xs[1], top))
        for x, mesh in zip(xs[2:], (flow, grown)):
            marked = truth.copy()
            depth = (mesh[:, col] - base[:, col]) @ normal
            y = (WIDTH - np.interp(u, np.arange(len(depth)), depth)) * (size - 1) / (2 * WIDTH)
            overlay = ImageDraw.Draw(marked)
            line = [(i, float(v)) for i, v in enumerate(y)]
            overlay.line(line, fill="#112624", width=4)
            overlay.line(line, fill=trace, width=2)
            page.paste(marked, (x, top))
    label(30, 647, "Teal is the method's surface. All panels within a row use the same contrast and coordinates.", 16)
    label(30, 671, "These are deliberately extreme examples. The five-region totals include all 244 seeded surfaces.", 16)
    destination.parent.mkdir(parents=True, exist_ok=True)
    page.save(destination)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ct_report", type=Path)
    p.add_argument("native_report", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--examples", type=Path)
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    ct, native = (json.loads(path.read_text(encoding="utf-8")) for path in (args.ct_report, args.native_report))
    cases = extremes(ct)
    result = {"ct_only": summary(ct, ("attempted", "eligible"), METHODS),
              "vc3d": summary(native, ("eligible", "common"), ("growpatch", "grown")),
              "unavailable_for_vc3d": native["unavailable"],
              "illustrated_charts": [{"region": region, "index": index, "target_rate_difference": delta}
                                     for delta, region, index in cases]}
    if args.examples:
        illustrations(ct, cases, args.examples, args.offline)
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
