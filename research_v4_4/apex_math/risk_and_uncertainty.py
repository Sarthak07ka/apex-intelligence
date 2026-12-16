"""
Exact empirical upper-tail VaR and CVaR (Expected Shortfall) and clustered
uncertainty utilities.
"""
from __future__ import annotations
from typing import Tuple
import numpy as np


def compute_var_cvar_upper(samples: np.ndarray, alpha: float = 0.90) -> Tuple[float, float]:
    """
    Exact empirical upper-tail VaR and CVaR for loss variable X.
    Uses exact empirical inverted-CDF quantile x_{(ceil(alpha * n))} so:
      VaR_alpha(X) <= CVaR_alpha(X) <= max(X)  and  E[X] <= CVaR_alpha(X) <= max(X).
    """
    x = np.asarray(samples, dtype=np.float64)
    if x.ndim != 1 or x.size == 0 or not np.all(np.isfinite(x)):
        raise ValueError("Samples must be a non-empty 1D finite array.")
    if not np.isfinite(alpha) or not (0.0 < alpha < 1.0):
        raise ValueError("alpha must be finite and strictly in (0, 1).")

    x_sorted = np.sort(x)
    n = x_sorted.size
    k_idx = min(max(int(np.ceil(alpha * n)) - 1, 0), n - 1)
    var_a = float(x_sorted[k_idx])
    cvar_a = float(var_a + np.mean(np.maximum(0.0, x_sorted - var_a)) / (1.0 - alpha))
    return var_a, cvar_a


def effective_sample_size_clustered(cluster_sizes: np.ndarray, icc: float) -> float:
    """Kish design-effect approximation: N_eff = sum(m_g) / (1 + (m_bar - 1) * icc)."""
    m = np.asarray(cluster_sizes, dtype=np.float64)
    if m.ndim != 1 or m.size == 0 or not np.all(np.isfinite(m)) or np.any(m <= 0):
        raise ValueError("cluster_sizes must be a non-empty 1D array of positive finite values.")
    if not np.isfinite(icc) or not (0.0 <= icc <= 1.0):
        raise ValueError("icc must be finite and in [0, 1].")
    n_tot = float(np.sum(m))
    m_bar = float(np.mean(m))
    return n_tot / (1.0 + max(0.0, m_bar - 1.0) * icc)
