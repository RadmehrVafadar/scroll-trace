"""A CT-only ridge tracker with displacement and gap-contrast alarms."""

from collections.abc import Sequence
from itertools import pairwise

RADIUS = 10
DISTANCE_PENALTY = 2
DEFAULT_THRESHOLD = 6
GAP_THRESHOLD = 10
PROBE_OFFSETS = (8, 12, 16, 20, 24)
RAYS = tuple((dz, dx) for dz in (-1, 0, 1) for dx in (-1, 0, 1) if (dz, dx) != (0, 0))


def track(plane: Sequence[bytes], start: int, stop: int, seed: int) -> list[int]:
    """Return one row for each column in the inclusive interval [start, stop]."""
    height = len(plane)
    width = len(plane[0]) if height else 0
    if not (0 <= start <= stop < width and 0 <= seed < height):
        raise ValueError("Trace endpoints and seed must be inside the CT section.")
    if any(len(row) != width for row in plane):
        raise ValueError("CT rows must all have the same width.")

    rows = [seed]
    for x in range(start + 1, stop + 1):
        previous = rows[-1]
        columns = (max(x - 1, 0), x, min(x + 1, width - 1))

        best_rank = None
        best_row = previous
        candidates = range(
            max(0, previous - RADIUS), min(height, previous + RADIUS + 1)
        )
        for y in candidates:
            neighbors = (max(y - 1, 0), y, min(y + 1, height - 1))
            intensity_sum = sum(plane[v][u] for v in neighbors for u in columns)
            distance = abs(y - previous)
            # Keep the 3x3 mean in integer units. Prefer the nearest row on ties.
            rank = (intensity_sum - 9 * DISTANCE_PENALTY * distance, -distance, -y)
            if best_rank is None or rank > best_rank:
                best_rank, best_row = rank, y
        rows.append(best_row)
    return rows


def step_sizes(rows: Sequence[int]) -> list[int]:
    """The seed has zero displacement by convention."""
    return [0, *(abs(b - a) for a, b in pairwise(rows))] if rows else []


def gap_score(
    volume: bytes,
    shape: tuple[int, int, int],
    section: int,
    column: int,
    previous_row: int,
    row: int,
) -> float:
    """Persistent CT trough depth as a percentage of the dimmer endpoint.

    The two rows are sampled across rays in the section/column plane. Complete
    rays have five distinct probes. A zero score means no supported dark gap.
    """
    low, high = sorted((previous_row, row))
    if high - low < 2:
        return 0.0
    depth, height, width = shape
    best = 0
    for dz, dx in RAYS:
        far_z = section + PROBE_OFFSETS[-1] * dz
        far_x = column + PROBE_OFFSETS[-1] * dx
        if not (0 <= far_z < depth and 1 <= far_x < width):
            continue
        contrasts = []
        for distance in PROBE_OFFSETS:
            z = section + distance * dz
            x = column + distance * dx
            first = (z * height + low) * width + x
            last = first + (high - low) * width
            # Two-column sums are proportional to means and cancel in the ratio.
            dimmer = min(
                volume[first - 1] + volume[first], volume[last - 1] + volume[last]
            )
            trough = min(
                volume[p - 1] + volume[p] for p in range(first, last + 1, width)
            )
            contrasts.append(10_000 * (dimmer - trough) // dimmer if dimmer else 0)
        best = max(best, sorted(contrasts)[len(contrasts) // 2])
    return best / 100


def classify(before: int, after: int, step: float, threshold: float) -> str:
    """Score either alarm against two independently sampled instance labels."""
    if not before or not after:
        return "unlabeled"
    if before != after:
        return "caught" if step >= threshold else "missed"
    return "false_alarm" if step >= threshold else "same_sheet"
