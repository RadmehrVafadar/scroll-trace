"""Calibrate v4 on the previous panel and score a frozen model on untouched cubes."""

import argparse
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from functools import partial
from pathlib import Path

from scan_data import HASHES, ROOT, SURFACE_TEST
from surface_benchmark import (
    STEP,
    WIDTH,
    counts,
    eligible_rays,
    guides,
    labels_at,
    load_pair,
)
from surface_context import (
    Decoder,
    config,
    context_predictions,
    mesh_from_offsets,
    offsets,
)
from surface_context_net import WEIGHTS, load_weights
from surface_context_panel import read_manifest
from surface_grow import grow, refine
from surface_ridge import track_surface as ridge_surface
from surface_ridge_benchmark import file_digest
from surface_ridge_benchmark import verify_lock as verify_v3
from surface_validation import save

LOCK = ROOT / "docs/surface-context-lock.json"
PREVIOUS_CONTROLS = ROOT / "docs/surface-ridge-previous.json"
CONTROLS = ("profile", "flow", "center", "cautious", "ridge")
SWEEP = tuple(
    Decoder(contact, affinity, across, subpixel, smoothing)
    for contact, affinity, across, subpixel, smoothing in (
        (0, 0, 0, True, 0), (.5, 0, 0, True, 0), (1, 0, 0, True, 0),
        (2, 0, 0, True, 0), (4, 0, 0, True, 0), (7, 0, 0, True, 0),
        (12, 0, 0, True, 0), (20, 0, 0, True, 0),
        (0, .16, 0, True, 0), (.5, .16, 0, True, 0), (1, .16, 0, True, 0),
        (2, .16, 0, True, 0), (4, .16, 0, True, 0), (7, .16, 0, True, 0),
        (.5, 0, .7, True, 0), (2, 0, .7, True, 0), (4, 0, .7, True, 0),
        (.5, .16, .7, True, 0), (2, .16, .7, True, 0), (4, .16, .7, True, 0),
        (2, 0, 0, False, 0), (4, 0, 0, False, 0),
        (2, 0, .7, True, .65), (4, 0, .7, True, .65),
        (1, .08, .7, True, .65), (2, .08, .7, True, .65),
        (4, .08, .7, True, .65), (7, .08, .7, True, .65),
        (8, 0, .7, True, .65), (12, 0, .7, True, .65),
    )
)
SWEEP += tuple(
    Decoder(contact, affinity, across, subpixel=True, depth_smoothing=.55, log_target=log_target)
    for contact, affinity, across, log_target in (
        (16, 0, 0, False), (24, 0, 0, False), (30, 0, 0, False),
        (45, 0, 0, False), (70, 0, 0, False),
        (18, 0, .65, False), (25, 0, .65, False), (40, 0, .65, False),
        (20, .12, 0, False), (35, .12, 0, False),
        (4, 0, 0, True), (8, 0, 0, True), (12, 0, 0, True),
        (18, 0, 0, True), (25, 0, 0, True), (40, 0, 0, True),
        (12, 0, .65, True), (20, 0, .65, True), (35, 0, .65, True),
        (12, .14, 0, True), (20, .14, 0, True), (35, .14, 0, True),
    )
)



FOCUSED = tuple(
    Decoder(contact, across=across, depth_smoothing=depth, link_support=link)
    for contact, across, depth, link in (
        (8, .7, .65, 0), (9, .7, .65, 0), (10, .7, .65, 0),
        (11, .7, .65, 0), (12, .7, .65, 0), (13, .7, .65, 0),
        (14, .7, .65, 0), (16, .7, .65, 0), (18, .7, .65, 0),
        (15, .7, .65, 0), (17, .7, .65, 0), (19, .7, .65, 0),
        (20, .7, .65, 0), (22, .7, .65, 0), (26, .7, .65, 0),
        (16, .95, .85, 0), (18, .95, .85, 0), (20, .95, .85, 0),
        (16, .7, .65, .13), (18, .7, .65, .13), (20, .7, .65, .13),
        (8, 0, 0, 0), (10, 0, 0, 0), (12, 0, 0, 0), (14, 0, 0, 0),
        (9, .95, .85, 0), (11, .95, .85, 0), (13, .95, .85, 0),
        (10, .7, .4, 0), (12, .7, .4, 0), (14, .7, .4, 0),
        (10, .7, .65, .10), (12, .7, .65, .10), (14, .7, .65, .10),
        (10, .7, .65, .23), (12, .7, .65, .23), (14, .7, .65, .23),
        (13, .7, .65, .35), (15, .7, .65, .35),
    )
)


FOCUSED += tuple(
    Decoder(contact, across=.7, depth_smoothing=.65, jump_limit=jump)
    for contact in (14, 16, 18, 20, 22) for jump in (5, 8)
)


def verify_lock():
    verify_v3()
    lock = json.loads(LOCK.read_text())
    for name, digest in lock["files"].items():
        if file_digest(ROOT / name) != digest:
            raise ValueError(f"{name} differs from the frozen contextual evaluation.")
    if lock["decoder"] != asdict(config()):
        raise ValueError("The contextual decoder configuration changed.")
    return lock


def total(methods):
    return {"charts": 0, "attempted": 0, "eligible": 0,
            "methods": {key: Counter(target=0, other_sheet=0, unlabeled=0, outside=0,
                                     charts_touching_other=0) for key in methods}}


