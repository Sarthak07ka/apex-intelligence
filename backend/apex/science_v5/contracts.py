"""Shared Epistemic, Identifiability & Validation Contracts for APEX V5 Motorsport Science.

Explicitly enforces:
- Distinction between POINT_IDENTIFIED, SET_IDENTIFIED_BOUNDS, PROXY_ONLY_CONFOUNDED,
  and UNIDENTIFIABLE_FROM_PUBLIC_TELEMETRY quantities.
- Strict separation between SYNTHETIC_TEST_FIXTURE verification and OBSERVED historical data.
- Reproducible abstention & failure status reporting.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
import numpy as np


class IdentifiabilityStatus(str, Enum):
    POINT_IDENTIFIED = "POINT_IDENTIFIED"
    SET_IDENTIFIED_BOUNDS = "SET_IDENTIFIED_BOUNDS"
    PROXY_ONLY_CONFOUNDED = "PROXY_ONLY_CONFOUNDED"
    UNIDENTIFIABLE_FROM_PUBLIC_TELEMETRY = "UNIDENTIFIABLE_FROM_PUBLIC_TELEMETRY"


class EpistemicClaimType(str, Enum):
    OBSERVATIONAL_ASSOCIATION = "OBSERVATIONAL_ASSOCIATION"
    IDENTIFIED_CAUSAL_ESTIMATE = "IDENTIFIED_CAUSAL_ESTIMATE"
    PARTIALLY_IDENTIFIED_BOUNDS = "PARTIALLY_IDENTIFIED_BOUNDS"
    COUNTERFACTUAL_SCM_SIMULATION = "COUNTERFACTUAL_SCM_SIMULATION"
    LATENT_PROXY_ESTIMATE = "LATENT_PROXY_ESTIMATE"


class DataProvenance(str, Enum):
    OBSERVED = "OBSERVED"
    DERIVED = "DERIVED"
    SIMULATION = "SIMULATION"
    SYNTHETIC_TEST_FIXTURE = "SYNTHETIC_TEST_FIXTURE"


@dataclass(frozen=True)
class IdentifiedParameter:
    name: str
    value: float | None
    se: float | None
    ci95: tuple[float | None, float | None]
    identifiability: IdentifiabilityStatus
    units: str
    confounding_note: str


def benjamini_hochberg(p_values: np.ndarray) -> np.ndarray:
    p = np.asarray(p_values, dtype=float)
    m = len(p)
    if m == 0:
        return np.array([], dtype=float)
    order = np.argsort(p)
    ranked = p[order]
    q = np.empty(m, dtype=float)
    run_min = 1.0
    for i in range(m - 1, -1, -1):
        run_min = min(run_min, ranked[i] * m / (i + 1))
        q[i] = min(1.0, run_min)
    out = np.empty(m, dtype=float)
    out[order] = q
    return out


def holm_bonferroni(p_values: np.ndarray) -> np.ndarray:
    p = np.asarray(p_values, dtype=float)
    m = len(p)
    if m == 0:
        return np.array([], dtype=float)
    order = np.argsort(p)
    ranked = p[order]
    adj = np.empty(m, dtype=float)
    run_max = 0.0
    for i in range(m):
        run_max = max(run_max, min(1.0, ranked[i] * (m - i)))
        adj[i] = run_max
    out = np.empty(m, dtype=float)
    out[order] = adj
    return out
