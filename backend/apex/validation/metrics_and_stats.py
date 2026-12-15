"""Proper Scoring Rules, Calibration Diagnostics, Multiple Testing & Race-Clustered Inference.

Addresses Independent Review Findings #2 and #3:
- `race_clustered_coverage_ci()`: computes race-clustered bootstrap 95% CI (and Wilson
  binomial fallback when clusters < min_clusters) for empirical prediction-interval coverage
  so coverage failures are judged against sample size and cluster uncertainty!
- `race_clustered_era_skill_shift()`: computes exact race-clustered bootstrap 95% CI and
  one-sided p-value for pre-era vs post-era skill drop (`skill_pre - skill_post`), preventing
  finite-sample false alarms in ADV-10A!
"""
from __future__ import annotations
import math
from typing import Any, Callable
import numpy as np
from scipy import stats
from scipy.optimize import minimize


def brier_score(y_true: np.ndarray, y_prob: np.ndarray, weights: np.ndarray | None = None) -> float:
    yt, yp = np.asarray(y_true, dtype=float), np.asarray(y_prob, dtype=float)
    sq = (yp - yt) ** 2
    if weights is None:
        return float(np.mean(sq))
    w = np.asarray(weights, dtype=float)
    m = w > 0.0
    return float(np.sum(w[m] * sq[m]) / np.sum(w[m])) if np.any(m) else float("nan")


def brier_skill_score(model_brier: float, baseline_brier: float) -> float:
    return float(1.0 - model_brier / max(1e-9, baseline_brier))


def log_loss_binary(y_true: np.ndarray, y_prob: np.ndarray, eps: float = 1e-6) -> float:
    yt = np.asarray(y_true, dtype=float)
    yp = np.clip(np.asarray(y_prob, dtype=float), eps, 1.0 - eps)
    return float(-np.mean(yt * np.log(yp) + (1.0 - yt) * np.log(1.0 - yp)))


def weighted_expected_calibration_error(
    y_true: np.ndarray, y_prob: np.ndarray, weights: np.ndarray | None = None, n_bins: int = 8
) -> float:
    yt, yp = np.asarray(y_true, dtype=float), np.asarray(y_prob, dtype=float)
    if len(yt) == 0:
        return 0.0
    w = np.ones(len(yt), dtype=float) if weights is None else np.asarray(weights, dtype=float)
    m_pos = w > 0.0
    if not np.any(m_pos):
        return 0.0
    yt, yp, w = yt[m_pos], yp[m_pos], w[m_pos]
    w_tot = float(np.sum(w))
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        m = (yp >= bins[i]) & (yp <= bins[i + 1] if i == n_bins - 1 else yp < bins[i + 1])
        if np.any(m):
            wb = float(np.sum(w[m]))
            ece += (wb / w_tot) * abs(float(np.sum(w[m] * yp[m]) / wb) - float(np.sum(w[m] * yt[m]) / wb))
    return round(float(ece), 5)


def cox_calibration_slope_intercept(y_true: np.ndarray, y_prob: np.ndarray, eps: float = 1e-5) -> dict[str, float | None]:
    yt = np.asarray(y_true, dtype=float)
    yp = np.clip(np.asarray(y_prob, dtype=float), eps, 1.0 - eps)
    if len(yt) < 20 or len(np.unique(yt)) < 2 or float(np.std(yp)) < 1e-6:
        return {"intercept": None, "slope": None}
    lo = np.log(yp / (1.0 - yp))

    def nll(params: np.ndarray) -> float:
        a, b = float(params[0]), float(params[1])
        z = np.clip(a + b * lo, -20.0, 20.0)
        p = 1.0 / (1.0 + np.exp(-z))
        return float(-np.sum(yt * np.log(np.clip(p, 1e-12, 1.0)) + (1.0 - yt) * np.log(np.clip(1.0 - p, 1e-12, 1.0))) + 1e-3 * (a * a + (b - 1.0) ** 2))

    res = minimize(nll, np.array([0.0, 1.0]), method="BFGS")
    return {"intercept": round(float(res.x[0]), 4), "slope": round(float(res.x[1]), 4)}


def mae(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.mean(np.abs(np.asarray(y_true, dtype=float) - np.asarray(y_pred, dtype=float))))


