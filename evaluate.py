"""Compare CT detectors on the same fixed, label-independent sampling grid."""

import argparse
import hashlib
import json
import struct
from collections import Counter
from pathlib import Path
from statistics import median

import scan_data
from continuation import (
    BAND_ENDS,
    MIN_TEXTURE,
    MIN_TROUGH,
    STRONG_TEXTURE,
    ContinuationDetector,
)
from detector import DEFAULT_THRESHOLD, GAP_THRESHOLD, gap_score, track
from texture import MODEL_PATH, TEXTURE_THRESHOLD, TextureDetector

# The earlier gap-detector holdouts became development cubes for texture.
HOLDOUTS = ("07376_03024_04048", "10192_03792_03792")
FRESH = ("00064_02664_04304", "08400_04304_03280")
CONTINUATION_HOLDOUTS = ("00768_02152_03536", "09168_02512_02768")
SHAPE = (scan_data.SIZE,) * 3
SECTIONS = range(4, 256, 8)
STARTS = range(0, 256, 64)
SEEDS = range(8, 256, 16)
WARMUP = 4


def outcome(crossing: bool, alert: bool) -> str:
    if crossing:
        return "tp" if alert else "fn"
    return "fp" if alert else "tn"


def paired_counts():
    return Counter(
        dict.fromkeys(
            ("rescued", "new_misses", "avoided_false_alarms", "new_false_alarms"), 0
        )
    )


def record_change(counts, crossed, before, after):
    if before != after:
        if crossed:
            counts["rescued" if after else "new_misses"] += 1
        else:
            counts["new_false_alarms" if after else "avoided_false_alarms"] += 1


def grid_window(plane, start, seen):
    """Yield each seeded path and its previously unseen post-warmup edge indices."""
    for seed in SEEDS:
        rows = track(plane, start, start + 63, seed)
        indices = []
        for i in range(WARMUP + 1, len(rows)):
            edge = (start + i, rows[i - 1], rows[i])
            if edge not in seen:
                seen.add(edge)
                indices.append(i)
        yield seed, rows, indices


def evaluate_cube(cube: str, ct: bytes, mask: bytes, *, continuation=False) -> dict:
    texture = TextureDetector(ct, SHAPE)
    candidate = ContinuationDetector(ct, SHAPE) if continuation else None
    methods = (
        ("step", "gap", "combined", "continuation")
        if candidate
        else ("step", "gap", "combined")
    )
    totals = {
        name: Counter(dict.fromkeys(("tp", "fp", "fn", "tn"), 0)) for name in methods
    }
    eligible = unscored = duplicates = 0
    crossing_steps = [0] * 11
    tiny = [Counter(dict.fromkeys(("tp", "fp", "fn", "tn"), 0)) for _ in range(2)]
    alternative_tiny = [c.copy() for c in tiny]
    paired, texture_changes = paired_counts(), paired_counts()
    scores = {True: [], False: []}
    examples = {}
    for z in SECTIONS:
        offset = z * scan_data.SIZE**2
        plane = [
            ct[offset + i * scan_data.SIZE : offset + (i + 1) * scan_data.SIZE]
            for i in range(scan_data.SIZE)
        ]
        labels = struct.unpack_from(f"<{scan_data.SIZE**2}H", mask, 2 * offset)
        seen = set()
        for start in STARTS:
            for seed, ys, indices in grid_window(plane, start, seen):
                duplicates += len(ys) - WARMUP - 1 - len(indices)
                for i in indices:
                    x, a, b = start + i, ys[i - 1], ys[i]
                    before = labels[a * scan_data.SIZE + x - 1]
                    after = labels[b * scan_data.SIZE + x]
                    if not before or not after:
                        unscored += 1
                        continue
                    eligible += 1
                    crossed = before != after
                    size = abs(b - a)
                    if crossed:
                        crossing_steps[size] += 1
                    old = size >= DEFAULT_THRESHOLD
                    new = gap_score(ct, SHAPE, z, x, a, b) >= GAP_THRESHOLD
                    combined = alternative = new
                    if size <= 1:
                        score = texture.score(z, x, a, b)
                        combined = score >= TEXTURE_THRESHOLD
                        tiny[size][outcome(crossed, combined)] += 1
                        if candidate:
                            scores[crossed].append(score)
                            alternative = candidate.alert(z, x, a, b, score)
                            alternative_tiny[size][outcome(crossed, alternative)] += 1
                            record_change(
                                texture_changes, crossed, combined, alternative
                            )
                    if candidate:
                        totals["continuation"][outcome(crossed, alternative)] += 1
                    totals["step"][outcome(crossed, old)] += 1
                    totals["gap"][outcome(crossed, new)] += 1
                    totals["combined"][outcome(crossed, combined)] += 1
                    record_change(paired, crossed, old, new)
                    # Bookmarks illustrate the completed evaluation; they do not filter its counts.
                    key = (
                        "rescued"
                        if crossed and new and not old
                        else "missed"
                        if crossed and not new
                        else ""
                    )
                    keys = [key] if key else []
                    if size <= 1 and (crossed or combined):
                        state = outcome(crossed, combined)
                        keys.extend((f"tiny_{state}", f"tiny_{size}_{state}"))
                    keys = [k for k in keys if k not in examples]
                    if keys and i + 5 < len(ys):
                        left = [
                            labels[ys[j] * scan_data.SIZE + start + j]
                            for j in range(i - 5, i)
                        ]
                        right = [
                            labels[ys[j] * scan_data.SIZE + start + j]
                            for j in range(i, i + 6)
                        ]
                        if all(v == before for v in left) and all(
                            v == after for v in right
                        ):
                            bookmark = {
                                "section": z,
                                "start": start,
                                "seed": seed,
                                "stop": start + 63,
                                "column": x,
                            }
                            for key in keys:
                                examples[key] = bookmark
    result = {
        "cube": cube,
        "traces": len(SECTIONS) * len(STARTS) * len(SEEDS),
        "scored": eligible,
        "unlabeled": unscored,
        "duplicates": duplicates,
        "counts": totals,
        "paired": paired,
        "crossings_by_step_px": crossing_steps,
        "combined_by_small_step": tiny,
        "examples": examples,
    }
    if candidate:
        result["continuation_by_small_step"] = alternative_tiny
        result["continuation_vs_combined"] = texture_changes
        result["small_texture_scores"] = {
            name: {
                "n": len(values),
                "median": median(values) if values else None,
                "at_least_20": sum(v >= 20 for v in values),
                "eligible_for_continuation": sum(v >= MIN_TEXTURE for v in values),
            }
            for name, values in (
                ("crossing", scores[True]),
                ("same_sheet", scores[False]),
            )
        }
    return result


