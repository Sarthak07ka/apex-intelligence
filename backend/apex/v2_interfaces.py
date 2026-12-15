from __future__ import annotations

"""
Unified Priority 1 / V3 Algorithm Suite & Modular Interfaces (`v2_interfaces`).

Integrates Gemini V3 audited algorithms with all P0 audit fixes applied:
- Retrospective Viterbi HMM (`HMMCircuitMapMatcher`) strictly separated from causal forward-filtering
  `CausalOnlineHMMMapMatcher` (Defect #18: zero future observation access in live mode).
- `HeadingAwareGreedyMatcher` strong baseline, continuous segment projection, spike-immune heading.
- `CompetingRiskEncounterModel` with right-censoring & horizon-overflow fix (Defect #13: events > horizon
  stay y=0 through horizon; Defect #14: exact IPCW Brier & ECE verification across all causes).
- Exact DerSimonian-Laird `HierarchicalDriverCircuitModel` & `HierarchicalDriverCircuitPrior`.
- AR(1) ESS-discounted & conflict-tempered `DynamicBayesianOvertakeUpdater` & `DynamicBayesianUpdater`.
- `RegulationTransferAdapter` (Kish ESS) & `RegulationDriftMonitor` (PSI).
- `evaluate_shadow_promotion_gate` with race/encounter cluster-block bootstrap & cluster Wilcoxon (Defect #17).
"""

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Protocol, Sequence, Tuple

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


class CircuitMapMatcherProtocol(Protocol):
    name: str
    mode: str

    def match_point(
        self,
        x: Optional[float] = None,
        y: Optional[float] = None,
        lap_distance_m: Optional[float] = None,
    ) -> Dict[str, Any]: ...

    def match_trajectory(
        self, xs: Sequence[float], ys: Sequence[float], headings: Optional[Sequence[float]] = None
    ) -> List[Dict[str, Any]]: ...


def _angular_diff(a: np.ndarray | float, b: float) -> np.ndarray | float:
    return np.abs((a - b + math.pi) % (2.0 * math.pi) - math.pi)


def _compute_ece(y_true: np.ndarray, y_prob: np.ndarray, weights: Optional[np.ndarray] = None, n_bins: int = 8) -> float:
    n = len(y_true)
    if n == 0:
        return 0.0
    w = np.ones(n, dtype=float) if weights is None else np.asarray(weights, dtype=float)
    w_tot = float(np.sum(w))
    if w_tot <= 0:
        return 0.0
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        m = (y_prob >= bins[i]) & (y_prob <= bins[i + 1] if i == n_bins - 1 else y_prob < bins[i + 1])
        wm = float(np.sum(w[m]))
        if wm > 0:
            mp = float(np.sum(w[m] * y_prob[m]) / wm)
            mt = float(np.sum(w[m] * y_true[m]) / wm)
            ece += (wm / w_tot) * abs(mp - mt)
    return round(float(ece), 4)


def estimate_spike_immune_headings(
    xs: np.ndarray,
    ys: np.ndarray,
    valid_mask: np.ndarray,
    dt_s: float | np.ndarray = 0.25,
    max_phys_speed_mps: float = 120.0,
    causal_only: bool = False,
) -> np.ndarray:
    """
    Estimates travel heading using physically plausible non-spike neighbors.
    When `causal_only=True` (required for live inference), ONLY looks backward `(i-1 -> i)` and never `i+1`!
    """
    n = len(xs)
    headings = np.full(n, np.nan, dtype=float)
    valid_ts = [i for i in range(n) if valid_mask[i]]
    for pos, i in enumerate(valid_ts):
        prev_i = valid_ts[pos - 1] if pos > 0 else None
        next_i = None if causal_only else (valid_ts[pos + 1] if pos + 1 < len(valid_ts) else None)
        dt_prev = (
            float(np.sum(dt_s[prev_i + 1 : i + 1]))
            if (prev_i is not None and isinstance(dt_s, np.ndarray))
            else (float(dt_s) * (i - prev_i) if prev_i is not None else 0.0)
        )
        dt_next = (
            float(np.sum(dt_s[i + 1 : next_i + 1]))
            if (next_i is not None and isinstance(dt_s, np.ndarray))
            else (float(dt_s) * (next_i - i) if next_i is not None else 0.0)
        )
        ok_prev = prev_i is not None and math.hypot(float(xs[i] - xs[prev_i]), float(ys[i] - ys[prev_i])) <= max(250.0, max_phys_speed_mps * 10.0 * max(0.1, dt_prev))
        ok_next = next_i is not None and math.hypot(float(xs[next_i] - xs[i]), float(ys[next_i] - ys[i])) <= max(250.0, max_phys_speed_mps * 10.0 * max(0.1, dt_next))
        if ok_prev and ok_next:
            dx, dy = float(xs[next_i] - xs[prev_i]), float(ys[next_i] - ys[prev_i])
        elif ok_next:
            dx, dy = float(xs[next_i] - xs[i]), float(ys[next_i] - ys[i])
        elif ok_prev:
            dx, dy = float(xs[i] - xs[prev_i]), float(ys[i] - ys[prev_i])
        else:
            continue
        if math.hypot(dx, dy) > 0.5:
            headings[i] = math.atan2(dy, dx)
    return headings


