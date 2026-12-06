"""Compare three detectors on the same fixed, label-independent sampling grid."""

import argparse
import hashlib
import json
import struct
from collections import Counter
from pathlib import Path

import scan_data
from detector import DEFAULT_THRESHOLD, GAP_THRESHOLD, gap_score, track
from texture import MODEL_PATH, TEXTURE_THRESHOLD, TextureDetector

# The earlier gap-detector holdouts became development cubes for texture.
HOLDOUTS = ("07376_03024_04048", "10192_03792_03792")
FRESH = ("00064_02664_04304", "08400_04304_03280")
SHAPE = (scan_data.SIZE,) * 3
SECTIONS = range(4, 256, 8)
STARTS = range(0, 256, 64)
SEEDS = range(8, 256, 16)
WARMUP = 4


def outcome(crossing: bool, alert: bool) -> str:
    if crossing:
        return "tp" if alert else "fn"
    return "fp" if alert else "tn"


def evaluate_cube(cube: str, ct: bytes, mask: bytes) -> dict:
    texture = TextureDetector(ct, SHAPE)
    totals = {
        name: Counter(dict.fromkeys(("tp", "fp", "fn", "tn"), 0))
        for name in ("step", "gap", "combined")
    }
    eligible = unscored = duplicates = 0
    crossing_steps = [0] * 11
    tiny = [Counter(dict.fromkeys(("tp", "fp", "fn", "tn"), 0)) for _ in range(2)]
    paired = Counter(
        dict.fromkeys(
            ("rescued", "new_misses", "avoided_false_alarms", "new_false_alarms"), 0
        )
    )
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
            for seed in SEEDS:
                ys = track(plane, start, start + 63, seed)
                for i in range(WARMUP + 1, len(ys)):
                    x, a, b = start + i, ys[i - 1], ys[i]
                    edge = (x, a, b)
                    if edge in seen:
                        duplicates += 1
                        continue
                    seen.add(edge)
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
                    combined = new
                    if size <= 1:
                        combined = texture.score(z, x, a, b) >= TEXTURE_THRESHOLD
                        tiny[size][outcome(crossed, combined)] += 1
                    totals["step"][outcome(crossed, old)] += 1
                    totals["gap"][outcome(crossed, new)] += 1
                    totals["combined"][outcome(crossed, combined)] += 1
                    if old != new:
                        if crossed:
                            paired["rescued" if new else "new_misses"] += 1
                        else:
                            paired[
                                "new_false_alarms" if new else "avoided_false_alarms"
                            ] += 1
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
    return {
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


def run(cache: Path, offline: bool) -> dict:
    regions = []
    for name in (*HOLDOUTS, *FRESH):
        ct = scan_data.unpack_nrrd(
            scan_data.cube_bytes(cache, "volume", offline, name), "volume"
        )
        mask = scan_data.unpack_nrrd(
            scan_data.cube_bytes(cache, "mask", offline, name), "mask"
        )
        result = evaluate_cube(name, ct, mask)
        print(
            name,
            json.dumps(result["counts"]),
            json.dumps(result["combined_by_small_step"]),
            flush=True,
        )
        regions.append(result)
    return {
        "step_px": DEFAULT_THRESHOLD,
        "gap_percent": GAP_THRESHOLD,
        "texture_cutoff": TEXTURE_THRESHOLD,
        "texture_model_sha256": hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest(),
        "development": [scan_data.CUBE, *HOLDOUTS],
        "fresh": list(FRESH),
        "regions": regions,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=scan_data.ROOT / ".scan-cache")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    results = json.dumps(run(args.cache, args.offline), indent=2) + "\n"
    if args.output:
        scan_data.atomic_write(args.output, results.encode())
    else:
        print(results)
