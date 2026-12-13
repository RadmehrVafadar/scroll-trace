"""Compare a frozen CT trace with historical methods on identical normal rays."""

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import combinations
from pathlib import Path

from scan_data import HASHES, ROOT, SIZE, SOURCE, SURFACE_TEST
from surface_benchmark import (
    STEP,
    WIDTH,
    counts,
    eligible_rays,
    guides,
    labels_at,
    load_pair,
)
from surface_grow import grow, refine
from surface_ridge import track_surface
from surface_validation import save

INPUTS = ROOT / "docs/surface-ridge-inputs.json"
LOCK = ROOT / "docs/surface-ridge-lock.json"
METHODS = ("profile", "flow", "center", "cautious", "ridge")


def origin(region):
    return tuple(map(int, region.split("_")))


def disjoint(a, b):
    return any(abs(x - y) >= SIZE for x, y in zip(origin(a), origin(b), strict=True))


def selection(candidates, excluded, limit):
    """Fill across longitudinal origin bands before maximizing spread overall."""
    selected = []

    def choose(pool):
        available = [box for box in pool if all(disjoint(box, seen) for seen in selected)]
        if available:
            def order(box):
                distance = min(sum((x - y) ** 2 for x, y in zip(origin(box), origin(seen), strict=True))
                               for seen in (*excluded, *selected))
                return -distance, box
            selected.append(min(available, key=order))

    for band in sorted({origin(box)[0] for box in candidates}):
        if len(selected) == limit:
            break
        choose(box for box in candidates if origin(box)[0] == band)
    while len(selected) < limit:
        previous = len(selected)
        choose(candidates)
        if len(selected) == previous:
            break
    return selected


def verify_inputs():
    record = json.loads(INPUTS.read_text())
    excluded = record["excluded_origins"]
    chosen = record["selected_origins"]
    candidates = record["candidate_origins"]
    directory = record["directory_origins"]
    if (record["listing_url"] != SOURCE or excluded != sorted(HASHES)
            or len(excluded) != 35 or len(chosen) != 16
            or len(directory) != len(set(directory))
            or candidates != [box for box in directory if all(disjoint(box, old) for old in excluded)]
            or not all(disjoint(a, b) for a, b in combinations(chosen, 2))
            or chosen != selection(candidates, excluded, 16)
            or set(chosen) != set(record["hashes"])):
        raise ValueError("The fresh panel no longer matches its geographic selection.")
    return record


def file_digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_lock():
    lock = json.loads(LOCK.read_text())
    for name, digest in lock["files"].items():
        if file_digest(ROOT / name) != digest:
            raise ValueError(f"{name} differs from the code or inputs frozen before fresh scoring.")
    return lock


def evaluate_region(region, *, offline, fresh_files):
    if fresh_files:
        # The existing loader enforces the hashes before reading any array.
        HASHES[region] = fresh_files
    ct, labels = load_pair(region, offline)
    result = empty_counts()
    for sheet, rail in guides(labels):
        profile, base, _, normal = grow(ct, rail, WIDTH, STEP, comparisons=True)
        center, cautious, flow = refine(ct, profile, base, normal, WIDTH, STEP)
        ridge = track_surface(ct, profile, base, normal, WIDTH, STEP)
        eligible = eligible_rays(labels, sheet, base, normal)
        result["charts"] += 1
        result["attempted"] += int((len(base) - 1) * base.shape[1])
        result["eligible"] += int(eligible.sum())
        for name, mesh in zip(METHODS, (profile, flow, center, cautious, ridge), strict=True):
            row = counts(labels_at(labels, mesh)[eligible], sheet)
            row["charts_touching_other"] = int(row["other_sheet"] > 0)
            result["methods"][name].update(row)
    print(region, result["charts"], result["eligible"], dict(result["methods"]["ridge"]), flush=True)
    return result


def empty_counts():
    return {"charts": 0, "attempted": 0, "eligible": 0,
            "methods": {name: Counter(target=0, other_sheet=0, unlabeled=0, outside=0,
                                      charts_touching_other=0) for name in METHODS}}


def targets(row):
    n = row["eligible"]
    hit = row["methods"]["ridge"]["target"]
    wrong = row["methods"]["ridge"]["other_sheet"]
    return {"target_over_94_percent": hit * 100 > n * 94,
            "contacts_below_0_71_percent": wrong * 10000 < n * 71}


def summarize(regions):
    pooled = empty_counts()
    for row in regions.values():
        for key in ("charts", "attempted", "eligible"):
            pooled[key] += row[key]
        for name, values in row["methods"].items():
            if sum(values[key] for key in ("target", "other_sheet", "unlabeled", "outside")) != row["eligible"]:
                raise ValueError("Method scores do not reconcile with the eligible count.")
            pooled["methods"][name].update(values)
    return {"overall": pooled, "strict_goals": targets(pooled), "regions": regions}


def evaluate_job(item, *, offline):
    region, files = item
    return evaluate_region(region, offline=offline, fresh_files=files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("previous", "fresh"))
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("Choose at least one worker.")
    lock = verify_lock()
    if args.panel == "fresh":
        inputs = verify_inputs()
        regions = {region: inputs["hashes"][region] for region in inputs["selected_origins"]}
    else:
        regions = dict.fromkeys(SURFACE_TEST)
    with ProcessPoolExecutor(args.jobs) as pool:
        values = pool.map(partial(evaluate_job, offline=args.offline), regions.items())
        scores = summarize(dict(zip(regions, values, strict=True)))
    report = {"panel": args.panel, "half_width_voxels": WIDTH, "step_voxels": STEP,
              "seed_rows_excluded": 1, "lock_sha256": file_digest(LOCK),
              "method": lock["method"], **scores}
    save(report, args.output)
    print(json.dumps(scores["overall"], indent=2))
    print(scores["strict_goals"])


if __name__ == "__main__":
    main()
