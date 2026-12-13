"""Build a private, reproducible TIFXYZ example from eight official Scroll 1 chunks."""

import argparse
import json
from pathlib import Path

import numpy as np

from scan_data import ROOT
from surface_context import track_surface
from surface_example import (
    GUIDE,
    STEP,
    VOLUME,
    VOLUME_ID,
    VOXEL_UM,
    area,
    load_scan,
)
from surface_grow import grow, new_directory, refine, write_tifxyz
from surface_review import depth_plate

HALF_WIDTH = 24


def geometry(mesh, base, normal):
    offsets = (mesh - base) @ normal
    changes = np.concatenate([np.diff(offsets, axis=axis).ravel() for axis in (0, 1)])
    return {"vertices": int(np.isfinite(offsets).sum()), "area_mm2": area(mesh),
            "p95_normal_change_voxels": float(np.nanquantile(abs(changes), .95)),
            "max_normal_change_voxels": float(np.nanmax(abs(changes)))}


def example(out, cache, offline):
    ct, origin = load_scan(cache, offline)
    profile, base, _, normal = grow(ct, GUIDE - origin, HALF_WIDTH, STEP, comparisons=True)
    center = refine(ct, profile, base, normal, HALF_WIDTH, STEP, center_only=True)
    context = track_surface(ct, profile, base, normal, HALF_WIDTH, STEP)
    if not np.isfinite(context).all():
        raise ValueError("The pinned example lacks a complete contextual mesh.")
    metadata = {"mode": "context", "scroll": "PHercParis4", "volume": VOLUME_ID,
                "ct_url": VOLUME, "voxel_um": VOXEL_UM, "half_width": HALF_WIDTH, "step": STEP,
                "control_points": [{"xyz": point.tolist()} for point in GUIDE],
                "shape": list(context.shape[:2]),
                "geometry": {key: geometry(mesh, base, normal) for key, mesh in
                             (("profile", profile), ("center", center), ("context", context))}}
    with new_directory(out) as dest:
        write_tifxyz(dest / "scroll1-sheet", context, STEP, origin)
        depth_plate(ct, context, normal, dest)
        (dest / "example.json").write_text(json.dumps(metadata, indent=2) + "\n")
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path, default=ROOT / ".scan-cache" / "paris4-native.zarr")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    print(json.dumps(example(args.output, args.cache, args.offline), indent=2))


if __name__ == "__main__":
    main()
