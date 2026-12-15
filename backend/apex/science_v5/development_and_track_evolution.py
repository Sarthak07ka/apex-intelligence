"""Research Programme E — Constructor Development, Structural Change-Points & Latent Track Evolution.

Mathematical Formulation:
1. Exact Bayesian Online Change-Point Detection (BOCPD, Adams & MacKay 2007):
   Maintains the exact posterior distribution over run length r_t (rounds since last structural
   upgrade/regression) using a conjugate Normal-Inverse-Gamma (NIG) prior (mu_0, kappa_0, alpha_0, beta_0)
   and Student-t predictive density:
       pi_t^{(r)} = StudentT_{2 alpha_r}(x_t | mu_r, beta_r * (kappa_r + 1) / (alpha_r * kappa_r))
   With constant hazard H = 1 / lambda_run:
       P(r_t = r_{t-1} + 1, x_{1:t}) = P(r_{t-1}, x_{1:t-1}) * pi_t^{(r)} * (1 - H)
       P(r_t = 0, x_{1:t})           = sum_r P(r_{t-1}, x_{1:t-1}) * pi_t^{(r)} * H
   Detects mid-season constructor upgrade steps causally round-by-round without peeking at future races!
2. Dynamic State-Space Kalman Constructor + Circuit-Suitability Model:
   Observation at round r on circuit archetype a(r) in {HIGH_SPEED, HIGH_DOWNFORCE, STREET}:
       y_r = mu_r + gamma_{a(r)} + eps_r,    mu_r = mu_{r-1} + eta_r
   Tracks latent constructor pace development mu_r while removing circuit-specific oscillation gamma_{a(r)}.
3. Latent Track Evolution Panel Decomposition:
   Given multi-car lap times y_{i,t} across lap/time bin t of a session:
       y_{i,t} = alpha_i + tau_t + beta_deg * tyre_age_{i,t} + eps_{i,t}
   Identifiability Warning (Explicitly Enforced):
   - In a race where all cars burn fuel at roughly constant rate k_fuel s/lap while the track rubbers in
     at linear rate k_track s/lap, ONLY the sum (k_track - k_fuel) is identifiable from lap times!
   - Nonlinear deviations in tau_t (e.g., sudden rain onset, cloud-cover track cooling, post-SC rubbering)
     and cross-stint overlapping cars (fresh vs old tyres at the same timestamp t) identify relative
     track-evolution fluctuations tau_t, explicitly tagged LATENT_PROXY_NOT_DIRECTLY_MEASURED.
"""
from __future__ import annotations
import math
from typing import Any
import numpy as np
import pandas as pd
from scipy import stats
from apex.science_v5.contracts import EpistemicClaimType, IdentifiabilityStatus