def rmse(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(np.sqrt(np.mean((np.asarray(y_true, dtype=float) - np.asarray(y_pred, dtype=float)) ** 2)))


def empirical_interval_coverage(y_true: np.ndarray, low: np.ndarray, high: np.ndarray) -> float:
    yt, lo, hi = np.asarray(y_true, dtype=float), np.asarray(low, dtype=float), np.asarray(high, dtype=float)
    return float(np.mean((yt >= lo) & (yt <= hi))) if len(yt) else 0.0


def wilson_score_ci(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 1.0
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p)) / n + (z * z) / (4.0 * n * n))
    return max(0.0, center - half), min(1.0, center + half)


def race_clustered_coverage_ci(
    hits: np.ndarray,
    race_ids: np.ndarray | None = None,
    n_boot: int = 400,
    min_clusters: int = 3,
    seed: int = 42,
) -> dict[str, Any]:
    """Sample-size and race-cluster uncertainty interval for empirical PI coverage."""
    h = np.asarray(hits, dtype=float)
    n = len(h)
    if n == 0:
        return {"coverage": 0.0, "ci95": [0.0, 1.0], "n": 0, "race_clusters": 0, "method": "EMPTY"}
    pt = float(np.mean(h))
    w_lo, w_hi = wilson_score_ci(int(np.sum(h > 0.5)), n)
    if race_ids is None:
        return {"coverage": round(pt, 4), "ci95": [round(w_lo, 4), round(w_hi, 4)], "n": n, "race_clusters": 0, "method": "WILSON_BINOMIAL"}

    r_arr = np.asarray(race_ids).astype(str)
    uniq = np.unique(r_arr)
    if len(uniq) < min_clusters:
        return {"coverage": round(pt, 4), "ci95": [round(w_lo, 4), round(w_hi, 4)], "n": n, "race_clusters": int(len(uniq)), "method": "WILSON_FALLBACK_FEW_CLUSTERS"}

    rng = np.random.default_rng(seed)
    r2i = {r: np.where(r_arr == r)[0] for r in uniq}
    draws = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        idx = np.concatenate([r2i[r] for r in rng.choice(uniq, size=len(uniq), replace=True)])
        draws[b] = float(np.mean(h[idx]))
    # Take the wider of cluster-bootstrap and Wilson bounds so small-n edge cases (e.g. 100% hits) never get zero-width CIs!
    b_lo, b_hi = float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))
    lo, hi = min(b_lo, w_lo), max(b_hi, w_hi)
    return {
        "coverage": round(pt, 4),
        "ci95": [round(lo, 4), round(hi, 4)],
        "se": round(float(np.std(draws, ddof=1)), 4),
        "n": n,
        "race_clusters": int(len(uniq)),
        "method": "RACE_CLUSTER_BOOTSTRAP_WITH_WILSON_ENVELOPE",
    }


def race_clustered_era_skill_shift(
    race_ids_pre: np.ndarray,
    ml_pre: np.ndarray,
    bl_pre: np.ndarray,
    race_ids_post: np.ndarray,
    ml_post: np.ndarray,
    bl_post: np.ndarray,
    n_boot: int = 500,
    min_clusters_per_era: int = 3,
    seed: int = 42,
) -> dict[str, Any]:
    """Race-clustered bootstrap uncertainty & one-sided p-value for era skill deterioration (skill_pre - skill_post)."""
    r_pre = np.asarray(race_ids_pre).astype(str)
    r_post = np.asarray(race_ids_post).astype(str)
    u_pre, u_post = np.unique(r_pre), np.unique(r_post)

    s_pre = float(1.0 - np.mean(ml_pre) / max(1e-9, float(np.mean(bl_pre))))
    s_post = float(1.0 - np.mean(ml_post) / max(1e-9, float(np.mean(bl_post))))
    drop_pt = s_pre - s_post

    if len(u_pre) < min_clusters_per_era or len(u_post) < min_clusters_per_era or len(ml_pre) < 30 or len(ml_post) < 30:
        return {
            "sufficient_power": False,
            "pre_races": int(len(u_pre)), "post_races": int(len(u_post)),
            "pre_n": int(len(ml_pre)), "post_n": int(len(ml_post)),
            "pre_era_skill": round(s_pre, 4), "post_era_skill": round(s_post, 4),
            "skill_drop": round(drop_pt, 4),
            "drop_ci95": [None, None], "one_sided_p_value": None,
        }

    rng = np.random.default_rng(seed)
    pre_idx = {r: np.where(r_pre == r)[0] for r in u_pre}
    post_idx = {r: np.where(r_post == r)[0] for r in u_post}
    drops = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        ipre = np.concatenate([pre_idx[r] for r in rng.choice(u_pre, size=len(u_pre), replace=True)])
        ipost = np.concatenate([post_idx[r] for r in rng.choice(u_post, size=len(u_post), replace=True)])
        sp = float(1.0 - np.mean(ml_pre[ipre]) / max(1e-9, float(np.mean(bl_pre[ipre]))))
        sq = float(1.0 - np.mean(ml_post[ipost]) / max(1e-9, float(np.mean(bl_post[ipost]))))
        drops[b] = sp - sq

    ci_lo, ci_hi = float(np.percentile(drops, 2.5)), float(np.percentile(drops, 97.5))
    # One-sided bootstrap p-value H0: skill_drop <= 0 (no deterioration)
    p_one = float((np.sum(drops <= 0.0) + 1.0) / (n_boot + 1.0))
    return {
        "sufficient_power": True,
        "pre_races": int(len(u_pre)), "post_races": int(len(u_post)),
        "pre_n": int(len(ml_pre)), "post_n": int(len(ml_post)),
        "pre_era_skill": round(s_pre, 4), "post_era_skill": round(s_post, 4),
        "skill_drop": round(drop_pt, 4),
        "drop_ci95": [round(ci_lo, 4), round(ci_hi, 4)],
        "drop_se": round(float(np.std(drops, ddof=1)), 4),
        "one_sided_p_value": round(p_one, 5),
        "statistically_significant_drop": bool(ci_lo > 0.0 and p_one < 0.05),
    }


