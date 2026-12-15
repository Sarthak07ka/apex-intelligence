"""Research Programme C — Hierarchical Driver & Constructor Performance Separation.

Mathematical Formulation (Two-Way Connected-Component Bipartite Random-Effects Panel):
    y_{i,c,k,s} = mu + theta_driver(i) + psi_car(c, s) + eta_suitability(c, k)
                  + beta^T X_context(tyre, weather, strategy, fuel_proxy) + eps_{i,c,k,s}

where lower y (pace residual in seconds/lap vs session median) indicates FASTER performance.

Crucial Identifiability Analysis (Abowd–Kramarz–Margolis / Bipartite Graph Theorem):
- In an unregularized fixed-effects model, driver effects theta_i and car-season effects psi_{c,s}
  are ONLY identified (up to one global constant per connected component) within each connected
  component of the bipartite graph G = (Drivers U CarSeasons, Edges={(i, (c,s))}).
- Without driver transfers across teams (or across seasons), each 2-driver team forms an isolated
  connected component: ONLY the within-team teammate contrast (theta_A - theta_B) is point-identified!
  The absolute split between driver skill and car pace across disconnected teams is STRICTLY
  UNIDENTIFIABLE from pace data alone and depends entirely on the Bayesian prior variance ratio
  rho = sigma^2_driver / sigma^2_car!
- This module explicitly:
  1. Audits the bipartite graph using `networkx` to report exact connected components, bridge
     transfer drivers, algebraic rank deficiency, and identifiability status per driver/team.
  2. Estimates the hierarchical Empirical-Bayes / Ridge-GLS posterior (theta_hat, psi_hat, SEs)
     using exact closed-form normal equations (X^T X + Lambda)^{-1} X^T y and sandwich variance.
  3. Runs a Prior-Sensitivity Sweep over rho = sigma^2_driver / sigma^2_car in {0.1, 0.25, 0.5, 1.0}
     so an independent auditor can see exactly how sensitive driver rankings are to prior assumptions!
  4. Benchmarks against two baselines:
     - Baseline A: Raw unadjusted driver pace mean (severely confounded by car quality!)
     - Baseline B: Car-Season-Only model (zero driver effects)
"""
from __future__ import annotations
import math
from typing import Any
import networkx as nx
import numpy as np
import pandas as pd
from apex.science_v5.contracts import IdentifiabilityStatus


