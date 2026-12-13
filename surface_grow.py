"""Grow a local papyrus surface sideways from an ordered line of scan coordinates."""

import argparse
import json
import math
import shutil
import uuid
from contextlib import contextmanager
from itertools import pairwise
from pathlib import Path

import numpy as np
from PIL import Image


def sample(volume, xyz):
    """Trilinear samples in XYZ from a ZYX array. Outside the scan is unknown."""
    last = np.asarray(volume.shape[::-1]) - 1
    valid = np.all((xyz >= 0) & (xyz <= last), axis=-1)
    bounded = np.clip(np.where(valid[..., None], xyz, 0), 0, last)
    lo = np.minimum(bounded.astype(np.intp), last - 1)
    frac = bounded - lo
    x, y, z = np.moveaxis(lo, -1, 0)
    fx, fy, fz = np.moveaxis(frac, -1, 0)
    result = np.zeros(valid.shape, dtype=np.float32)
    for dz, wz in enumerate((1 - fz, fz)):
        for dy, wy in enumerate((1 - fy, fy)):
            result += wz * wy * (
                (1 - fx) * volume[z + dz, y + dy, x]
                + fx * volume[z + dz, y + dy, x + 1]
            )
    return np.where(valid, result, np.nan)


def unit(vector):
    length = np.linalg.norm(vector)
    if not np.isfinite(length) or length < 1e-6:
        raise ValueError("The seed line needs a distinct start and end.")
    return vector / length


def seed_grid(volume, anchors, half_width, step):
    """A common parameter grid for the CT method and both reference methods."""
    anchors = np.asarray(anchors, dtype=float)
    if anchors.ndim != 2 or anchors.shape[1] != 3 or len(anchors) < 2:
        raise ValueError("Supply at least two ordered XYZ points.")
    if not np.isfinite(anchors).all() or not (1 <= step <= half_width):
        raise ValueError("Use finite coordinates and a positive step up to the half-width.")
    if volume.ndim != 3 or min(volume.shape) < 2:
        raise ValueError("The scan must be a three-dimensional ZYX array.")
    lengths = np.linalg.norm(np.diff(anchors, axis=0), axis=1)
    if np.any(lengths < 1e-5):
        raise ValueError("Consecutive seed points must be distinct.")
    rows = [np.linspace(a, b, math.ceil(d / step) + 1)[:-1]
            for a, b, d in zip(anchors[:-1], anchors[1:], lengths)]
    rail = np.vstack([*rows, anchors[-1:]])
    tangent = unit(anchors[-1] - anchors[0])
    # The strongest CT gradient perpendicular to the line estimates the sheet normal.
    offsets = np.array([(x, y, z) for x in (-3, 0, 3) for y in (-3, 0, 3)
                        for z in (-3, 0, 3)])
    sites = rail[:, None] + offsets
    gradients = np.stack([sample(volume, sites + 2 * a) - sample(volume, sites - 2 * a)
                          for a in np.eye(3)], axis=-1).reshape(-1, 3)
    gradients = gradients[np.isfinite(gradients).all(axis=1)]
    gradients = gradients @ (np.eye(3) - np.outer(tangent, tangent))
    values, vectors = np.linalg.eigh(gradients.T @ gradients)
    if values[-1] < 1e-6:
        raise ValueError("The scan has no measurable sheet orientation at this seed.")
    normal = vectors[:, -1]
    normal *= np.sign(normal[np.argmax(abs(normal))])
    side = unit(np.cross(tangent, normal))
    count = math.ceil(half_width / step)
    across = np.linspace(-half_width, half_width, 2 * count + 1)
    return rail[None, :, :] + across[:, None, None] * side, normal


def normalized(profiles):
    centered = profiles - profiles.mean(axis=-1, keepdims=True)
    return centered / np.maximum(np.linalg.norm(centered, axis=-1, keepdims=True), 1e-8)


def near_columns(a):
    """Average evidence from adjacent columns along the seed, retaining endpoints."""
    return (2 * a + a.take(np.maximum(np.arange(len(a)) - 1, 0), axis=0)
            + a.take(np.minimum(np.arange(len(a)) + 1, len(a) - 1), axis=0)) / 4


