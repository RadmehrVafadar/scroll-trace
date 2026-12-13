"""Cache supplementary fitting charts and repeated validation geometry separately."""

import argparse
import os
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import pairwise, permutations

import numpy as np

from scan_data import HASHES, ROOT
from surface_benchmark import STEP, WIDTH, eligible_rays, guides, labels_at, load_pair
from surface_context_data import PAD, trace_inputs
from surface_grow import grow
from surface_spatial_panel import historical

FIT_CACHE = ROOT / ".scan-cache/spatial-fit-v1"
VALIDATION_CACHE = ROOT / ".scan-cache/spatial-validation-v1"


def extra_guides(labels):
    """Use a shifted, deterministic sampling grid on fitting regions only."""
    for axes in permutations(range(3)):
        scan = labels.transpose(axes)
        for section in (48, 112, 176, 208):
            for start in (64, 160):
                columns = np.arange(start, start + 49, 16)
                columns_of_runs = []
                for col in columns:
                    depth = scan[section, :, col]
                    boundaries = np.r_[0, 1 + np.flatnonzero(np.diff(depth)), len(depth)]
                    runs = {}
                    for lo, hi in pairwise(boundaries):
                        name = int(depth[lo])
                        if name and lo >= 42 and hi <= 214 and hi - lo <= 24:
                            runs.setdefault(name, []).append((lo + hi - 1) / 2)
                    columns_of_runs.append(runs)
                for name in sorted(set.intersection(*(set(runs) for runs in columns_of_runs))):
                    for first in columns_of_runs[0][name]:
                        path = [first]
                        for runs in columns_of_runs[1:]:
                            path.append(min(runs[name], key=lambda x: abs(x - path[-1])))
                        if np.max(np.abs(np.diff(path))) <= 18:
                            local = np.column_stack((np.full(4, section), path, columns))
                            global_zyx = np.empty_like(local)
                            global_zyx[:, axes] = local
                            yield name, global_zyx[:, ::-1]


def write_cache(item, *, cache, vocabulary, offline):
    region, hashes = item
    HASHES[region] = hashes
    path = cache / f"{region}.npz"
    if path.exists():
        return
    ct, labels = load_pair(region, offline)
    fitting = vocabulary == "fitting"
    fields = {k: [] for k in ("slab", "tracks", "truth") if k != "truth" or fitting}
    if not fitting:
        fields.update(base=[], eligible=[], normal=[], sheet=[])
    starts = [0]
    depths = np.arange(-WIDTH - PAD, WIDTH + PAD + 1)
    for index, (sheet, rail) in enumerate(extra_guides(labels) if fitting else guides(labels)):
        if fitting and index % 2:
            continue
        profile, base, _, normal = grow(ct, rail, WIDTH, STEP, comparisons=True)
        slab, proposals = trace_inputs(ct, profile, base, normal, WIDTH, STEP)
        fields["slab"].append(slab.transpose(1, 0, 2))
        fields["tracks"].append(proposals.transpose(1, 0, 2))
        if fitting:
            found = labels_at(labels, base[..., None, :] + depths[:, None] * normal)
            targets = np.where(found == sheet, 2, np.where(found > 0, 1, np.where(found == 0, 0, -100)))
            fields["truth"].append(targets.transpose(1, 0, 2).astype(np.int8))
        else:
            fields["base"].append(base.transpose(1, 0, 2))
            fields["eligible"].append(eligible_rays(labels, sheet, base, normal).T)
            fields["normal"].append(normal)
            fields["sheet"].append(sheet)
        starts.append(starts[-1] + slab.shape[1])
    if not fields["slab"]:
        raise ValueError(f"No guides for {region}.")
    chunks = {"normal", "sheet"}
    data = {key: np.asarray(values) if key in chunks else np.concatenate(values) for key, values in fields.items()}
    pending = path.with_suffix(".tmp")
    with pending.open("wb") as handle:
        np.savez(handle, **data, starts=np.asarray(starts))
    os.replace(pending, path)
    print(region, len(starts) - 1, starts[-1], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=("fitting", "validation"))
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("Choose at least one worker.")
    training, previous, former = historical()
    fitting = args.split == "fitting"
    table = training if fitting else {**previous, **former}
    cache = FIT_CACHE if fitting else VALIDATION_CACHE
    cache.mkdir(parents=True, exist_ok=True)
    action = partial(write_cache, cache=cache, vocabulary=args.split, offline=args.offline)
    with ProcessPoolExecutor(args.jobs) as pool:
        list(pool.map(action, table.items()))


if __name__ == "__main__":
    main()
