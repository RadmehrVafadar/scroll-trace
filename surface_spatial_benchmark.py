"""Validate v5 decoders on historical panels and score the sealed panel once."""

import argparse
import json
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from functools import partial
from itertools import pairwise
from pathlib import Path

import numpy as np

from scan_data import HASHES, ROOT, SIZE, cube_bytes, unpack_nrrd
from surface_benchmark import (
    STEP,
    WIDTH,
    counts,
    eligible_rays,
    guides,
    labels_at,
    load_pair,
)
from surface_context import mesh_from_offsets
from surface_context import track_surface as context_surface
from surface_context_benchmark import verify_lock as verify_v4
from surface_context_data import trace_inputs
from surface_grow import grow, refine
from surface_ridge import track_surface as ridge_surface
from surface_ridge_benchmark import file_digest
from surface_spatial import (
    SpatialDecoder,
    configuration,
    context_arrays,
    decode,
    potential,
)
from surface_spatial_data import VALIDATION_CACHE
from surface_spatial_net import WEIGHTS, fitted
from surface_spatial_panel import historical, read_manifest
from surface_validation import save

LOCK = ROOT / "docs/surface-spatial-lock.json"
METHODS = ("profile", "flow", "center", "cautious", "ridge", "context", "spatial")
SWEEP = (
    *(SpatialDecoder(p) for p in (8, 12, 16, 19, 24, 30)),
    *(SpatialDecoder(p, log_target=True) for p in (12, 20, 28, 40, 55)),
    *(SpatialDecoder(p, support_floor=.24) for p in (14, 19, 23, 27)),
    *(SpatialDecoder(p, support_floor=.18, prior_pull=.05) for p in (16, 21, 26)),
    *(SpatialDecoder(p, support_floor=.14, lateral=.045) for p in (13, 17, 21, 25)),
    *(SpatialDecoder(p, support_floor=.18, prior_pull=.08, lateral=.10) for p in (17, 22, 27)),
    *(SpatialDecoder(p, support_floor=.13, path_cost=.035, lateral=.035) for p in (13, 17, 21, 25)),
    *(SpatialDecoder(p, log_target=True, path_cost=.12, lateral=.08, prior_pull=.12) for p in (16, 26, 40)),
    *(SpatialDecoder(p, support_floor=.12, path_cost=.075, lateral=.07, prior_pull=.07) for p in (14, 19, 24)),
)


FOCUS = (
    *(SWEEP[i] for i in (0, 1, 2, 3, 6, 7, 8, 11, 18, 19, 25, 26, 27, 29, 30, 31, 32, 33)),
    *(SpatialDecoder(p, support_floor=.12, path_cost=.035, lateral=.035, slope_hint=.8) for p in (11, 15, 19)),
    *(SpatialDecoder(p, log_target=True, path_cost=.10, lateral=.07, slope_hint=.8) for p in (14, 21, 28)),
)


ADAPTIVE = (
    *(SpatialDecoder(p, log_target=True, adaptive=.9, repair=6) for p in (12, 16, 20, 24, 30)),
    *(SpatialDecoder(p, log_target=True, adaptive=1.35, repair=6) for p in (15, 20, 25, 30)),
    *(SpatialDecoder(p, support_floor=.14, adaptive=1.2, repair=6) for p in (8, 10, 13, 16)),
    *(SpatialDecoder(p, log_target=True, adaptive=.9, path_cost=.062, lateral=.055, slope_hint=.7)
      for p in (11, 16, 21, 26)),
    *(SpatialDecoder(p, log_target=True, repair=6) for p in (14, 20, 26)),
)


LATE = (
    *(FOCUS[i] for i in (0, 1, 2, 4, 5, 6, 8, 11, 14, 17, 18, 19, 21, 22)),
    *(ADAPTIVE[i] for i in (0, 2, 4, 6, 7, 10, 11, 13, 14, 15, 17, 18)),
)


def verify_lock():
    verify_v4()
    lock = json.loads(LOCK.read_text())
    for name, digest in lock["files"].items():
        if file_digest(ROOT / name) != digest:
            raise ValueError(f"{name} differs from the frozen v5 evaluation.")
    if lock["decoder"] != asdict(configuration()):
        raise ValueError("The selected decoder changed.")
    if lock["fresh_origins"] != read_manifest()["selected_origins"]:
        raise ValueError("The frozen geographic inventory changed.")
    return lock


def totals(names):
    return {"charts": 0, "attempted": 0, "eligible": 0,
            "methods": {name: Counter(target=0, other_sheet=0, unlabeled=0, outside=0,
                                      charts_touching_other=0) for name in names}}


def accumulate(result, name, labels, sheet, mesh, eligible):
    row = counts(labels_at(labels, mesh)[eligible], sheet)
    row["charts_touching_other"] = int(row["other_sheet"] > 0)
    result["methods"][name].update(row)


