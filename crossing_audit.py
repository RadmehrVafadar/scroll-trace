"""Inspect H's exact small crossings and evaluate a frozen CT-only rule."""

import argparse
import csv
import hashlib
import io
import json
from bisect import bisect_left, bisect_right
from concurrent.futures import ProcessPoolExecutor
from itertools import product, repeat
from pathlib import Path
from typing import NamedTuple

import scan_data
from continuation import STRONG_TEXTURE
from detector import GAP_THRESHOLD
from evaluate import CONTINUATION_HOLDOUTS, SHAPE, outcome, paired_counts, record_change
from ridge_audit import COUNTS, FRESH_G, prior_alert, score_cube
from ridge_percentile import CALIBRATION_PATH, FRESH_H, regional_cutoff

FRESH_I = "02000_02000_02000"
DEVELOPMENT = (*CONTINUATION_HOLDOUTS, FRESH_G, FRESH_H)
FREEZE_PATH = scan_data.ROOT / "docs/flank-calibration.json"
FLANK_OFFSET = 4
SECTION_RADIUS = 1
MIN_FLANK_PERCENT = 95


class Edge(NamedTuple):
    z: int
    x: int
    a: int
    b: int
    before: int
    after: int
    texture: float
    trough: float
    center: int
    flank: int

    @property
    def crossing(self):
        return self.before != self.after if self.before and self.after else None

    @property
    def size(self):
        return abs(self.b - self.a)


class Region(NamedTuple):
    cube: str
    edges: list[Edge]
    large: dict[str, int]


def flank_profile(ct, shape, z, x, a, b):
    """Sum the two CT endpoints and their row flanks across three sections."""
    depth, height, width = shape
    levels = []
    for shift in (-FLANK_OFFSET, 0, FLANK_OFFSET):
        left = min(height - 1, max(0, a + shift)) * width + x - 1
        right = min(height - 1, max(0, b + shift)) * width + x
        total = 0
        for dz in range(-SECTION_RADIUS, SECTION_RADIUS + 1):
            offset = min(depth - 1, max(0, z + dz)) * height * width
            total += ct[offset + left] + ct[offset + right]
        levels.append(total)
    return levels[1], max(levels[0], levels[2])


def competing_flank(center, flank):
    return center > 0 and 100 * flank >= MIN_FLANK_PERCENT * center


def flank_alert(center, flank, texture, trough, rule):
    return competing_flank(center, flank) and (
        texture >= rule["min_texture"] or trough >= rule["min_trough_percent"]
    )


def collect_edges(cube, cache, offline):
    ct, mask = (
        scan_data.unpack_nrrd(scan_data.cube_bytes(cache, kind, offline, cube), kind)
        for kind in ("volume", "mask")
    )
    edges = []

    def record(z, x, a, b, before, after, step):
        center, flank = flank_profile(ct, SHAPE, z, x, a, b)
        edges.append(
            Edge(z, x, a, b, before, after, step.texture, step.trough, center, flank)
        )

    counts = score_cube(cube, ct, mask, SHAPE, observe_small=record)
    return Region(cube, edges, counts.large)


def rank_rows(region, rule):
    """List every small crossing and every false alarm from the old percentile."""
    ridges = sorted(e.trough for e in region.edges)
    textures = sorted(e.texture for e in region.edges)
    same_sheet = sorted(e.trough for e in region.edges if e.crossing is False)
    cutoff = regional_cutoff(ridges, rule["previous_upper_tail_ppm"])
    n = len(ridges)
    rows = []
    for e in region.edges:
        alert = cutoff is not None and e.trough >= cutoff
        if e.crossing is None or (not e.crossing and not alert):
            continue
        route = "none"
        if e.texture >= STRONG_TEXTURE:
            route = "strong_texture"
        elif prior_alert(e):
            route = "texture_and_ridge"
        rows.append(
            {
                "event": "crossing" if e.crossing else "false_alarm",
                "section": e.z,
                "column": e.x,
                "row_before": e.a,
                "row_after": e.b,
                "sheet_before": e.before,
                "sheet_after": e.after,
                "step_px": e.size,
                "ridge_percent": e.trough,
                "ridge_rank_first": n - bisect_right(ridges, e.trough) + 1,
                "ridge_rank_last": n - bisect_left(ridges, e.trough),
                "same_sheet_at_or_above_ridge": len(same_sheet)
                - bisect_left(same_sheet, e.trough),
                "texture_score": e.texture,
                "texture_rank_last": n - bisect_left(textures, e.texture),
                "percentile_alert": alert,
                "continuation_route": route,
                "local_prominence_percent": 100 * (e.center - e.flank) / e.center
                if e.center
                else None,
                "competing_flank": competing_flank(e.center, e.flank),
                "flank_alert": flank_alert(
                    e.center, e.flank, e.texture, e.trough, rule
                ),
            }
        )
    return sorted(
        rows,
        key=lambda r: (
            r["event"],
            r["ridge_rank_last"],
            r["section"],
            r["column"],
            r["row_before"],
            r["row_after"],
        ),
    )