class _BaseGeometryMatcher:
    def __init__(self, circuit: Dict[str, Any], n_states: int = 180, off_track_threshold_m: float = 180.0, abstain_distance_m: float = 950.0) -> None:
        self.circuit = circuit
        self.length_m = float(circuit.get("length_m") or 5000.0)
        self.corners = sorted(circuit.get("corners", []), key=lambda c: float(c["distance_m"]))
        geom = circuit.get("geometry", [])
        self.n_states = max(36, n_states)
        self.off_track_threshold_m = off_track_threshold_m
        self.abstain_distance_m = abstain_distance_m

        if geom and len(geom) >= 4:
            g_arr = np.array([[g["d"], g["x"], g["y"]] for g in geom], dtype=np.float64)
            order = np.argsort(g_arr[:, 0])
            gd = g_arr[order, 0]
            grid_d = np.linspace(0.0, self.length_m, self.n_states, endpoint=False)
            gx = np.interp(grid_d, gd, g_arr[order, 1], period=self.length_m)
            gy = np.interp(grid_d, gd, g_arr[order, 2], period=self.length_m)
            self.state_d = grid_d
            self.state_xy = np.column_stack([gx, gy])
            dx = np.roll(gx, -1) - np.roll(gx, 1)
            dy = np.roll(gy, -1) - np.roll(gy, 1)
            self.state_heading = np.arctan2(dy, dx)
        else:
            self.state_d = np.linspace(0.0, self.length_m, self.n_states, endpoint=False)
            self.state_xy = np.empty((0, 2))
            self.state_heading = np.empty((0,))

        if self.corners:
            self._corner_d = np.array([float(c["distance_m"]) for c in self.corners])
            self._corner_n = [int(c["number"]) for c in self.corners]
        else:
            self._corner_d = np.empty((0,))
            self._corner_n = []

    def _project_continuous_s(self, idx: int, x: float, y: float) -> Tuple[float, float]:
        if len(self.state_xy) < 2:
            return float(self.state_d[idx]), 0.0
        n = len(self.state_d)
        best_s = float(self.state_d[idx])
        best_d = float(math.hypot(float(self.state_xy[idx, 0] - x), float(self.state_xy[idx, 1] - y)))
        for i0, i1 in (((idx - 1) % n, idx), (idx, (idx + 1) % n)):
            x0, y0 = float(self.state_xy[i0, 0]), float(self.state_xy[i0, 1])
            x1, y1 = float(self.state_xy[i1, 0]), float(self.state_xy[i1, 1])
            vx, vy = x1 - x0, y1 - y0
            v2 = vx * vx + vy * vy
            if v2 < 1e-9:
                continue
            t = max(0.0, min(1.0, ((x - x0) * vx + (y - y0) * vy) / v2))
            px, py = x0 + t * vx, y0 + t * vy
            d = math.hypot(x - px, y - py)
            if d < best_d:
                ds = (float(self.state_d[i1]) - float(self.state_d[i0])) % max(1.0, self.length_m)
                best_s = (float(self.state_d[i0]) + t * ds) % max(1.0, self.length_m)
                best_d = d
        return best_s, best_d

    def _dist_to_corner(self, dist_m: float, emission_err: float, mode_tag: str, matcher_name: str) -> Dict[str, Any]:
        if not self._corner_n:
            return {
                "corner_number": None,
                "nearest_corner": None,
                "phase": "UNKNOWN",
                "distance_m": round(dist_m, 1),
                "uncertainty_m": round(emission_err / 10.0, 1),
                "matcher": matcher_name,
                "mode": mode_tag,
            }
        diffs = self._corner_d - dist_m
        abs_d = np.minimum(np.abs(diffs), self.length_m - np.abs(diffs))
        idx = int(np.argmin(abs_d))
        cnum = self._corner_n[idx]
        signed = dist_m - self._corner_d[idx]
        if signed > self.length_m / 2:
            signed -= self.length_m
        elif signed < -self.length_m / 2:
            signed += self.length_m
        if -120.0 <= signed < -25.0:
            phase = "CORNER_ENTRY"
        elif -25.0 <= signed <= 25.0:
            phase = "APEX"
        elif 25.0 < signed <= 130.0:
            phase = "CORNER_EXIT"
        else:
            phase = "STRAIGHT"
        return {
            "corner_number": cnum if phase != "STRAIGHT" or abs_d[idx] < 260.0 else None,
            "nearest_corner": cnum,
            "phase": phase,
            "distance_m": round(float(dist_m), 1),
            "uncertainty_m": round(max(8.0, emission_err / 10.0), 1),
            "matcher": matcher_name,
            "mode": mode_tag,
        }


class HeadingAwareGreedyMatcher(_BaseGeometryMatcher):
    """Strong frame-by-frame greedy baseline using causal backward heading + continuity + abstention."""

    name = "heading-aware-greedy-baseline"
    mode = "CAUSAL_GREEDY_BASELINE"

    def __init__(self, circuit: Dict[str, Any], n_states: int = 180, heading_weight: float = 120.0, continuity_weight: float = 0.06) -> None:
        super().__init__(circuit, n_states=n_states)
        self.heading_weight = heading_weight
        self.continuity_weight = continuity_weight

    def match_point(self, x: Optional[float] = None, y: Optional[float] = None, lap_distance_m: Optional[float] = None) -> Dict[str, Any]:
        if lap_distance_m is not None:
            return self._dist_to_corner(float(lap_distance_m) % max(self.length_m, 1.0), 100.0, self.mode, self.name)
        if x is None or y is None or len(self.state_xy) == 0 or math.isnan(x) or math.isnan(y):
            return {"corner_number": None, "phase": "MISSING_TELEMETRY", "distance_m": None, "uncertainty_m": None, "matcher": self.name, "mode": self.mode}
        dists = np.linalg.norm(self.state_xy - np.array([x, y]), axis=1)
        idx = int(np.argmin(dists))
        s_cont, d_cont = self._project_continuous_s(idx, x, y)
        return self._dist_to_corner(s_cont, d_cont, self.mode, self.name)

    def match_trajectory(self, xs: Sequence[float], ys: Sequence[float], headings: Optional[Sequence[float]] = None) -> List[Dict[str, Any]]:
        n = len(xs)
        if n == 0 or len(self.state_xy) == 0:
            return []
        obs_x, obs_y = np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)
        valid = np.isfinite(obs_x) & np.isfinite(obs_y)
        obs_h = np.asarray(headings, dtype=float) if headings is not None else estimate_spike_immune_headings(obs_x, obs_y, valid, causal_only=True)
        out, prev_s = [], None
        for t in range(n):
            if not valid[t]:
                out.append({"corner_number": None, "nearest_corner": None, "phase": "MISSING_TELEMETRY", "distance_m": None, "uncertainty_m": None, "matcher": self.name, "mode": self.mode})
                continue
            dists = np.hypot(self.state_xy[:, 0] - obs_x[t], self.state_xy[:, 1] - obs_y[t])
            if float(np.min(dists)) > self.abstain_distance_m:
                out.append({"corner_number": None, "nearest_corner": None, "phase": "UNKNOWN_ABSTAIN", "distance_m": None, "uncertainty_m": None, "matcher": self.name, "mode": self.mode})
                continue
            cost = dists.copy()
            if np.isfinite(obs_h[t]) and len(self.state_heading) == self.n_states:
                cost += self.heading_weight * _angular_diff(self.state_heading, float(obs_h[t]))
            if prev_s is not None:
                raw = np.abs(self.state_d - prev_s)
                cost += self.continuity_weight * np.minimum(raw, self.length_m - raw)
            idx = int(np.argmin(cost))
            s_cont, d_cont = self._project_continuous_s(idx, float(obs_x[t]), float(obs_y[t]))
            prev_s = s_cont
            out.append(self._dist_to_corner(s_cont, d_cont, self.mode, self.name))
        return out


