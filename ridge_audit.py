"""Audit every small CT step on E/F, then apply the frozen ridge cutoff on G."""

import argparse
import hashlib
import json
import struct
from bisect import bisect_left, bisect_right
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path
from typing import NamedTuple

import scan_data
from continuation import MIN_TEXTURE, MIN_TROUGH, STRONG_TEXTURE, ContinuationDetector
from detector import GAP_THRESHOLD, gap_score
from evaluate import (
    CONTINUATION_HOLDOUTS,
    SECTIONS,
    SHAPE,
    STARTS,
    WARMUP,
    grid_window,
    outcome,
    paired_counts,
    record_change,
)
from texture import TEXTURE_THRESHOLD, TextureDetector

FRESH_G = "02256_02000_02000"
AUDIT_PATH = scan_data.ROOT / "docs/ridge-audit.json"
COUNTS = ("tp", "fn", "fp", "tn")


class SmallStep(NamedTuple):
    size: int
    crossing: bool | None
    texture: float
    trough: float


class CubeScores(NamedTuple):
    cube: str
    small: list[SmallStep]
    large: dict[str, int]
    unlabeled_large: int
    duplicates: int


def collect(cube: str, cache: Path, offline: bool) -> CubeScores:
    def read(kind):
        return scan_data.unpack_nrrd(
            scan_data.cube_bytes(cache, kind, offline, cube), kind
        )

    return score_cube(cube, read("volume"), read("mask"), SHAPE)


def score_cube(cube, ct, mask, shape, *, observe_small=None):
    ridge, texture = ContinuationDetector(ct, shape), TextureDetector(ct, shape)
    small = []
    large = dict.fromkeys(COUNTS, 0)
    unlabeled_large = duplicates = 0
    _, height, width = shape
    for z in SECTIONS:
        offset = z * height * width
        plane = [
            ct[offset + y * width : offset + (y + 1) * width] for y in range(height)
        ]
        labels = struct.unpack_from(f"<{height * width}H", mask, offset * 2)
        seen = set()
        for start in STARTS:
            for _, rows, indices in grid_window(plane, start, seen):
                duplicates += len(rows) - WARMUP - 1 - len(indices)
                for i in indices:
                    x, a, b = start + i, rows[i - 1], rows[i]
                    before, after = labels[a * width + x - 1], labels[b * width + x]
                    crossing = before != after if before and after else None
                    size = abs(b - a)
                    if size <= 1:
                        step = SmallStep(
                            size,
                            crossing,
                            texture.score(z, x, a, b),
                            ridge.trough(z, x, a, b),
                        )
                        small.append(step)
                        if observe_small is not None:
                            observe_small(z, x, a, b, before, after, step)
                    elif crossing is None:
                        unlabeled_large += 1
                    else:
                        alert = gap_score(ct, shape, z, x, a, b) >= GAP_THRESHOLD
                        large[outcome(crossing, alert)] += 1
    return CubeScores(cube, small, large, unlabeled_large, duplicates)


def prior_alert(step):
    return step.texture >= STRONG_TEXTURE or (
        step.texture >= MIN_TEXTURE and step.trough >= MIN_TROUGH
    )


def budget_cutoff(same_sheet_scores, budget):
    """Lowest hundredth-percent cutoff satisfying the cap, including boundary ties."""
    if len(same_sheet_scores) <= budget:
        return 0.0
    first_excluded = sorted(same_sheet_scores, reverse=True)[budget]
    return bisect_right(range(10001), first_excluded, key=lambda n: n / 100) / 100


def catches_at_budget(steps, budget):
    """Count crossings with at most this many same-sheet scores at or above them."""
    negatives = sorted(s.trough for s in steps if s.crossing is False)
    return sum(
        len(negatives) - bisect_left(negatives, s.trough) <= budget
        for s in steps
        if s.crossing is True
    )