def write_ranks(path, rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    scan_data.atomic_write(path, output.getvalue().encode())


def within_budgets(fp, caps):
    return fp[0] + fp[1] <= caps[0] and fp[2] <= caps[1] and fp[3] <= caps[2]


def fit_thresholds(regions, caps):
    """Fit separate whole-point cutoffs for the two CT signals on E/F/G/H."""
    eligible = [
        [
            e
            for e in r.edges
            if e.crossing is not None and competing_flank(e.center, e.flank)
        ]
        for r in regions
    ]

    def options(feature):
        negatives = [
            sorted(getattr(e, feature) for e in edges if not e.crossing)
            for edges in eligible
        ]
        # Raising a cutoff to the floor of the next admitted crossing cannot lose recall.
        # 101 disables a signal. A branch over budget alone is also over budget in a union.
        levels = {101} | {
            int(getattr(e, feature)) for edges in eligible for e in edges if e.crossing
        }
        return sorted(
            t
            for t in levels
            if within_budgets([len(s) - bisect_left(s, t) for s in negatives], caps)
        )

    textures, troughs = options("texture"), options("trough")
    eligible = [
        [e for e in edges if e.texture >= textures[0] or e.trough >= troughs[0]]
        for edges in eligible
    ]
    best = None
    for t, r in product(textures, troughs):
        alerts = [
            [e for e in edges if e.texture >= t or e.trough >= r] for edges in eligible
        ]
        tp = [sum(e.crossing for e in edges) for edges in alerts]
        fp = [len(edges) - n for edges, n in zip(alerts, tp, strict=True)]
        if within_budgets(fp, caps):
            key = (sum(n > 0 for n in tp), sum(tp), -sum(fp), t, r)
            if best is None or key > best:
                best = key
    return best[-2:]


def summarize(region, rule):
    scores = sorted(e.trough for e in region.edges)
    cutoff = regional_cutoff(scores, rule["previous_upper_tail_ppm"])
    names = ("continuation", "regional_percentile", "flank")
    counts = {name: [dict.fromkeys(COUNTS, 0) for _ in range(2)] for name in names}
    changes = {name: paired_counts() for name in names[:2]}
    for e in region.edges:
        if e.crossing is None:
            continue
        old = prior_alert(e)
        pct = cutoff is not None and e.trough >= cutoff
        new = flank_alert(e.center, e.flank, e.texture, e.trough, rule)
        for name, alert in zip(names, (old, pct, new), strict=True):
            counts[name][e.size][outcome(e.crossing, alert)] += 1
        record_change(changes["continuation"], e.crossing, old, new)
        record_change(changes["regional_percentile"], e.crossing, pct, new)
    methods = {
        name: {
            "by_small_step": strata,
            "all": {k: region.large[k] + sum(c[k] for c in strata) for k in COUNTS},
        }
        for name, strata in counts.items()
    }
    candidate = counts["flank"]
    same = sum(c["fp"] + c["tn"] for c in candidate)
    crossings = sum(c["tp"] + c["fn"] for c in candidate)
    fp = sum(c["fp"] for c in candidate)
    rate_cap = (
        same * rule["calibration_small_fp"] // rule["calibration_same_sheet_small"]
    )
    previous = counts["continuation"]
    previous_fp = sum(c["fp"] for c in previous)
    improved = sum(c["tp"] for c in candidate) > sum(c["tp"] for c in previous)
    return {
        "cube": region.cube,
        "small_ct_steps": len(scores),
        "small_crossings": crossings,
        "same_sheet_small_steps": same,
        "unlabeled_small_steps": len(scores) - crossings - same,
        "previous_percentile_raw_cutoff": cutoff,
        "large_steps": region.large,
        "methods": methods,
        "flank_vs": changes,
        "budget_check": {
            "small_fp_at_calibration_rate": rate_cap,
            "previous_continuation_small_fp": previous_fp,
            "flank_small_fp": fp,
            "within_calibration_rate": fp <= rate_cap,
            "within_previous_continuation": fp <= previous_fp,
            "more_catches_than_continuation": improved,
            "meets_criterion": improved and fp <= min(rate_cap, previous_fp),
        },
    }


def calibrate(regions):
    if tuple(r.cube for r in regions) != DEVELOPMENT:
        raise ValueError("The development set must be E, F, G and H in order.")
    old_raw = CALIBRATION_PATH.read_bytes().replace(b"\r\n", b"\n")
    old = json.loads(old_raw)
    budget = old["rule"]["small_false_alarm_budget"]
    denominator = old["rule"]["calibration_same_sheet_small_steps"]
    caps = [budget]
    for region in regions[2:]:
        negatives = [e for e in region.edges if e.crossing is False]
        caps.append(
            min(
                len(negatives) * budget // denominator,
                sum(prior_alert(e) for e in negatives),
            )
        )
    t, r = fit_thresholds(regions, caps)
    rule = {
        "flank_offset_rows": FLANK_OFFSET,
        "section_radius": SECTION_RADIUS,
        "min_flank_percent_of_center": MIN_FLANK_PERCENT,
        "min_texture": t,
        "min_trough_percent": r,
        "large_gap_percent": GAP_THRESHOLD,
        "previous_upper_tail_ppm": old["rule"]["upper_tail_ppm"],
        "calibration_small_fp": budget,
        "calibration_same_sheet_small": denominator,
    }
    summaries = [summarize(c, rule) for c in regions]
    controls = list(old["regions"])
    for label in ("g", "h"):
        controls.append(
            json.loads(
                (scan_data.ROOT / f"docs/ridge-percentile-{label}.json").read_bytes()
            )["region"]
        )
    for new, control in zip(summaries, controls, strict=True):
        if (
            new["cube"] != control["cube"]
            or new["small_ct_steps"] != control["ridge_checks"]
            or any(
                new["methods"][m] != control["methods"][m]
                for m in ("continuation", "regional_percentile")
            )
        ):
            raise ValueError(
                "Development grid or control decisions differ from the frozen prior experiment."
            )
    return {
        "development": list(DEVELOPMENT),
        "fresh": FRESH_I,
        "previous_calibration_sha256": hashlib.sha256(old_raw).hexdigest(),
        "fit_caps_ef_g_h": caps,
        "selection": "Maximize development regions with a catch, then total catches, then minimize false alarms. Remaining ties prefer higher texture, then ridge cutoffs.",
        "fresh_criterion": "More small catches than continuation with false alarms at or below both its count and the floored E/F rate.",
        "rule": rule,
        "regions": summaries,
    }


def holdout(cache, offline):
    raw = FREEZE_PATH.read_bytes().replace(b"\r\n", b"\n")
    frozen = json.loads(raw)
    rule = frozen["rule"]
    if (
        frozen["development"] != list(DEVELOPMENT)
        or frozen["fresh"] != FRESH_I
        or (
            rule["flank_offset_rows"],
            rule["section_radius"],
            rule["min_flank_percent_of_center"],
            rule["large_gap_percent"],
        )
        != (FLANK_OFFSET, SECTION_RADIUS, MIN_FLANK_PERCENT, GAP_THRESHOLD)
    ):
        raise ValueError("Frozen rule and evaluator disagree.")
    region = collect_edges(FRESH_I, cache, offline)
    return {
        "frozen_calibration_sha256": hashlib.sha256(raw).hexdigest(),
        "rule": rule,
        "region": summarize(region, rule),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=("calibrate", "holdout"))
    parser.add_argument("--cache", type=Path, default=scan_data.ROOT / ".scan-cache")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--h-ranks", type=Path, help="Write H's per-edge audit during calibration."
    )
    args = parser.parse_args()
    if args.part == "calibrate":
        with ProcessPoolExecutor(max_workers=2) as pool:
            regions = list(
                pool.map(
                    collect_edges, DEVELOPMENT, repeat(args.cache), repeat(args.offline)
                )
            )
        report = calibrate(regions)
        if args.h_ranks:
            write_ranks(args.h_ranks, rank_rows(regions[-1], report["rule"]))
    else:
        if args.h_ranks:
            parser.error("--h-ranks is available during calibration.")
        report = holdout(args.cache, args.offline)
    encoded = json.dumps(report, indent=2, allow_nan=False) + "\n"
    if args.output:
        scan_data.atomic_write(args.output, encoded.encode())
    else:
        print(encoded, end="")
