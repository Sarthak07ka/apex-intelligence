from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Sequence, Tuple

import numpy as np


# ==============================================================================
# MODULAR GEMINI V2 INTERFACES & CONCRETE BASELINE/PRODUCTION IMPLEMENTATIONS
# Designed so incoming Gemini V2 modules drop into Registry without rewrites.
# ==============================================================================


class CircuitMapMatcherProtocol(Protocol):
    """Interface for circuit map-matching (Nearest-Point or Viterbi HMM)."""

    name: str

    def match_point(
        self,
        x: Optional[float] = None,
        y: Optional[float] = None,
        lap_distance_m: Optional[float] = None,
    ) -> Dict[str, Any]: ...

    def match_trajectory(self, xs: Sequence[float], ys: Sequence[float]) -> List[Dict[str, Any]]: ...


class HMMCircuitMapMatcher:
    """
    Discrete-state Hidden Markov Model (Viterbi) circuit map matcher.
    Models hidden track-distance bins s_k around the circuit circumference with:
      - Gaussian XY emission log-likelihood: -||p_t - g(s_k)||^2 / (2 * sigma_xy^2)
      - Directional forward-motion transition prior on closed-loop lap progress.
    Eliminates hairpin/crossover jump ambiguity (e.g. Monaco/Baku/Silverstone Pit-Entry).
    """

    name = "hmm-viterbi-v2-interface"

    def __init__(
        self,
        circuit: Dict[str, Any],
        n_states: int = 180,
        sigma_xy: float = 280.0,
    ) -> None:
        self.circuit = circuit
        self.length_m = float(circuit.get("length_m") or 5000.0)
        self.corners = sorted(circuit.get("corners", []), key=lambda c: float(c["distance_m"]))
        geom = circuit.get("geometry", [])
        self.n_states = max(36, n_states)
        self.sigma_xy = sigma_xy

        if geom:
            g_arr = np.array([[g["d"], g["x"], g["y"]] for g in geom], dtype=np.float64)
            # Sample uniformly spaced states around closed track loop
            grid_d = np.linspace(0.0, self.length_m, self.n_states, endpoint=False)
            order = np.argsort(g_arr[:, 0])
            gd = g_arr[order, 0]
            gx = np.interp(grid_d, gd, g_arr[order, 1], period=self.length_m)
            gy = np.interp(grid_d, gd, g_arr[order, 2], period=self.length_m)
            self.state_d = grid_d
            self.state_xy = np.column_stack([gx, gy])
        else:
            self.state_d = np.linspace(0.0, self.length_m, self.n_states, endpoint=False)
            self.state_xy = np.empty((0, 2))

        if self.corners:
            self._corner_d = np.array([float(c["distance_m"]) for c in self.corners])
            self._corner_n = [int(c["number"]) for c in self.corners]
        else:
            self._corner_d = np.empty((0,))
            self._corner_n = []

        # Transition matrix log-probabilities: forward 0..4 bins favoured cleanly
        k_idx = np.arange(self.n_states)
        delta_bins = (k_idx[None, :] - k_idx[:, None]) % self.n_states
        # Forward 0, 1, 2, 3, 4 bins carry realistic F1 speed (~0 to ~100 m/s over ~1s)
        expected_step = 1.5
        forward_penalty = -0.5 * ((np.where(delta_bins <= 8, delta_bins, -10.0) - expected_step) / 1.8) ** 2
        backward_penalty = np.where((delta_bins > 8) & (delta_bins < self.n_states - 1), -25.0, 0.0)
        wrap_small = np.where(delta_bins >= self.n_states - 1, -6.0, 0.0)
        self.log_trans = forward_penalty + backward_penalty + wrap_small

    def _dist_to_corner(self, dist_m: float, emission_err: float) -> Dict[str, Any]:
        if not self._corner_n:
            return {"corner_number": None, "nearest_corner": None, "phase": "UNKNOWN", "distance_m": round(dist_m, 1), "uncertainty_m": round(emission_err / 10.0, 1)}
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

    def match_trajectory(self, xs: Sequence[float], ys: Sequence[float]) -> List[Dict[str, Any]]:
        n_obs = len(xs)
        if n_obs == 0 or len(self.state_xy) == 0:
            return []
        obs = np.column_stack([np.asarray(xs, dtype=np.float64), np.asarray(ys, dtype=np.float64)])
        diff = obs[:, None, :] - self.state_xy[None, :, :]
        sq_dist = np.sum(diff * diff, axis=2)
        log_emit = -sq_dist / (2.0 * (self.sigma_xy ** 2))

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
            s_idx = int(path[t])
            err = float(np.sqrt(sq_dist[t, s_idx]))
            out.append(self._dist_to_corner(float(self.state_d[s_idx]), err))
        return out


class SurvivalCompetingRiskProtocol(Protocol):
    """Interface for competing-risk survival modeling of encounter resolution (PASS vs PIT vs SC/DEFENDED)."""

    def predict_cif(self, features: np.ndarray, horizons: Sequence[int] = (1, 2, 3)) -> Dict[str, np.ndarray]: ...


@dataclass
class HierarchicalDriverCircuitPrior:
    """Empirical Bayes hierarchical partial-pooling estimator for (driver, circuit_archetype) performance."""

    prior_mean: float = 0.0
    prior_strength: float = 12.0

    def shrink(self, group_mean: float, n_obs: int, baseline_mean: Optional[float] = None) -> Dict[str, float]:
        mu0 = self.prior_mean if baseline_mean is None else baseline_mean
        w = float(n_obs) / (float(n_obs) + self.prior_strength)
        post_mean = w * float(group_mean) + (1.0 - w) * float(mu0)
        # Posterior SE drops with sqrt(n_obs + prior_strength)
        post_se = 1.0 / np.sqrt(max(1.0, float(n_obs) + self.prior_strength))
        return {
            "posterior_mean": round(float(post_mean), 4),
            "shrinkage_weight": round(w, 4),
            "uncertainty_radius": round(1.96 * float(post_se), 4),
        }


@dataclass
class DynamicBayesianUpdater:
    """Sequential in-race Beta-Binomial updater combining prior overtake/survival probability with live lap evidence."""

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


class HashChainedLedger:
    """Cryptographic SHA-256 hash chain for immutable prospective forecast verification."""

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
    """Central hook point allowing hot-plugging of external Gemini V2 algorithm implementations."""

    def __init__(self) -> None:
        self._components: Dict[str, Any] = {
            "map_matcher": HMMCircuitMapMatcher,
            "hierarchical_prior": HierarchicalDriverCircuitPrior,
            "bayesian_updater": DynamicBayesianUpdater,
            "hash_chain": HashChainedLedger,
        }

    def register(self, slot: str, implementation: Any) -> None:
        self._components[slot] = implementation

    def get(self, slot: str) -> Any:
        return self._components.get(slot)

    def slots(self) -> List[str]:
        return sorted(self._components.keys())


v2_registry = V2AlgorithmRegistry()
