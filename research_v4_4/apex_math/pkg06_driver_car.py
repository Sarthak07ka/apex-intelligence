"""
PKG-06: Huber-IRLS Crossed Hierarchical Driver-Constructor Separator
with Bipartite Teammate-Network Identifiability Enforcement & Race-Clustered SEs.
"""
from __future__ import annotations
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Dict, Optional, Sequence, Set, Tuple
import numpy as np


@dataclass(frozen=True)
class DriverEst:
    driver_id: str
    effect_pct: float
    se_pct: float
    status: str
    component_id: int


class DriverConstructorSeparator:
    def __init__(self, lam_d: float = 3.0, lam_ts: float = 1.5, huber_delta: float = 0.5):
        if lam_d <= 0.0 or lam_ts <= 0.0 or huber_delta <= 0.0:
            raise ValueError("Regularization and Huber parameters must be positive.")
        self.lam_d, self.lam_ts, self.huber_delta = float(lam_d), float(lam_ts), float(huber_delta)
        self.driver_est_: Dict[str, DriverEst] = {}
        self.cov_: np.ndarray = np.empty((0, 0))
        self.d_idx_: Dict[str, int] = {}
        self.n_comp_: int = 0

    @staticmethod
    def _components(drivers, tss):
        adj: Dict[str, Set[str]] = defaultdict(set)
        for d, ts in zip(drivers, tss):
            adj[f"D:{d}"].add(f"T:{ts}"); adj[f"T:{ts}"].add(f"D:{d}")
        comp, cid = {}, 0
        for node in sorted(adj):
            if node in comp:
                continue
            q = deque([node]); comp[node] = cid
            while q:
                u = q.popleft()
                for v in adj[u]:
                    if v not in comp:
                        comp[v] = cid; q.append(v)
            cid += 1
        dc, tc = {}, defaultdict(set)
        for k, v in comp.items():
            if k.startswith("D:"):
                dc[k[2:]] = v
            else:
                tc[v].add(k[2:])
        return dc, {k: len(v) for k, v in tc.items()}

    def fit(self, drivers: Sequence[str], tss: Sequence[str], y_pct: np.ndarray, race_ids: Optional[Sequence[str]] = None) -> "DriverConstructorSeparator":
        y = np.asarray(y_pct, dtype=np.float64)
        if y.ndim != 1 or y.size == 0 or not np.all(np.isfinite(y)):
            raise ValueError("y_pct must be a non-empty finite 1D array.")
        if len(drivers) != len(y) or len(tss) != len(y):
            raise ValueError("drivers, tss, and y_pct must have identical length.")

        ud, uts = sorted(set(drivers)), sorted(set(tss))
        dm = {d: i for i, d in enumerate(ud)}
        tm = {t: len(ud) + i for i, t in enumerate(uts)}
        p = len(ud) + len(uts) + 1
        X = np.zeros((len(y), p))
        for i, (d, t) in enumerate(zip(drivers, tss)):
            X[i, dm[d]] = 1.0; X[i, tm[t]] = 1.0; X[i, -1] = 1.0
        pen = np.array([self.lam_d] * len(ud) + [self.lam_ts] * len(uts) + [1e-4])
        P = np.diag(pen)
        w, beta = np.ones(len(y)), np.zeros(p)
        for _ in range(12):
            Xw = X * w[:, None]
            beta = np.linalg.solve(Xw.T @ X + P, Xw.T @ y)
            r = np.abs(y - X @ beta)
            w = np.where(r <= self.huber_delta, 1.0, self.huber_delta / np.maximum(r, 1e-9))

        resid = y - X @ beta
        bread = np.linalg.inv(X.T @ (X * w[:, None]) + P)
        if race_ids is not None and len(set(race_ids)) >= 2:
            r_arr = np.asarray(race_ids)
            meat = np.zeros((p, p), dtype=np.float64)
            uniq_r = np.unique(r_arr)
            for rid in uniq_r:
                m = r_arr == rid
                u_g = (X[m] * (w[m] * resid[m])[:, None]).sum(axis=0)
                meat += np.outer(u_g, u_g)
            g = len(uniq_r)
            self.cov_ = (g / max(g - 1, 1)) * (bread @ meat @ bread)
        else:
            s2 = float(np.mean(resid ** 2))
            self.cov_ = s2 * bread

        self.d_idx_ = dm
        dc, tc = self._components(drivers, tss)
        self.n_comp_ = len(set(dc.values()))
        largest = max(tc, key=lambda c: tc[c]) if tc else -1
        self.driver_est_ = {}
        for d, i in dm.items():
            cid = dc[d]
            if tc[cid] <= 1:
                nd = sum(1 for v in dc.values() if v == cid)
                st = "IDENTIFIABLE_ONLY_VS_TEAMMATE" if nd >= 2 else "SINGLETON_UNIDENTIFIABLE"
            elif cid == largest:
                st = "GLOBALLY_LINKED_COMPONENT"
            else:
                st = "IDENTIFIABLE_ONLY_VS_TEAMMATE"
            self.driver_est_[d] = DriverEst(d, float(beta[i]), float(np.sqrt(max(self.cov_[i, i], 0.0))), st, cid)
        return self

    def contrast(self, da: str, db: str) -> Tuple[float, float]:
        if da not in self.driver_est_ or db not in self.driver_est_:
            raise KeyError(f"Unknown driver(s): {da}, {db}")
        ca, cb = self.driver_est_[da].component_id, self.driver_est_[db].component_id
        if ca != cb:
            raise ValueError(
                f"Non-identifiable contrast: {da} (component {ca}) and {db} (component {cb}) "
                "belong to disconnected driver-constructor bipartite components."
            )
        ia, ib = self.d_idx_[da], self.d_idx_[db]
        diff = self.driver_est_[da].effect_pct - self.driver_est_[db].effect_pct
        var = self.cov_[ia, ia] + self.cov_[ib, ib] - 2.0 * self.cov_[ia, ib]
        return float(diff), float(np.sqrt(max(var, 0.0)))