def summarize(rows):
    report = totals(next(iter(rows.values()))["methods"])
    for row in rows.values():
        for key in ("charts", "attempted", "eligible"):
            report[key] += row[key]
        for name, method in row["methods"].items():
            if sum(method[key] for key in ("target", "other_sheet", "unlabeled", "outside")) != row["eligible"]:
                raise ValueError("Method counts fail the denominator check.")
            report["methods"][name].update(method)
    return report


def goal(row, name):
    n = row["eligible"]
    m = row["methods"][name]
    return {"target_over_94_percent": m["target"] * 100 > n * 94,
            "contacts_below_0_71_percent": m["other_sheet"] * 10000 < n * 71}


def groups(regions, previous, former):
    splits = {"all": regions}
    for name, eligible in (("previous", previous), ("former", former)):
        subset = {key: row for key, row in regions.items() if key in eligible}
        hard = {key: row for key, row in subset.items() if key.startswith("10192_")}
        if subset:
            splits[name] = subset
        if hard:
            splits[f"{name}_10192"] = hard
    return {name: summarize(rows) for name, rows in splits.items()}


def inputs(region, hashes, offline, sealed=None):
    HASHES[region] = hashes
    if sealed is None:
        return load_pair(region, offline)
    return tuple(np.frombuffer(unpack_nrrd(cube_bytes(sealed, kind, True, region), kind), dtype=dtype)
                 .reshape((SIZE,) * 3) for kind, dtype in (("volume", np.uint8), ("mask", "<u2")))


def cached_logits(region, cache, data, model, ensemble):
    if cache is not None:
        path = cache / f"{region}.npy"
        if path.exists():
            return np.load(path, allow_pickle=False, mmap_mode="r")
    parts = []
    for low, high in pairwise(data["starts"]):
        slab = data["slab"][low:high].transpose(1, 0, 2)
        tracks = data["tracks"][low:high].transpose(1, 0, 2)
        parts.append(potential(model, slab, tracks, ensemble).transpose(1, 0, 2, 3))
    packed = np.concatenate(parts)
    if cache is not None:
        temporary = path.with_suffix(".tmp")
        with temporary.open("wb") as handle:
            np.save(handle, packed, allow_pickle=False)
        os.replace(temporary, path)
    return packed


def validation_region(item, *, weights, settings, cache, offline):
    region, hashes = item
    ct, labels = inputs(region, hashes, offline)
    with np.load(VALIDATION_CACHE / f"{region}.npz", allow_pickle=False) as archive:
        data = {key: archive[key] for key in archive.files}
    model = fitted(weights)
    ensemble = next(iter(settings.values())).ensemble
    probabilities = cached_logits(region, cache, data, model, ensemble)
    result = totals(settings)
    for index, (low, high) in enumerate(pairwise(data["starts"])):
        slab = data["slab"][low:high].transpose(1, 0, 2)
        tracks = data["tracks"][low:high].transpose(1, 0, 2)
        args = context_arrays(slab, tracks)
        classes = probabilities[low:high].transpose(1, 0, 2, 3)
        eligible = data["eligible"][low:high].T
        base = data["base"][low:high].transpose(1, 0, 2)
        normal, sheet = data["normal"][index], int(data["sheet"][index])
        result["charts"] += 1
        result["attempted"] += int((len(base) - 1) * base.shape[1])
        result["eligible"] += int(eligible.sum())
        for name, setting in settings.items():
            surface = mesh_from_offsets(ct, base, normal, decode(classes, *args, setting))
            accumulate(result, name, labels, sheet, surface, eligible)
    print(region, result["charts"], result["eligible"], flush=True)
    return result


def fresh_region(item, *, decoder, offline, sealed):
    region, hashes = item
    ct, labels = inputs(region, hashes, offline, sealed)
    model = fitted()
    result = totals(METHODS)
    for sheet, rail in guides(labels):
        profile, base, _, normal = grow(ct, rail, WIDTH, STEP, comparisons=True)
        slab, tracks = trace_inputs(ct, profile, base, normal, WIDTH, STEP)
        classes = potential(model, slab, tracks, decoder.ensemble)
        heights = decode(classes, *context_arrays(slab, tracks), decoder)
        spatial = mesh_from_offsets(ct, base, normal, heights)
        center, cautious, flow = refine(ct, profile, base, normal, WIDTH, STEP)
        ridge = ridge_surface(ct, profile, base, normal, WIDTH, STEP)
        context = context_surface(ct, profile, base, normal, WIDTH, STEP)
        eligible = eligible_rays(labels, sheet, base, normal)
        result["charts"] += 1
        result["attempted"] += int((len(base) - 1) * base.shape[1])
        result["eligible"] += int(eligible.sum())
        for name, mesh in zip(METHODS, (profile, flow, center, cautious, ridge, context, spatial), strict=True):
            accumulate(result, name, labels, sheet, mesh, eligible)
    print(region, result["charts"], result["eligible"], dict(result["methods"]["spatial"]), flush=True)
    return result


