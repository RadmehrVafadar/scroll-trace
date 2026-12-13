"""Estimate a sheet center from raw CT and flag risky departures from two trackers."""

import numpy as np


def advect(slab, width, step):
    """Integrate Farnebäck motion between successive CT sections from the four marks."""
    import cv2

    pad = slab.shape[-1] // 2
    cols = (slab.shape[1] - 1) * step + 1
    sections = [cv2.resize(np.nan_to_num(row.T).astype(np.uint8),
                           (cols, slab.shape[-1]), interpolation=cv2.INTER_LINEAR) for row in slab]
    middle = len(slab) // 2
    x = np.linspace(0, cols - 1, slab.shape[1], dtype=np.float32)
    heights = np.zeros(slab.shape[:2], dtype=np.float32)
    for direction in (-1, 1):
        for row in range(middle + direction, len(slab) if direction > 0 else -1, direction):
            last = row - direction
            flow = cv2.calcOpticalFlowFarneback(sections[last], sections[row], None,
                                                 0.5, 3, 15, 3, 5, 1.2, 0)
            motion = cv2.remap(flow, x[None, :], (heights[last] + pad)[None, :],
                               cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]
            moved = x + motion[:, 0]
            order = np.argsort(moved, kind="stable")
            heights[row] = np.clip(np.interp(x, moved[order], (heights[last] + motion[:, 1])[order]),
                                   -width, width)
    return heights


def center_offsets(slab, profile, reach):
    """Iterate a local CT centroid and a smoothness constraint on the same normal rays."""
    y = np.nan_to_num(profile).astype(np.float32)
    mid = len(y) // 2
    x = np.arange(slab.shape[-1], dtype=np.float32) - slab.shape[-1] // 2
    guide = slab[mid, :, len(x) // 2]
    if not np.isfinite(guide).any():
        raise ValueError("No CT support on the guide.")
    threshold = np.nanmedian(guide) - 20
    signal = np.where(np.isfinite(slab), 1 / (1 + np.exp((threshold - slab) / 11)), 0)
    for _ in range(12):
        weights = np.exp(-0.5 * ((x - y[..., None]) / 1.65) ** 2) * signal
        total = weights.sum(axis=-1)
        target = np.divide((weights * x).sum(axis=-1), total, out=y.copy(), where=total > 0)
        p = np.pad(y, 1, mode="edge")
        neighbors = (p[2:, 1:-1] + p[:-2, 1:-1] + p[1:-1, 2:] + p[1:-1, :-2]) / 4
        y = np.clip(.45 * neighbors + .55 * target, -reach, reach)
        y[mid] = np.nan_to_num(profile[mid])
    return np.where(np.isfinite(profile), y, np.nan)


def cautious_mask(slab, profile, center, flow):
    """Require a connected path to the seed. The score is a heuristic, not a probability."""
    import cv2

    supported = np.isfinite(center)
    h = np.nan_to_num(center)
    mid = len(h) // 2
    depth = slab.shape[-1] // 2

    def around(y, radius):
        index = np.rint(y).astype(int)[..., None] + depth + np.arange(-radius, radius + 1)
        return np.take_along_axis(slab, index, axis=-1)

    # Twice the distance outside the interval spanned by the two independent estimates.
    distance = abs(h - profile) + abs(h - flow) - abs(profile - flow)
    slope = 2 * np.hypot(*np.gradient(flow)) + abs(np.gradient(h, axis=1))
    # A dark trough near the proposed center helps separate two touching layers.
    local = cv2.GaussianBlur(np.nan_to_num(around(h, 7)), (0, 0), .8,
                             borderType=cv2.BORDER_REPLICATE)
    trough = np.minimum(local[..., :7].min(axis=-1), local[..., 8:].min(axis=-1))
    contrast = np.mean(around(flow, 1), axis=-1) - trough
    risk = cv2.GaussianBlur(np.nan_to_num(distance + slope - contrast / 25, nan=10),
                            (0, 0), 2.5, borderType=cv2.BORDER_REPLICATE)
    keep = supported & (risk <= 3)
    keep[mid] = supported[mid]
    for side in (keep[mid:], keep[mid::-1]):
        np.logical_and.accumulate(side, axis=0, out=side)
    return keep