class HMMCircuitMapMatcher(_BaseGeometryMatcher):
    """
    RETROSPECTIVE ONLY (Viterbi smooth trajectory reconstruction):
    Uses bidirectional smoothing and backward DP traceback across the complete trajectory.
    NEVER use inside live real-time causal forecasting! (Use CausalOnlineHMMMapMatcher for live.)
    """

    name = "heading-aware-hmm-viterbi"
    mode = "RETROSPECTIVE_VITERBI_RECONSTRUCTION"

    def __init__(
        self,
        circuit: Dict[str, Any],
        n_states: int = 180,
        sigma_xy: float = 280.0,
        kappa_heading: float = 2.5,
        huber_cap_xy: float = 900.0,
    ) -> None:
        super().__init__(circuit, n_states=n_states)
        self.sigma_xy = sigma_xy
        self.kappa_heading = kappa_heading
        self.huber_cap_xy = huber_cap_xy

        k_idx = np.arange(self.n_states)
        delta_bins = (k_idx[None, :] - k_idx[:, None]) % self.n_states
        expected_step = 1.5
        forward_penalty = -0.5 * ((np.where(delta_bins <= 8, delta_bins, -10.0) - expected_step) / 1.8) ** 2
        backward_penalty = np.where((delta_bins > 8) & (delta_bins < self.n_states - 1), -28.0, 0.0)
        wrap_small = np.where(delta_bins >= self.n_states - 1, -6.0, 0.0)
        self.log_trans = forward_penalty + backward_penalty + wrap_small

    def match_point(
        self,
        x: Optional[float] = None,
        y: Optional[float] = None,
        lap_distance_m: Optional[float] = None,
    ) -> Dict[str, Any]:
        if lap_distance_m is not None:
            return self._dist_to_corner(float(lap_distance_m) % max(self.length_m, 1.0), 100.0, self.mode, self.name)
        if x is None or y is None or len(self.state_xy) == 0 or not (math.isfinite(x) and math.isfinite(y)):
            return {"corner_number": None, "phase": "UNKNOWN", "distance_m": None, "uncertainty_m": None, "matcher": self.name, "mode": self.mode}
        dists = np.linalg.norm(self.state_xy - np.array([x, y]), axis=1)
        idx = int(np.argmin(dists))
        s_cont, d_cont = self._project_continuous_s(idx, x, y)
        return self._dist_to_corner(s_cont, d_cont, self.mode, self.name)

    def match_trajectory(
        self,
        xs: Sequence[float],
        ys: Sequence[float],
        headings: Optional[Sequence[float]] = None,
    ) -> List[Dict[str, Any]]:
        n_obs = len(xs)
        if n_obs == 0 or len(self.state_xy) == 0:
            return []
        obs_x = np.asarray(xs, dtype=np.float64)
        obs_y = np.asarray(ys, dtype=np.float64)
        valid_mask = np.isfinite(obs_x) & np.isfinite(obs_y)
        if not np.any(valid_mask):
            return [{"corner_number": None, "nearest_corner": None, "phase": "MISSING_TELEMETRY", "distance_m": None, "uncertainty_m": None, "matcher": self.name, "mode": self.mode} for _ in range(n_obs)]

        obs_hdg = np.asarray(headings, dtype=np.float64) if headings is not None else estimate_spike_immune_headings(obs_x, obs_y, valid_mask, causal_only=False)
        obs = np.column_stack([obs_x, obs_y])
        sq_dist = np.full((n_obs, self.n_states), 0.0, dtype=np.float64)
        log_emit = np.zeros((n_obs, self.n_states), dtype=np.float64)

        for t in range(n_obs):
            if not valid_mask[t]:
                continue
            d_raw = np.hypot(self.state_xy[:, 0] - obs[t, 0], self.state_xy[:, 1] - obs[t, 1])
            d_eff = np.minimum(d_raw, self.huber_cap_xy)
            sq_dist[t] = d_raw ** 2
            le = -(d_eff ** 2) / (2.0 * (self.sigma_xy ** 2))
            if np.isfinite(obs_hdg[t]) and len(self.state_heading) == self.n_states:
                h_diff = _angular_diff(self.state_heading, float(obs_hdg[t]))
                le += self.kappa_heading * np.cos(np.minimum(h_diff, 2.2))
            log_emit[t] = le

        dp = np.zeros((n_obs, self.n_states), dtype=np.float64)
        back = np.zeros((n_obs, self.n_states), dtype=np.int32)
        dp[0] = log_emit[0]
        for t in range(1, n_obs):
            scores = dp[t - 1][:, None] + self.log_trans
            best_prev = np.argmax(scores, axis=0)
            dp[t] = scores[best_prev, np.arange(self.n_states)] + log_emit[t]
            back[t] = best_prev

        path = np.zeros(n_obs, dtype=np.int32)
        path[-1] = int(np.argmax(dp[-1]))
        for t in range(n_obs - 2, -1, -1):
            path[t] = back[t + 1, path[t + 1]]

        out = []
        for t in range(n_obs):
            if not valid_mask[t]:
                out.append({"corner_number": None, "nearest_corner": None, "phase": "MISSING_TELEMETRY", "distance_m": None, "uncertainty_m": None, "matcher": self.name, "mode": self.mode})
                continue
            s_idx = int(path[t])
            s_cont, d_cont = self._project_continuous_s(s_idx, float(obs_x[t]), float(obs_y[t]))
            out.append(self._dist_to_corner(s_cont, d_cont, self.mode, self.name))
        return out


class CausalOnlineHMMMapMatcher(HMMCircuitMapMatcher):
    """
    Strictly CAUSAL forward-filtering HMM for live real-time telemetry inference (Defect #18).
    Uses ONLY backward-lag heading `(t-1 -> t)` and forward filtering alpha_t = max_k(alpha_{t-1} + trans) + emit_t.
    Zero access to subsequent telemetry frames `(t+1..N)`.
    """

    name = "causal-online-hmm-filter"
    mode = "CAUSAL_ONLINE_FORWARD_FILTER"

    def __init__(self, circuit: Dict[str, Any], n_states: int = 180, sigma_xy: float = 280.0, kappa_heading: float = 2.5) -> None:
        super().__init__(circuit, n_states=n_states, sigma_xy=sigma_xy, kappa_heading=kappa_heading)
        self._alpha: Optional[np.ndarray] = None
        self._prev_xy: Optional[Tuple[float, float]] = None

    def reset(self) -> None:
        self._alpha = None
        self._prev_xy = None

    def step(self, x: Optional[float], y: Optional[float], heading_rad: Optional[float] = None) -> Dict[str, Any]:
        if x is None or y is None or not (math.isfinite(x) and math.isfinite(y)) or len(self.state_xy) == 0:
            if self._alpha is not None:
                # Coast prior forward during dropout without phantom emissions
                scores = self._alpha[:, None] + self.log_trans
                self._alpha = np.max(scores, axis=0)
            return {"corner_number": None, "nearest_corner": None, "phase": "MISSING_TELEMETRY", "distance_m": None, "uncertainty_m": None, "matcher": self.name, "mode": self.mode}

        obs_h = heading_rad
        if obs_h is None and self._prev_xy is not None:
            dx, dy = float(x - self._prev_xy[0]), float(y - self._prev_xy[1])
            if math.hypot(dx, dy) > 1.0:
                obs_h = math.atan2(dy, dx)
        self._prev_xy = (float(x), float(y))

        d_raw = np.hypot(self.state_xy[:, 0] - float(x), self.state_xy[:, 1] - float(y))
        d_eff = np.minimum(d_raw, self.huber_cap_xy)
        le = -(d_eff ** 2) / (2.0 * (self.sigma_xy ** 2))
        if obs_h is not None and math.isfinite(obs_h) and len(self.state_heading) == self.n_states:
            h_diff = _angular_diff(self.state_heading, float(obs_h))
            le += self.kappa_heading * np.cos(np.minimum(h_diff, 2.2))

        if self._alpha is None:
            self._alpha = le
        else:
            scores = self._alpha[:, None] + self.log_trans
            self._alpha = np.max(scores, axis=0) + le

        s_idx = int(np.argmax(self._alpha))
        s_cont, d_cont = self._project_continuous_s(s_idx, float(x), float(y))
        return self._dist_to_corner(s_cont, d_cont, self.mode, self.name)

    def match_trajectory(
        self,
        xs: Sequence[float],
        ys: Sequence[float],
        headings: Optional[Sequence[float]] = None,
    ) -> List[Dict[str, Any]]:
        self.reset()
        out = []
        for i, (xv, yv) in enumerate(zip(xs, ys)):
            hv = float(headings[i]) if headings is not None and np.isfinite(headings[i]) else None
            out.append(self.step(float(xv) if xv is not None else None, float(yv) if yv is not None else None, hv))
        return out


