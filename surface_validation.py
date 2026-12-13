"""Evaluate center tracing on the fixed twenty-region panel, optionally against VC3D."""

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from scan_data import SURFACE_TEST, atomic_write
from surface_benchmark import (
    DEVELOPMENT,
    STEP,
    WIDTH,
    counts,
    eligible_rays,
    guides,
    labels_at,
    load_pair,
)
from surface_grow import grow, refine
from surface_native_benchmark import run_region


def measure(index, ct, labels, sheet, rail, base, normal, profile, reference=None):
    """Compare every method at the same sites. Blanks remain in the denominator."""
    center, cautious, flow = refine(ct, profile, base, normal, WIDTH, STEP)
    surfaces = {"profile": profile, "flow": flow, "center": center, "cautious": cautious}
    native = reference is not None
    if native:
        surfaces["growpatch"] = reference
    eligible = eligible_rays(labels, sheet, base, normal, int(native))
    ids = {k: labels_at(labels, mesh)[eligible] for k, mesh in surfaces.items()}
    record = {"index": index, "sheet": sheet, "seed_xyz": rail.tolist(),
              "attempted": (len(base) - 1 - 2 * int(native)) * base.shape[1],
              "eligible": int(eligible.sum()),
              "methods": {name: counts(found, sheet) for name, found in ids.items()}}
    if native:
        shared = (ids["growpatch"] >= 0) & (ids["center"] >= 0)
        record["common"] = int(shared.sum())
        record["shared"] = {k: counts(v[shared], sheet) for k, v in ids.items()}
    return record


def evaluate_region(region, *, offline):
    ct, labels = load_pair(region, offline)
    rows = []
    for i, (sheet, rail) in enumerate(guides(labels)):
        profile, base, _, normal = grow(ct, rail, WIDTH, STEP, comparisons=True)
        rows.append(measure(i, ct, labels, sheet, rail, base, normal, profile))
    print(region, len(rows), "charts", flush=True)
    return rows


def aggregate(charts, native=False):
    result = {"charts": len(charts)}
    for key in ("attempted", "eligible", "common") if native else ("attempted", "eligible"):
        result[key] = sum(row[key] for row in charts)
    for key in ("methods", "shared") if native else ("methods",):
        result[key] = {}
        for name in ("profile", "flow", "center", "cautious", *(("growpatch",) if native else ())):
            total = Counter(target=0, other_sheet=0, unlabeled=0, outside=0)
            contacts = better = worse = 0
            for row in charts:
                counts_here = row[key][name]
                total.update(counts_here)
                contacts += counts_here["other_sheet"] > 0
                before = row[key]["profile"]["target"]
                better += counts_here["target"] > before
                worse += counts_here["target"] < before
            result[key][name] = {**total, "charts_touching_other": contacts,
                                 "charts_above_profile": better, "charts_below_profile": worse}
    return result


def summarize(raw):
    result = {"half_width_voxels": WIDTH, "step_voxels": STEP}
    for key, regions in raw.items():
        native = key == "vc3d"
        result[key] = {"overall": aggregate([row for rows in regions.values() for row in rows], native),
                       "regions": {region: aggregate(rows, native) for region, rows in regions.items()}}
    return result


def save(result, path):
    atomic_write(path, (json.dumps(result, indent=2, allow_nan=False) + "\n").encode())


def comparison_figure(ct, path):
    """Plot per-region paired rates without embedding any scan pixels."""
    rows = sorted(ct["regions"].items(), key=lambda pair:
                  pair[1]["methods"]["profile"]["target"] / pair[1]["eligible"])
    height = 176 + 30 * len(rows)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1060 {height}">',
           '<title>Scroll 1. Target and other-sheet rates by region</title>',
           '<rect width="100%" height="100%" fill="#f8f8f5"/>',
           '<g font-family="Segoe UI,Arial,sans-serif" font-size="15" fill="#252824">',
           '<text x="28" y="38" font-size="24" font-weight="600">Scroll 1 · Paired results by region</text>',
           '<circle cx="709" cy="30" r="5" fill="#737b80"/><text x="723" y="36">Original profile</text>',
           '<circle cx="877" cy="30" r="5" fill="#087769"/><text x="891" y="36">Sheet center</text>',
           '<text x="28" y="83">Region</text>']
    for start, stop, title, key, low, high in (
        (234, 618, "On target · higher is better", "target", 70, 100),
        (704, 1012, "On another sheet · lower is better", "other_sheet", 0, 5),
    ):
        values = [100 * row["methods"][method][key] / row["eligible"]
                  for _, row in rows for method in ("profile", "center")]
        if min(values) < low or max(values) > high:
            low, high = 0, 100
        svg.append(f'<text x="{start}" y="83" font-weight="600">{title}</text>')
        steps = 5 if high == 5 else 3
        for i in range(steps + 1):
            x = start + (stop - start) * i / steps
            label = low + (high - low) * i / steps
            svg.append(f'<text x="{x}" y="112" text-anchor="middle">{label:.0f}%</text>')
            svg.append(f'<path d="M{x} 120V{height - 46}" stroke="#d7dbd6"/>')
        for i, (region, _) in enumerate(rows):
            y = 137 + i * 30
            if key == "target":
                svg.append(f'<text x="28" y="{y + 5}" font-family="monospace">{region}</text>')
            a, b = [(start + (v - low) * (stop - start) / (high - low)) for v in values[2*i:2*i+2]]
            svg.append(f'<path d="M{a:.2f} {y}H{b:.2f}" stroke="#b8c1bf" stroke-width="3"/>')
            svg.append(f'<circle cx="{a:.2f}" cy="{y}" r="6" fill="#737b80"/>')
            svg.append(f'<circle cx="{b:.2f}" cy="{y}" r="5" fill="#087769" stroke="#fff"/>')
    count = ct["overall"]["eligible"]
    svg.append(f'<text x="28" y="{height - 17}">{count:,} eligible points. '
               'Both methods use the same four simulated marks per trace. Blank points count as misses.</text>')
    svg.append('</g></svg>')
    atomic_write(path, ("\n".join(svg) + "\n").encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", action="store_true", help="Use the three calibration regions only")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--bin-dir", type=Path, help="Also run the six-region VC3D comparison")
    parser.add_argument("--output", type=Path, required=True, help="Aggregate results")
    parser.add_argument("--figure", type=Path, help="Per-region comparison SVG")
    parser.add_argument("--details", type=Path, help="Local per-chart results with the simulated guides")
    args = parser.parse_args()
    if args.jobs < 1 or (args.bin_dir and args.development):
        parser.error("Use a positive job count and reserve --bin-dir for the test panel.")
    regions = DEVELOPMENT if args.development else tuple(SURFACE_TEST)
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        values = pool.map(partial(evaluate_region, offline=args.offline), regions)
        raw = {"ct": dict(zip(regions, values, strict=True))}
    if args.bin_dir:
        raw["vc3d"] = {}
        for region, files in SURFACE_TEST.items():
            if "semantic" in files:
                raw["vc3d"][region] = run_region(region, args.bin_dir.resolve(), args.offline,
                                                 args.jobs, False, evaluate=measure)
    if args.details:
        save(raw, args.details)
    summary = summarize(raw)
    save(summary, args.output)
    if args.figure:
        comparison_figure(summary["ct"], args.figure)
    for key in raw:
        print(key, summary[key]["overall"])


if __name__ == "__main__":
    main()