def record(result, name, labels, sheet, mesh, eligible):
    row = counts(labels_at(labels, mesh)[eligible], sheet)
    row["charts_touching_other"] = int(row["other_sheet"] > 0)
    result["methods"][name].update(row)


def score_region(item, *, offline, weights, settings, controls):
    region, hashes = item
    HASHES[region] = hashes
    ct, labels = load_pair(region, offline)
    model = load_weights(weights)
    result = total([*(CONTROLS if controls else ()), *settings])
    for sheet, rail in guides(labels):
        profile, base, _, normal = grow(ct, rail, WIDTH, STEP, comparisons=True)
        eligible = eligible_rays(labels, sheet, base, normal)
        result["charts"] += 1
        result["attempted"] += int((len(base) - 1) * base.shape[1])
        result["eligible"] += int(eligible.sum())
        reflect = next(iter(settings.values())).reflect
        inputs = context_predictions(ct, profile, base, normal, WIDTH, STEP, model, reflect=reflect)
        for name, decoder in settings.items():
            heights = offsets(*inputs, decoder)
            mesh = mesh_from_offsets(ct, base, normal, heights)
            record(result, name, labels, sheet, mesh, eligible)
        if controls:
            center, cautious, flow = refine(ct, profile, base, normal, WIDTH, STEP)
            ridge = ridge_surface(ct, profile, base, normal, WIDTH, STEP)
            for name, mesh in zip(CONTROLS, (profile, flow, center, cautious, ridge), strict=True):
                record(result, name, labels, sheet, mesh, eligible)
    print(region, result["charts"], result["eligible"], dict(next(reversed(result["methods"].values()))),
          flush=True)
    return result


def goals(row, name):
    n = row["eligible"]
    values = row["methods"][name]
    return {"target_over_94_percent": values["target"] * 100 > 94 * n,
            "contacts_below_0_71_percent": values["other_sheet"] * 10000 < 71 * n}


def summarize(regions):
    methods = next(iter(regions.values()))["methods"]
    result = total(methods)
    for row in regions.values():
        for key in ("charts", "attempted", "eligible"):
            result[key] += row[key]
        for name, values in row["methods"].items():
            if sum(values[key] for key in ("target", "other_sheet", "unlabeled", "outside")) != row["eligible"]:
                raise ValueError("A method does not reconcile with the fixed eligible count.")
            result["methods"][name].update(values)
    return result


def include_previous_controls(regions):
    prior = json.loads(PREVIOUS_CONTROLS.read_text())["regions"]
    for region, row in regions.items():
        historical = prior[region]
        if any(row[key] != historical[key] for key in ("charts", "attempted", "eligible")):
            raise ValueError(f"The v3 denominators differ on {region}.")
        row["methods"] = {**historical["methods"], **row["methods"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("previous", "fresh"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--sweep", action="store_true", help="Development only, using the previous panel")
    parser.add_argument("--weights", type=Path, default=WEIGHTS, help="Development checkpoint, with --sweep")
    parser.add_argument("--focus", action="store_true", help="Development only, focus on the useful penalty range.")
    parser.add_argument("--reflect", action="store_true", help="Development only, average reflected CT evidence")
    parser.add_argument("--pilot", action="store_true", help="Development only, every fourth previous region")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("Choose at least one worker.")
    if (args.sweep and args.panel != "previous") or ((args.pilot or args.reflect or args.focus) and not args.sweep):
        parser.error("Sweeps and pilots are restricted to the previous panel.")
    if not args.sweep and args.weights != WEIGHTS:
        parser.error("A frozen evaluation requires the shipped model.")
    if args.sweep:
        grid = FOCUSED if args.focus else SWEEP
        settings = {f"candidate_{i:02}": replace(item, reflect=args.reflect) for i, item in enumerate(grid)}
        locked = None
    else:
        locked = verify_lock()
        settings = {"context": config()}
    fresh = args.panel == "fresh"
    if fresh:
        input_file = read_manifest()
        regions = {name: input_file["hashes"][name] for name in input_file["selected_origins"]}
    else:
        selected = list(SURFACE_TEST)[::4] if args.pilot else SURFACE_TEST
        regions = {name: SURFACE_TEST[name] for name in selected}
    with ProcessPoolExecutor(args.jobs) as pool:
        func = partial(score_region, offline=args.offline, weights=args.weights, settings=settings, controls=fresh)
        results = dict(zip(regions, pool.map(func, regions.items()), strict=True))
    if not fresh and not args.sweep:
        include_previous_controls(results)
    overall = summarize(results)
    report = {"panel": args.panel, "pilot": args.pilot, "half_width_voxels": WIDTH, "step_voxels": STEP,
              "seed_rows_excluded": 1, "weights_sha256": file_digest(args.weights),
              "lock_sha256": file_digest(LOCK) if locked else None,
              "settings": {name: asdict(value) for name, value in settings.items()},
              "overall": overall, "strict_goals": {name: goals(overall, name) for name in settings},
              "regions": results}
    save(report, args.output)
    n = overall["eligible"]
    for name, row in overall["methods"].items():
        print(name, row["target"], row["other_sheet"],
              f"{100 * row['target'] / n:.4f}% target, {100 * row['other_sheet'] / n:.4f}% contacts")


if __name__ == "__main__":
    main()
