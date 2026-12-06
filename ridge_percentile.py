"""Calibrate a regional CT ridge percentile on E/F and apply it to G or H."""

import argparse
import hashlib
import json
import struct
from bisect import bisect_left, bisect_right
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path

import scan_data
from continuation import ContinuationDetector
from detector import GAP_THRESHOLD
from evaluate import CONTINUATION_HOLDOUTS, SECTIONS, SHAPE, STARTS, grid_window
from ridge_audit import AUDIT_PATH, FRESH_G, collect, summarize

FRESH_H = "01024_02152_04048"
CALIBRATION_PATH = scan_data.ROOT / "docs/ridge-percentile-calibration.json"
PPM = 1_000_000


def regional_cutoff(sorted_scores, tail_ppm):
    """Lowest admitted raw score on sorted CT steps. A boundary tie must fit."""
    if not 0 <= tail_ppm <= PPM:
        raise ValueError("Tail fraction must be between 0 and 1,000,000 ppm.")
    n = len(sorted_scores)
    quota = n * tail_ppm // PPM
    if not quota:
        return None
    if quota == n:
        return sorted_scores[0]
    first = bisect_right(sorted_scores, sorted_scores[n - quota - 1])
    return sorted_scores[first] if first < n else None


def fit_tail_ppm(cubes, budget):
    """Most permissive ppm whose pooled calibration false alarms fit the cap."""
    if budget < 0:
        raise ValueError("The false-alarm budget must be nonnegative.")
    activation = []
    for data in cubes:
        scores = sorted(step.trough for step in data.small)
        n = len(scores)
        for step in data.small:
            if step.crossing is False:
                rank = n - bisect_left(scores, step.trough)
                activation.append((rank * PPM + n - 1) // n)
    if len(activation) <= budget:
        return PPM
    # At this next activation at least budget + 1 negatives would alert.
    return sorted(activation)[budget] - 1


def compare(data, rule):
    scores = sorted(step.trough for step in data.small)
    tail = rule["upper_tail_ppm"]
    cutoff = regional_cutoff(scores, tail)
    absolute = summarize(data, rule["absolute_ridge_percent"])
    percentile = summarize(data, float("inf") if cutoff is None else cutoff)
    candidate = percentile["methods"]["frozen_ridge"]
    small = candidate["by_small_step"]
    return {
        "cube": data.cube,
        "ridge_checks": len(scores),
        "quota": len(scores) * tail // PPM,
        "alerts_including_unlabeled": (
            len(scores) - bisect_left(scores, cutoff) if cutoff is not None else 0
        ),
        "min_admitted_trough_percent": cutoff,
        "unlabeled_small_steps": percentile["unlabeled_small_steps"],
        "same_sheet_small_steps": sum(c["tn"] + c["fp"] for c in small),
        "small_crossings": sum(c["tp"] + c["fn"] for c in small),
        "large_steps": data.large,
        "methods": {
            "continuation": absolute["methods"]["continuation"],
            "absolute_ridge": absolute["methods"]["frozen_ridge"],
            "regional_percentile": candidate,
        },
    }


def calibration(cubes):
    previous = json.loads(AUDIT_PATH.read_bytes())
    anchor = previous["rule"]
    if [c.cube for c in cubes] != previous["development"]:
        raise ValueError("Calibration requires the original E and F grids.")
    budget = anchor["calibration_small_false_alarm_budget"]
    tail = fit_tail_ppm(cubes, budget)
    rule = {
        "upper_tail_ppm": tail,
        "percentile": 100 - tail / 10_000,
        "population": "All unique post-warmup 0/1-pixel CT steps per cube, including unlabeled steps.",
        "admission": "Count all scores >= the step score. Alert when count * 1000000 <= upper_tail_ppm * population size.",
        "large_gap_percent": GAP_THRESHOLD,
        "absolute_ridge_percent": anchor["min_trough_percent"],
        "small_false_alarm_budget": budget,
        "calibration_same_sheet_small_steps": anchor[
            "calibration_same_sheet_small_steps"
        ],
    }
    regions = [compare(c, rule) for c in cubes]
    for region, baseline in zip(regions, previous["regions"], strict=True):
        if (
            region["cube"] != baseline["cube"]
            or region["ridge_checks"] != baseline["ridge_checks"]
            or region["methods"]["absolute_ridge"]
            != baseline["methods"]["frozen_ridge"]
            or region["methods"]["continuation"] != baseline["methods"]["continuation"]
        ):
            raise ValueError(
                "Calibration grid or baseline differs from the ridge audit."
            )
    return {
        "development": [c.cube for c in cubes],
        "known_jump_region": FRESH_G,
        "fresh_region": FRESH_H,
        "criterion": "Catch more small crossings than continuation and meet both its observed small FP count and the floored E/F small FP rate.",
        "rule": rule,
        "regions": regions,
    }


def calibrate(cache, offline):
    with ProcessPoolExecutor(max_workers=2) as pool:
        cubes = list(
            pool.map(collect, CONTINUATION_HOLDOUTS, repeat(cache), repeat(offline))
        )
    return calibration(cubes)


def budget_check(region, rule):
    methods = region["methods"]
    new = methods["regional_percentile"]["by_small_step"]
    old = methods["continuation"]["by_small_step"]
    rate_cap = (
        region["same_sheet_small_steps"]
        * rule["small_false_alarm_budget"]
        // rule["calibration_same_sheet_small_steps"]
    )
    continuation_cap = sum(c["fp"] for c in old)
    fp = sum(c["fp"] for c in new)
    more = sum(c["tp"] for c in new) > sum(c["tp"] for c in old)
    return {
        "small_fp_at_calibration_rate": rate_cap,
        "previous_continuation_small_fp": continuation_cap,
        "percentile_small_fp": fp,
        "within_calibration_rate": fp <= rate_cap,
        "within_previous_continuation": fp <= continuation_cap,
        "more_small_catches_than_continuation": more,
        "meets_criterion": more and fp <= min(rate_cap, continuation_cap),
    }


def known_jump(data, region, rule, cache, offline):
    """Revisit G's exact tracked edge and rank its unrounded CT score."""
    z, x, a, b = 20, 89, 72, 73
    _, height, width = SHAPE
    ct = scan_data.unpack_nrrd(
        scan_data.cube_bytes(cache, "volume", offline, FRESH_G), "volume"
    )
    offset = z * height * width
    plane = [ct[offset + i * width : offset + (i + 1) * width] for i in range(height)]
    start = max(s for s in STARTS if s <= x)
    if z not in SECTIONS or not any(
        (start + i, rows[i - 1], rows[i]) == (x, a, b)
        for _, rows, indices in grid_window(plane, start, set())
        for i in indices
    ):
        raise ValueError("The known G crossing is missing from the scoring grid.")
    score = ContinuationDetector(ct, SHAPE).trough(z, x, a, b)
    mask = scan_data.unpack_nrrd(
        scan_data.cube_bytes(cache, "mask", offline, FRESH_G), "mask"
    )
    ids = [
        struct.unpack_from("<H", mask, 2 * (offset + y * width + col))[0]
        for y, col in ((a, x - 1), (b, x))
    ]
    if ids != [18, 19]:
        raise ValueError("Reference sheet IDs differ at the known G crossing.")
    cutoff = region["min_admitted_trough_percent"]
    return {
        "section": z,
        "column": x,
        "rows": [a, b],
        "sheet_ids": ids,
        "trough_percent": score,
        "ct_scores_at_or_above": sum(s.trough >= score for s in data.small),
        "absolute_ridge_alert": score >= rule["absolute_ridge_percent"],
        "regional_percentile_alert": cutoff is not None and score >= cutoff,
    }


def check(part, cache, offline):
    raw = CALIBRATION_PATH.read_bytes().replace(b"\r\n", b"\n")
    frozen = json.loads(raw)
    if (
        frozen["development"] != list(CONTINUATION_HOLDOUTS)
        or frozen["known_jump_region"] != FRESH_G
        or frozen["fresh_region"] != FRESH_H
        or frozen["rule"]["large_gap_percent"] != GAP_THRESHOLD
    ):
        raise ValueError("Frozen percentile protocol does not match the evaluation.")
    cube = FRESH_G if part == "g" else FRESH_H
    data = collect(cube, cache, offline)
    rule = frozen["rule"]
    region = compare(data, rule)
    result = {
        "frozen_calibration_sha256": hashlib.sha256(raw).hexdigest(),
        "upper_tail_ppm": rule["upper_tail_ppm"],
        "region": region,
        "budget_check": budget_check(region, rule),
    }
    if part == "g":
        result["known_jump"] = known_jump(data, region, rule, cache, offline)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=("calibrate", "g", "holdout"))
    parser.add_argument("--cache", type=Path, default=scan_data.ROOT / ".scan-cache")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.part == "calibrate":
        result = calibrate(args.cache, args.offline)
    else:
        result = check(args.part, args.cache, args.offline)
    report = json.dumps(result, indent=2, allow_nan=False) + "\n"
    if args.output:
        scan_data.atomic_write(args.output, report.encode())
    else:
        print(report, end="")
