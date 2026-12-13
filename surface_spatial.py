"""Trace a 3D sheet from neighboring CT features and coherent depth peaks."""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numba import njit
from scipy.ndimage import gaussian_filter1d, median_filter

from surface_context import local_subpixel, mesh_from_offsets
from surface_context_data import PAD, trace_inputs
from surface_grow import grow, load_crop, read_guide, write_tifxyz
from surface_spatial_net import fitted, probabilities

CONFIG = Path(__file__).resolve().parent / "docs/surface-spatial-config.json"


@dataclass(frozen=True)
class SpatialDecoder:
    contact: float
    ensemble: int = 2
    log_target: bool = False
    support_floor: float = 0
    path_cost: float = 0
    lateral: float = 0
    prior_pull: float = 0
    slope_hint: float = 0
    adaptive: float = 0
    repair: int = 0


def configuration():
    return SpatialDecoder(**json.loads(CONFIG.read_text()))


def score_field(classes, prior, decoder):
    """Prefer plausible target peaks while making contact with a foreign layer costly."""
    target = classes[..., 2]
    value = np.log(np.maximum(target, .0001)) if decoder.log_target else target
    contact = decoder.contact
    if decoder.adaptive:
        peak = target.argmax(axis=-1)
        depth = np.arange(target.shape[-1])
        nearby = np.abs(depth - peak[..., None]) <= 4
        crowd = np.where(nearby, classes[..., 1], 0).max(axis=-1, keepdims=True)
        multiplier = 1 + decoder.adaptive * (np.clip(crowd / .55, 0, 1) - .45)
        contact = contact * multiplier
    utility = value - contact * classes[..., 1]
    utility = gaussian_filter1d(gaussian_filter1d(utility, .65, axis=-1), .7, axis=1)
    if decoder.support_floor:
        confidence = gaussian_filter1d(target, .55, axis=-1)
        floor = confidence.max(axis=-1, keepdims=True) * decoder.support_floor
        penalty = 1.2 * np.maximum(np.log((floor + .003) / (confidence + .003)), 0)
        utility -= penalty
    if decoder.prior_pull:
        depth = np.arange(target.shape[-1], dtype=np.float32) - target.shape[-1] // 2
        distance = np.abs(depth - prior[..., None])
        weak_support = .25 + .75 * (1 - target.max(axis=-1, keepdims=True))
        utility -= decoder.prior_pull * np.minimum(distance, 15) * weak_support
    return utility


@njit(cache=True)
def _paths(score, seed, strength, trend):
    rows, cols, depths = score.shape
    center = rows // 2
    result = np.empty((rows, cols), dtype=np.int64)
    back = np.empty((rows, depths), dtype=np.int64)
    values = np.empty(depths, dtype=np.float64)
    updated = np.empty(depths, dtype=np.float64)
    for col in range(cols):
        start = np.float32(seed[col] + depths // 2)
        result[center, col] = int(np.rint(start))
        for direction in (-1, 1):
            stop = rows if direction == 1 else -1
            for at in range(depths):
                values[at] = -(.22 + strength) * (at - start) ** 2
            for row in range(center + direction, stop, direction):
                movement = 0.
                if trend is not None:
                    movement = max(-2., min(2., float(trend[row, col] - trend[row - direction, col])))
                for at in range(depths):
                    best = -np.inf
                    parent = 0
                    for delta in range(-5, 6):
                        previous = at - delta
                        if 0 <= previous < depths:
                            candidate = values[previous] - strength * (delta - movement) ** 2
                            if candidate > best:
                                best = candidate
                                parent = previous
                    back[row, at] = parent
                    updated[at] = score[row, col, at] + best
                values, updated = updated, values
            peak = values.argmax()
            for row in range(stop - direction, center, -direction):
                result[row, col] = peak
                peak = back[row, peak]
    return result


def paths(score, seed, strength, trend=None):
    """Follow bounded candidate steps from the guide in each transverse direction."""
    return _paths(np.ascontiguousarray(score), seed, strength, trend)


def consensus(score, initial, seed, decoder, trend):
    """Rechoose peaks near a shared surface without averaging selected heights."""
    index = initial
    center = len(score) // 2
    depth = np.arange(score.shape[-1], dtype=np.float32)
    index[center] = np.rint(seed).astype(np.intp) + len(depth) // 2
    for _ in range(2):
        # Keep small, gradual lateral changes cheap and penalize conflicting jumps.
        reference = median_filter(index, size=(1, 3), mode="nearest")
        distance = np.maximum(np.abs(depth - reference[..., None]) - 1, 0)
        local = score - decoder.lateral * np.minimum(distance, 11) ** 2
        index = paths(local, seed, decoder.path_cost, trend) if decoder.path_cost else local.argmax(axis=-1)
        index[center] = np.rint(seed).astype(np.intp) + len(depth) // 2
    return index


def decode(classes, prior, seed, valid, decoder):
    score = np.where(valid, score_field(classes, prior, decoder), -100)
    trend = decoder.slope_hint * gaussian_filter1d(prior, .9, axis=0) if decoder.slope_hint else None
    index = paths(score, seed, decoder.path_cost, trend) if decoder.path_cost else score.argmax(axis=-1)
    if decoder.lateral:
        index = consensus(score, index, seed, decoder, trend)
    if decoder.repair:
        reference = median_filter(index, size=(3, 3), mode="nearest")
        differs = np.abs(index - reference) > decoder.repair
        if differs.any():
            depth = np.arange(score.shape[-1])
            candidates = (np.abs(depth - reference[differs, None]) <= decoder.repair // 2) & valid[differs]
            restricted = np.where(candidates, score[differs], -np.inf)
            replacement = restricted.argmax(axis=-1)
            index[differs] = np.where(candidates.any(axis=-1), replacement, index[differs])
    offsets = local_subpixel(score, index) - score.shape[-1] // 2
    offsets[len(score) // 2] = seed
    return offsets


def context_arrays(slab, tracks):
    seed = np.nan_to_num(tracks[len(slab) // 2, :, 0]).astype(np.float32)
    prior = np.nan_to_num(tracks[..., 2]).astype(np.float32)
    valid = np.isfinite(slab[..., PAD:-PAD])
    return prior, seed, valid


def potential(model, slab, tracks, ensemble):
    classes, _ = probabilities(model, slab, tracks, ensemble)
    return np.ascontiguousarray(classes[..., PAD:-PAD, :])


def track_surface(ct, profile, base, normal, width, step, *, model=None, decoder=None):
    if ct.dtype != np.uint8:
        raise ValueError("Spatial tracing requires an 8-bit CT scan.")
    if decoder is None:
        decoder = configuration()
    if model is None:
        model = fitted()
    slab, tracks = trace_inputs(ct, profile, base, normal, width, step)
    classes = potential(model, slab, tracks, decoder.ensemble)
    heights = decode(classes, *context_arrays(slab, tracks), decoder)
    return mesh_from_offsets(ct, base, normal, heights)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("volume", help="Local or official Zarr or a ZYX NumPy crop")
    parser.add_argument("guide", type=Path, help="VC3D point collection or compact ordered XYZ marks")
    parser.add_argument("output", type=Path, help="New TIFXYZ directory")
    parser.add_argument("--collection", type=int)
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
    print(f"Saved {mesh.shape[0]} x {mesh.shape[1]} spatial surface at {args.output}")


if __name__ == "__main__":
    main()
