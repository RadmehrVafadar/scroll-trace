"""Prepare CT-only trace features and build geographically separated training caches."""

import argparse
import os
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from scan_data import HASHES, ROOT
from surface_benchmark import STEP, WIDTH, guides, labels_at, load_pair
from surface_center import advect, center_offsets
from surface_context_panel import split
from surface_grow import grow, sample

PAD = 10
CHANNELS = 9
CACHE = ROOT / ".scan-cache" / "context-v1"


def trace_inputs(ct, profile, base, normal, width, step):
    """Keep the benchmark's fixed grid and derive every feature from CT and marks."""
    depths = np.arange(-width - PAD, width + PAD + 1)
    slab = sample(ct, base[..., None, :] + depths[:, None] * normal)
    initial = (profile - base) @ normal
    optical = advect(slab, width, step)
    seed = np.nan_to_num(initial[len(base) // 2])
    flow = np.clip(optical + seed, -width, width)
    center = center_offsets(slab, initial, width)
    tracks = np.stack((initial, flow, center), axis=-1)
    return slab.astype(np.float16), tracks.astype(np.float16)


def planes(slab, tracks, columns=None):
    """Form one transverse CT plane per column, with the two neighboring planes."""
    slab = np.asarray(slab, dtype=np.float32)
    tracks = np.asarray(tracks, dtype=np.float32)
    rows, cols, depth = slab.shape
    middle = rows // 2
    if columns is None:
        columns = np.arange(cols)
    center = depth // 2
    guide_value = np.nanmedian(slab[middle, :, center])
    guide_value = 128.0 if not np.isfinite(guide_value) else guide_value
    image = np.nan_to_num(slab, nan=guide_value - 32)
    axis = np.arange(depth, dtype=np.float32) - center
    source = image[:, columns]
    channels = [(image[:, np.clip(columns + offset, 0, cols - 1)] - guide_value) / 42
                for offset in (-1, 0, 1)]
    channels.append((source - 128) / 64)
    for index, sigma in enumerate((1.7, 2.5, 1.7)):
        offset = axis - tracks[:, columns, index, None]
        channels.append(np.nan_to_num(np.exp(-.5 * (offset / sigma) ** 2)))
    offsets = axis - np.nan_to_num(tracks[middle, columns, 0, None])
    seed = np.zeros_like(source)
    seed[middle] = np.exp(-.5 * (offsets / 1.25) ** 2)
    channels.append(seed)
    row_distance = np.abs(np.arange(rows, dtype=np.float32) - middle) / max(1, middle)
    channels.append(np.broadcast_to(row_distance[:, None, None], source.shape))
    return np.ascontiguousarray(np.stack(channels, axis=0).transpose(2, 0, 1, 3), dtype=np.float32)


def make_region(item, *, cache, offline):
    region, hashes = item
    HASHES[region] = hashes
    path = cache / f"{region}.npz"
    if path.is_file():
        return region
    ct, labels = load_pair(region, offline)
    slabs, tracks, targets, starts = [], [], [], [0]
    depths = np.arange(-WIDTH - PAD, WIDTH + PAD + 1)
    for sheet, rail in guides(labels):
        profile, base, _, normal = grow(ct, rail, WIDTH, STEP, comparisons=True)
        slab, proposals = trace_inputs(ct, profile, base, normal, WIDTH, STEP)
        found = labels_at(labels, base[..., None, :] + depths[:, None] * normal)
        truth = np.where(found == sheet, 2, np.where(found > 0, 1, np.where(found == 0, 0, -100)))
        slabs.append(slab.transpose(1, 0, 2))
        tracks.append(proposals.transpose(1, 0, 2))
        targets.append(truth.transpose(1, 0, 2).astype(np.int8))
        starts.append(starts[-1] + slab.shape[1])
    if not slabs:
        raise ValueError(f"No simulated guides in training cube {region}.")
    pending = path.with_suffix(".tmp")
    with pending.open("wb") as handle:
        np.savez(handle, slab=np.concatenate(slabs), tracks=np.concatenate(tracks),
                 truth=np.concatenate(targets), starts=np.asarray(starts))
    os.replace(pending, path)
    print(region, len(slabs), starts[-1], flush=True)
    return region


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("Choose at least one worker.")
    args.cache.mkdir(parents=True, exist_ok=True)
    training, _ = split()
    with ProcessPoolExecutor(args.jobs) as pool:
        list(pool.map(partial(make_region, cache=args.cache, offline=args.offline), training.items()))


if __name__ == "__main__":
    main()