def compute_psi(ref: np.ndarray, cur: np.ndarray, n_bins: int = 8) -> float:
    ref_a = np.asarray(ref, dtype=float); cur_a = np.asarray(cur, dtype=float)
    ref_a = ref_a[np.isfinite(ref_a)]; cur_a = cur_a[np.isfinite(cur_a)]
    if len(ref_a) < 10 or len(cur_a) < 10:
        return 0.0
    qs = np.quantile(ref_a, np.linspace(0.0, 1.0, n_bins + 1))
    qs[0] = -np.inf; qs[-1] = np.inf
    edges = np.unique(qs)
    if len(edges) < 3:
        return 0.0
    r_p = np.clip(np.histogram(ref_a, bins=edges)[0] / len(ref_a), 1e-4, 1.0)
    c_p = np.clip(np.histogram(cur_a, bins=edges)[0] / len(cur_a), 1e-4, 1.0)
    return round(float(np.sum((c_p - r_p) * np.log(c_p / r_p))), 4)


def benjamini_hochberg_fdr(p_values: np.ndarray) -> np.ndarray:
    p = np.asarray(p_values, dtype=float); m = len(p)
    if m == 0: return np.array([], dtype=float)
    order = np.argsort(p); ranked = p[order]; q = np.empty(m, dtype=float); rm = 1.0
    for i in range(m - 1, -1, -1):
        rm = min(rm, ranked[i] * m / (i + 1)); q[i] = min(1.0, rm)
    out = np.empty(m, dtype=float); out[order] = q
    return out


def benjamini_yekutieli_fdr(p_values: np.ndarray) -> np.ndarray:
    p = np.asarray(p_values, dtype=float); m = len(p)
    if m == 0: return np.array([], dtype=float)
    return np.minimum(1.0, benjamini_hochberg_fdr(p) * float(np.sum(1.0 / np.arange(1, m + 1))))


def holm_bonferroni_fwer(p_values: np.ndarray) -> np.ndarray:
    p = np.asarray(p_values, dtype=float); m = len(p)
    if m == 0: return np.array([], dtype=float)
    order = np.argsort(p); ranked = p[order]; adj = np.empty(m, dtype=float); rm = 0.0
    for i in range(m):
        rm = max(rm, min(1.0, ranked[i] * (m - i))); adj[i] = rm
    out = np.empty(m, dtype=float); out[order] = adj
    return out


