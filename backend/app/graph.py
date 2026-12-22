"""Which titles are enjoyed by the same people, as a graph built from TMDB's audience recommendations."""
import numpy as np

# Little-known titles often point to famous ones. That says little about what fans of the famous one enjoy.
BACKWARDS = 0.5


class Audience:
    def __init__(self, size: int, edges: list[tuple[int, int, float]]):
        """edges: (from row, to row, strength 0..1). Links count less when followed backwards."""
        self.size = size
        src, dst, weight = (np.array(c) for c in zip(*edges)) if edges else (np.empty(0, int), np.empty(0, int), np.empty(0))
        a, b, w = np.r_[src, dst].astype(np.int32), np.r_[dst, src].astype(np.int32), np.r_[weight, BACKWARDS * weight].astype(np.float32)
        order = np.argsort(a, kind="stable")
        self._to, self._w = b[order], w[order]
        self._start = np.searchsorted(a[order], np.arange(size + 1))
        self._degree = np.maximum(np.bincount(a, weights=w, minlength=size), 1e-6)
        self._cache: dict[int, np.ndarray] = {}

    def near(self, row: int) -> np.ndarray:
        """0..1 for every title: up to 1 when linked directly, up to 0.6 when they share neighbours."""
        if row not in self._cache:
            direct, hop = np.zeros(self.size), np.zeros(self.size)
            start, stop = self._start[row], self._start[row + 1]
            np.maximum.at(direct, self._to[start:stop], self._w[start:stop])
            for i in np.flatnonzero(direct):
                s = slice(self._start[i], self._start[i + 1])
                np.add.at(hop, self._to[s], direct[i] * self._w[s] / self._degree[i])
            hop /= np.sqrt(self._degree)  # otherwise the most famous titles are near everything
            hop[row] = 0
            if hop.max() > 0:
                hop *= 0.6 / hop.max()
            if len(self._cache) > 500:
                self._cache.clear()
            self._cache[row] = np.clip(np.maximum(direct, hop) + 0.25 * np.minimum(direct, hop), 0, 1).astype(np.float32)
        return self._cache[row]