# ==============================================================================
# Audited Probabilistic & Survival Models (Defects #13, #14, #17 Fix)
# ==============================================================================


def race_block_bootstrap_ci(
    race_ids: np.ndarray,
    y_true: np.ndarray,
    y_pred: np.ndarray,
    metric_fn: Callable[[np.ndarray, np.ndarray], float],
    n_boot: int = 300,
    seed: int = 42,
    min_clusters: int = 2,
) -> Dict[str, Any]:
    """Cluster-level race-block bootstrap 95% CI. Refuses degenerate zero-width intervals when <2 clusters."""
    unique_r = np.unique(race_ids)
    pt = float(metric_fn(y_true, y_pred))
    if len(unique_r) < min_clusters:
        return {
            "point": round(pt, 4),
            "ci95_low": None,
            "ci95_high": None,
            "clusters": int(len(unique_r)),
            "cluster_ci_status": "INSUFFICIENT_RACE_CLUSTERS",
        }
    rng = np.random.default_rng(seed)
    r2i = {r: np.where(race_ids == r)[0] for r in unique_r}
    samples = []
    for _ in range(n_boot):
        idx = np.concatenate([r2i[r] for r in rng.choice(unique_r, size=len(unique_r), replace=True)])
        try:
            v = float(metric_fn(y_true[idx], y_pred[idx]))
            if math.isfinite(v):
                samples.append(v)
        except Exception:
            continue
    return {
        "point": round(pt, 4),
        "ci95_low": round(float(np.percentile(samples, 2.5)), 4) if samples else None,
        "ci95_high": round(float(np.percentile(samples, 97.5)), 4) if samples else None,
        "clusters": int(len(unique_r)),
        "cluster_ci_status": "VALID_CLUSTER_BOOTSTRAP" if samples else "BOOTSTRAP_FAILED",
    }


