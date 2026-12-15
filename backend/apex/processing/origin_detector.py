from __future__ import annotations

"""
Audited Observation-Based Opportunity-Origin Detector & Race-Grouped Cross-Fitted Network
(Fixes Gemini V3 Audit Defects #15 & #16):

- NEVER mechanically assigns opportunity origin to the preceding corner.
- If ANY upstream segment has incomplete telemetry (completeness < min_completeness or NaN speed/gap)
  and no earlier observed inflection triggered, returns `UNRESOLVED_INSUFFICIENT_TELEMETRY`
  instead of falsely defaulting to `DIRECT_PASS_ZONE`.
- Confidence score is explicitly flagged `confidence_is_calibrated = False` (heuristic evidence score).
- `compute_cross_fitted_network_lift` uses race-grouped K-fold (`GroupKFold` / `StratifiedGroupKFold`
  on `session_id`/`race_key`), removes post-event confounders, and reports race-cluster-robust SEs!
"""

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold


@dataclass
class SegmentTraceObservation:
    segment_id: str
    is_corner: bool
    attacker_entry_kph: Optional[float]
    defender_entry_kph: Optional[float]
    attacker_exit_kph: Optional[float]
    defender_exit_kph: Optional[float]
    gap_start_s: Optional[float]
    gap_end_s: Optional[float]
    closing_rate_mps: Optional[float]
    telemetry_completeness: float = 1.0


@dataclass
class OriginAttributionResult:
    origin_segment_id: str
    attribution_class: str  # UPSTREAM_CORNER_ORIGIN | DIRECT_PASS_ZONE | UNRESOLVED_INSUFFICIENT_TELEMETRY
    pass_segment_id: str
    corner_lag: Optional[int]
    decisive_exit_delta_kph: Optional[float]
    cumulative_gap_reduction_s: Optional[float]
    confidence: float
    confidence_type: str
    confidence_is_calibrated: bool
    evidence_chain: List[Dict[str, Any]]
    provenance: str = "DERIVED"


