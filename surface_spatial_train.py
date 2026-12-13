"""Fit cross-column contextual layers on the original 31 fitting cubes."""

import argparse
import json
import resource
from contextlib import ExitStack
from itertools import pairwise
from pathlib import Path

import numpy as np
import torch
from torch.nn import functional as F

from surface_context_data import CACHE, CHANNELS, planes
from surface_context_net import WEIGHTS as V4_WEIGHTS
from surface_context_net import ContextNet, restore_weights, save_weights
from surface_context_train import affinity_targets
from surface_spatial_data import FIT_CACHE
from surface_spatial_net import SpatialNet, reflect_columns
from surface_spatial_panel import historical


def read_training():
    inputs = [(region, path / f"{region}.npz", extra) for region in historical()[0]
              for path, extra in ((CACHE, False), (FIT_CACHE, True))]
    total = 0
    for _, path, _ in inputs:
        with np.load(path, allow_pickle=False) as data:
            total += int(data["starts"][-1])
    features = np.empty((total, CHANNELS, 25, 69), dtype=np.float16)
    truth = np.empty((total, 25, 69), dtype=np.int8)
    charts = []
    offset = 0
    for region, path, extra in inputs:
        with np.load(path, allow_pickle=False) as data:
            slab, tracks, starts = (data[k] for k in ("slab", "tracks", "starts"))
            truth[offset:offset + len(slab)] = data["truth"]
        for start, end in pairwise(starts):
            features[offset + start:offset + end] = planes(
                slab[start:end].transpose(1, 0, 2), tracks[start:end].transpose(1, 0, 2)
            )
            charts.append((offset + start, offset + end, extra, region.startswith("10192_")))
        offset += len(slab)
    return features, truth, charts


def draw(charts, rng, window, hard_focus=False):
    examples = []
    for begin, end, extra, hard in charts:
        if hard_focus:
            use = 1 if hard else (.32 if extra else .60)
            if rng.random() >= use:
                continue
            repeats = 1 + int(hard and rng.random() < .85)
        else:
            if extra and rng.random() >= (.77 if hard else .48):
                continue
            repeats = 1 + int(hard and rng.random() < .35)
        for _ in range(repeats):
            start = rng.integers(begin, max(begin, end - window) + 1)
            examples.append(np.arange(start, start + window).clip(begin, end - 1))
    rng.shuffle(examples)
    return np.asarray(examples)


def augment(x, y, rng):
    if rng.random() < .5:
        x, y = reflect_columns(x), y.flip(1)
    if rng.random() < .5:
        x, y = x.flip(-2), y.flip(-2)
    if rng.random() < .5:
        x, y = x.flip(-1), y.flip(-1)
    x[:, :, :4] *= float(rng.uniform(.89, 1.11))
    x[:, :, :4] += float(rng.uniform(-.12, .12))
    if rng.random() < .16:
        x[:, :, int(rng.integers(4, 7))] = 0
    return x, y


def link_loss(logits, labels):
    positive, known = affinity_targets(labels)
    error = F.binary_cross_entropy_with_logits(logits[..., :-1, :], positive, reduction="none")
    return (error * (1 + 2 * positive) * known).sum() / known.sum().clamp_min(1)


def loss_values(logits, y):
    batch, cols, rows, depths = y.shape
    flat_y = y.flatten(0, 1)
    flat = logits.flatten(0, 1)
    error = F.cross_entropy(flat[:, :3], flat_y, ignore_index=-100, reduction="none")
    nearby = F.max_pool1d((flat_y == 2).float(), 9, stride=1, padding=4)
    weights = torch.where(flat_y == 2, 1.4, torch.where(flat_y == 1, 1.05 + .40 * nearby, .42))
    weights = weights * (flat_y >= 0)
    dense = (error * weights).sum() / weights.sum().clamp_min(1)
    transverse = link_loss(flat[:, 3:8], flat_y)
    axial_y = y.transpose(1, 2).reshape(batch * rows, cols, depths)
    axial_prediction = logits[:, :, 8:].permute(0, 3, 2, 1, 4).reshape(batch * rows, 5, cols, depths)
    longitudinal = link_loss(axial_prediction, axial_y)
    return dense + .17 * transverse + .10 * longitudinal, dense


def average_checkpoints(paths, output):
    with ExitStack() as cleanup:
        runs = [cleanup.enter_context(np.load(path, allow_pickle=False)) for path in paths]
        final = runs[-1]
        blended = {}
        for name in final.files:
            sample = final[name]
            if np.issubdtype(sample.dtype, np.floating):
                blended[name] = np.mean([run[name] for run in runs], axis=0, dtype=np.float64).astype(sample.dtype)
            else:
                blended[name] = sample
        with output.open("wb") as handle:
            np.savez_compressed(handle, **blended)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=4)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--batch", type=int, default=7)
    parser.add_argument("--window", type=int, default=9)
    parser.add_argument("--warm-start", type=Path, help="Continue a saved spatial checkpoint.")
    parser.add_argument("--hard-focus", action="store_true", help="Prioritize the 10192 fitting charts.")
    parser.add_argument("--average", type=Path, nargs="+", help="Average existing spatial model checkpoints.")
    args = parser.parse_args()
    if min(args.epochs, args.threads, args.batch) < 1 or not 3 <= args.window <= 19:
        parser.error("Use positive counts and a window of 3 to 19 contiguous rays.")
    args.output.mkdir(parents=True, exist_ok=True)
    if args.average:
        average_checkpoints(args.average, args.output / "averaged.npz")
        return
    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    seed = 27824 if args.warm_start else 27823
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    if args.warm_start:
        model = restore_weights(SpatialNet().to(memory_format=torch.channels_last), args.warm_start)
    else:
        prior = restore_weights(ContextNet(), V4_WEIGHTS)
        model = SpatialNet().to(memory_format=torch.channels_last)
        model.load_state_dict(prior.state_dict(), strict=False)
    features, truth, charts = read_training()
    print(f"{len(charts)} fitting traces and {len(features)} cached columns", flush=True)
    new, old = [], []
    for name, value in model.named_parameters():
        (new if name.startswith(("mix", "column_head")) else old).append(value)
    scale = .60 if args.warm_start else 1
    optimizer = torch.optim.AdamW([{"params": old, "lr": scale * .00038},
                                   {"params": new, "lr": scale * .0015}],
                                  weight_decay=.00016)
    report = []
    for epoch in range(1, args.epochs + 1):
        indices = draw(charts, rng, args.window, args.hard_focus)
        total = dense_total = 0
        for start in range(0, len(indices), args.batch):
            rows = indices[start:start + args.batch]
            x = torch.from_numpy(features[rows]).float()
            y = torch.from_numpy(truth[rows].astype(np.int64))
            x, y = augment(x, y, rng)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device_type="cpu", dtype=torch.bfloat16):
                loss, dense = loss_values(model(x), y)
            loss.backward()
            optimizer.step()
            total += float(loss.detach()) * len(rows)
            dense_total += float(dense.detach()) * len(rows)
        save_weights(model, args.output / f"epoch-{epoch:02}.npz")
        stats = {"epoch": epoch, "training_windows": len(indices), "loss": total / len(indices),
                 "dense_loss": dense_total / len(indices),
                 "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
        report.append(stats)
        (args.output / "training.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(stats), flush=True)


if __name__ == "__main__":
    main()