class CompetingRiskEncounterModel:
    """
    Audited Discrete-Time Competing-Risk Survival Model (fixes V3 Defects #13 & #14).
    - Events occurring BEYOND prediction horizon (`raw_dur > max_steps`) stay at-risk (`y=0`) for `1..max_steps`
      and are NEVER relabeled as occurring AT `s = max_steps`!
    - Explicit `CENSORED` handling in person-period risk set + Kaplan-Meier G(t) IPCW evaluation across all causes.
    """

    CAUSES = ("PASS_CONVERTED", "PIT_STOP_ABORT", "DEFENDED_OR_BROKEN")
    CENSORED_LABEL = "CENSORED"

    def __init__(self, max_steps: int = 4, c_reg: float = 1.0) -> None:
        self.max_steps = max_steps
        self.c_reg = c_reg
        self._model: Optional[Pipeline] = None
        self._feature_cols: List[str] = []
        self._marginal_cif: Dict[str, List[float]] = {}
        self._censoring_surv_g: Dict[int, float] = {}

    def _expand_with_censoring(self, df: pd.DataFrame, cols: List[str]) -> Tuple[np.ndarray, np.ndarray]:
        Xr, yr = [], []
        for _, row in df.iterrows():
            raw_dur = int(row["duration_steps"])
            if raw_dur < 1:
                raw_dur = 1
            cause = str(row["event_cause"])
            if cause == self.CENSORED_LABEL:
                final_code = 0
            elif cause in self.CAUSES:
                final_code = self.CAUSES.index(cause) + 1
            else:
                raise ValueError(f"Unknown event_cause '{cause}'. Expected {self.CAUSES} or '{self.CENSORED_LABEL}'.")

            bf = [float(row[c]) for c in cols]
            horizon_steps = min(self.max_steps, raw_dur)
            for s in range(1, horizon_steps + 1):
                Xr.append(bf + [float(s), float(s * s)])
                # Defect #13 Fix: Only assign cause at step `s == raw_dur` if raw_dur <= max_steps!
                # If raw_dur > max_steps, the event occurs AFTER horizon T, so within 1..T it is still risk-set y=0.
                yr.append(final_code if (raw_dur <= self.max_steps and s == raw_dur) else 0)
        return np.array(Xr, dtype=float), np.array(yr, dtype=int)

    def _fit_km_censoring_survival(self, df: pd.DataFrame) -> Dict[int, float]:
        """Kaplan-Meier censoring survival G(t) = P(C > t) cleanly handling times > max_steps."""
        g = 1.0
        out = {0: 1.0}
        for t in range(1, self.max_steps + 1):
            at_risk = int(np.sum(df["duration_steps"] >= t))
            cens_t = int(np.sum((df["duration_steps"] == t) & (df["event_cause"] == self.CENSORED_LABEL)))
            if at_risk > 0:
                g *= (1.0 - cens_t / at_risk)
            out[t] = max(0.05, g)
        return out

    def fit(self, train_df: pd.DataFrame, feature_cols: List[str]) -> Dict[str, Any]:
        self._feature_cols = list(feature_cols)
        Xp, yp = self._expand_with_censoring(train_df, feature_cols)
        self._model = Pipeline([("scaler", StandardScaler()), ("clf", LogisticRegression(C=self.c_reg, max_iter=500))]).fit(Xp, yp)
        self._censoring_surv_g = self._fit_km_censoring_survival(train_df)

        surv = 1.0
        running = {c: 0.0 for c in self.CAUSES}
        self._marginal_cif = {c: [] for c in self.CAUSES}
        for t in range(1, self.max_steps + 1):
            at_risk = int(np.sum(train_df["duration_steps"] >= t))
            h_sum = 0.0
            for c in self.CAUSES:
                ev_t = int(np.sum((train_df["duration_steps"] == t) & (train_df["event_cause"] == c)))
                h_ct = (ev_t / at_risk) if at_risk > 0 else 0.0
                running[c] += surv * h_ct
                self._marginal_cif[c].append(round(running[c], 6))
                h_sum += h_ct
            surv = max(0.0, surv * (1.0 - min(1.0, h_sum)))

        return {
            "person_period_rows": int(len(yp)),
            "censoring_rate": round(float(np.mean(train_df["event_cause"] == self.CENSORED_LABEL)), 4),
            "classes_fitted": [int(c) for c in self._model.named_steps["clf"].classes_],
            "aalen_johansen_marginal_cif": self._marginal_cif,
        }

    def predict_cif(self, x_row: Dict[str, float]) -> Dict[str, Any]:
        if self._model is None:
            raise RuntimeError("CompetingRiskEncounterModel not fitted.")
        bf = [float(x_row[c]) for c in self._feature_cols]
        classes = list(self._model.named_steps["clf"].classes_)
        surv = 1.0
        cif = {c: [] for c in self.CAUSES}
        surv_curve = []
        running = {c: 0.0 for c in self.CAUSES}
        max_cons_err = 0.0

        for s in range(1, self.max_steps + 1):
            probs = self._model.predict_proba(np.array([bf + [float(s), float(s * s)]]))[0]
            pm = {cls: float(pr) for cls, pr in zip(classes, probs)}
            h_sum = 0.0
            for idx, c in enumerate(self.CAUSES, start=1):
                hk = pm.get(idx, 0.0)
                running[c] += surv * hk
                cif[c].append(round(running[c], 6))
                h_sum += hk
            surv = surv * max(0.0, 1.0 - h_sum)
            surv_curve.append(round(surv, 6))
            max_cons_err = max(max_cons_err, abs(sum(running.values()) + surv - 1.0))

        return {
            "steps": list(range(1, self.max_steps + 1)),
            "cumulative_incidence": cif,
            "survival_curve": surv_curve,
            "prob_still_active_after_horizon": round(surv, 6),
            "max_probability_conservation_error": round(max_cons_err, 9),
        }

    def compute_ipcw_weights_and_targets(self, df: pd.DataFrame, target_cause: str) -> Tuple[np.ndarray, np.ndarray]:
        """Exact Uno / Blanche IPCW weights & binary indicators at horizon T=self.max_steps."""
        weights, y_ind = [], []
        g_horizon = self._censoring_surv_g.get(self.max_steps, 1.0)
        for _, row in df.iterrows():
            raw_dur = max(1, int(row["duration_steps"]))
            cause = str(row["event_cause"])
            if raw_dur > self.max_steps:
                # Defect #13 & #14 Fix: Subject survived past horizon T=max_steps cleanly -> y=0, weight=1/G(T)!
                weights.append(1.0 / g_horizon)
                y_ind.append(0.0)
            elif cause == self.CENSORED_LABEL and raw_dur < self.max_steps:
                weights.append(0.0)
                y_ind.append(0.0)
            elif cause == self.CENSORED_LABEL and raw_dur == self.max_steps:
                # Censored at horizon boundary
                weights.append(0.0)
                y_ind.append(0.0)
            elif cause == target_cause:
                weights.append(1.0 / self._censoring_surv_g.get(raw_dur - 1, 1.0))
                y_ind.append(1.0)
            else:
                weights.append(1.0 / self._censoring_surv_g.get(raw_dur - 1, 1.0))
                y_ind.append(0.0)
        return np.array(weights, dtype=float), np.array(y_ind, dtype=float)

    def evaluate_all_causes_ipcw(self, test_df: pd.DataFrame) -> Dict[str, Any]:
        preds_by_cause: Dict[str, List[float]] = {c: [] for c in self.CAUSES}
        for _, row in test_df.iterrows():
            res = self.predict_cif(row.to_dict())
            for c in self.CAUSES:
                preds_by_cause[c].append(res["cumulative_incidence"][c][-1])

        per_cause = {}
        for c in self.CAUSES:
            p_mod = np.array(preds_by_cause[c], dtype=float)
            p_base = np.full(len(test_df), self._marginal_cif[c][-1], dtype=float)
            w, y = self.compute_ipcw_weights_and_targets(test_df, c)
            mask = w > 0
            if np.sum(mask) == 0:
                per_cause[c] = {"ipcw_effective_n": 0, "ipcw_brier": None}
                continue
            b_mod = float(np.sum(w[mask] * (p_mod[mask] - y[mask]) ** 2) / np.sum(w[mask]))
            b_base = float(np.sum(w[mask] * (p_base[mask] - y[mask]) ** 2) / np.sum(w[mask]))
            per_cause[c] = {
                "ipcw_effective_n": int(np.sum(mask)),
                "ipcw_weight_sum": round(float(np.sum(w[mask])), 3),
                "ipcw_brier": round(b_mod, 4),
                "baseline_aalen_johansen_brier": round(b_base, 4),
                "brier_skill_vs_aj": round(1.0 - b_mod / max(1e-6, b_base), 4),
                "ipcw_ece": _compute_ece(y[mask], p_mod[mask], weights=w[mask]),
                "beats_baseline": bool(b_mod < b_base),
            }
        return {"horizon_steps": self.max_steps, "test_total_n": len(test_df), "per_cause": per_cause}

    @staticmethod
    def compute_censoring_brier_sensitivity_bounds(
        y_prob: np.ndarray,
        y_true: np.ndarray,
        is_censored: np.ndarray,
    ) -> Dict[str, Any]:
        """
        Quantifies conditional-vs-unconditional selection sensitivity bounds when censored
        encounters are present. Computes worst-case and best-case unconditional Brier scores
        across all censored observations rather than claiming conditional calibration proves unconditional calibration.
        """
        probs = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
        ys = np.asarray(y_true, dtype=float)
        cens = np.asarray(is_censored, dtype=bool)
        n_total = len(probs)
        n_cens = int(np.sum(cens))
        n_ret = n_total - n_cens
        if n_total == 0:
            return {"total_n": 0, "censored_n": 0, "censoring_rate": 0.0}
        ret_brier = float(np.mean((probs[~cens] - ys[~cens]) ** 2)) if n_ret > 0 else None
        err_ret = (probs[~cens] - ys[~cens]) ** 2 if n_ret > 0 else np.empty((0,), dtype=float)
        # Adversarial vs best possible outcomes for unobserved censored horizons in {0, 1}
        cens_p = probs[cens]
        err_cens_min = np.minimum((cens_p - 0.0) ** 2, (cens_p - 1.0) ** 2)
        err_cens_max = np.maximum((cens_p - 0.0) ** 2, (cens_p - 1.0) ** 2)
        best_brier = float((np.sum(err_ret) + np.sum(err_cens_min)) / n_total)
        worst_brier = float((np.sum(err_ret) + np.sum(err_cens_max)) / n_total)
        return {
            "total_n": int(n_total),
            "retained_n": int(n_ret),
            "censored_n": int(n_cens),
            "censoring_rate": round(float(n_cens / n_total), 4),
            "conditional_retained_brier": round(ret_brier, 4) if ret_brier is not None else None,
            "unconditional_brier_best_case": round(best_brier, 4),
            "unconditional_brier_worst_case": round(worst_brier, 4),
            "sensitivity_bound_width": round(worst_brier - best_brier, 4),
        }


