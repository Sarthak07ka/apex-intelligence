"""
PKG-03: Huber-IRLS Hierarchical Tyre Degradation Model.

Fixes Second Audit Defects:
- Unknown compounds explicitly abstain (abstained=True, reason="UNSUPPORTED_COMPOUND")
  rather than returning 0.0 degradation with CI [0, 0].
- Unseen constructors on a known compound use compound fixed-effect fallback with
  inflated uncertainty (adding empirical between-constructor slope variance tau^2)
  and explicit fallback_used="COMPOUND_FIXED_EFFECT".
- Validates all fit() and predict() inputs.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np


def _is_int(v: object) -> bool:
    return isinstance(v, (int, np.integer)) and not isinstance(v, bool)


@dataclass(frozen=True)
class TyreEstimate:
    compound: str
    constructor_id: str
    tyre_age_laps: int
    abstained: bool
    abstention_reasons: List[str] = field(default_factory=list)
    fallback_used: Optional[str] = None
    expected_deg_s_per_lap: Optional[float] = None
    statistical_ci90: Optional[Tuple[float, float]] = None
    structural_min_slope: Optional[float] = None
    structural_max_slope: Optional[float] = None
    extrapolation_warning: bool = False


class HierarchicalTyreModel:
    def __init__(
        self,
        cliff_knots: Optional[Dict[str, float]] = None,
        team_lambda: float = 12.0,
        huber_delta: float = 0.4,
        fuel_grid: Sequence[float] = (0.04, 0.06, 0.08),
        track_grid: Sequence[float] = (0.0, 0.015, 0.03),
    ):
        self.cliff_knots = cliff_knots or {"SOFT": 14.0, "MEDIUM": 22.0, "HARD": 30.0}
        self.team_lambda = float(team_lambda)
        self.huber_delta = float(huber_delta)
        self.fuel_grid = tuple(fuel_grid)
        self.track_grid = tuple(track_grid)
        self.fits_: Dict[float, Dict[str, object]] = {}
        self.max_age_: Dict[str, float] = {}
        self.fitted_compounds_: set = set()
        self.fitted_constructors_: set = set()
        self.nom_offset_: float = 0.06

    def _fit_offset(self, lt, laps, ages, comps, teams, traf, net_gain, cluster_ids=None):
        y = (lt + net_gain * laps) - np.mean(lt + net_gain * laps)
        u_teams, u_comps = sorted(set(teams.tolist())), sorted(set(comps.tolist()))
        cmap, cols, pens = {}, [], []
        for t in u_teams:
            cmap[f"ti_{t}"] = len(cols); cols.append((teams == t).astype(float)); pens.append(0.01)
        for c in u_comps:
            mc = (comps == c).astype(float)
            k = self.cliff_knots.get(c, 20.0)
            for name, vec, pen in [
                (f"ci_{c}", mc, 0.01),
                (f"lin_{c}", mc * ages, 0.05),
                (f"clf_{c}", mc * (np.maximum(0.0, ages - k) ** 2), 1.0),
            ]:
                cmap[name] = len(cols); cols.append(vec); pens.append(pen)
        for t in u_teams:
            for c in u_comps:
                cmap[f"u_{t}_{c}"] = len(cols); cols.append(((teams == t) & (comps == c)).astype(float) * ages); pens.append(self.team_lambda)
        cmap["traf"] = len(cols); cols.append(traf.astype(float)); pens.append(0.1)

        X = np.column_stack(cols)
        P = np.diag(pens)
        w = np.ones(len(y))
        beta = np.zeros(X.shape[1])
        for _ in range(12):
            Xw = X * w[:, None]
            beta = np.linalg.solve(Xw.T @ X + P, Xw.T @ y)
            r = np.abs(y - X @ beta)
            w = np.where(r <= self.huber_delta, 1.0, self.huber_delta / np.maximum(r, 1e-9))

        resid = y - X @ beta
        bread = np.linalg.inv(X.T @ (X * w[:, None]) + P)
        if cluster_ids is not None and len(set(cluster_ids.tolist())) >= 2:
            meat = np.zeros((X.shape[1], X.shape[1]), dtype=np.float64)
            uniq_cl = np.unique(cluster_ids)
            for cid in uniq_cl:
                m = cluster_ids == cid
                u_g = (X[m] * (w[m] * resid[m])[:, None]).sum(axis=0)
                meat += np.outer(u_g, u_g)
            g = len(uniq_cl)
            cov = (g / max(g - 1, 1)) * (bread @ meat @ bread)
        else:
            s2 = float(np.mean(resid ** 2))
            cov = s2 * bread

        # Estimate empirical between-team random-slope variance per compound for unseen-team fallback
        team_var_by_comp = {}
        for c in u_comps:
            u_vals = [beta[cmap[f"u_{t}_{c}"]] for t in u_teams if f"u_{t}_{c}" in cmap]
            team_var_by_comp[c] = float(np.var(u_vals) + 1e-4) if len(u_vals) >= 2 else 0.0004
        return {"beta": beta, "cov": cov, "cmap": cmap, "team_var": team_var_by_comp}

    def fit(self, lt, laps, ages, comps, teams, traf, cluster_ids=None) -> "HierarchicalTyreModel":
        lt = np.asarray(lt, dtype=np.float64)
        laps = np.asarray(laps, dtype=np.float64)
        ages = np.asarray(ages, dtype=np.float64)
        comps = np.asarray(comps)
        teams = np.asarray(teams)
        traf = np.asarray(traf, dtype=np.float64)
        n = len(lt)
        if n < 4 or not all(len(a) == n for a in (laps, ages, comps, teams, traf)):
            raise ValueError("All fit arrays must have identical length >= 4.")
        if not (np.all(np.isfinite(lt)) and np.all(lt > 0) and np.all(np.isfinite(laps)) and np.all(laps >= 1) and np.all(np.isfinite(ages)) and np.all(ages >= 1) and np.all(np.isfinite(traf))):
            raise ValueError("Invalid non-finite or non-positive values in fit inputs.")

        self.fitted_compounds_ = set(comps.tolist())
        self.fitted_constructors_ = set(teams.tolist())
        for c in self.fitted_compounds_:
            self.max_age_[c] = float(np.percentile(ages[comps == c], 85))
        offs = sorted({round(f + tr, 5) for f in self.fuel_grid for tr in self.track_grid})
        self.nom_offset_ = offs[len(offs) // 2]
        for off in offs:
            self.fits_[off] = self._fit_offset(lt, laps, ages, comps, teams, traf, off, cluster_ids)
        return self

    def predict(self, compound: str, constructor_id: str, age: int) -> TyreEstimate:
        if not self.fits_:
            raise RuntimeError("Model must be fitted before calling predict().")
        reasons: List[str] = []
        if compound not in self.fitted_compounds_:
            reasons.append("UNSUPPORTED_COMPOUND")
        if not _is_int(age) or age < 1:
            reasons.append("INVALID_TYRE_AGE")
        if reasons:
            return TyreEstimate(
                compound=compound, constructor_id=constructor_id,
                tyre_age_laps=int(age) if _is_int(age) else -1,
                abstained=True, abstention_reasons=reasons, extrapolation_warning=True,
            )

        k = self.cliff_knots.get(compound, 20.0)
        unseen_team = constructor_id not in self.fitted_constructors_
        fallback = "COMPOUND_FIXED_EFFECT" if unseen_team else None

        def _ev(fo):
            b, cov, cm = fo["beta"], fo["cov"], fo["cmap"]
            slp, g = 0.0, np.zeros(len(b))
            if f"lin_{compound}" in cm:
                slp += b[cm[f"lin_{compound}"]]; g[cm[f"lin_{compound}"]] += 1.0
            if not unseen_team and f"u_{constructor_id}_{compound}" in cm:
                slp += b[cm[f"u_{constructor_id}_{compound}"]]; g[cm[f"u_{constructor_id}_{compound}"]] += 1.0
            if f"clf_{compound}" in cm and age > k:
                slp += 2.0 * max(0.0, b[cm[f"clf_{compound}"]]) * (age - k)
                g[cm[f"clf_{compound}"]] += 2.0 * (age - k)
            var = float(max(0.0, g @ cov @ g))
            if unseen_team:
                var += fo["team_var"].get(compound, 0.0004)
            return float(slp), float(np.sqrt(var))

        nom, se = _ev(self.fits_[self.nom_offset_])
        all_s = [_ev(f)[0] for f in self.fits_.values()]
        extrap = bool(age > self.max_age_.get(compound, 0.0) or unseen_team)
        return TyreEstimate(
            compound=compound, constructor_id=constructor_id, tyre_age_laps=int(age),
            abstained=False, abstention_reasons=[], fallback_used=fallback,
            expected_deg_s_per_lap=nom,
            statistical_ci90=(nom - 1.645 * se, nom + 1.645 * se),
            structural_min_slope=float(min(all_s)),
            structural_max_slope=float(max(all_s)),
            extrapolation_warning=extrap,
        )