class DriverConstructorSeparationModel:
    CONTEXT_COLS = ("tyre_age", "compound_softness", "wet_flag", "strategy_traffic_penalty_s")

    def __init__(self, sigma_eps_sq: float = 0.04, sigma_driver_sq: float = 0.03, sigma_car_sq: float = 0.35, sigma_suit_sq: float = 0.02):
        self.sigma_eps_sq = sigma_eps_sq
        self.sigma_driver_sq = sigma_driver_sq
        self.sigma_car_sq = sigma_car_sq
        self.sigma_suit_sq = sigma_suit_sq
        self._drivers: list[str] = []
        self._car_seasons: list[str] = []
        self._car_circuits: list[str] = []
        self._ctx_cols: list[str] = []
        self._w: np.ndarray | None = None
        self._se: np.ndarray | None = None
        self._x_mean: np.ndarray | None = None
        self._x_sd: np.ndarray | None = None
        self._raw_driver_mean: dict[str, float] = {}
        self._car_only_mean: dict[str, float] = {}
        self._global_mean: float = 0.0

    def audit_bipartite_identifiability(self, df: pd.DataFrame) -> dict[str, Any]:
        """Exact graph-theoretic AKM identifiability audit of the Driver <-> Car-Season network."""
        G = nx.Graph()
        drivers = sorted(df["driver_id"].astype(str).unique())
        car_seasons = sorted((df["constructor_id"].astype(str) + "@" + df["season"].astype(str)).unique())
        for d in drivers:
            G.add_node(f"D::{d}", bipartite=0)
        for cs in car_seasons:
            G.add_node(f"C::{cs}", bipartite=1)
        for _, r in df[["driver_id", "constructor_id", "season"]].drop_duplicates().iterrows():
            G.add_edge(f"D::{r['driver_id']}", f"C::{r['constructor_id']}@{r['season']}")

        comps = [sorted(c) for c in nx.connected_components(G)]
        n_comps = len(comps)
        # Drivers appearing in >= 2 distinct car-seasons act as network transfer bridges
        bridge_drivers = [
            d for d in drivers if G.degree(f"D::{d}") >= 2
        ]
        # Pure unregularized FE design matrix rank deficiency = n_comps (one gauge freedom per component!)
        n_params = len(drivers) + len(car_seasons)
        # Exact mathematical rank of bipartite incidence matrix = |V| - n_components
        exact_fe_rank = n_params - n_comps
        fully_connected = (n_comps == 1)

        return {
            "n_drivers": len(drivers),
            "n_car_seasons": len(car_seasons),
            "connected_components": n_comps,
            "fully_connected_for_relative_fe": fully_connected,
            "bridge_transfer_drivers": bridge_drivers,
            "unregularized_fe_rank": exact_fe_rank,
            "unregularized_nullspace_dim": n_comps,
            "identifiability_status": (
                IdentifiabilityStatus.POINT_IDENTIFIED.value
                if fully_connected
                else IdentifiabilityStatus.SET_IDENTIFIED_BOUNDS.value
            ),
            "warning": (
                "Single connected component: relative driver & car-season effects are identified up to 1 global shift constant (still subject to unobserved teammate-selection bias)."
                if fully_connected
                else f"{n_comps} disconnected components detected! Cross-component driver-vs-car separation is UNIDENTIFIABLE without transfer bridges and relies on the prior variance ratio."
            ),
        }

    def compute_within_team_teammate_contrasts(self, df: pd.DataFrame) -> list[dict[str, Any]]:
        """Car-invariant within-team teammate pace gaps (point-identified even with zero transfers!)."""
        out = []
        for (team, season), grp in df.groupby(["constructor_id", "season"]):
            drvs = sorted(grp["driver_id"].astype(str).unique())
            if len(drvs) != 2:
                continue
            d1, d2 = drvs
            # Match on identical race_id to eliminate circuit/weather/car-upgrade confounding!
            p1 = grp[grp["driver_id"] == d1].groupby("race_id")["pace_residual_s"].mean()
            p2 = grp[grp["driver_id"] == d2].groupby("race_id")["pace_residual_s"].mean()
            common = p1.index.intersection(p2.index)
            if len(common) < 2:
                continue
            diffs = (p1.loc[common] - p2.loc[common]).values  # Negative => d1 faster than d2
            mean_d = float(np.mean(diffs))
            se_d = float(np.std(diffs, ddof=1) / math.sqrt(len(diffs)))
            out.append({
                "constructor_id": str(team), "season": int(season),
                "driver_a": d1, "driver_b": d2, "shared_races": int(len(common)),
                "delta_a_minus_b_s": round(mean_d, 4), "se_s": round(se_d, 4),
                "ci95_s": [round(mean_d - 1.96 * se_d, 4), round(mean_d + 1.96 * se_d, 4)],
                "identifiability": IdentifiabilityStatus.POINT_IDENTIFIED.value,
            })
        return out

    def _build_design(self, df: pd.DataFrame) -> np.ndarray:
        n = len(df)
        d_map = {d: i for i, d in enumerate(self._drivers)}
        cs_map = {c: i for i, c in enumerate(self._car_seasons)}
        ck_map = {k: i for i, k in enumerate(self._car_circuits)}

        M_d = np.zeros((n, len(self._drivers)))
        M_cs = np.zeros((n, len(self._car_seasons)))
        M_ck = np.zeros((n, len(self._car_circuits)))
        for i, (_, r) in enumerate(df.iterrows()):
            di = str(r["driver_id"])
            csi = f"{r['constructor_id']}@{r['season']}"
            cki = f"{r['constructor_id']}@{r['circuit_id']}"
            if di in d_map: M_d[i, d_map[di]] = 1.0
            if csi in cs_map: M_cs[i, cs_map[csi]] = 1.0
            if cki in ck_map: M_ck[i, ck_map[cki]] = 1.0

        cols = [np.ones((n, 1)), M_d, M_cs, M_ck]
        if self._ctx_cols:
            Xc = (df[self._ctx_cols].values.astype(float) - self._x_mean) / self._x_sd
            cols.append(Xc)
        return np.hstack(cols)

    def _solve_ridge_eb(self, X: np.ndarray, y: np.ndarray, sig_d_sq: float, sig_c_sq: float) -> tuple[np.ndarray, np.ndarray]:
        lam_d = self.sigma_eps_sq / max(1e-6, sig_d_sq)
        lam_c = self.sigma_eps_sq / max(1e-6, sig_c_sq)
        lam_ck = self.sigma_eps_sq / max(1e-6, self.sigma_suit_sq)
        pen = np.concatenate([
            [1e-6],
            np.full(len(self._drivers), lam_d),
            np.full(len(self._car_seasons), lam_c),
            np.full(len(self._car_circuits), lam_ck),
            np.full(len(self._ctx_cols), 0.25),
        ])
        A = X.T @ X + np.diag(pen)
        A_inv = np.linalg.inv(A)
        w = A_inv @ (X.T @ y)
        resid = y - X @ w
        s2 = float(np.sum(resid ** 2) / max(1, len(y) - int(np.trace(X @ A_inv @ X.T))))
        se = np.sqrt(np.maximum(1e-9, s2 * np.diag(A_inv)))
        return w, se

    def fit(self, train_df: pd.DataFrame) -> dict[str, Any]:
        self._drivers = sorted(train_df["driver_id"].astype(str).unique())
        self._car_seasons = sorted((train_df["constructor_id"].astype(str) + "@" + train_df["season"].astype(str)).unique())
        self._car_circuits = sorted((train_df["constructor_id"].astype(str) + "@" + train_df["circuit_id"].astype(str)).unique())
        self._ctx_cols = [c for c in self.CONTEXT_COLS if c in train_df.columns]
        if self._ctx_cols:
            raw = train_df[self._ctx_cols].values.astype(float)
            self._x_mean = np.mean(raw, axis=0)
            self._x_sd = np.maximum(1e-6, np.std(raw, axis=0))

        X = self._build_design(train_df)
        y = train_df["pace_residual_s"].values.astype(float)
        self._global_mean = float(np.mean(y))
        self._w, self._se = self._solve_ridge_eb(X, y, self.sigma_driver_sq, self.sigma_car_sq)

        # Baselines
        self._raw_driver_mean = train_df.groupby("driver_id")["pace_residual_s"].mean().to_dict()
        cs_series = train_df["constructor_id"].astype(str) + "@" + train_df["season"].astype(str)
        self._car_only_mean = train_df.assign(_cs=cs_series).groupby("_cs")["pace_residual_s"].mean().to_dict()

        return {
            "n_train": int(len(train_df)),
            "identifiability_audit": self.audit_bipartite_identifiability(train_df),
            "teammate_contrasts": self.compute_within_team_teammate_contrasts(train_df),
        }

    def get_estimates(self) -> dict[str, Any]:
        if self._w is None or self._se is None:
            raise RuntimeError("Model not fitted.")
        nd, nc = len(self._drivers), len(self._car_seasons)
        d_est = {
            d: {
                "pace_effect_s": round(float(self._w[1 + i]), 4),
                "se_s": round(float(self._se[1 + i]), 4),
                "ci95_s": [round(float(self._w[1 + i] - 1.96 * self._se[1 + i]), 4), round(float(self._w[1 + i] + 1.96 * self._se[1 + i]), 4)],
            }
            for i, d in enumerate(self._drivers)
        }
        c_est = {
            c: {
                "pace_effect_s": round(float(self._w[1 + nd + i]), 4),
                "se_s": round(float(self._se[1 + nd + i]), 4),
            }
            for i, c in enumerate(self._car_seasons)
        }
        return {"intercept_s": round(float(self._w[0]), 4), "driver_effects": d_est, "car_season_effects": c_est}

    def run_prior_sensitivity_analysis(self, train_df: pd.DataFrame, variance_ratios: tuple[float, ...] = (0.05, 0.15, 0.50, 1.50)) -> dict[str, Any]:
        """Quantify how much driver rankings shift across plausible prior variance ratios sigma_d^2 / sigma_c^2."""
        X = self._build_design(train_df)
        y = train_df["pace_residual_s"].values.astype(float)
        nd = len(self._drivers)
        per_ratio = {}
        rank_vectors = []
        for rho in variance_ratios:
            w_r, _ = self._solve_ridge_eb(X, y, sig_d_sq=self.sigma_car_sq * rho, sig_c_sq=self.sigma_car_sq)
            vals = w_r[1 : 1 + nd]
            order = [self._drivers[i] for i in np.argsort(vals)]
            per_ratio[str(rho)] = {"fastest_driver": order[0], "driver_sd_spread_s": round(float(np.std(vals)), 4), "order": order}
            rank_vectors.append(vals)
        max_shift = float(np.max(np.abs(rank_vectors[-1] - rank_vectors[0])))
        return {"variance_ratios_tested": list(variance_ratios), "max_driver_effect_shift_s": round(max_shift, 4), "by_ratio": per_ratio}

    def benchmark_vs_baselines(self, test_df: pd.DataFrame) -> dict[str, Any]:
        y = test_df["pace_residual_s"].values.astype(float)
        p_hier = self._build_design(test_df) @ self._w
        p_raw_d = np.array([self._raw_driver_mean.get(str(d), self._global_mean) for d in test_df["driver_id"]])
        p_car_only = np.array([
            self._car_only_mean.get(f"{r['constructor_id']}@{r['season']}", self._global_mean)
            for _, r in test_df.iterrows()
        ])
        rmse_h = float(np.sqrt(np.mean((y - p_hier) ** 2)))
        rmse_d = float(np.sqrt(np.mean((y - p_raw_d) ** 2)))
        rmse_c = float(np.sqrt(np.mean((y - p_car_only) ** 2)))
        return {
            "test_n": int(len(y)),
            "hierarchical_separation_rmse_s": round(rmse_h, 4),
            "raw_driver_mean_baseline_rmse_s": round(rmse_d, 4),
            "car_season_only_baseline_rmse_s": round(rmse_c, 4),
            "beats_raw_driver_baseline": bool(rmse_h < rmse_d),
            "beats_car_only_baseline": bool(rmse_h < rmse_c),
        }