class BayesianOnlineChangePointDetector:
    """Exact conjugate Normal-Inverse-Gamma BOCPD (Adams & MacKay 2007)."""

    def __init__(self, hazard_rate: float = 1.0 / 12.0, mu0: float = 0.0, kappa0: float = 0.5, alpha0: float = 2.0, beta0: float = 0.02):
        self.H = hazard_rate
        self.mu0, self.kappa0, self.alpha0, self.beta0 = mu0, kappa0, alpha0, beta0

    def run(self, rounds: list[int], observations: np.ndarray, cp_prob_threshold: float = 0.35) -> dict[str, Any]:
        x = np.asarray(observations, dtype=float)
        T = len(x)
        if T < 3:
            return {"status": "ABSTAIN_INSUFFICIENT_ROUNDS", "detected_changepoints": []}

        # Run-length posterior vector R[r] = P(r_t = r | x_{1:t})
        R = np.array([1.0], dtype=float)
        mu = np.array([self.mu0], dtype=float)
        kappa = np.array([self.kappa0], dtype=float)
        alpha = np.array([self.alpha0], dtype=float)
        beta = np.array([self.beta0], dtype=float)

        cp_probs, expected_rl, map_rl, post_means = [], [], [], []
        detected = []
        prev_map = 0

        for t in range(T):
            xt = float(x[t])
            # Predictive Student-t density for each active run length
            df = 2.0 * alpha
            scale = np.sqrt(np.maximum(1e-9, beta * (kappa + 1.0) / (alpha * kappa)))
            pred_p = stats.t.pdf(xt, df=df, loc=mu, scale=scale)
            pred_p = np.maximum(pred_p, 1e-12)

            growth = R * pred_p * (1.0 - self.H)
            cp_mass = float(np.sum(R * pred_p * self.H))
            R_new = np.concatenate([[cp_mass], growth])
            R_new /= max(1e-15, float(np.sum(R_new)))

            # Update sufficient NIG parameters for all run lengths (prepended with prior for r=0)
            kappa_new = np.concatenate([[self.kappa0], kappa + 1.0])
            mu_new = np.concatenate([[self.mu0], (kappa * mu + xt) / (kappa + 1.0)])
            alpha_new = np.concatenate([[self.alpha0], alpha + 0.5])
            beta_new = np.concatenate([[self.beta0], beta + 0.5 * kappa * ((xt - mu) ** 2) / (kappa + 1.0)])

            R, mu, kappa, alpha, beta = R_new, mu_new, kappa_new, alpha_new, beta_new

            # Short-run-length mass P(r_t <= 2 | x_{1:t}) captures both immediate & 1-2 round confirmed regime shifts
            p_recent_cp = float(np.sum(R[: min(3, len(R))])) if t >= 3 else 0.0
            cur_map = int(np.argmax(R))
            cp_probs.append(round(p_recent_cp, 4))
            expected_rl.append(round(float(np.sum(np.arange(len(R)) * R)), 3))
            map_rl.append(cur_map)
            post_means.append(round(float(np.sum(R * mu)), 4))

            # Flag causal change-point when MAP run length collapses from >=3 down to <=2 with high recent-CP mass
            if t >= 4 and prev_map >= 3 and cur_map <= 2 and p_recent_cp >= cp_prob_threshold:
                detected.append({
                    "detected_at_round": int(rounds[t]),
                    "estimated_shift_round": int(rounds[max(0, t - cur_map)]),
                    "recent_cp_posterior_prob": round(p_recent_cp, 4),
                    "posterior_mean_after_s": round(float(np.sum(R * mu)), 4),
                })
            prev_map = cur_map

        return {
            "status": "OK",
            "causal_online": True,
            "rounds": list(rounds),
            "posterior_means_s": post_means,
            "recent_cp_probs": cp_probs,
            "map_run_lengths": map_rl,
            "detected_changepoints": detected,
        }


class ConstructorDevelopmentKalmanModel:
    """State-space Kalman filter separating smooth seasonal development from circuit-archetype suitability."""

    ARCHETYPES = ("HIGH_SPEED", "HIGH_DOWNFORCE", "STREET")

    def __init__(self, obs_var: float = 0.015, dev_proc_var: float = 0.006, suit_prior_var: float = 0.04):
        self.R = obs_var
        self.q_dev = dev_proc_var
        self.suit_prior_var = suit_prior_var

    def filter_and_benchmark(self, rounds: list[int], pace_residuals_s: np.ndarray, archetypes: list[str]) -> dict[str, Any]:
        """Run causal 1-step Kalman filter tracking [dev_level, suit_HS, suit_HD, suit_ST] vs Rolling-3 MA & Static Mean."""
        y = np.asarray(pace_residuals_s, dtype=float)
        T = len(y)
        if T < 6:
            return {"status": "ABSTAIN_INSUFFICIENT_ROUNDS"}

        # State vector s_t = [dev_level_t, gamma_HS, gamma_HD, gamma_ST]
        # Random-walk process noise ONLY on dev_level (index 0); circuit suitabilities are static within season!
        x = np.array([float(y[0]), 0.0, 0.0, 0.0], dtype=float)
        P = np.diag([0.20, self.suit_prior_var, self.suit_prior_var, self.suit_prior_var])
        Q = np.diag([self.q_dev, 0.0, 0.0, 0.0])
        a_idx = {a: i + 1 for i, a in enumerate(self.ARCHETYPES)}

        preds_kal, preds_ma3, preds_static = [], [], []
        dev_traj = []
        for t in range(T):
            H = np.zeros((1, 4), dtype=float)
            H[0, 0] = 1.0
            if archetypes[t] in a_idx:
                H[0, a_idx[archetypes[t]]] = 1.0
            if t > 0:
                P = P + Q
            y_hat = float((H @ x)[0])
            preds_kal.append(y_hat)
            preds_ma3.append(float(np.mean(y[max(0, t - 3) : t])) if t > 0 else float(y[0]))
            preds_static.append(float(np.mean(y[:t])) if t > 0 else float(y[0]))

            S = float((H @ P @ H.T)[0, 0] + self.R)
            K = (P @ H.T) / S
            x = x + K[:, 0] * (float(y[t]) - y_hat)
            P = (np.eye(4) - np.outer(K[:, 0], H[0])) @ P
            dev_traj.append(round(float(x[0]), 4))

        # Evaluate causal 1-step ahead MAE from round 5 onward (after initial suitability burn-in)
        sl = slice(4, T)
        mae_kal = float(np.mean(np.abs(y[sl] - np.array(preds_kal)[sl])))
        mae_ma3 = float(np.mean(np.abs(y[sl] - np.array(preds_ma3)[sl])))
        mae_stat = float(np.mean(np.abs(y[sl] - np.array(preds_static)[sl])))

        return {
            "status": "OK",
            "development_trajectory_s": dev_traj,
            "estimated_circuit_suitability_s": {a: round(float(x[a_idx[a]]), 4) for a in self.ARCHETYPES},
            "kalman_1step_mae_s": round(mae_kal, 4),
            "rolling3_ma_baseline_mae_s": round(mae_ma3, 4),
            "static_mean_baseline_mae_s": round(mae_stat, 4),
            "beats_rolling3_baseline": bool(mae_kal < mae_ma3),
            "beats_static_baseline": bool(mae_kal < mae_stat),
            "epistemic_claim_type": EpistemicClaimType.LATENT_PROXY_ESTIMATE.value,
        }