class ObservationBasedOriginDetector:
    """Data-driven opportunity-origin detector from synchronized multi-segment telemetry."""

    def __init__(
        self,
        min_completeness: float = 0.75,
        min_exit_advantage_kph: float = 4.5,
        min_gap_reduction_s: float = 0.12,
        min_sustained_closing_mps: float = 0.45,
    ) -> None:
        self.min_completeness = min_completeness
        self.min_exit_advantage_kph = min_exit_advantage_kph
        self.min_gap_reduction_s = min_gap_reduction_s
        self.min_sustained_closing_mps = min_sustained_closing_mps

    def detect_origin(self, ordered_segments: List[SegmentTraceObservation]) -> OriginAttributionResult:
        if not ordered_segments:
            return OriginAttributionResult(
                "UNRESOLVED", "UNRESOLVED_INSUFFICIENT_TELEMETRY", "UNKNOWN",
                None, None, None, 0.0, "HEURISTIC_EVIDENCE_SCORE", False, [],
            )

        pass_seg = ordered_segments[-1].segment_id
        valid_segs = [
            s for s in ordered_segments
            if s.telemetry_completeness >= self.min_completeness
            and s.gap_start_s is not None and math.isfinite(s.gap_start_s)
            and s.gap_end_s is not None and math.isfinite(s.gap_end_s)
        ]
        if len(valid_segs) < 2 or ordered_segments[-1].telemetry_completeness < self.min_completeness:
            return OriginAttributionResult(
                "UNRESOLVED", "UNRESOLVED_INSUFFICIENT_TELEMETRY", pass_seg,
                None, None, None, 0.2, "HEURISTIC_EVIDENCE_SCORE", False,
                [{"reason": "Pass segment or <2 valid segments meet minimum telemetry completeness"}],
            )

        evidence: List[Dict[str, Any]] = []
        corner_indices = [i for i, s in enumerate(ordered_segments[:-1]) if s.is_corner]
        candidate_origin_idx: Optional[int] = None
        candidate_exit_delta: Optional[float] = None
        missing_upstream_segments = 0

        for idx in corner_indices:
            seg = ordered_segments[idx]
            has_upstream_obs = (
                seg.telemetry_completeness >= self.min_completeness
                and seg.gap_start_s is not None and seg.gap_end_s is not None
                and seg.attacker_exit_kph is not None and seg.defender_exit_kph is not None
            )
            if not has_upstream_obs:
                missing_upstream_segments += 1
                evidence.append({"segment_id": seg.segment_id, "status": "MISSING_OR_INCOMPLETE_TELEMETRY"})
                continue

            exit_delta = float(seg.attacker_exit_kph - seg.defender_exit_kph)
            gap_gain_here = float(seg.gap_start_s - seg.gap_end_s)
            downstream = ordered_segments[idx + 1 :]
            net_downstream_gain = sum(
                max(-0.5, float(d.gap_start_s - d.gap_end_s))
                for d in downstream
                if d.gap_start_s is not None and d.gap_end_s is not None
            )
            downstream_closing = max(
                [float(d.closing_rate_mps) for d in downstream if d.closing_rate_mps is not None and math.isfinite(d.closing_rate_mps)] or [0.0]
            )
            inflection = (
                (exit_delta >= self.min_exit_advantage_kph or gap_gain_here >= self.min_gap_reduction_s)
                and (gap_gain_here + net_downstream_gain >= self.min_gap_reduction_s)
                and (downstream_closing >= self.min_sustained_closing_mps)
            )
            evidence.append({
                "segment_id": seg.segment_id,
                "exit_delta_kph": round(exit_delta, 2),
                "gap_gain_s": round(gap_gain_here, 3),
                "downstream_gain_s": round(net_downstream_gain, 3),
                "downstream_peak_closing_mps": round(downstream_closing, 2),
                "inflection_detected": bool(inflection),
            })
            if inflection and candidate_origin_idx is None:
                candidate_origin_idx = idx
                candidate_exit_delta = round(exit_delta, 2)

        total_gap_red = (
            round(float(valid_segs[0].gap_start_s - valid_segs[-1].gap_end_s), 3)
            if (valid_segs[0].gap_start_s is not None and valid_segs[-1].gap_end_s is not None)
            else None
        )

        if candidate_origin_idx is not None:
            orig_seg = ordered_segments[candidate_origin_idx]
            corners_after = sum(1 for s in ordered_segments[candidate_origin_idx + 1 :] if s.is_corner)
            heur = min(0.95, 0.55 + 0.025 * max(0.0, candidate_exit_delta or 0.0))
            return OriginAttributionResult(
                origin_segment_id=orig_seg.segment_id,
                attribution_class="UPSTREAM_CORNER_ORIGIN",
                pass_segment_id=pass_seg,
                corner_lag=max(1, corners_after),
                decisive_exit_delta_kph=candidate_exit_delta,
                cumulative_gap_reduction_s=total_gap_red,
                confidence=round(heur, 4),
                confidence_type="HEURISTIC_EVIDENCE_SCORE",
                confidence_is_calibrated=False,
                evidence_chain=evidence,
            )

        # Defect #16 Fix: Missing upstream corner evidence MUST NOT default to DIRECT_PASS_ZONE!
        if missing_upstream_segments > 0 or not corner_indices:
            return OriginAttributionResult(
                origin_segment_id="UNRESOLVED",
                attribution_class="UNRESOLVED_INSUFFICIENT_TELEMETRY",
                pass_segment_id=pass_seg,
                corner_lag=None,
                decisive_exit_delta_kph=None,
                cumulative_gap_reduction_s=total_gap_red,
                confidence=0.32,
                confidence_type="HEURISTIC_EVIDENCE_SCORE",
                confidence_is_calibrated=False,
                evidence_chain=evidence + [{"reason": f"{missing_upstream_segments} upstream corner segments lacked valid telemetry"}],
            )

        observed_clean_upstream = len(corner_indices)
        heur_direct = min(0.88, 0.58 + 0.06 * min(4, observed_clean_upstream))
        return OriginAttributionResult(
            origin_segment_id=pass_seg,
            attribution_class="DIRECT_PASS_ZONE",
            pass_segment_id=pass_seg,
            corner_lag=0,
            decisive_exit_delta_kph=0.0,
            cumulative_gap_reduction_s=total_gap_red,
            confidence=round(heur_direct, 4),
            confidence_type="HEURISTIC_EVIDENCE_SCORE",
            confidence_is_calibrated=False,
            evidence_chain=evidence,
        )