def continuation_summary(holdouts):
    totals = {}
    for name, tiny_key in (
        ("combined", "combined_by_small_step"),
        ("continuation", "continuation_by_small_step"),
    ):
        totals[name] = {
            "small_caught": sum(c["tp"] for r in holdouts for c in r[tiny_key]),
            "false_alarms": sum(r["counts"][name]["fp"] for r in holdouts),
        }
    old, candidate = totals["combined"], totals["continuation"]
    return {
        "small_crossings": sum(sum(r["crossings_by_step_px"][:2]) for r in holdouts),
        "same_sheet_steps": sum(
            r["counts"]["gap"]["fp"] + r["counts"]["gap"]["tn"] for r in holdouts
        ),
        **totals,
        "meets_criterion": candidate["small_caught"] > old["small_caught"]
        and candidate["false_alarms"] <= old["false_alarms"],
    }


def run(cache: Path, offline: bool, *, continuation=False) -> dict:
    regions = []
    development = (scan_data.CUBE, *HOLDOUTS)
    fresh = FRESH
    cubes = (*HOLDOUTS, *FRESH)
    if continuation:
        development = (*development, *FRESH)
        fresh = CONTINUATION_HOLDOUTS
        cubes = (*development, *fresh)
    for name in cubes:
        ct = scan_data.unpack_nrrd(
            scan_data.cube_bytes(cache, "volume", offline, name), "volume"
        )
        mask = scan_data.unpack_nrrd(
            scan_data.cube_bytes(cache, "mask", offline, name), "mask"
        )
        result = evaluate_cube(name, ct, mask, continuation=continuation)
        print(
            name,
            json.dumps(result["counts"]),
            json.dumps(result["combined_by_small_step"]),
            flush=True,
        )
        regions.append(result)
    report = {
        "step_px": DEFAULT_THRESHOLD,
        "gap_percent": GAP_THRESHOLD,
        "texture_cutoff": TEXTURE_THRESHOLD,
        "texture_model_sha256": hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest(),
        "development": list(development),
        "fresh": list(fresh),
        "regions": regions,
    }
    if continuation:
        report["continuation_rule"] = {
            "strong_texture": STRONG_TEXTURE,
            "min_texture": MIN_TEXTURE,
            "min_trough_percent": MIN_TROUGH,
            "section_band_ends": list(BAND_ENDS),
        }
        report["fresh_comparison"] = continuation_summary(
            [r for r in regions if r["cube"] in fresh]
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=scan_data.ROOT / ".scan-cache")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument(
        "--continuation",
        action="store_true",
        help="Evaluate the split-ridge rule on development cubes and fresh E and F.",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    results = (
        json.dumps(
            run(args.cache, args.offline, continuation=args.continuation), indent=2
        )
        + "\n"
    )
    if args.output:
        scan_data.atomic_write(args.output, results.encode())
    else:
        print(results)
