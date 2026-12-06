"""Swap A and B in equal-sized texture fits to measure transfer at equal false alarms."""

import argparse
import json
from pathlib import Path

import numpy as np

import scan_data
from evaluate import HOLDOUTS, SECTIONS
from fit_texture import (
    fit_classifier,
    labeled_tracker_pairs,
    patch_features,
    read_cube,
    sample_pairs,
)
from texture import TEXTURE_THRESHOLD


def diagnose(cache: Path, offline: bool):
    training, testing = {}, {}
    original = scan_data.CUBE
    for i, cube in enumerate((original, *HOLDOUTS)):
        volume = read_cube(cache, offline, cube, "volume")
        mask = read_cube(cache, offline, cube, "mask")
        rows = sample_pairs(volume, mask, i)
        training[cube] = patch_features(volume, rows[:, :4]), rows[:, 4]
        if cube in HOLDOUTS:
            grid = np.concatenate(
                [labeled_tracker_pairs(volume, mask, z) for z in SECTIONS]
            )
            testing[cube] = patch_features(volume, grid[:, :4]), grid[:, 4].astype(bool)

    report = json.loads((scan_data.ROOT / "docs/texture-results.json").read_bytes())
    budgets = {
        r["cube"]: sum(c["fp"] for c in r["combined_by_small_step"])
        for r in report["regions"]
    }
    class_sizes = [
        min(np.count_nonzero(training[c][1] == target) for c in HOLDOUTS)
        for target in (0, 1)
    ]
    results = []
    for cube in HOLDOUTS:
        features, targets = training[cube]
        rng = np.random.default_rng(4102)
        indices = np.sort(
            np.concatenate(
                [
                    rng.choice(np.flatnonzero(targets == target), count, replace=False)
                    for target, count in enumerate(class_sizes)
                ]
            )
        )
        train_x, train_y = training[original]
        labels = np.concatenate([train_y, targets[indices]])
        model = fit_classifier(np.concatenate([train_x, features[indices]]), labels)
        for test_cube, (test_x, crossed) in testing.items():
            scores = np.round(100 * model.predict_proba(test_x)[:, 1], 2)
            budget = budgets[test_cube]
            same_sheet = scores[~crossed]
            cutoff = np.sort(same_sheet)[-budget]
            if np.count_nonzero(same_sheet >= cutoff) > budget:
                cutoff = round(cutoff + 0.01, 2)
            results.append(
                {
                    "training": [original, cube],
                    "training_pairs": len(labels),
                    "training_crossings": int(labels.sum()),
                    "test": test_cube,
                    "small_crossings": int(crossed.sum()),
                    "median_crossing_score": float(np.median(scores[crossed])),
                    "caught_at_63": int(
                        np.count_nonzero(scores[crossed] >= TEXTURE_THRESHOLD)
                    ),
                    "false_alarms_at_63": int(
                        np.count_nonzero(same_sheet >= TEXTURE_THRESHOLD)
                    ),
                    "matched_cutoff": float(cutoff),
                    "caught_at_budget": int(
                        np.count_nonzero(scores[crossed] >= cutoff)
                    ),
                    "false_alarms_at_budget": int(
                        np.count_nonzero(same_sheet >= cutoff)
                    ),
                }
            )
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=scan_data.ROOT / ".scan-cache")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    print(json.dumps(diagnose(args.cache, args.offline), indent=2))