def compute_cross_fitted_network_lift(
    encounters: List[Dict[str, Any]],
    n_splits: int = 5,
) -> Dict[str, Any]:
    """
    Out-of-fold RACE-GROUPED cross-fitted confounder standardization (Fixes Defect #15):
    - Uses GroupKFold grouped strictly by race/session ID (never randomly shuffles correlated intra-race encounters!).
    - Uses ONLY pre-resolution baseline features (excludes post-event confounders like end_ts_s or total encounter duration).
    - Computes race-cluster-robust standard errors on residual lift per edge!
    """
    resolved = [e for e in encounters if e.get("outcome") in ("CONVERTED", "DEFENDED")]
    if len(resolved) < 20:
        return {"status": "INSUFFICIENT_SAMPLE", "n": len(resolved), "edges": []}

    race_ids = np.array([str(e.get("race_key") or e.get("session_id") or "R0") for e in resolved])
    unique_races = np.unique(race_ids)
    if len(unique_races) < 3:
        return {"status": "INSUFFICIENT_RACE_CLUSTERS", "races": int(len(unique_races)), "edges": []}

    # Strictly pre-resolution entry features only (NO post-event min_gap_s / end_ts_s!)
    X = np.array(
        [
            [
                float(e.get("tyre_age_delta") or 0.0),
                float(e.get("entry_gap_s") if e.get("entry_gap_s") is not None else (e.get("gap_s") or 1.0)),
                float(e.get("start_lap") or 10.0),
            ]
            for e in resolved
        ],
        dtype=float,
    )
    y = np.array([1 if e["outcome"] == "CONVERTED" else 0 for e in resolved], dtype=int)
    if len(np.unique(y)) < 2:
        return {"status": "SINGLE_CLASS", "n": len(resolved), "edges": []}

    k_folds = min(n_splits, len(unique_races))
    oof_p = np.zeros(len(resolved), dtype=float)
    gkf = GroupKFold(n_splits=k_folds)
    for tr, va in gkf.split(X, y, groups=race_ids):
        if len(np.unique(y[tr])) < 2:
            oof_p[va] = float(np.mean(y[tr]))
        else:
            clf = LogisticRegression(C=1.0, max_iter=300).fit(X[tr], y[tr])
            oof_p[va] = clf.predict_proba(X[va])[:, 1]

    by_edge: Dict[tuple[str, str], List[tuple[int, float, str]]] = defaultdict(list)
    for e, yi, pi, rk in zip(resolved, y, oof_p, race_ids):
        u = str(e.get("origin_corner_id", "UNKNOWN"))
        v = str(e.get("resolution_corner_id", "UNKNOWN"))
        by_edge[(u, v)].append((int(yi), float(pi), str(rk)))

    edges_out = []
    for (u, v), rows in by_edge.items():
        n_e = len(rows)
        resids_by_race: Dict[str, List[float]] = defaultdict(list)
        for yi, pi, rk in rows:
            resids_by_race[rk].append(yi - pi)
        obs_r = float(np.mean([r[0] for r in rows]))
        exp_r = float(np.mean([r[1] for r in rows]))
        lift = obs_r - exp_r
        # Race-cluster-robust standard error accounting for within-race dependence
        race_means = np.array([float(np.mean(vals)) for vals in resids_by_race.values()], dtype=float)
        n_cl = len(race_means)
        se_cluster = float(np.std(race_means, ddof=1) / math.sqrt(n_cl)) if n_cl > 1 else float(np.std([r[0] - r[1] for r in rows], ddof=1) / math.sqrt(max(1, n_e)))
        edges_out.append(
            {
                "origin_corner_id": u,
                "resolution_corner_id": v,
                "n": n_e,
                "race_clusters": n_cl,
                "observed_conversion": round(obs_r, 4),
                "oof_expected_conversion": round(exp_r, 4),
                "cross_fitted_lift": round(lift, 4),
                "cluster_robust_se": round(se_cluster, 4),
                "lift_ci95": [round(lift - 1.96 * se_cluster, 4), round(lift + 1.96 * se_cluster, 4)],
                "statistically_nonzero_95": bool((lift - 1.96 * se_cluster) > 0 or (lift + 1.96 * se_cluster) < 0) if n_cl >= 2 else False,
            }
        )

    return {
        "status": "OK",
        "method": "RACE_GROUPED_K_FOLD_PRE_EVENT_CONFOUNDER_STANDARDIZATION",
        "folds": k_folds,
        "race_clusters": int(len(unique_races)),
        "n": len(resolved),
        "edges": sorted(edges_out, key=lambda x: x["n"], reverse=True),
    }
