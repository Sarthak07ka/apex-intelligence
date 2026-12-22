import numpy as np


def bounded_interp(grid: np.ndarray, samples: np.ndarray, values: np.ndarray, max_gap: float) -> np.ndarray:
    """Keep exact samples and interpolate only across short spans of sorted, finite data."""
    if not len(samples):
        return np.full(grid.shape, np.nan)
    right = np.searchsorted(samples, grid)
    left = np.maximum(right - 1, 0)
    right = np.minimum(right, len(samples) - 1)
    supported = (grid == samples[right]) | (samples[right] - samples[left] <= max_gap)
    result = np.interp(grid, samples, values, left=np.nan, right=np.nan)
    return np.where(supported, result, np.nan)