class HierarchicalDriverCircuitModel:
    """Exact DerSimonian-Laird unbalanced random-effects Empirical Bayes partial-pooling estimator."""

    def fit_partial_pooling(self, group_observations: Dict[str, List[float]], known_within_var: Optional[float] = None) -> Dict[str, Any]:
        valid = {k: np.array(v, dtype=float) for k, v in group_observations.items() if len(v) > 0}
        k = len(valid)
        if k == 0:
            return {"grand_mean_re": None, "tau_sq_dl": None, "groups": {}}

        if known_within_var is not None:
            sigma_w_sq = float(known_within_var)
        else:
            ss_within = sum(float(np.sum((arr - np.mean(arr)) ** 2)) for arr in valid.values() if len(arr) > 1)
            df_within = sum(len(arr) - 1 for arr in valid.values() if len(arr) > 1)
            sigma_w_sq = (ss_within / df_within) if df_within > 0 else float(np.var(np.concatenate(list(valid.values()))))
            sigma_w_sq = max(1e-9, sigma_w_sq)

        names = list(valid.keys())
        ns = np.array([len(valid[g]) for g in names], dtype=float)
        ybars = np.array([float(np.mean(valid[g])) for g in names], dtype=float)
        vs = sigma_w_sq / ns
        ws = 1.0 / vs
        mu_fe = float(np.sum(ws * ybars) / np.sum(ws))

        if k >= 2:
            Q = float(np.sum(ws * (ybars - mu_fe) ** 2))
            C = float(np.sum(ws) - np.sum(ws ** 2) / np.sum(ws))
            tau_sq_dl = max(0.0, (Q - (k - 1)) / max(1e-12, C))
        else:
            Q, tau_sq_dl = 0.0, 0.0

        w_re = 1.0 / (vs + tau_sq_dl)
        mu_re = float(np.sum(w_re * ybars) / np.sum(w_re))

        groups_out = {}
        for i, g in enumerate(names):
            vi = float(vs[i])
            if tau_sq_dl <= 1e-12:
                B_i = 1.0
                post_mean = mu_re
                post_var = 0.0
            else:
                B_i = vi / (vi + tau_sq_dl)
                post_mean = (1.0 - B_i) * float(ybars[i]) + B_i * mu_re
                post_var = (vi * tau_sq_dl) / (vi + tau_sq_dl)
            psd = math.sqrt(max(0.0, post_var))
            groups_out[g] = {
                "n": int(ns[i]),
                "raw_mean": round(float(ybars[i]), 6),
                "sampling_var": round(vi, 6),
                "shrinkage_weight_B": round(B_i, 6),
                "pooled_estimate": round(post_mean, 6),
                "posterior_sd": round(psd, 6),
                "posterior_ci95": [round(post_mean - 1.96 * psd, 6), round(post_mean + 1.96 * psd, 6)],
            }
        return {
            "estimator": "DERSIMONIAN_LAIRD_EMPIRICAL_BAYES",
            "k_groups": k,
            "cochran_Q": round(Q, 6),
            "within_var_sq": round(sigma_w_sq, 6),
            "tau_sq_dl": round(tau_sq_dl, 6),
            "grand_mean_fe": round(mu_fe, 6),
            "grand_mean_re": round(mu_re, 6),
            "groups": groups_out,
        }


@dataclass
class HierarchicalDriverCircuitPrior:
    """Backward-compatible wrapper + exact DerSimonian-Laird pooling helper."""

    prior_mean: float = 0.0
    prior_strength: float = 12.0

    def shrink(self, group_mean: float, n_obs: int, baseline_mean: Optional[float] = None) -> Dict[str, float]:
        mu0 = self.prior_mean if baseline_mean is None else baseline_mean
        w = float(n_obs) / (float(n_obs) + self.prior_strength)
        post_mean = w * float(group_mean) + (1.0 - w) * float(mu0)
        post_se = 1.0 / np.sqrt(max(1.0, float(n_obs) + self.prior_strength))
        return {
            "posterior_mean": round(float(post_mean), 4),
            "shrinkage_weight": round(w, 4),
            "uncertainty_radius": round(1.96 * float(post_se), 4),
        }

    @staticmethod
    def fit_exact_eb(group_observations: Dict[str, List[float]], known_within_var: Optional[float] = None) -> Dict[str, Any]:
        return HierarchicalDriverCircuitModel().fit_partial_pooling(group_observations, known_within_var=known_within_var)


