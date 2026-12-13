"""Compare surface growth on public Scroll 1 CT with hidden manual sheet labels."""

import argparse
import json
from collections import Counter
from itertools import pairwise, permutations
from pathlib import Path

import numpy as np

from scan_data import CUBE, ROOT, SIZE, atomic_write, cube_bytes, unpack_nrrd
from surface_grow import grow, sample

DEVELOPMENT = (CUBE, "07376_03024_04048", "10192_03792_03792")
HOLDOUT = ("00000_02408_04560", "02256_02512_04816", "07632_03024_04304",
           "08656_04304_04048", "10448_02512_02256")
WIDTH, STEP = 24, 2
METHODS = ("straight", "independent_profile", "farneback", "grown")


def load_pair(region, offline):
    def read(kind, dtype):
        raw = cube_bytes(ROOT / ".scan-cache", kind, offline, region)
        return np.frombuffer(unpack_nrrd(raw, kind), dtype=dtype).reshape((SIZE,) * 3)
    return read("volume", np.uint8), read("mask", "<u2")


def section_guides(labels):
    for z in (64, 128, 192):
        for start in (48, 144):
            xs = np.arange(start, start + 49, 16)
            rails = []
            for x in xs:
                column = labels[z, :, x]
                sites = {}
                bounds = np.r_[0, 1 + np.flatnonzero(np.diff(column)), len(column)]
                for a, b in pairwise(bounds):
                    sheet = int(column[a])
                    if sheet and a >= 42 and b <= 214 and b - a <= 24:
                        sites.setdefault(sheet, []).append((a + b - 1) / 2)
                rails.append(sites)
            for sheet in sorted(set.intersection(*(set(rail) for rail in rails))):
                for first in rails[0][sheet]:
                    ys = [first]
                    for rail in rails[1:]:
                        ys.append(min(rail[sheet], key=lambda y: abs(y - ys[-1])))
                    if np.max(np.abs(np.diff(ys))) <= 18:
                        yield sheet, np.column_stack((xs, ys, np.full(4, z)))


def guides(labels):
    """Use all six axis orders and only the four seed columns in each window."""
    for axes in permutations(range(3)):
        for sheet, local in section_guides(labels.transpose(axes)):
            original = np.empty_like(local)
            original[:, axes] = local[:, ::-1]
            yield sheet, original[:, ::-1]


def labels_at(mask, xyz):
    valid = np.isfinite(xyz).all(axis=-1)
    ijk = np.rint(np.where(valid[..., None], xyz, 0)).astype(int)
    valid &= np.all((ijk >= 0) & (ijk < np.array(mask.shape[::-1])), axis=-1)
    x, y, z = np.moveaxis(np.where(valid[..., None], ijk, 0), -1, 0)
    return np.where(valid, mask[z, y, x].astype(np.int32), -1)


def optical_flow(ct, base, normal):
    """Advect the same seed with OpenCV's dense Farnebäck optical flow."""
    import cv2

    pad = WIDTH + 10
    depths = np.arange(-pad, pad + 1)
    slab = sample(ct, base[:, :, None, :] + depths[None, None, :, None] * normal)
    cols = (base.shape[1] - 1) * STEP + 1
    sections = [cv2.resize(np.nan_to_num(row.T).astype(np.uint8),
                           (cols, len(depths)), interpolation=cv2.INTER_LINEAR) for row in slab]
    middle = len(base) // 2
    x = np.linspace(0, cols - 1, base.shape[1], dtype=np.float32)
    heights = np.zeros(base.shape[:2], dtype=np.float32)
    for direction in (-1, 1):
        for row in range(middle + direction, len(base) if direction > 0 else -1, direction):
            last = row - direction
            flow = cv2.calcOpticalFlowFarneback(sections[last], sections[row], None,
                                                 0.5, 3, 15, 3, 5, 1.2, 0)
            motion = cv2.remap(flow, x[None, :], (heights[last] + pad)[None, :],
                               cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]
            moved = x + motion[:, 0]
            order = np.argsort(moved, kind="stable")
            heights[row] = np.clip(np.interp(x, moved[order], (heights[last] + motion[:, 1])[order]),
                                   -WIDTH, WIDTH)
    return base + heights[:, :, None] * normal


def scores(labels, sheet, base, normal, meshes):
    distances = np.arange(-WIDTH, WIDTH + 1)
    rays = base[:, :, None, :] + distances[None, None, :, None] * normal
    available = (labels_at(labels, rays) == sheet).any(axis=-1)
    available[len(base) // 2] = False
    result = {"attempted": int((len(base) - 1) * base.shape[1]),
              "eligible": int(available.sum())}
    for name, mesh in zip(METHODS, meshes):
        found = labels_at(labels, mesh)[available]
        result[name] = {
            "target": int(np.count_nonzero(found == sheet)),
            "other_sheet": int(np.count_nonzero((found > 0) & (found != sheet))),
            "unlabeled": int(np.count_nonzero(found == 0)),
            "outside": int(np.count_nonzero(found < 0)),
        }
    return result


def run(regions, offline):
    overall = {name: Counter() for name in METHODS}
    totals = Counter()
    by_region = {}
    for region in regions:
        ct, labels = load_pair(region, offline)
        charts = []
        for sheet, rail in guides(labels):
            grown, base, snapped, normal = grow(ct, rail, WIDTH, STEP, comparisons=True)
            flow = optical_flow(ct, base, normal)
            row = scores(labels, sheet, base, normal, (base, snapped, flow, grown))
            row.update(sheet=sheet, seed_xyz=rail.tolist())
            charts.append(row)
            for name in METHODS:
                overall[name].update(row[name])
            totals.update({key: row[key] for key in ("attempted", "eligible")})
        by_region[region] = charts
        print(region, len(charts), "charts", sum(r["eligible"] for r in charts), "sites",
              *[sum(r[name]["target"] for r in charts) for name in METHODS], flush=True)
    return {"half_width_voxels": WIDTH, "step_voxels": STEP, "counts": dict(totals),
            "methods": {n: dict(c) for n, c in overall.items()}, "regions": by_region}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=("development", "holdout"))
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run(DEVELOPMENT if args.split == "development" else HOLDOUT, args.offline)
    print(result["methods"])
    if args.output:
        atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
