"""Track a bright papyrus layer through a normal-ray CT slab."""

import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter, minimum_filter1d

from surface_center import advect, center_offsets

CONTACT_COST = 7
SMOOTHING_CELLS = .55


def ridge_cost(slab, width):
    """Use broad bright intervals and bracket them with local dark valleys."""
    depth = slab.shape[-1] // 2
    guide = slab[len(slab) // 2, :, depth]
    image = gaussian_filter(np.nan_to_num(slab), (.55, .55, .85))
    lo = minimum_filter1d(image, 9, origin=4, axis=-1, mode="nearest")
    hi = minimum_filter1d(image, 9, origin=-4, axis=-1, mode="nearest")
    threshold = np.nanmedian(guide) - 25
    bright = 1 / (1 + np.exp((threshold - image) / 15))
    prominence = np.clip((image - np.maximum(lo, hi)) / 45, 0, 1)
    valid = slice(depth - width, depth + width + 1)
    return np.where(np.isfinite(slab[..., valid]), 1 - .75 * bright[..., valid]
                    - .25 * prominence[..., valid], 8).astype(np.float32)


def ridge_paths(cost, initial, seed, width, step, anchor, motion_weight):
    """Find low-cost normal offsets from the fixed guide, with short smooth steps."""
    middle = len(cost) // 2
    cols = np.arange(cost.shape[1])
    offsets = np.arange(-width, width + 1, dtype=np.float32)
    neighbor = max(2, math.ceil(step * 1.5))
    shifts = np.arange(-neighbor, neighbor + 1)
    transition = np.arange(len(offsets)) + shifts[:, None]
    valid = (transition >= 0) & (transition < len(offsets))
    indices = transition.clip(0, len(offsets) - 1)
    output = np.empty(cost.shape[:2], dtype=np.float32)
    output[middle] = seed
    unary = cost + anchor * np.minimum((offsets - initial[..., None]) ** 2, 100)
    for direction in (-1, 1):
        rows = list(range(middle + direction, len(cost) if direction > 0 else -1, direction))
        running = .25 * (offsets - seed[:, None]) ** 2
        back = []
        for row in rows:
            motion = initial[row] - initial[row - direction]
            penalty = motion_weight * (shifts[:, None] + motion) ** 2 + .017 * shifts[:, None] ** 2
            options = running[:, indices] + penalty.T[..., None]
            options = np.where(valid, options, np.inf)
            choice = options.argmin(axis=1)
            back.append(indices[choice, np.arange(len(offsets))])
            running = unary[row] + np.take_along_axis(options, choice[:, None, :], axis=1)[:, 0, :]
        at = running.argmin(axis=-1)
        for row, previous in zip(reversed(rows), reversed(back), strict=True):
            output[row] = offsets[at]
            at = previous[cols, at]
    smooth = gaussian_filter(output, .75)
    smooth[middle] = seed
    return smooth


def components(slab, profile, width, step):
    """Shared CT-only intermediates for tracking and method comparisons."""
    prior = np.nan_to_num(profile).astype(np.float32)
    seed = prior[len(slab) // 2]
    flow = advect(slab, width, step)
    # Farnebäck starts at zero in v2. Transport the interpolated guide offsets too.
    motion = np.clip(flow + seed, -width, width)
    centered = center_offsets(slab, profile, width)
    cost = ridge_cost(slab, width)
    return prior, seed, flow, motion, centered, cost


def candidate_features(slab, profile, width, step):
    """Describe each depth using CT and the geometry of CT-only trajectories."""
    prior, seed, flow, motion, center, cost = components(slab, profile, width, step)
    blend = .55 * motion + .45 * prior
    paths = (
        ridge_paths(cost, blend, seed, width, step, .013, .075),
        ridge_paths(cost, np.nan_to_num(center), seed, width, step, .014, .045),
    )
    center = np.nan_to_num(center)
    depth = np.arange(-width, width + 1, dtype=np.float32)
    shape = (*prior.shape, len(depth))
    pad = slab.shape[-1] // 2
    mid = len(slab) // 2
    at = np.arange(pad - width, pad + width + 1)
    images = (slab, gaussian_filter(np.nan_to_num(slab), (.75, .75, 1.0)),
              gaussian_filter(np.nan_to_num(slab), (1.3, 1.3, 2.4)))
    guide = np.nanmedian(slab[mid, :, pad])
    features = []

    def add(data):
        features.append(np.broadcast_to(data, shape))

    for image in images:
        add((image[..., at] - guide) / 50)
    for shift in (2, 4, 7):
        for image in images[:2]:
            left = image[..., at - shift]
            right = image[..., at + shift]
            add((np.minimum(left, right) - guide) / 50)
            add((np.maximum(left, right) - guide) / 50)
    add(cost)
    add(abs(depth) / 12)
    add(abs(np.arange(len(slab), dtype=np.float32)[:, None, None] - mid) * step / 24)
    add(guide / 100)
    for track in (prior, flow, motion, center, *paths):
        add(abs(depth - track[..., None]) / 8)
    add(abs(depth - gaussian_filter(center, 2)[..., None]) / 8)
    add(abs(depth - gaussian_filter(blend, 2)[..., None]) / 8)
    for first, second in ((prior, flow), (center, flow), (center, paths[0])):
        add(abs(first - second)[..., None] / 8)
    for track in (flow, center, paths[0]):
        add(np.hypot(*np.gradient(track))[..., None])
        add(abs(track - gaussian_filter(track, 2))[..., None])
    return np.stack(features, axis=-1, dtype=np.float32), seed


@lru_cache(maxsize=1)
def fitted_model():
    import lightgbm

    return lightgbm.Booster(model_file=str(Path(__file__).resolve().parent / "docs/surface-ridge-model.txt"))


def track_surface(volume, profile, base, normal, width, step):
    """Find a CT-supported surface through the same guide and normal rays."""
    from surface_grow import sample

    if volume.dtype != np.uint8:
        raise ValueError("Ridge mode requires an 8-bit CT scan.")
    distances = np.arange(-width - 10, width + 11)
    slab = sample(volume, base[..., None, :] + distances[:, None] * normal)
    features, seed = candidate_features(slab, (profile - base) @ normal, width, step)
    probabilities = fitted_model().predict(features.reshape(-1, features.shape[-1]), num_threads=1)
    probabilities = probabilities.reshape(*features.shape[:-1], 3).astype(np.float32)
    score = probabilities[..., 2] - CONTACT_COST * probabilities[..., 1]
    score = np.where(np.isfinite(slab[..., 10:-10]), score, -np.inf)
    offsets = score.argmax(axis=-1).astype(np.float32) - width
    middle = len(offsets) // 2
    offsets[middle] = seed
    offsets = gaussian_filter(offsets, SMOOTHING_CELLS)
    offsets[middle] = seed
    mesh = base + offsets[..., None] * normal
    mesh[~np.isfinite(sample(volume, mesh))] = np.nan
    return mesh