class DynamicBayesianOvertakeUpdater:
    """Calibrated Sequential Bayesian Filter with AR(1) ESS discount + conflict tempering."""

    def __init__(self, prior_prob: float = 0.30, autocorr_rho: float = 0.55) -> None:
        self.prior_prob = max(0.02, min(0.98, prior_prob))
        self.autocorr_rho = max(0.0, min(0.95, autocorr_rho))
        self.ess_factor = (1.0 - self.autocorr_rho) / (1.0 + self.autocorr_rho)
        self._grid = np.linspace(-5.0, 5.0, 201)
        prior_lo = math.log(self.prior_prob / (1.0 - self.prior_prob))
        prior_log_density = -0.5 * ((self._grid - prior_lo) / 1.15) ** 2
        self._log_post = prior_log_density - np.logaddexp.reduce(prior_log_density)
        self._mu1: Optional[np.ndarray] = None
        self._mu0: Optional[np.ndarray] = None
        self._var1: Optional[np.ndarray] = None
        self._var0: Optional[np.ndarray] = None
        self.llr_history: List[float] = []
        self.history: List[Dict[str, Any]] = []

    def fit_likelihoods(self, X: np.ndarray, y: np.ndarray) -> Dict[str, Any]:
        X1, X0 = X[y == 1], X[y == 0]
        if len(X1) < 3 or len(X0) < 3:
            raise ValueError("Need >= 3 observations per class to calibrate Bayesian likelihoods.")
        self._mu1, self._mu0 = np.mean(X1, axis=0), np.mean(X0, axis=0)
        self._var1, self._var0 = np.var(X1, axis=0, ddof=1) + 1e-3, np.var(X0, axis=0, ddof=1) + 1e-3
        return {"n_pos": int(len(X1)), "n_neg": int(len(X0)), "n_features": int(X.shape[1])}

    def update_from_vector(self, x: np.ndarray) -> Dict[str, Any]:
        if self._mu1 is None:
            raise RuntimeError("Call fit_likelihoods first.")
        lp1 = -0.5 * np.sum(np.log(2.0 * math.pi * self._var1) + ((x - self._mu1) ** 2) / self._var1)
        lp0 = -0.5 * np.sum(np.log(2.0 * math.pi * self._var0) + ((x - self._mu0) ** 2) / self._var0)
        raw_llr = float(np.clip(lp1 - lp0, -6.0, 6.0))
        eff_llr = raw_llr * self.ess_factor
        self.llr_history.append(eff_llr)

        p_grid = 1.0 / (1.0 + np.exp(-self._grid))
        log_like = np.log(p_grid * math.exp(eff_llr) + (1.0 - p_grid))
        self._log_post = self._log_post + log_like
        self._log_post = self._log_post - np.logaddexp.reduce(self._log_post)

        conflict = False
        if len(self.llr_history) >= 2 and (self.llr_history[-1] * self.llr_history[-2] < -0.25):
            conflict = True
            self._log_post = 0.78 * self._log_post
            self._log_post = self._log_post - np.logaddexp.reduce(self._log_post)

        weights = np.exp(self._log_post)
        post_mean = float(np.sum(weights * p_grid))
        post_var = float(np.sum(weights * (p_grid - post_mean) ** 2))
        cdf = np.cumsum(weights)
        q05 = float(p_grid[np.searchsorted(cdf, 0.05)])
        q95 = float(p_grid[min(len(p_grid) - 1, np.searchsorted(cdf, 0.95))])
        snap = {
            "step": len(self.llr_history),
            "raw_llr": round(raw_llr, 4),
            "ess_discounted_llr": round(eff_llr, 4),
            "conflict_tempered": conflict,
            "posterior_prob": round(post_mean, 4),
            "posterior_sd": round(math.sqrt(max(0.0, post_var)), 4),
            "ci90": [round(q05, 4), round(q95, 4)],
        }
        self.history.append(snap)
        return snap


@dataclass
class DynamicBayesianUpdater:
    """Backward-compatible wrapper + access to AR(1) ESS-discounted filter."""

    prior_strength: float = 8.0
    autocorr_rho: float = 0.45

    def update_probability(self, prior_prob: float, observed_events: int, observed_trials: int) -> Dict[str, float]:
        p0 = float(np.clip(prior_prob, 0.01, 0.99))
        ess = (1.0 - self.autocorr_rho) / (1.0 + self.autocorr_rho)
        eff_trials = float(max(0, observed_trials)) * ess
        eff_events = float(max(0, min(observed_events, observed_trials))) * ess
        alpha0 = p0 * self.prior_strength
        beta0 = (1.0 - p0) * self.prior_strength
        alpha_post = alpha0 + eff_events
        beta_post = beta0 + max(0.0, eff_trials - eff_events)
        mean_p = alpha_post / (alpha_post + beta_post)
        var_p = (alpha_post * beta_post) / (((alpha_post + beta_post) ** 2) * (alpha_post + beta_post + 1.0))
        sd_p = float(np.sqrt(max(1e-8, var_p)))
        return {
            "posterior_prob": round(float(mean_p), 4),
            "ci_low": round(float(max(0.0, mean_p - 1.645 * sd_p)), 4),
            "ci_high": round(float(min(1.0, mean_p + 1.645 * sd_p)), 4),
        }


class RegulationTransferAdapter:
    """Regulation-era weighting with exact Kish Effective Sample Size N_eff = (sum w)^2 / sum(w^2)."""

    def compute_sample_weights(
        self, seasons: np.ndarray, target_season: int = 2026, era_decay: float = 0.55
    ) -> Tuple[np.ndarray, Dict[str, Any]]:
        s = np.asarray(seasons, dtype=int)
        weights = np.where((s >= 2026) == (target_season >= 2026), 1.0, era_decay).astype(float)
        ess = float((np.sum(weights) ** 2) / max(1e-12, float(np.sum(weights ** 2))))
        return weights, {
            "target_season": target_season,
            "era_decay": era_decay,
            "n_raw": int(len(s)),
            "kish_effective_sample_size": round(ess, 4),
        }


class RegulationDriftMonitor:
    @staticmethod
    def compute_psi(expected: np.ndarray, actual: np.ndarray, n_bins: int = 8) -> float:
        exp, act = expected[np.isfinite(expected)], actual[np.isfinite(actual)]
        if len(exp) < 20 or len(act) < 20:
            return 0.0
        bins = np.unique(np.percentile(exp, np.linspace(0.0, 100.0, n_bins + 1)))
        if len(bins) < 3:
            return 0.0
        bins[0], bins[-1] = -np.inf, np.inf
        e_cnt, _ = np.histogram(exp, bins=bins)
        a_cnt, _ = np.histogram(act, bins=bins)
        e_pct = np.clip(e_cnt / max(1, len(exp)), 1e-4, 1.0)
        a_pct = np.clip(a_cnt / max(1, len(act)), 1e-4, 1.0)
        return round(float(np.sum((a_pct - e_pct) * np.log(a_pct / e_pct))), 4)

    @classmethod
    def audit_feature_drift(cls, era_a: Dict[str, np.ndarray], era_b: Dict[str, np.ndarray]) -> Dict[str, Any]:
        per_feat = {k: cls.compute_psi(era_a[k], era_b[k]) for k in era_a if k in era_b}
        max_psi = max(per_feat.values(), default=0.0)
        status = "STABLE" if max_psi < 0.1 else ("MODERATE_SHIFT" if max_psi < 0.25 else "SIGNIFICANT_ERA_SHIFT")
        return {"status": status, "max_psi": max_psi, "feature_psi": per_feat}