def connect_anchors(profiles, anchors, reach, step):
    """Join adjacent fixed controls in the CT, allowing a smooth normal offset."""
    lengths = np.linalg.norm(np.diff(anchors, axis=0), axis=1)
    indices = np.r_[0, np.cumsum(np.ceil(lengths / step).astype(int))]
    height = np.zeros(len(profiles))
    for first, last in pairwise(indices):
        if last <= first + 1:
            continue
        radius = min(reach, math.ceil((last - first) * step / 4))
        offsets = np.arange(-radius, radius + 1)
        probes = profiles[first:last + 1, reach + offsets]
        mix = np.linspace(0, 1, len(probes))[:, None]
        first_match = np.sum(probes * profiles[first, reach], axis=-1)
        last_match = np.sum(probes * profiles[last, reach], axis=-1)
        cost = 1 - (1 - mix) * first_match - mix * last_match
        cost = np.where(np.isfinite(cost), cost, 2.0) + 0.009 * offsets ** 2
        change = offsets[:, None] - offsets[None, :]
        penalty = 0.09 * change ** 2
        running = np.full(len(offsets), np.inf)
        running[radius] = 0
        back = np.zeros(cost.shape, dtype=int)
        for row in range(1, len(cost)):
            options = running[:, None] + penalty
            back[row] = options.argmin(axis=0)
            running = cost[row] + options.min(axis=0)
        at = radius
        for row in range(len(cost) - 1, 0, -1):
            height[first + row] = offsets[at]
            at = back[row, at]
    return height


def refine(volume, profile, base, normal, width, step, *, center_only=False):
    """Return the center, its cautious subset and the optical flow reference."""
    from surface_center import advect, cautious_mask, center_offsets

    if volume.dtype != np.uint8:
        raise ValueError("Center modes require an 8-bit CT scan.")
    depth = np.arange(-width - 10, width + 11)
    slab = sample(volume, base[..., None, :] + depth[:, None] * normal)
    previous = (profile - base) @ normal
    centered = center_offsets(slab, previous, width)
    mesh = base + centered[..., None] * normal
    mesh[~np.isfinite(sample(volume, mesh))] = np.nan
    if center_only:
        return mesh
    motion = advect(slab, width, step)
    keep = cautious_mask(slab, previous, centered, motion)
    return mesh, np.where(keep[..., None], mesh, np.nan), base + motion[..., None] * normal


