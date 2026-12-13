"""Fit the contextual CT model only on the original 15 and previously scored v3 16."""

import argparse
import json
import resource
from itertools import pairwise
from pathlib import Path

import numpy as np
import torch
from torch.nn import functional as F

from surface_context_data import CACHE, CHANNELS, PAD, planes
from surface_context_net import SHIFTS, ContextNet, restore_weights, save_weights
from surface_context_panel import split


def assemble(cache):
    """Load float16 planes and keep each chart's extent for stratified column sampling."""
    training, _ = split()
    sizes = []
    for region in training:
        with np.load(cache / f"{region}.npz", allow_pickle=False) as data:
            sizes.append(int(data["starts"][-1]))
    total = sum(sizes)
    features = np.empty((total, CHANNELS, 25, 69), dtype=np.float16)
    labels = np.empty((total, 25, 69), dtype=np.int8)
    charts = []
    offset = 0
    for region, size in zip(training, sizes, strict=True):
        with np.load(cache / f"{region}.npz", allow_pickle=False) as data:
            slab, tracks, starts = (data[key] for key in ("slab", "tracks", "starts"))
            labels[offset:offset + size] = data["truth"]
        for start, end in pairwise(starts):
            selected = slice(start, end)
            features[offset + start:offset + end] = planes(
                slab[selected].transpose(1, 0, 2), tracks[selected].transpose(1, 0, 2)
            )
            charts.append((offset + start, offset + end))
        offset += size
    return features, labels, charts


def draw_columns(charts, rng, per_chart):
    chosen = [rng.choice(end - start, min(end - start, per_chart), replace=False) + start
              for start, end in charts]
    rows = np.concatenate(chosen)
    rng.shuffle(rows)
    return rows


def augment(x, y, rng):
    """Reflect the transverse and normal axes and perturb CT contrast slightly."""
    if rng.random() < .5:
        x, y = x.flip(-2), y.flip(-2)
    if rng.random() < .5:
        x, y = x.flip(-1), y.flip(-1)
    if rng.random() < .5:
        x[:, [0, 2]] = x[:, [2, 0]]
    x[:, :4] *= float(rng.uniform(.9, 1.1))
    x[:, :4] += float(rng.uniform(-.12, .12))
    if rng.random() < .18:
        x[:, int(rng.integers(4, 7))] = 0
    return x.contiguous(memory_format=torch.channels_last), y


def affinity_targets(y):
    pair_labels = F.pad(y[:, 1:], (2, 2), value=-100)
    window = pair_labels.unfold(-1, len(SHIFTS), 1)
    source = y[:, :-1, :, None]
    positive = (source == 2) & (window == 2)
    known = (source >= 0) & (window >= 0)
    return positive.permute(0, 3, 1, 2).float(), known.permute(0, 3, 1, 2)


def losses(logits, labels, weights):
    classes = F.cross_entropy(logits[:, :3], labels, weight=weights, ignore_index=-100)
    positive, known = affinity_targets(labels)
    affinity = F.binary_cross_entropy_with_logits(logits[:, 3:, :-1], positive, reduction="none")
    weighted = affinity * (1 + 2 * positive) * known
    return classes + .22 * (weighted.sum() / known.sum().clamp_min(1)), classes



def decision_loss(logits, labels):
    """Reward selecting one target point on an eligible training ray."""
    truth = labels[..., PAD:-PAD]
    logits = logits[:, :3, :, PAD:-PAD].float()
    probability = logits.softmax(dim=1)
    utility = probability[:, 2].clamp_min(1e-5).log() - 9 * probability[:, 1]
    utility = utility.masked_fill(truth < 0, -20)
    weights = (4 * utility).softmax(dim=-1)
    target = truth == 2
    eligible = target.any(dim=-1)
    eligible[:, eligible.shape[1] // 2] = False
    success = (weights * target).sum(dim=-1)
    contacts = (weights * (truth == 1)).sum(dim=-1)
    loss = -success.clamp_min(1e-6).log() + 2 * contacts
    return (loss * eligible).sum() / eligible.sum().clamp_min(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=9)
    parser.add_argument("--schedule-epochs", type=int, help="Use the learning-rate schedule of a longer run.")
    parser.add_argument("--columns", type=int, default=12)
    parser.add_argument("--batch", type=int, default=64)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--warm-start", type=Path, help="Continue an existing supervised checkpoint.")
    parser.add_argument("--decision", action="store_true", help="Fine-tune with a supervised ray decision loss.")
    args = parser.parse_args()
    schedule = args.schedule_epochs if args.schedule_epochs is not None else args.epochs
    if schedule < args.epochs:
        parser.error("The schedule needs at least as many epochs as the run.")
    if min(args.epochs, args.columns, args.batch, args.threads) < 1:
        parser.error("Choose positive training counts.")
    if args.decision and args.warm_start is None:
        parser.error("Decision fine-tuning requires a supervised starting checkpoint.")
    args.output.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    seed = 13923 if args.warm_start else 12973
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    data, labels, charts = assemble(args.cache)
    model = ContextNet().to(memory_format=torch.channels_last)
    if args.warm_start is not None:
        restore_weights(model, args.warm_start)
    learning_rate = .00075 if args.warm_start else .0026
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate, weight_decay=.0002)
    weights = torch.tensor([.42, 1.05, 1.4])
    print(f"{len(charts)} charts and {len(data)} cached columns", flush=True)
    log = []
    for epoch in range(1, args.epochs + 1):
        model.train()
        chosen = draw_columns(charts, rng, args.columns)
        total = primary = 0.0
        for group in optimizer.param_groups:
            group["lr"] = learning_rate * (.40 + .60 * (1 - (epoch - 1) / schedule))
        for start in range(0, len(chosen), args.batch):
            indices = chosen[start:start + args.batch]
            x = torch.from_numpy(data[indices]).float()
            truth = torch.from_numpy(labels[indices].astype(np.int64))
            x, truth = augment(x, truth, rng)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device_type="cpu", dtype=torch.bfloat16):
                logits = model(x)
                loss, classes = losses(logits, truth, weights)
                if args.decision:
                    loss = loss + .22 * decision_loss(logits, truth)
            loss.backward()
            optimizer.step()
            total += loss.item() * len(indices)
            primary += classes.item() * len(indices)
        save_weights(model, args.output / f"epoch-{epoch:02}.npz")
        metrics = {"epoch": epoch, "columns": len(chosen), "loss": total / len(chosen),
                   "class_loss": primary / len(chosen),
                   "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
        log.append(metrics)
        (args.output / "training.json").write_text(json.dumps(log, indent=2) + "\n")
        print(json.dumps(metrics), flush=True)


if __name__ == "__main__":
    main()
