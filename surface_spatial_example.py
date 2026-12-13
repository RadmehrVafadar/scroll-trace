"""Export and inspect the same native 2.4-micron guide used for earlier examples."""

import argparse
import json
from pathlib import Path

import numpy as np

from scan_data import ROOT
from surface_context import track_surface as context_surface
from surface_context_example import geometry
from surface_example import GUIDE, STEP, VOLUME, VOLUME_ID, VOXEL_UM, load_scan
from surface_grow import grow, new_directory, refine, write_tifxyz
from surface_review import depth_plate
from surface_spatial import track_surface

HALF_WIDTH = 24


def example(out, cache, offline):
    ct, origin = load_scan(cache, offline)
    profile, base, _, normal = grow(ct, GUIDE - origin, HALF_WIDTH, STEP, comparisons=True)
    center = refine(ct, profile, base, normal, HALF_WIDTH, STEP, center_only=True)
    context = context_surface(ct, profile, base, normal, HALF_WIDTH, STEP)
    spatial = track_surface(ct, profile, base, normal, HALF_WIDTH, STEP)
    if not np.isfinite(spatial).all():
        raise ValueError("The pinned example lacks a complete spatial mesh.")
    metadata = {"mode": "spatial", "scroll": "PHercParis4", "volume": VOLUME_ID, "ct_url": VOLUME,
                "voxel_um": VOXEL_UM, "half_width": HALF_WIDTH, "step": STEP,
                "control_points": [{"xyz": point.tolist()} for point in GUIDE],
                "shape": list(spatial.shape[:2]),
                "geometry": {name: geometry(mesh, base, normal) for name, mesh in
                             (("profile", profile), ("center", center), ("context", context), ("spatial", spatial))}}
    with new_directory(out) as dest:
        write_tifxyz(dest / "scroll1-sheet", spatial, STEP, origin)
        depth_plate(ct, spatial, normal, dest)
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