def grow(volume, anchors, half_width=24, step=2, *, comparisons=False, mode="profile"):
    """Return a TIFXYZ grid. Missing CT support is represented by NaN vertices."""
    base, normal = seed_grid(volume, anchors, half_width, step)
    middle, cols = len(base) // 2, base.shape[1]
    heights = np.zeros(base.shape[:2], dtype=float)
    reach, profile_radius = math.ceil(half_width), 6
    depth = np.arange(-reach - profile_radius, reach + profile_radius + 1)
    intensities = sample(volume, base[:, :, None, :] + depth[None, None, :, None] * normal)
    profiles = normalized(np.lib.stride_tricks.sliding_window_view(
        intensities, 2 * profile_radius + 1, axis=-1))
    column_index = np.arange(cols)
    heights[middle] = connect_anchors(profiles[middle], anchors, reach, step)
    rail_profile = profiles[middle, column_index, heights[middle].astype(int) + reach]
    shifts = np.arange(-math.ceil(1.5 * step), math.ceil(1.5 * step) + 1)
    supported = np.zeros(heights.shape, dtype=bool)
    supported[middle] = np.isfinite(rail_profile).all(axis=-1)
    for direction in (-1, 1):
        previous = rail_profile
        for row in range(middle + direction, len(base) if direction > 0 else -1, direction):
            old = heights[row - direction]
            center = np.rint(old).astype(int)
            candidates = np.clip(center[:, None] + shifts, -reach, reach)
            probes = profiles[row, column_index[:, None], candidates + reach]
            local = np.sum(previous[:, None, :] * probes, axis=-1)
            seed = np.sum(rail_profile[:, None, :] * probes, axis=-1)
            cost = 1 - (0.85 * local + 0.15 * seed)
            cost = near_columns(np.where(np.isfinite(cost), cost, 2.0))
            cost += 0.012 * (candidates - old[:, None]) ** 2
            choice = cost.argmin(axis=1)
            best = candidates[column_index, choice].astype(float)
            # Quadratic interpolation avoids accumulating a half-voxel rounding bias.
            mid = cost[column_index, choice]
            left = cost[column_index, np.maximum(choice - 1, 0)]
            right = cost[column_index, np.minimum(choice + 1, len(shifts) - 1)]
            delta = np.clip((left - right) / np.maximum(2 * (left + right - 2 * mid), 1e-7),
                            -0.5, 0.5)
            best += np.where((choice > 0) & (choice < len(shifts) - 1), delta, 0)
            heights[row] = np.clip(near_columns(best), -reach, reach)
            indices = np.rint(heights[row]).astype(int) + reach
            previous = profiles[row, column_index, indices]
            supported[row] = supported[row - direction] & np.isfinite(previous).all(axis=-1)
    mesh = base + heights[:, :, None] * normal
    mesh[~supported] = np.nan
    if mode == "center":
        mesh = refine(volume, mesh, base, normal, half_width, step, center_only=True)
    elif mode == "cautious":
        _, mesh, _ = refine(volume, mesh, base, normal, half_width, step)
    elif mode == "ridge":
        from surface_ridge import track_surface

        mesh = track_surface(volume, mesh, base, normal, half_width, step)
    elif mode != "profile":
        raise ValueError("Unknown growth mode.")
    if not comparisons:
        return mesh
    # Independent profile matching gets the same normal, templates and search range.
    offsets = np.arange(-reach, reach + 1)
    cost = 1 - np.sum(profiles * profiles[middle, :, reach][None, :, None, :], axis=-1)
    cost += 0.002 * np.abs(offsets)
    independent = offsets[np.where(np.isfinite(cost), cost, np.inf).argmin(axis=-1)]
    snapped = base + independent[:, :, None] * normal
    snapped[~np.isfinite(cost).any(axis=-1)] = np.nan
    return mesh, base, snapped, normal


