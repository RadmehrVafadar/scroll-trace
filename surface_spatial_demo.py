"""Build a private Spatial v5 and Center v2 CT review from official Scroll 1 data."""

import argparse
import json
from pathlib import Path

import numpy as np

from scan_data import ROOT, SIZE, SURFACE_TEST, cube_bytes, unpack_nrrd
from surface_benchmark import STEP, WIDTH, eligible_rays, guides, labels_at
from surface_context_example import geometry
from surface_example import GUIDE, VOLUME, VOLUME_ID, VOXEL_UM, load_scan
from surface_exhibit import mount_exhibit, overview_plane
from surface_grow import grow, new_directory, refine, write_tifxyz
from surface_review import inspection_case, review_html
from surface_spatial import track_surface
from surface_spatial_net import fitted

REGION = min(name for name in SURFACE_TEST if name.startswith("10192_"))
RULE = ("Use the first 10192 cube in the earlier 20 by sorted origin. "
        "In benchmark guide order, take the first gain and first loss in target hits. "
        "Open the first section with the largest change in the illustrated direction.")
DEFAULT_CACHE = ROOT / ".scan-cache"


def predictions(ct, marks, model):
    """Run both methods on one shared frame using CT and four marks only."""
    profile, base, _, normal = grow(ct, marks, WIDTH, STEP, comparisons=True)
    center = refine(ct, profile, base, normal, WIDTH, STEP, center_only=True)
    spatial = track_surface(ct, profile, base, normal, WIDTH, STEP, model=model)
    return base, normal, {"spatial": spatial, "center": center}


def largest_jump(offsets):
    """Locate both ends of the largest absolute normal-offset change."""
    best = None
    for axis in (0, 1):
        diff = abs(np.diff(offsets, axis=axis))
        if not np.isfinite(diff).any():
            continue
        row, column = np.unravel_index(np.nanargmax(diff), diff.shape)
        change = float(diff[row, column])
        if best is None or change > best["voxels"]:
            best = {"voxels": change, "vertices": [[int(column), int(row)],
                    [int(column + (axis == 1)), int(row + (axis == 0))]]}
    return best


def development_examples(ct, labels, model):
    chosen = {}
    for index, (sheet, marks) in enumerate(guides(labels)):
        prepared = predictions(ct, marks, model)
        base, normal, meshes = prepared
        eligible = eligible_rays(labels, sheet, base, normal)
        hits = {key: (labels_at(labels, mesh) == sheet) & eligible for key, mesh in meshes.items()}
        by_column = hits["spatial"].sum(axis=0) - hits["center"].sum(axis=0)
        delta = by_column.sum()
        if delta == 0:
            continue
        kind = "Gain" if delta > 0 else "Failure"
        if kind in chosen:
            continue
        column = int((by_column if delta > 0 else -by_column).argmax())
        case, _ = inspection_case(f"{kind} · labeled trace",
                                  f"Earlier cube {REGION} · Guide {index} (zero-based) · Four simulated marks",
                                  ct, np.zeros(3), marks, WIDTH, STEP, "spatial",
                                  spacing=7.91, labels=labels, sheet=sheet, prepared=prepared)
        case.pop("sheet")
        case["column"] = column
        for key, mesh in meshes.items():
            found = labels_at(labels, mesh)
            outside = int((eligible & (found < 0) & np.isfinite(mesh).all(axis=-1)).sum())
            item = case["methods"][key]
            item["outside"] = outside
            item["unlabeled"] = case["eligible"] - sum(item[k] for k in ("hits", "wrong", "blank", "outside"))
        case["review"] = {"kind": "development", "rule": RULE}
        chosen[kind] = (case, {"kind": kind.lower(), "guide_index": index, "section": column + 1,
                               "eligible": case["eligible"],
                               "methods": {name: {k: v for k, v in values.items() if k not in ("heights", "verdict")}
                                           for name, values in case["methods"].items()}})
        if len(chosen) == 2:
            return [chosen[k] for k in ("Gain", "Failure")]
    raise ValueError("The fixed development cube did not contain both illustrative cases.")


def demo(output, cache, offline):
    model = fitted()
    ct, origin = load_scan(cache / "paris4-native.zarr", offline)
    marks = GUIDE - origin
    prepared = predictions(ct, marks, model)
    base, normal, meshes = prepared
    native, mesh = inspection_case("Native guide", "Scroll 1 · Four VC3D guide marks · Unlabeled native CT",
                                   ct, origin, marks, WIDTH, STEP, "spatial", spacing=VOXEL_UM, prepared=prepared)
    jump = largest_jump((mesh - base) @ normal)
    native["review"] = {"kind": "native", "jump": jump}
    arrays = [np.frombuffer(unpack_nrrd(cube_bytes(cache, kind, offline, REGION), kind), dtype=dtype)
              .reshape((SIZE,) * 3) for kind, dtype in (("volume", np.uint8), ("mask", "<u2"))]
    labeled = development_examples(*arrays, model)
    result = {"native": {"source": VOLUME, "volume": VOLUME_ID, "voxel_um": VOXEL_UM,
                         "half_width_voxels": WIDTH, "step_voxels": STEP, "shape": list(mesh.shape[:2]),
                         "control_points_xyz": GUIDE.tolist(), "largest_jump": jump,
                         "geometry": {key: geometry(values, base, normal) for key, values in meshes.items()}},
              "development": {"region": REGION, "input_sha256": SURFACE_TEST[REGION], "selection": RULE,
                              "examples": [evidence for _, evidence in labeled]}}
    plane = overview_plane(cache / "overview", offline)
    with new_directory(output) as folder:
        folder.chmod(0o700)
        write_tifxyz(folder / "scroll1-sheet", mesh, STEP, origin)
        inspection = review_html([native, *(case for case, _ in labeled)])
        (folder / "review.html").write_text(mount_exhibit(inspection, plane), encoding="utf-8")
        (folder / "example.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("private-preview"),
                        help="New private output directory (default: private-preview)")
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE, help="Directory for official cached CT and labels")
    parser.add_argument("--offline", action="store_true", help="Require verified inputs in the cache")
    args = parser.parse_args()
    print(json.dumps(demo(args.output, args.cache, args.offline), indent=2))


if __name__ == "__main__":
    main()
