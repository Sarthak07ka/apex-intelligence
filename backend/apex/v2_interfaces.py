from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Protocol, Sequence, Tuple

import numpy as np


# ==============================================================================
# MODULAR ALGORITHM INTERFACES & CONCRETE IMPLEMENTATIONS (PRIORITY 1 SUITE)
# Supports:
#   - Heading-aware HMM Viterbi circuit map matching
#   - Competing-risk discrete survival analysis
#   - Hierarchical empirical Bayes pooling
#   - Dynamic Bayesian updating
#   - Regulation-era drift monitoring (PSI)
#   - Shadow-mode champion/challenger evaluation
#   - Hash-chained tamper-evident prospective prediction ledger
# ==============================================================================


class CircuitMapMatcherProtocol(Protocol):
    name: str

    def match_point(
        self,
        x: Optional[float] = None,
        y: Optional[float] = None,
        lap_distance_m: Optional[float] = None,
    ) -> Dict[str, Any]: ...

    def match_trajectory(
        self, xs: Sequence[float], ys: Sequence[float], headings: Optional[Sequence[float]] = None
    ) -> List[Dict[str, Any]]: ...


class HMMCircuitMapMatcher:
    """
    Heading-aware Discrete-State Hidden Markov Model (Viterbi) circuit map matcher.
    Hidden states are uniform perimeter bins s_k around the closed circuit geometry with:
      - Track tangent heading theta_k = atan2(dy_k, dx_k)
      - Combined Gaussian XY + von-Mises angular heading emission log-likelihood:
          -||p_t - g(s_k)||^2 / (2*sigma_xy^2) + kappa * cos(theta_obs_t - theta_k)
      - Forward-progression transition prior rejecting crossovers/pit-lane jumps.
    """

    name = "heading-aware-hmm-viterbi"

    def __init__(
        self,
        circuit: Dict[str, Any],
        n_states: int = 180,
        sigma_xy: float = 280.0,
        kappa_heading: float = 2.5,
    ) -> None:
        self.circuit = circuit
        self.length_m = float(circuit.get("length_m") or 5000.0)
        self.corners = sorted(circuit.get("corners", []), key=lambda c: float(c["distance_m"]))
        geom = circuit.get("geometry", [])
        self.n_states = max(36, n_states)
        self.sigma_xy = sigma_xy
        self.kappa_heading = kappa_heading

        if geom and len(geom) >= 4:
            g_arr = np.array([[g["d"], g["x"], g["y"]] for g in geom], dtype=np.float64)
            order = np.argsort(g_arr[:, 0])
            gd = g_arr[order, 0]
            grid_d = np.linspace(0.0, self.length_m, self.n_states, endpoint=False)
            gx = np.interp(grid_d, gd, g_arr[order, 1], period=self.length_m)
            gy = np.interp(grid_d, gd, g_arr[order, 2], period=self.length_m)
            self.state_d = grid_d
            self.state_xy = np.column_stack([gx, gy])
            # Tangent heading vectors along track centerline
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

        k_idx = np.arange(self.n_states)
        delta_bins = (k_idx[None, :] - k_idx[:, None]) % self.n_states
        expected_step = 1.5
        forward_penalty = -0.5 * ((np.where(delta_bins <= 8, delta_bins, -10.0) - expected_step) / 1.8) ** 2
        backward_penalty = np.where((delta_bins > 8) & (delta_bins < self.n_states - 1), -28.0, 0.0)
        wrap_small = np.where(delta_bins >= self.n_states - 1, -6.0, 0.0)
        self.log_trans = forward_penalty + backward_penalty + wrap_small

    def _dist_to_corner(self, dist_m: float, emission_err: float) -> Dict[str, Any]:
        if not self._corner_n:
            return {
                "corner_number": None,
                "nearest_corner": None,
                "phase": "UNKNOWN",
                "distance_m": round(dist_m, 1),
                "uncertainty_m": round(emission_err / 10.0, 1),
                "matcher": self.name,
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
            "matcher": self.name,
        }

    def match_point(
        self,
        x: Optional[float] = None,
        y: Optional[float] = None,
        lap_distance_m: Optional[float] = None,
    ) -> Dict[str, Any]:
        if lap_distance_m is not None:
            return self._dist_to_corner(float(lap_distance_m) % max(self.length_m, 1.0), 100.0)
        if x is None or y is None or len(self.state_xy) == 0:
            return {"corner_number": None, "phase": "UNKNOWN", "distance_m": None, "uncertainty_m": None}
        dists = np.linalg.norm(self.state_xy - np.array([x, y]), axis=1)
        idx = int(np.argmin(dists))
        return self._dist_to_corner(float(self.state_d[idx]), float(dists[idx]))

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
            return [{"corner_number": None, "nearest_corner": None, "phase": "UNKNOWN", "distance_m": None, "uncertainty_m": None} for _ in range(n_obs)]

        # Derive instantaneous trajectory heading where valid consecutive points exist
        if headings is None and n_obs >= 2:
            vx = np.gradient(np.where(valid_mask, obs_x, np.nan))
            vy = np.gradient(np.where(valid_mask, obs_y, np.nan))
            speed_xy = np.hypot(vx, vy)
            obs_hdg = np.where(speed_xy > 1e-3, np.arctan2(vy, vx), np.nan)
        elif headings is not None:
            obs_hdg = np.asarray(headings, dtype=np.float64)
        else:
            obs_hdg = np.full(n_obs, np.nan)

        obs = np.column_stack([obs_x, obs_y])
        sq_dist = np.full((n_obs, self.n_states), 0.0, dtype=np.float64)
        log_emit = np.zeros((n_obs, self.n_states), dtype=np.float64)
        for t in range(n_obs):
            if not valid_mask[t]:
                # Unobserved telemetry gap: uniform emission across states (no phantom pull!)
                continue
            d2 = np.sum((self.state_xy - obs[t]) ** 2, axis=1)
            sq_dist[t] = d2
            le = -d2 / (2.0 * (self.sigma_xy ** 2))
            if np.isfinite(obs_hdg[t]) and len(self.state_heading) == self.n_states:
                le += self.kappa_heading * np.cos(obs_hdg[t] - self.state_heading)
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
                out.append({"corner_number": None, "nearest_corner": None, "phase": "MISSING_TELEMETRY", "distance_m": None, "uncertainty_m": None, "matcher": self.name})
                continue
            s_idx = int(path[t])
            err = float(np.sqrt(sq_dist[t, s_idx]))
            out.append(self._dist_to_corner(float(self.state_d[s_idx]), err))
        return out