@contextmanager
def new_directory(destination):
    """Build beside the destination and inherit its parent's access permissions."""
    dest = Path(destination)
    if dest.exists():
        raise FileExistsError(f"Choose a new output directory: {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    staging = dest.with_name(f".{dest.name}.{uuid.uuid4().hex}.tmp")
    staging.mkdir()
    try:
        yield staging
        if dest.exists():
            raise FileExistsError(dest)
        staging.rename(dest)
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def write_tifxyz(destination, xyz, step, offset=(0, 0, 0), *, review=None):
    """Publish a new mesh directory after all three coordinate images are complete."""
    dest = Path(destination)
    good = np.isfinite(xyz).all(axis=-1)
    if not good.any():
        raise ValueError("The surface has no supported vertices.")
    xyz = np.asarray(xyz + np.asarray(offset), dtype=np.float32)
    with new_directory(dest) as mesh_dir:
        for axis, coord in enumerate("xyz"):
            plane = np.where(good, xyz[:, :, axis], np.float32(-1))
            Image.fromarray(plane).save(mesh_dir / f"{coord}.tif", compression="tiff_deflate")
        Image.fromarray(good.astype(np.uint8) * 255).save(mesh_dir / "mask.tif", compression="tiff_deflate")
        meta = {"type": "seg", "format": "tifxyz", "uuid": dest.name,
                "scale": [1 / step, 1 / step],
                "bbox": [xyz[good].min(axis=0).tolist(), xyz[good].max(axis=0).tolist()]}
        (mesh_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        if review is not None:
            (mesh_dir / "review.html").write_text(review, encoding="utf-8")


def load_crop(path, anchors, origin, width):
    """Read only a guide's neighborhood from a local crop or a level-zero Zarr scan."""
    source = str(path)
    if not source.startswith(("https://", "http://")) and Path(source).suffix == ".npy":
        data = np.load(source, mmap_mode="r", allow_pickle=False)
    else:
        import zarr

        root = zarr.open(source, mode="r")
        if hasattr(root, "shape"):
            data = root
        else:
            series = root.attrs.get("multiscales", [])
            axes = series[0].get("axes", []) if series else []
            names = [a.get("name") if isinstance(a, dict) else a for a in axes]
            if names and names != ["z", "y", "x"]:
                raise ValueError("Expected a three-dimensional ZYX scan.")
            first = series[0]["datasets"][0]["path"] if series else "0"
            data = root[first]
    if len(data.shape) != 3:
        raise ValueError("Expected a three-dimensional ZYX scan.")
    local = anchors - origin
    shape = np.asarray(data.shape[::-1])
    if not np.all(np.isfinite(local) & (local >= 0) & (local <= shape - 1)):
        raise ValueError("A guide point is outside the supplied scan.")
    margin = 2 * width + 10
    low = np.maximum(np.floor(local.min(axis=0)).astype(int) - margin, 0)
    high = np.minimum(np.ceil(local.max(axis=0)).astype(int) + margin + 1, shape)
    slices = tuple(slice(a, b) for a, b in zip(low[::-1], high[::-1]))
    crop = data[slices]
    if isinstance(crop, np.memmap):
        crop = np.array(crop)  # Release the input file as soon as the crop has been read.
    return crop, origin + low


def read_guide(path, collection=None):
    """Read one ordered line from the compact format or a VC3D point export."""
    guide = json.loads(path.read_text(encoding="utf-8-sig"))
    if "point_collections" in guide:
        groups = guide["point_collections"]
        if collection is None and len(groups) != 1:
            raise ValueError("Select one point collection with --collection INDEX (zero-based).")
        index = 0 if collection is None else collection
        if not 0 <= index < len(groups):
            raise ValueError("The collection index is outside the VC3D export.")
        guide = groups[index]
    elif collection is not None:
        raise ValueError("--collection requires a VC3D point collection export.")
    anchors = np.asarray([p.get("xyz", p.get("position")) for p in guide["control_points"]], dtype=float)
    if anchors.ndim != 2 or anchors.shape[1] != 3 or len(anchors) < 2 or not np.isfinite(anchors).all():
        raise ValueError("The guide must contain at least two finite XYZ points.")
    return anchors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("volume", help="OME-Zarr path or public HTTP(S) URL, or a local ZYX NumPy crop")
    parser.add_argument("guide", type=Path, help="VC3D point export or ordered control_points[].xyz in native voxels")
    parser.add_argument("--collection", type=int, help="Zero-based VC3D collection index")
    parser.add_argument("--review", action="store_true", help="Add an offline 3D inspection page for 8-bit CT")
    parser.add_argument("--mode", choices=("profile", "center", "cautious", "ridge"), default="profile",
                        help="Choose profile, center, cautious center or guide-conditioned ridge tracking")
    parser.add_argument("output", type=Path, help="New VC3D TIFXYZ directory")
    parser.add_argument("--origin", type=int, nargs=3, default=(0, 0, 0), metavar=("X", "Y", "Z"))
    parser.add_argument("--half-width", type=int, default=24, help="Voxels to grow on each side")
    parser.add_argument("--step", type=int, default=2, help="Nominal mesh spacing in voxels")
    args = parser.parse_args()
    try:
        anchors = read_guide(args.guide, args.collection)
    except (KeyError, TypeError, ValueError) as error:
        parser.error(str(error))
    if not 1 <= args.step <= args.half_width:
        parser.error("Choose a positive step no larger than the half-width.")
    volume, origin = load_crop(args.volume, anchors, np.asarray(args.origin), args.half_width)
    review = None
    if args.review:
        from surface_review import inspection_case, review_html

        case, mesh = inspection_case("Local patch", args.guide.name, volume, origin, anchors - origin,
                                     args.half_width, args.step, args.mode)
        review = review_html([case])
    else:
        mesh = grow(volume, anchors - origin, args.half_width, args.step, mode=args.mode)
    write_tifxyz(args.output, mesh, args.step, origin, review=review)
    print(f"Saved {mesh.shape[0]} x {mesh.shape[1]} surface at {args.output}")


if __name__ == "__main__":
    main()