def native_geometry(weights, settings):
    from surface_context_example import geometry
    from surface_example import GUIDE, load_scan

    ct, origin = load_scan(ROOT / ".scan-cache/paris4-native.zarr", True)
    profile, base, _, normal = grow(ct, GUIDE - origin, WIDTH, STEP, comparisons=True)
    slab, tracks = trace_inputs(ct, profile, base, normal, WIDTH, STEP)
    arrays = context_arrays(slab, tracks)
    model = fitted(weights)
    classes = potential(model, slab, tracks, next(iter(settings.values())).ensemble)
    return {name: geometry(mesh_from_offsets(ct, base, normal, decode(classes, *arrays, decoder)), base, normal)
            for name, decoder in settings.items()}


def include_controls(regions, previous):
    earlier = json.loads((ROOT / "docs/surface-context-previous.json").read_text())["regions"]
    former = json.loads((ROOT / "docs/surface-context-fresh.json").read_text())["regions"]
    for name, row in regions.items():
        historic = (earlier if name in previous else former)[name]
        for key in ("charts", "attempted", "eligible"):
            if row[key] != historic[key]:
                raise ValueError(f"The historical denominator changed for {name}.")
        row["methods"] = {**historic["methods"], **row["methods"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("validation", "fresh"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--sweep", action="store_true")
    parser.add_argument("--weights", type=Path, default=WEIGHTS)
    parser.add_argument("--ensemble", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--hard-only", action="store_true")
    parser.add_argument("--focus", action="store_true", help="Compare the narrower historical decoder grid.")
    parser.add_argument("--adaptive", action="store_true", help="Compare the risk-adaptive historical decoder grid.")
    parser.add_argument("--late", action="store_true", help="Compare representative late-model decoders.")
    parser.add_argument("--cache", type=Path, help="Private validation-only posterior cache")
    parser.add_argument("--sealed", type=Path, help="Verify locked fresh input bytes in this directory before decoding")
    args = parser.parse_args()
    fresh = args.panel == "fresh"
    if args.jobs < 1 or (fresh and (args.sweep or args.hard_only or args.cache or args.focus or args.adaptive or args.late)):
        parser.error("The fresh panel accepts only a frozen model and scoring settings.")
    if not args.sweep and (args.weights != WEIGHTS or args.ensemble != 2 or args.hard_only or args.focus or args.adaptive or args.late):
        parser.error("Checkpoint, ensemble and subset changes require a validation sweep.")
    if args.sealed and not fresh:
        parser.error("The sealed files can be used only in the frozen fresh run.")
    _, previous, former = historical()
    lock = None if args.sweep else verify_lock()
    if args.sweep:
        settings = {f"setting_{i:02}": SpatialDecoder(**{**asdict(d), "ensemble": args.ensemble})
                    for i, d in enumerate(LATE if args.late else ADAPTIVE if args.adaptive else FOCUS if args.focus else SWEEP)}
    else:
        settings = {"spatial": configuration()}
    if fresh:
        manifest = read_manifest()
        panel = {name: manifest["hashes"][name] for name in manifest["selected_origins"]}
        run = partial(fresh_region, decoder=settings["spatial"], offline=args.offline, sealed=args.sealed)
    else:
        panel = {**previous, **former}
        if args.hard_only:
            panel = {name: hashes for name, hashes in panel.items() if name.startswith("10192_")}
        cache = None
        if args.cache:
            cache = args.cache / f"{file_digest(args.weights)}-{args.ensemble}"
            cache.mkdir(parents=True, exist_ok=True)
        run = partial(validation_region, weights=args.weights, settings=settings, cache=cache, offline=args.offline)
    with ProcessPoolExecutor(args.jobs) as pool:
        regions = dict(zip(panel, pool.map(run, panel.items()), strict=True))
    if not fresh and not args.sweep:
        include_controls(regions, previous)
    pooled = groups(regions, previous, former)
    report = {"panel": args.panel, "hard_only": args.hard_only, "half_width_voxels": WIDTH,
              "step_voxels": STEP, "seed_rows_excluded": 1, "weights_sha256": file_digest(args.weights),
              "lock_sha256": file_digest(LOCK) if lock else None,
              "settings": {key: asdict(d) for key, d in settings.items()}, "groups": pooled,
              "strict_goals": {g: {key: goal(row, key) for key in settings} for g, row in pooled.items()},
              "regions": regions}
    if not fresh:
        report["native"] = native_geometry(args.weights, settings)
    save(report, args.output)
    for name, row in pooled.items():
        print(name, row["eligible"], {k: (v["target"], v["other_sheet"]) for k, v in row["methods"].items()})


if __name__ == "__main__":
    main()
