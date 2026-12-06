"""Refit the published texture model using only the three development cubes."""

import argparse
import hashlib
import json
from itertools import product
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

import scan_data
from detector import track
from evaluate import HOLDOUTS, SEEDS, STARTS, WARMUP
from texture import describe


def patch_features(volume, coordinates):
    """Batch version of the clipped, pair-centered box sums used for playback."""
    summed = np.pad(volume, ((1, 0),) * 3)
    for axis in range(3):
        summed = summed.cumsum(axis, dtype=np.uint32)
    z, x, a, b = coordinates.T.astype(np.int32)
    depth, height, width = volume.shape

    def boxes(distance, radius):
        def bounds(lo, hi, k, limit):
            return (
                (lo + k * distance - radius).clip(0, limit - 1),
                (hi + k * distance + radius).clip(0, limit - 1) + 1,
            )

        means = {}
        for dz, dy, dx in product((-1, 0, 1), repeat=3):
            zl, zh = bounds(z, z, dz, depth)
            yl, yh = bounds(np.minimum(a, b), np.maximum(a, b), dy, height)
            xl, xh = bounds(x - 1, x, dx, width)
            total = (
                summed[zh, yh, xh]
                - summed[zl, yh, xh]
                - summed[zh, yl, xh]
                - summed[zh, yh, xl]
                + summed[zl, yl, xh]
                + summed[zl, yh, xl]
                + summed[zh, yl, xl]
                - summed[zl, yl, xl]
            )
            means[dz, dy, dx] = total.astype(np.float64) / (
                (zh - zl) * (yh - yl) * (xh - xl)
            )
        return means

    return np.asarray(list(describe(b - a, boxes)), dtype=np.float32).T.copy()


def labeled_tracker_pairs(volume, mask, z):
    """Distinct labeled small steps from the published grid on one section."""
    edges = set()
    plane = list(map(bytes, volume[z]))
    for start in STARTS:
        for seed in SEEDS:
            ys = track(plane, start, start + 63, seed)
            edges.update(
                (start + i, ys[i - 1], ys[i]) for i in range(WARMUP + 1, len(ys))
            )
    x, a, b = np.asarray(sorted(edges)).T
    left, right = mask[z, a, x - 1], mask[z, b, x]
    valid = (abs(a - b) <= 1) & (left != 0) & (right != 0)
    return np.column_stack((np.full_like(x, z), x, a, b, left != right))[valid]


def sample_pairs(volume, mask, cube_index):
    rng = np.random.default_rng(4102 + cube_index)
    batches = []
    for z in range(1, scan_data.SIZE, 2):
        for dy in (-1, 0, 1):
            low = max(0, -dy)
            high = min(scan_data.SIZE, scan_data.SIZE - dy)
            left = mask[z, low:high, :-1]
            right = mask[z, low + dy : high + dy, 1:]
            valid = (left != 0) & (right != 0)
            for crossing, limit in ((True, 96), (False, 110)):
                rows, columns = np.nonzero(valid & ((left != right) == crossing))
                keep = rng.choice(len(rows), min(limit, len(rows)), replace=False)
                a = rows[keep] + low
                batches.append(
                    np.column_stack(
                        (
                            np.full_like(a, z),
                            columns[keep] + 1,
                            a,
                            a + dy,
                            np.full_like(a, crossing),
                        )
                    )
                )

        # Supplement dense voxel pairs with negatives and positives on tracker paths.
        pairs = labeled_tracker_pairs(volume, mask, z)
        positives = np.flatnonzero(pairs[:, 4] == 1)
        negatives = np.flatnonzero(pairs[:, 4] == 0)
        selected = np.r_[
            positives, rng.choice(negatives, min(160, len(negatives)), replace=False)
        ]
        batches.append(pairs[selected])
    return np.concatenate(batches)


def read_cube(cache, offline, cube, kind):
    raw = scan_data.cube_bytes(cache, kind, offline, cube)
    data = scan_data.unpack_nrrd(raw, kind)
    dtype = "u1" if kind == "volume" else "<u2"
    return np.frombuffer(data, dtype=dtype).reshape((scan_data.SIZE,) * 3)


def fit_classifier(features, targets):
    model = HistGradientBoostingClassifier(
        max_iter=300,
        max_leaf_nodes=39,
        max_depth=8,
        learning_rate=0.12,
        l2_regularization=3,
        early_stopping=False,
        random_state=4102,
    )
    with threadpool_limits(limits=4, user_api="openmp"):
        model.fit(features, targets)
    return model


def fit(cache: Path, offline: bool, output: Path):
    features, targets = [], []
    for index, cube in enumerate((scan_data.CUBE, *HOLDOUTS)):
        volume = read_cube(cache, offline, cube, "volume")
        mask = read_cube(cache, offline, cube, "mask")
        sample = sample_pairs(volume, mask, index)
        print(f"{cube}: {len(sample):,} training pairs", flush=True)
        features.append(patch_features(volume, sample[:, :4]))
        targets.append(sample[:, 4])
    model = fit_classifier(np.concatenate(features), np.concatenate(targets))
    # Export the fitted numeric splits and additive leaf values for stdlib inference.
    trees = []
    for (tree,) in model._predictors:
        trees.append(
            [
                float(n["value"])
                if n["is_leaf"]
                else [
                    int(n["feature_idx"]),
                    float(n["num_threshold"]),
                    int(n["left"]),
                    int(n["right"]),
                ]
                for n in tree.nodes
            ]
        )
    payload = json.dumps(
        {"base": float(model._baseline_prediction[0, 0]), "trees": trees},
        separators=(",", ":"),
    ).encode()
    scan_data.atomic_write(output, payload)
    print(f"{output}: {hashlib.sha256(payload).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=scan_data.ROOT / ".scan-cache")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    fit(args.cache, args.offline, args.output)