@dataclass
class HierarchicalDriverCircuitPrior:
    """Empirical Bayes partial-pooling estimator for (driver, circuit_archetype) performance."""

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


@dataclass
class DynamicBayesianUpdater:
    """Sequential in-race Beta-Binomial updater combining prior pass/defence probability with live race evidence."""

    prior_strength: float = 8.0

    def update_probability(
        self, prior_prob: float, observed_events: int, observed_trials: int
    ) -> Dict[str, float]:
        p0 = float(np.clip(prior_prob, 0.01, 0.99))
        alpha0 = p0 * self.prior_strength
        beta0 = (1.0 - p0) * self.prior_strength
        alpha_post = alpha0 + max(0, observed_events)
        beta_post = beta0 + max(0, observed_trials - observed_events)
        mean_p = alpha_post / (alpha_post + beta_post)
        var_p = (alpha_post * beta_post) / (((alpha_post + beta_post) ** 2) * (alpha_post + beta_post + 1.0))
        sd_p = float(np.sqrt(max(1e-8, var_p)))
        return {
            "posterior_prob": round(float(mean_p), 4),
            "ci_low": round(float(max(0.0, mean_p - 1.645 * sd_p)), 4),
            "ci_high": round(float(min(1.0, mean_p + 1.645 * sd_p)), 4),
        }


class RegulationDriftMonitor:
    """
    Computes Population Stability Index (PSI) and feature distribution shifts across regulation eras
    (2022-2025 Ground Effect vs 2026+ Active Aero & 50/50 Hybrid).
    """

    @staticmethod
    def compute_psi(expected: np.ndarray, actual: np.ndarray, n_bins: int = 8) -> float:
        exp = expected[np.isfinite(expected)]
        act = actual[np.isfinite(actual)]
        if len(exp) < 20 or len(act) < 20:
            return 0.0
        quantiles = np.linspace(0.0, 100.0, n_bins + 1)
        bins = np.unique(np.percentile(exp, quantiles))
        if len(bins) < 3:
            return 0.0
        bins[0] = -np.inf
        bins[-1] = np.inf
        e_cnt, _ = np.histogram(exp, bins=bins)
        a_cnt, _ = np.histogram(act, bins=bins)
        e_pct = np.clip(e_cnt / max(1, len(exp)), 1e-4, 1.0)
        a_pct = np.clip(a_cnt / max(1, len(act)), 1e-4, 1.0)
        return round(float(np.sum((a_pct - e_pct) * np.log(a_pct / e_pct))), 4)

    @classmethod
    def audit_feature_drift(
        cls, era_a: Dict[str, np.ndarray], era_b: Dict[str, np.ndarray]
    ) -> Dict[str, Any]:
        per_feat: Dict[str, float] = {}
        for k, arr_a in era_a.items():
            if k in era_b:
                per_feat[k] = cls.compute_psi(arr_a, era_b[k])
        max_psi = max(per_feat.values(), default=0.0)
        status = "STABLE" if max_psi < 0.1 else ("MODERATE_SHIFT" if max_psi < 0.25 else "SIGNIFICANT_ERA_SHIFT")
        return {"status": status, "max_psi": max_psi, "feature_psi": per_feat}


class HashChainedLedger:
    """Cryptographic SHA-256 hash chain for tamper-evident prospective forecast verification."""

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
            calc = cls.compute_record_hash(stored_prev, r)
            if calc != stored_hash:
                return {"valid": False, "verified_count": verified, "broken_at": r.get("forecast_id"), "reason": "digest_mismatch"}
            expected_prev = stored_hash
            verified += 1
        return {"valid": True, "verified_count": verified, "head_hash": expected_prev}


class V2AlgorithmRegistry:
    def __init__(self) -> None:
        self._components: Dict[str, Any] = {
            "map_matcher": HMMCircuitMapMatcher,
            "hierarchical_prior": HierarchicalDriverCircuitPrior,
            "bayesian_updater": DynamicBayesianUpdater,
            "drift_monitor": RegulationDriftMonitor,
            "hash_chain": HashChainedLedger,
        }

    def register(self, slot: str, implementation: Any) -> None:
        self._components[slot] = implementation

    def get(self, slot: str) -> Any:
        return self._components.get(slot)

    def slots(self) -> List[str]:
        return sorted(self._components.keys())


v2_registry = V2AlgorithmRegistry()