def race_clustered_bootstrap_ci(
    race_ids: np.ndarray, values_a: np.ndarray, values_b: np.ndarray,
    metric_fn: Callable[[np.ndarray, np.ndarray], float],
    n_boot: int = 300, min_clusters: int = 3, seed: int = 42,
) -> dict[str, Any]:
    r_arr = np.asarray(race_ids).astype(str)
    va, vb = np.asarray(values_a, dtype=float), np.asarray(values_b, dtype=float)
    uniq = np.unique(r_arr)
    pt = float(metric_fn(va, vb))
    if len(uniq) < min_clusters:
        return {"point": round(pt, 5), "ci95_low": None, "ci95_high": None, "race_clusters": int(len(uniq)), "status": "INSUFFICIENT_RACE_CLUSTERS"}
    rng = np.random.default_rng(seed)
    r2i = {r: np.where(r_arr == r)[0] for r in uniq}
    draws = []
    for _ in range(n_boot):
        idx = np.concatenate([r2i[r] for r in rng.choice(uniq, size=len(uniq), replace=True)])
        v = float(metric_fn(va[idx], vb[idx]))
        if math.isfinite(v):
            draws.append(v)
    if len(draws) < 20:
        return {"point": round(pt, 5), "ci95_low": None, "ci95_high": None, "race_clusters": int(len(uniq)), "status": "BOOTSTRAP_FAILED"}
    return {
        "point": round(pt, 5),
        "ci95_low": round(float(np.percentile(draws, 2.5)), 5),
        "ci95_high": round(float(np.percentile(draws, 97.5)), 5),
        "se": round(float(np.std(draws, ddof=1)), 5),
        "race_clusters": int(len(uniq)),
        "status": "VALID_RACE_CLUSTER_BOOTSTRAP",
    }


def paired_race_clustered_comparison(
    race_ids: np.ndarray, model_losses: np.ndarray, baseline_losses: np.ndarray,
    lower_is_better: bool = True, n_boot: int = 400, min_clusters: int = 3, seed: int = 42,
) -> dict[str, Any]:
    r_arr = np.asarray(race_ids).astype(str)
    ml, bl = np.asarray(model_losses, dtype=float), np.asarray(baseline_losses, dtype=float)
    sign = 1.0 if lower_is_better else -1.0
    imp = sign * (bl - ml)
    pt_model, pt_base, pt_imp = float(np.mean(ml)), float(np.mean(bl)), float(np.mean(imp))
    rel_skill = float(pt_imp / max(1e-9, abs(pt_base)))
    uniq = np.unique(r_arr)

    if len(uniq) < min_clusters:
        return {
            "model_mean": round(pt_model, 5), "baseline_mean": round(pt_base, 5),
            "mean_improvement": round(pt_imp, 5), "relative_skill": round(rel_skill, 4),
            "improvement_ci95": [None, None], "cluster_bootstrap_p_value": None, "race_wilcoxon_p_value": None,
            "ci95_strictly_beats_baseline": False, "point_beats_baseline": bool(pt_imp > 0.0),
            "race_clusters": int(len(uniq)), "status": "INSUFFICIENT_RACE_CLUSTERS",
        }

    rng = np.random.default_rng(seed)
    r2i = {r: np.where(r_arr == r)[0] for r in uniq}
    boot_imps = np.empty(n_boot, dtype=float)
    for b in range(n_boot):
        idx = np.concatenate([r2i[r] for r in rng.choice(uniq, size=len(uniq), replace=True)])
        boot_imps[b] = float(np.mean(imp[idx]))
    ci_lo, ci_hi = float(np.percentile(boot_imps, 2.5)), float(np.percentile(boot_imps, 97.5))
    boot_p = float((np.sum(boot_imps <= 0.0) + 1.0) / (n_boot + 1.0))
    race_imps = np.array([float(np.mean(imp[r2i[r]])) for r in uniq], dtype=float)
    wilc_p = float(stats.wilcoxon(race_imps, alternative="greater")[1]) if (len(race_imps) >= 4 and not np.allclose(race_imps, 0.0)) else None
    return {
        "model_mean": round(pt_model, 5), "baseline_mean": round(pt_base, 5),
        "mean_improvement": round(pt_imp, 5), "relative_skill": round(rel_skill, 4),
        "improvement_ci95": [round(ci_lo, 5), round(ci_hi, 5)],
        "cluster_bootstrap_p_value": round(boot_p, 5),
        "race_wilcoxon_p_value": round(wilc_p, 5) if wilc_p is not None else None,
        "ci95_strictly_beats_baseline": bool(ci_lo > 0.0),
        "point_beats_baseline": bool(pt_imp > 0.0),
        "race_clusters": int(len(uniq)), "status": "VALID_RACE_CLUSTER_COMPARISON",
    }