def evaluate_shadow_promotion_gate(
    champion_probs: np.ndarray,
    challenger_probs: np.ndarray,
    y_true: np.ndarray,
    challenger_latencies_ms: np.ndarray,
    cluster_ids: Optional[np.ndarray] = None,
    challenger_coverage: float = 1.0,
    min_scored_n: int = 50,
    min_clusters: int = 5,
    min_brier_gain: float = 0.010,
    max_ece: float = 0.10,
    min_coverage: float = 0.85,
    max_p99_latency_ms: float = 25.0,
    alpha: float = 0.05,
    n_boot: int = 500,
    seed: int = 42,
) -> Dict[str, Any]:
    """
    Cluster/Race-Block Paired Statistical Gate (fixes Defect #17).
    When `cluster_ids` are supplied, resamples ENTIRE clusters (races/encounters) rather than
    treating correlated intra-race rows as independent samples, AND computes cluster-aggregated Wilcoxon!
    """
    n = len(y_true)
    if n < min_scored_n:
        return {"eligible_for_review": False, "auto_promoted": False, "reason": f"Insufficient paired outcomes: n={n} < {min_scored_n}.", "n": n}

    b_champ = (np.asarray(champion_probs, dtype=float) - np.asarray(y_true, dtype=float)) ** 2
    b_chal = (np.asarray(challenger_probs, dtype=float) - np.asarray(y_true, dtype=float)) ** 2
    diffs = b_chal - b_champ
    mean_gain = float(-np.mean(diffs))

    rng = np.random.default_rng(seed)
    if cluster_ids is not None:
        c_arr = np.asarray(cluster_ids)
        unique_c = np.unique(c_arr)
        if len(unique_c) < min_clusters:
            return {
                "eligible_for_review": False,
                "auto_promoted": False,
                "reason": f"Insufficient independent race/encounter clusters: {len(unique_c)} < {min_clusters}.",
                "n": int(n),
                "clusters": int(len(unique_c)),
            }
        c_idx = {c: np.where(c_arr == c)[0] for c in unique_c}
        boot_means = []
        for _ in range(n_boot):
            idx = np.concatenate([c_idx[c] for c in rng.choice(unique_c, size=len(unique_c), replace=True)])
            boot_means.append(float(np.mean(diffs[idx])))
        boot_means_arr = np.asarray(boot_means, dtype=float)
        cluster_diffs = np.array([float(np.mean(diffs[c_idx[c]])) for c in unique_c], dtype=float)
        resampling_method = "RACE_OR_ENCOUNTER_CLUSTER_BLOCK_BOOTSTRAP"
    else:
        return {
            "eligible_for_review": False,
            "auto_promoted": False,
            "reason": "Cluster/race IDs missing; refusing invalid i.i.d. row-level resampling.",
            "n": int(n),
        }

    ci95_low, ci95_high = float(np.percentile(boot_means_arr, 2.5)), float(np.percentile(boot_means_arr, 97.5))
    if np.allclose(cluster_diffs, 0.0):
        p_val = 1.0
    else:
        _, p_val = stats.wilcoxon(cluster_diffs, alternative="less")
        p_val = float(p_val)

    ece_chal = _compute_ece(np.asarray(y_true, dtype=float), np.asarray(challenger_probs, dtype=float))
    p99_lat = float(np.percentile(challenger_latencies_ms, 99)) if len(challenger_latencies_ms) else 0.0

    checks = {
        "sufficient_power_n": bool(n >= min_scored_n),
        "sufficient_clusters": bool(len(unique_c) >= min_clusters),
        "point_brier_gain_ok": bool(mean_gain >= min_brier_gain),
        "cluster_bootstrap_ci95_strictly_negative": bool(ci95_high < 0.0),
        "cluster_wilcoxon_p_significant": bool(p_val < alpha),
        "calibration_ece_ok": bool(ece_chal <= max_ece),
        "coverage_ok": bool(challenger_coverage >= min_coverage),
        "p99_latency_ok": bool(p99_lat <= max_p99_latency_ms),
    }
    return {
        "eligible_for_review": all(checks.values()),
        "auto_promoted": False,
        "resampling_method": resampling_method,
        "n": int(n),
        "clusters": int(len(unique_c)),
        "champion_brier": round(float(np.mean(b_champ)), 4),
        "challenger_brier": round(float(np.mean(b_chal)), 4),
        "mean_brier_gain": round(mean_gain, 4),
        "diff_cluster_bootstrap_ci95": [round(ci95_low, 4), round(ci95_high, 4)],
        "cluster_wilcoxon_p_value": round(p_val, 5),
        "challenger_ece": ece_chal,
        "challenger_coverage": round(challenger_coverage, 4),
        "challenger_p99_latency_ms": round(p99_lat, 3),
        "checks": checks,
    }


class HashChainedLedger:
    GENESIS_HASH = "0" * 64

    @staticmethod
    def compute_record_hash(prev_hash: str, record: Dict[str, Any]) -> str:
        canonical = json.dumps(
            {
                "prev_hash": prev_hash,
                "forecast_id": record.get("forecast_id"),
                "model_id": record.get("model_id"),
                "season": record.get("season"),
                "round_number": record.get("round_number"),
                "prediction_ts": record.get("prediction_ts"),
                "lap_number": record.get("lap_number"),
                "horizon": record.get("horizon"),
                "subject_key": record.get("subject_key"),
                "predicted_prob": record.get("predicted_prob"),
                "predicted_value": record.get("predicted_value"),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @classmethod
    def verify_chain(cls, records: List[Dict[str, Any]]) -> Dict[str, Any]:
        expected_prev = cls.GENESIS_HASH
        verified = 0
        for r in records:
            stored_prev = r.get("prev_hash") or cls.GENESIS_HASH
            stored_hash = r.get("record_hash")
            if not stored_hash:
                return {"valid": False, "verified_count": verified, "broken_at": r.get("forecast_id"), "reason": "missing_hash"}
            if stored_prev != expected_prev:
                return {"valid": False, "verified_count": verified, "broken_at": r.get("forecast_id"), "reason": "prev_hash_mismatch"}
            if cls.compute_record_hash(stored_prev, r) != stored_hash:
                return {"valid": False, "verified_count": verified, "broken_at": r.get("forecast_id"), "reason": "digest_mismatch"}
            expected_prev = stored_hash
            verified += 1
        return {"valid": True, "verified_count": verified, "head_hash": expected_prev}


class V2AlgorithmRegistry:
    def __init__(self) -> None:
        self._components: Dict[str, Any] = {
            "map_matcher": HMMCircuitMapMatcher,
            "causal_online_map_matcher": CausalOnlineHMMMapMatcher,
            "heading_greedy_baseline": HeadingAwareGreedyMatcher,
            "hierarchical_prior": HierarchicalDriverCircuitPrior,
            "hierarchical_eb_dl": HierarchicalDriverCircuitModel,
            "competing_risk_survival": CompetingRiskEncounterModel,
            "bayesian_updater": DynamicBayesianUpdater,
            "dynamic_bayesian_filter": DynamicBayesianOvertakeUpdater,
            "regulation_transfer": RegulationTransferAdapter,
            "drift_monitor": RegulationDriftMonitor,
            "hash_chain": HashChainedLedger,
            "shadow_promotion_gate": evaluate_shadow_promotion_gate,
        }

    def register(self, slot: str, implementation: Any) -> None:
        self._components[slot] = implementation

    def get(self, slot: str) -> Any:
        return self._components.get(slot)

    def slots(self) -> List[str]:
        return sorted(self._components.keys())


v2_registry = V2AlgorithmRegistry()