class LatentTrackEvolutionPanelModel:
    """Two-way fixed-effects panel extractor for latent session-wide track evolution tau_t."""

    def estimate_track_evolution(self, panel_df: pd.DataFrame, ridge_tau: float = 0.5) -> dict[str, Any]:
        """panel_df columns: [car_id, time_bin, tyre_age, lap_time_s].

        Separates car fixed effects alpha_i, tyre degradation slope beta_deg, and common-mode
        track evolution curve tau_t (sum-to-zero constrained). Explicitly documents collinearity
        with undisclosed constant fuel burn!
        """
        cars = sorted(panel_df["car_id"].astype(str).unique())
        bins = sorted(panel_df["time_bin"].astype(int).unique())
        if len(cars) < 4 or len(bins) < 5:
            return {"status": "ABSTAIN_INSUFFICIENT_PANEL_COVERAGE"}

        c_map = {c: i for i, c in enumerate(cars)}
        b_map = {b: i for i, b in enumerate(bins)}
        n, nc, nb = len(panel_df), len(cars), len(bins)

        M_car = np.zeros((n, nc))
        M_bin = np.zeros((n, nb))
        age = panel_df["tyre_age"].values.astype(float).reshape(-1, 1)
        for i, (_, r) in enumerate(panel_df.iterrows()):
            M_car[i, c_map[str(r["car_id"])]] = 1.0
            M_bin[i, b_map[int(r["time_bin"])]] = 1.0

        # Smoothness penalty (2nd difference) on tau_t + zero-mean constraint to separate from car intercepts
        X = np.hstack([M_car, M_bin, age])
        y = panel_df["lap_time_s"].values.astype(float)
        P_mat = np.zeros((nc + nb + 1, nc + nb + 1))
        # Tiny ridge on car FEs & tyre slope, second-order smoothness + sum-zero anchor on tau_t
        for i in range(nc): P_mat[i, i] = 1e-4
        P_mat[-1, -1] = 1e-4
        D2 = np.diff(np.eye(nb), n=2, axis=0)
        P_tau = ridge_tau * (D2.T @ D2) + 1.0 * np.ones((nb, nb)) / nb  # pins mean(tau)=0 cleanly!
        P_mat[nc : nc + nb, nc : nc + nb] = P_tau

        w = np.linalg.solve(X.T @ X + P_mat, X.T @ y)
        tau_hat = w[nc : nc + nb]
        tau_hat = tau_hat - float(np.mean(tau_hat))
        beta_deg = float(w[-1])
        rmse = float(np.sqrt(np.mean((y - X @ w) ** 2)))

        # Baseline: no track evolution (car FE + tyre age only)
        X0 = np.hstack([M_car, age])
        w0 = np.linalg.lstsq(X0, y, rcond=None)[0]
        rmse0 = float(np.sqrt(np.mean((y - X0 @ w0) ** 2)))

        return {
            "status": "OK",
            "time_bins": [int(b) for b in bins],
            "latent_track_evolution_s": [round(float(v), 4) for v in tau_hat],
            "estimated_tyre_deg_s_per_lap": round(beta_deg, 5),
            "panel_rmse_s": round(rmse, 4),
            "no_evolution_baseline_rmse_s": round(rmse0, 4),
            "beats_no_evolution_baseline": bool(rmse < rmse0),
            "identifiability": IdentifiabilityStatus.PROXY_ONLY_CONFOUNDED.value,
            "collinearity_disclosure": "Linear component of tau_t is mathematically collinear with undisclosed uniform fuel-burn rate; tau_t captures combined net (track_evolution - fuel_burn) plus nonlinear weather/grip shifts.",
        }