def summarize(data, cutoff):
    names = (
        "gap",
        "texture",
        "continuation",
        "ridge_at_55",
        "remove_floor_at_55",
        "frozen_ridge",
    )
    by_size = {name: [dict.fromkeys(COUNTS, 0) for _ in range(2)] for name in names}
    hidden = [dict.fromkeys(COUNTS, 0) for _ in range(2)]
    paired = paired_counts()
    unlabeled = 0
    for step in data.small:
        if step.crossing is None:
            unlabeled += 1
            continue
        ridge_55 = step.trough >= MIN_TROUGH
        old = prior_alert(step)
        frozen = step.trough >= cutoff
        flags = (
            False,
            step.texture >= TEXTURE_THRESHOLD,
            old,
            ridge_55,
            step.texture >= STRONG_TEXTURE or ridge_55,
            frozen,
        )
        for name, alert in zip(names, flags, strict=True):
            by_size[name][step.size][outcome(step.crossing, alert)] += 1
        if step.texture < MIN_TEXTURE:
            hidden[step.size][outcome(step.crossing, ridge_55)] += 1
        record_change(paired, step.crossing, old, frozen)
    methods = {}
    for name, strata in by_size.items():
        total = Counter(data.large)
        for counts in strata:
            total.update(counts)
        methods[name] = {"by_small_step": strata, "all": dict(total)}
    return {
        "cube": data.cube,
        "ridge_checks": len(data.small),
        "unlabeled_small_steps": unlabeled,
        "unlabeled_large_steps": data.unlabeled_large,
        "duplicates": data.duplicates,
        "large_steps": data.large,
        "below_texture_25_at_55": hidden,
        "methods": methods,
        "frozen_vs_continuation": dict(paired),
    }


def calibrate(cache, offline):
    with ProcessPoolExecutor(max_workers=2) as pool:
        cubes = list(
            pool.map(collect, CONTINUATION_HOLDOUTS, repeat(cache), repeat(offline))
        )
    negatives = [
        step for cube in cubes for step in cube.small if step.crossing is False
    ]
    budget = sum(prior_alert(step) for step in negatives)
    cutoff = budget_cutoff([step.trough for step in negatives], budget)
    return {
        "development": list(CONTINUATION_HOLDOUTS),
        "fresh": FRESH_G,
        "rule": {
            "min_trough_percent": cutoff,
            "large_gap_percent": GAP_THRESHOLD,
            "calibration_small_false_alarm_budget": budget,
            "calibration_same_sheet_small_steps": len(negatives),
        },
        "regions": [summarize(c, cutoff) for c in cubes],
    }


def holdout(cache, offline):
    frozen = AUDIT_PATH.read_bytes().replace(b"\r\n", b"\n")
    audit = json.loads(frozen)
    rule = audit["rule"]
    if (
        audit["development"] != list(CONTINUATION_HOLDOUTS)
        or audit["fresh"] != FRESH_G
        or rule["large_gap_percent"] != GAP_THRESHOLD
    ):
        raise ValueError("Frozen ridge protocol does not match the evaluation.")
    data = collect(FRESH_G, cache, offline)
    region = summarize(data, rule["min_trough_percent"])
    new, old = (region["methods"][k] for k in ("frozen_ridge", "continuation"))
    small = new["by_small_step"]
    same = sum(c["fp"] + c["tn"] for c in small)
    scaled = (
        same
        * rule["calibration_small_false_alarm_budget"]
        // rule["calibration_same_sheet_small_steps"]
    )
    frozen_fp = sum(c["fp"] for c in small)
    previous_fp = sum(c["fp"] for c in old["by_small_step"])
    common_budget = min(scaled, previous_fp)
    within_rate = frozen_fp <= scaled
    within_previous = new["all"]["fp"] <= old["all"]["fp"]
    more_catches = new["all"]["tp"] > old["all"]["tp"]
    return {
        "frozen_audit_sha256": hashlib.sha256(frozen).hexdigest(),
        "rule": rule,
        "region": region,
        "budget_check": {
            "small_fp_at_calibration_rate": scaled,
            "previous_continuation_small_fp": previous_fp,
            "frozen_small_fp": frozen_fp,
            "within_calibration_rate": within_rate,
            "within_previous_continuation": within_previous,
            "more_catches_than_previous_continuation": more_catches,
            "meets_criterion": more_catches and within_rate and within_previous,
        },
        "ridge_ranking_at_matched_budget": {
            "small_fp_ceiling": common_budget,
            "small_caught": catches_at_budget(data.small, common_budget),
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=("calibrate", "holdout"))
    parser.add_argument("--cache", type=Path, default=scan_data.ROOT / ".scan-cache")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    run = calibrate if args.part == "calibrate" else holdout
    report = json.dumps(run(args.cache, args.offline), indent=2) + "\n"
    if args.output:
        scan_data.atomic_write(args.output, report.encode())
    else:
        print(report)
