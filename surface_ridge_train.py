"""Fit CT-only depth scoring with supervision from the original 15 regions."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import lightgbm as lgb
import numpy as np

from scan_data import HASHES, SURFACE_TEST
from surface_benchmark import STEP, WIDTH, eligible_rays, guides, labels_at, load_pair
from surface_grow import grow, sample
from surface_ridge import candidate_features

TRAINING = tuple(region for region in HASHES if region not in SURFACE_TEST)


def training_rows(region, *, offline):
    ct, labels = load_pair(region, offline)
    rng = np.random.default_rng(int(region.replace("_", "")))
    inputs = []
    targets = []
    offsets = np.arange(-WIDTH, WIDTH + 1)
    for sheet, rail in guides(labels):
        profile, base, _, normal = grow(ct, rail, WIDTH, STEP, comparisons=True)
        slab = sample(ct, base[..., None, :] + np.arange(-WIDTH - 10, WIDTH + 11)[:, None] * normal)
        features, _ = candidate_features(slab, (profile - base) @ normal, WIDTH, STEP)
        valid = np.flatnonzero(eligible_rays(labels, sheet, base, normal))
        selected = rng.choice(valid, min(42, len(valid)), replace=False)
        sites = base.reshape(-1, 3)[selected, None, :] + offsets[:, None] * normal
        found = labels_at(labels, sites)
        usable = found >= 0
        inputs.append(features.reshape(-1, len(offsets), features.shape[-1])[selected][usable])
        targets.append(np.where(found == sheet, 2, found > 0)[usable].astype(np.uint8))
    print(region, len(inputs), flush=True)
    return np.concatenate(inputs), np.concatenate(targets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("Choose at least one worker.")
    args.model.parent.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(args.jobs) as pool:
        groups = list(pool.map(partial(training_rows, offline=args.offline), TRAINING))
    inputs = np.concatenate([group[0] for group in groups])
    targets = np.concatenate([group[1] for group in groups])
    print("Training candidates by class", np.bincount(targets), flush=True)
    dataset = lgb.Dataset(inputs, label=targets)
    params = {
        "objective": "multiclass", "num_class": 3, "seed": 177,
        "deterministic": True, "force_col_wise": True, "num_threads": args.jobs,
        "learning_rate": .095, "num_leaves": 24, "min_data_in_leaf": 120,
        "feature_fraction": .9, "verbosity": -1,
    }
    model = lgb.train(params, dataset, num_boost_round=105)
    model.save_model(args.model)


if __name__ == "__main__":
    main()
