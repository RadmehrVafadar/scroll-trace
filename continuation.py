"""Follow adjacent CT ridges through neighboring sections to look for a split."""

from statistics import median

from detector import track

STRONG_TEXTURE = 75
MIN_TEXTURE = 25
MIN_TROUGH = 55
BAND_ENDS = (3, 6, 12, 24)


class ContinuationDetector:
    def __init__(self, volume: bytes, shape: tuple[int, int, int]):
        depth, height, width = shape
        if min(shape) < 1 or len(volume) != depth * height * width:
            raise ValueError("CT dimensions do not match the supplied voxels.")
        self.volume = volume
        self.shape = shape
        self.planes = {}

    def _plane(self, x, reverse):
        key = x, reverse
        if key not in self.planes:
            _, height, width = self.shape
            if reverse:
                self.planes[key] = [row[::-1] for row in self._plane(x, False)]
            else:
                self.planes[key] = [
                    self.volume[y * width + x :: height * width] for y in range(height)
                ]
        return self.planes[key]

    def trough(self, z: int, x: int, a: int, b: int) -> float:
        """Strongest sustained dip between the two tracks in a complete section band."""
        depth, height, width = self.shape
        if not (
            0 <= z < depth and 1 <= x < width and 0 <= min(a, b) <= max(a, b) < height
        ):
            raise ValueError("Continuation step falls outside the CT volume.")
        best = 0.0
        for reverse in (False, True):
            start = depth - 1 - z if reverse else z
            stop = min(start + BAND_ENDS[-1], depth - 1)
            if stop - start < BAND_ENDS[0]:
                continue
            left, right = self._plane(x - 1, reverse), self._plane(x, reverse)
            ys = track(left, start, stop, a)
            rows = track(right, start, stop, b)
            band = []
            for i, (u, v) in enumerate(zip(ys[1:], rows[1:]), 1):
                section = start + i
                dimmer = min(left[u][section], right[v][section])
                span = abs(u - v)
                dip = 0.0
                if span >= 3 and dimmer:
                    probes = (min(u, v) + span * q // 4 for q in (1, 2, 3))
                    darkest = min(left[y][section] + right[y][section] for y in probes)
                    dip = 100 * (2 * dimmer - darkest) / (2 * dimmer)
                band.append(dip)
                if i in BAND_ENDS:
                    best = max(best, median(band))
                    band.clear()
        return best

    def alert(self, z: int, x: int, a: int, b: int, texture_score: float) -> bool:
        """Apply the frozen small-step rule to the CT-only texture and ridge evidence."""
        return abs(b - a) <= 1 and (
            texture_score >= STRONG_TEXTURE
            or (texture_score >= MIN_TEXTURE and self.trough(z, x, a, b) >= MIN_TROUGH)
        )
