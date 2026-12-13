"""Grow a VC3D surface with contextual CT segmentation and learned sheet continuity."""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d, median_filter

from surface_context_data import PAD, trace_inputs
from surface_context_net import SHIFTS, load_weights, predict_sections
from surface_grow import grow, load_crop, read_guide, write_tifxyz

CONFIG = Path(__file__).resolve().parent / "docs/surface-context-config.json"


@dataclass(frozen=True)
class Decoder:
    contact: float
    affinity: float = 0
    across: float = 0
    subpixel: bool = True
    depth_smoothing: float = 0
    reflect: bool = False
    log_target: bool = False
    link_support: float = 0
    jump_limit: int = 0


def config():
    return Decoder(**json.loads(CONFIG.read_text()))


def local_link_support(target, affinity):
    """Reward peaks linked to plausible target material on adjacent rows."""
    forward = np.zeros_like(target)
    backward = np.zeros_like(target)
    depth = np.arange(target.shape[-1])
    for index, shift in enumerate(SHIFTS):
        neighbor = depth + shift
        valid = (neighbor >= 0) & (neighbor < len(depth))
        source = depth[valid]
        dest = neighbor[valid]
        link = affinity[:-1, ..., source, index]
        forward[:-1, ..., source] = np.maximum(forward[:-1, ..., source], link * target[1:, ..., dest])
        backward[1:, ..., dest] = np.maximum(backward[1:, ..., dest], link * target[:-1, ..., source])
    forward[-1] = backward[-1]
    backward[0] = forward[0]
    return np.minimum(forward, backward)


def candidate_score(classes, affinity, decoder):
    """Penalize foreign-sheet probability before choosing a depth."""
    target = classes[..., 2]
    if decoder.log_target:
        target = np.log(np.maximum(target, 1e-5)) / 4
    score = target - decoder.contact * classes[..., 1]
    if decoder.link_support:
        score += decoder.link_support * local_link_support(classes[..., 2], affinity)
    if decoder.depth_smoothing:
        score = gaussian_filter1d(score, decoder.depth_smoothing, axis=-1)
    if decoder.across:
        score = gaussian_filter1d(score, decoder.across, axis=1)
    return score


def continuous_path(score, affinity, seed, strength):
    """Decode one path per column from the guide in each transverse direction."""
    rows, cols, depths = score.shape
    center = rows // 2
    values = np.arange(depths)
    seed = seed + depths // 2
    width = len(SHIFTS)
    shifts = np.asarray(SHIFTS)
    previous = values - shifts[:, None]
    valid = (previous >= 0) & (previous < depths)
    previous = np.clip(previous, 0, depths - 1)
    penalties = .025 * shifts[:, None] ** 2
    column = np.arange(cols)
    output = np.empty((rows, cols), dtype=np.intp)
    output[center] = np.rint(seed).astype(np.intp)
    for sign in (-1, 1):
        backward = []
        sweep = range(center + sign, rows if sign > 0 else -1, sign)
        running = -.22 * (values - seed[:, None]) ** 2
        for row in sweep:
            if sign > 0:
                edge = affinity[row - 1, :, previous, np.arange(width)[:, None]].transpose(2, 0, 1)
            else:
                edge = affinity[row].transpose(0, 2, 1)[:, ::-1, :]
            options = running[:, previous] + strength * edge - penalties
            options = np.where(valid, options, -np.inf)
            choice = options.argmax(axis=1)
            backward.append(previous[choice, values])
            running = score[row] + np.take_along_axis(options, choice[:, None, :], axis=1)[:, 0]
        chosen = running.argmax(axis=-1)
        for row, back in zip(reversed(sweep), reversed(backward), strict=True):
            output[row] = chosen
            chosen = back[column, chosen]
    return output


def local_subpixel(score, indices):
    """Interpolate inside a selected peak, without blending separate ridge depths."""
    stop = score.shape[-1] - 1
    middle, left, right = (np.take_along_axis(score, sites[..., None], axis=-1)[..., 0]
                           for sites in (indices, (indices - 1).clip(0, stop),
                                         (indices + 1).clip(0, stop)))
    curvature = 2 * middle - left - right
    peak = (indices > 0) & (indices < stop) & (middle >= left) & (middle >= right) & (curvature > 1e-5)
    delta = .5 * (right - left) / np.maximum(curvature, 1e-5)
    return indices + np.where(peak, np.clip(delta, -.48, .48), 0)


