"""CT patch classifier for steps too narrow to contain a vertical gap."""

import json
import math
from array import array
from functools import lru_cache
from itertools import product
from pathlib import Path

TEXTURE_THRESHOLD = 63
MODEL_PATH = Path(__file__).with_name("texture-model.json")
SCALES = ((2, 0), (4, 1), (8, 2), (16, 3), (28, 5))
DIRECTIONS = tuple(
    (z, y, x)
    for z, y, x in product((0, 1), (-1, 0, 1), (-1, 0, 1))
    if z > 0 or y > 0 or (y == 0 and x == 1)
)
PROFILE_DIRECTIONS = ((0, 1), (1, 0), (1, 1), (1, -1))


def describe(signed_step, boxes_at_scale):
    """Emit the same ordered contrasts for scalar inference and batch training."""
    yield signed_step
    for distance, radius in SCALES:
        boxes = boxes_at_scale(distance, radius)
        center = boxes[0, 0, 0]
        yield center
        for z, y, x in DIRECTIONS:
            plus = boxes[z, y, x]
            minus = boxes[-z, -y, -x]
            yield plus - minus
            yield plus + minus - 2 * center
        for z, y in PROFILE_DIRECTIONS:
            left = boxes[0, 0, -1]
            right = boxes[0, 0, 1]
            lo, hi = boxes[-z, -y, -1], boxes[z, y, -1]
            lo2, hi2 = boxes[-z, -y, 1], boxes[z, y, 1]
            yield (hi2 - lo2) - (hi - lo)
            yield (hi2 + lo2 - 2 * right) - (hi + lo - 2 * left)


@lru_cache(maxsize=1)
def _model():
    data = json.loads(MODEL_PATH.read_bytes())
    return data["base"], data["trees"]


class TextureDetector:
    """Score CT-only point pairs using bounded box means and the frozen trees."""

    def __init__(self, volume: bytes, shape: tuple[int, int, int]):
        self.shape = depth, height, width = shape
        if len(volume) != depth * height * width or min(shape) < 1:
            raise ValueError("CT dimensions do not match the supplied voxels.")
        self.row_stride = width + 1
        self.plane_stride = (height + 1) * self.row_stride
        # The full uint8 sum of a 256-cubed cube fits an unsigned 32-bit word.
        unit = "I" if len(volume) * 255 < 2**32 else "Q"
        sums = array(unit, [0]) * ((depth + 1) * self.plane_stride)
        offset = 0
        for z in range(1, depth + 1):
            for y in range(1, height + 1):
                pos = z * self.plane_stride + y * self.row_stride
                back = pos - self.plane_stride
                above = pos - self.row_stride
                diagonal = back - self.row_stride
                row_sum = 0
                for x, voxel in enumerate(volume[offset : offset + width], 1):
                    row_sum += voxel
                    sums[pos + x] = (
                        row_sum + sums[above + x] + sums[back + x] - sums[diagonal + x]
                    )
                offset += width
        self.sums = sums

    def score(self, z: int, x: int, a: int, b: int) -> float:
        """Return a 0-100 texture score for the edge (x-1, a) to (x, b)."""
        if abs(b - a) > 1:
            return 0.0
        depth, height, width = self.shape
        if not (
            0 <= z < depth and 1 <= x < width and 0 <= min(a, b) <= max(a, b) < height
        ):
            raise ValueError("Texture step falls outside the CT volume.")
        sums = self.sums

        def bounds(low, high, length, distance, radius, stride):
            for k in (-1, 0, 1):
                lo = min(length - 1, max(0, low + k * distance - radius))
                hi = min(length - 1, max(0, high + k * distance + radius)) + 1
                yield k, lo * stride, hi * stride, hi - lo

        def boxes(distance, radius):
            ys = tuple(
                bounds(min(a, b), max(a, b), height, distance, radius, self.row_stride)
            )
            xs = tuple(bounds(x - 1, x, width, distance, radius, 1))
            means = {}
            for dz, zl, zh, nz in bounds(
                z, z, depth, distance, radius, self.plane_stride
            ):
                for dy, yl, yh, ny in ys:
                    p, q, r, s = zh + yh, zl + yh, zh + yl, zl + yl
                    for dx, xl, xh, nx in xs:
                        total = (
                            (sums[p + xh] - sums[p + xl])
                            - (sums[q + xh] - sums[q + xl])
                            - (sums[r + xh] - sums[r + xl])
                            + (sums[s + xh] - sums[s + xl])
                        )
                        means[dz, dy, dx] = total / (nz * ny * nx)
            return means

        features = array("f", describe(b - a, boxes))
        value, trees = _model()
        for tree in trees:
            node = tree[0]
            while isinstance(node, list):
                feature, cutoff, left, right = node
                node = tree[left if features[feature] <= cutoff else right]
            value += node
        return round(100 / (1 + math.exp(-value)), 2)