def repair_isolated_peaks(score, indices, valid, jump_limit):
    """Search near the neighborhood's dominant depth at isolated large jumps."""
    median = median_filter(indices, size=3, mode="nearest")
    suspect = np.abs(indices - median) > jump_limit
    if not suspect.any():
        return indices
    depth = np.arange(score.shape[-1])
    near = np.abs(depth - median[suspect, None]) <= (jump_limit // 2)
    available = near & valid[suspect]
    choice = np.where(available, score[suspect], -np.inf).argmax(axis=-1)
    result = indices.copy()
    result[suspect] = np.where(available.any(axis=-1), choice, indices[suspect])
    return result


def offsets(classes, affinity, seed, valid, decoder):
    score = candidate_score(classes, affinity, decoder)
    # A finite floor keeps the path defined at the edges of a partially supported scan.
    score = np.where(valid, score, -20)
    indices = continuous_path(score, affinity, seed, decoder.affinity) if decoder.affinity else score.argmax(axis=-1)
    if decoder.jump_limit:
        indices[len(indices) // 2] = np.rint(seed).astype(np.intp) + score.shape[-1] // 2
        indices = repair_isolated_peaks(score, indices, valid, decoder.jump_limit)
    heights = local_subpixel(score, indices) if decoder.subpixel else indices.astype(np.float32)
    heights = heights - score.shape[-1] // 2
    heights[len(heights) // 2] = seed
    return heights


def context_predictions(ct, profile, base, normal, width, step, model, *, reflect=False):
    if ct.dtype != np.uint8:
        raise ValueError("Context mode requires an 8-bit CT scan.")
    slab, tracks = trace_inputs(ct, profile, base, normal, width, step)
    classes, affinity = predict_sections(model, slab, tracks, reflect=reflect)
    return (classes[..., PAD:-PAD, :], affinity[..., PAD:-PAD, :],
            np.nan_to_num(tracks[len(base) // 2, :, 0]).astype(np.float32),
            np.isfinite(slab[..., PAD:-PAD]))


def mesh_from_offsets(ct, base, normal, heights):
    """Write a blank when the continuous coordinates lack trilinear CT support."""
    mesh = base + heights[..., None] * normal
    valid = ((mesh >= 0) & (mesh <= np.asarray(ct.shape[::-1]) - 1)).all(axis=-1)
    mesh[~valid] = np.nan
    return mesh


def track_surface(ct, profile, base, normal, width, step, *, model=None, decoder=None):
    """Return the contextual mesh using only the supplied CT and guide geometry."""
    if model is None:
        model = load_weights()
    if decoder is None:
        decoder = config()
    inputs = context_predictions(ct, profile, base, normal, width, step, model, reflect=decoder.reflect)
    return mesh_from_offsets(ct, base, normal, offsets(*inputs, decoder))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("volume", help="Local or official Zarr scan, or a ZYX NumPy crop")
    parser.add_argument("guide", type=Path, help="VC3D point collection or compact XYZ marks")
    parser.add_argument("output", type=Path, help="New VC3D TIFXYZ directory")
    parser.add_argument("--collection", type=int, help="Zero-based VC3D collection index")
    parser.add_argument("--origin", type=int, nargs=3, default=(0, 0, 0), metavar=("X", "Y", "Z"))
    parser.add_argument("--half-width", type=int, default=24)
    parser.add_argument("--step", type=int, default=2)
    args = parser.parse_args()
    if not 1 <= args.step <= args.half_width:
        parser.error("Use a positive step up to the half-width.")
    rail = read_guide(args.guide, args.collection)
    ct, origin = load_crop(args.volume, rail, np.asarray(args.origin), args.half_width)
    profile, base, _, normal = grow(ct, rail - origin, args.half_width, args.step, comparisons=True)
    mesh = track_surface(ct, profile, base, normal, args.half_width, args.step)
    write_tifxyz(args.output, mesh, args.step, origin)
    print(f"Saved {mesh.shape[0]} x {mesh.shape[1]} context surface at {args.output}")


if __name__ == "__main__":
    main()
