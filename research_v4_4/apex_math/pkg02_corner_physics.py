"""
PKG-02: Corner-to-Corner Performance Decomposition & Observable Vehicle Dynamics.

V4.3 Targeted Fixes:
1. Segment conservation: fixes cursor progression on zero-width corner windows
   (e.g., CornerDef(1, 50, 0, 0) on 100m track), handles duplicate/boundary corners,
   and enforces a post-condition partition invariant (exact coverage [0, L], no gaps/overlaps).
2. Unsupported boundary extrapolation: rejects traces that do not cover circuit
   boundaries within max_boundary_gap_m (default 0.0m, rejecting 5-95m on 100m).
3. Physically invalid longitudinal parameter estimates: abstains with
   PHYSICALLY_INVALID_PARAMETER_ESTIMATE when unconstrained OLS yields non-positive
   P/m, non-positive CdA/m, or negative rolling resistance crr*g.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple
import numpy as np


@dataclass(frozen=True)
class CornerDef:
    corner_number: int
    apex_s_m: float
    nominal_entry_m: float = 120.0
    nominal_exit_m: float = 120.0


@dataclass(frozen=True)
class TrackSeg:
    segment_id: str
    segment_type: str
    s_start_m: float
    s_end_m: float


@dataclass(frozen=True)
class SegDelta:
    segment_id: str
    segment_type: str
    s_start_m: float
    s_end_m: float
    delta_t_s: float
    delta_t_se_s: float
    exit_dv_ms: float
    carryover_s: float


@dataclass(frozen=True)
class LongitudinalDynamicsResult:
    abstained: bool
    abstention_reasons: List[str] = field(default_factory=list)
    power_to_mass_w_per_kg: Optional[float] = None
    cda_to_mass_m2_per_kg: Optional[float] = None
    crr_g_ms2: Optional[float] = None
    matrix_rank: int = 0
    condition_number: float = float("inf")
    speed_span_ms: float = 0.0


def build_segments(corners: Sequence[CornerDef], track_length_m: float) -> List[TrackSeg]:
    if not np.isfinite(track_length_m) or track_length_m <= 0.0:
        raise ValueError("track_length_m must be finite and positive.")
    for c in corners:
        if not np.isfinite(c.apex_s_m) or c.apex_s_m < 0.0 or c.apex_s_m > track_length_m:
            raise ValueError(f"Corner {c.corner_number} apex_s_m={c.apex_s_m} outside [0, {track_length_m}].")
        if not np.isfinite(c.nominal_entry_m) or c.nominal_entry_m < 0.0 or not np.isfinite(c.nominal_exit_m) or c.nominal_exit_m < 0.0:
            raise ValueError(f"Corner {c.corner_number} entry/exit windows must be non-negative.")

    sc = sorted(corners, key=lambda c: (c.apex_s_m, c.corner_number))
    if not sc:
        return [TrackSeg("S1", "STRAIGHT", 0.0, float(track_length_m))]

    bounds = []
    for i, c in enumerate(sc):
        prev_mid = 0.0 if i == 0 else 0.5 * (sc[i - 1].apex_s_m + c.apex_s_m)
        next_mid = float(track_length_m) if i == len(sc) - 1 else 0.5 * (c.apex_s_m + sc[i + 1].apex_s_m)
        a = max(0.0, c.apex_s_m - c.nominal_entry_m, prev_mid)
        b = min(float(track_length_m), c.apex_s_m + c.nominal_exit_m, next_mid)
        bounds.append((c.corner_number, a, b))

    segs: List[TrackSeg] = []
    cursor = 0.0
    s_idx = 1
    for num, a, b in bounds:
        a = max(a, cursor)
        # Skip zero-width corners so they do not split or duplicate straights
        if b <= a + 1e-9:
            continue
        if a > cursor + 1e-9:
            segs.append(TrackSeg(f"S{s_idx}", "STRAIGHT", cursor, a))
            s_idx += 1
            cursor = a
        segs.append(TrackSeg(f"T{num}", "CORNER", a, b))
        cursor = b

    if cursor < track_length_m - 1e-9:
        segs.append(TrackSeg(f"S{s_idx}", "STRAIGHT", cursor, float(track_length_m)))

    # Permanent partition invariant: exact contiguous coverage of [0, track_length_m]
    assert segs, "Segment list cannot be empty."
    assert np.isclose(segs[0].s_start_m, 0.0, atol=1e-9), f"Starts at {segs[0].s_start_m}"
    assert np.isclose(segs[-1].s_end_m, track_length_m, atol=1e-9), f"Ends at {segs[-1].s_end_m}"
    for i in range(len(segs) - 1):
        assert np.isclose(segs[i].s_end_m, segs[i + 1].s_start_m, atol=1e-9), "Gap or overlap between segments."
    assert np.isclose(sum(s.s_end_m - s.s_start_m for s in segs), track_length_m, atol=1e-9), "Total length mismatch."
    return segs


def resample_clean(
    dist_m: np.ndarray,
    speed_ms: np.ndarray,
    track_len_m: float,
    step_m: float = 5.0,
    min_v: float = 5.0,
    min_coverage_fraction: float = 0.90,
    max_gap_fraction: float = 0.15,
    max_boundary_gap_m: float = 0.0,
) -> Tuple[np.ndarray, np.ndarray, int]:
    if not np.isfinite(track_len_m) or track_len_m <= 0.0:
        raise ValueError("track_len_m must be positive and finite.")
    if not np.isfinite(step_m) or step_m <= 0.0:
        raise ValueError("step_m must be positive and finite.")
    if not np.isfinite(max_boundary_gap_m) or max_boundary_gap_m < 0.0:
        raise ValueError("max_boundary_gap_m must be finite and non-negative.")

    dist_m = np.asarray(dist_m, dtype=np.float64)
    speed_ms = np.asarray(speed_ms, dtype=np.float64)
    if dist_m.ndim != 1 or speed_ms.ndim != 1 or len(dist_m) != len(speed_ms) or len(dist_m) == 0:
        raise ValueError("dist_m and speed_ms must be non-empty 1D arrays of equal length.")

    ok = np.isfinite(dist_m) & np.isfinite(speed_ms) & (dist_m >= 0.0) & (dist_m <= track_len_m)
    d, v = dist_m[ok], speed_ms[ok]
    mov = v >= min_v
    n_rem = int(np.sum(~mov))
    d, v = d[mov], v[mov]
    if len(d) < 2:
        raise ValueError("Insufficient valid samples after stationary-car filter.")

    order = np.argsort(d)
    uniq_d, inv = np.unique(d[order], return_inverse=True)
    uniq_v = np.bincount(inv, weights=v[order]) / np.bincount(inv)

    # Reject unsupported boundary extrapolation (e.g., 5-95m on 100m track)
    start_gap = float(uniq_d[0])
    end_gap = float(track_len_m - uniq_d[-1])
    if start_gap > max_boundary_gap_m + 1e-9 or end_gap > max_boundary_gap_m + 1e-9:
        raise ValueError(
            f"Unsupported boundary extrapolation: observed [{uniq_d[0]:.2f}m, {uniq_d[-1]:.2f}m] "
            f"on [0.00m, {track_len_m:.2f}m] exceeds max_boundary_gap_m={max_boundary_gap_m:.2f}m."
        )

    span = float(uniq_d[-1] - uniq_d[0])
    coverage = span / float(track_len_m)
    if coverage < min_coverage_fraction:
        raise ValueError(
            f"Insufficient spatial coverage: {coverage:.2%} < {min_coverage_fraction:.0%}."
        )
    max_allowed_gap = max(25.0, max_gap_fraction * track_len_m)
    max_internal_gap = float(np.max(np.diff(uniq_d))) if len(uniq_d) > 1 else track_len_m
    if max_internal_gap > max_allowed_gap:
        raise ValueError(f"Excessive telemetry gap: {max_internal_gap:.1f}m > {max_allowed_gap:.1f}m.")

    s_grid = np.arange(0.0, track_len_m, step_m)
    if s_grid.size == 0 or not np.isclose(s_grid[-1], track_len_m):
        s_grid = np.append(s_grid, track_len_m)
    v_grid = np.maximum(np.interp(s_grid, uniq_d, uniq_v), min_v)
    return s_grid, v_grid, n_rem


def decompose_delta(
    dist_a: np.ndarray,
    va: np.ndarray,
    dist_b: np.ndarray,
    vb: np.ndarray,
    corners: Sequence[CornerDef],
    track_len_m: float,
    step_m: float = 5.0,
    sigma_v: float = 0.5,
    max_boundary_gap_m: float = 0.0,
) -> Tuple[float, float, List[SegDelta]]:
    if not np.isfinite(sigma_v) or sigma_v < 0.0:
        raise ValueError("sigma_v must be finite and non-negative.")
    sg, v_a, _ = resample_clean(dist_a, va, track_len_m, step_m, max_boundary_gap_m=max_boundary_gap_m)
    _, v_b, _ = resample_clean(dist_b, vb, track_len_m, step_m, max_boundary_gap_m=max_boundary_gap_m)
    segs = build_segments(corners, track_len_m)

    out, tot_dt, tot_var = [], 0.0, 0.0
    for i, s in enumerate(segs):
        interior = sg[(sg > s.s_start_m + 1e-9) & (sg < s.s_end_m - 1e-9)]
        ss = np.concatenate(([s.s_start_m], interior, [s.s_end_m]))
        sa = np.interp(ss, sg, v_a)
        sb = np.interp(ss, sg, v_b)

        trapz_fn = getattr(np, "trapezoid", None) or np.trapz
        dt = float(trapz_fn(1.0 / sa - 1.0 / sb, ss))
        ds = np.diff(ss)
        va_m, vb_m = 0.5 * (sa[:-1] + sa[1:]), 0.5 * (sb[:-1] + sb[1:])
        var = float(np.sum((ds ** 2) * (sigma_v ** 2) * (1.0 / (va_m ** 4) + 1.0 / (vb_m ** 4))))
        dv = float(sa[-1] - sb[-1])
        co = 0.0
        if s.segment_type == "CORNER" and i + 1 < len(segs) and segs[i + 1].segment_type == "STRAIGHT":
            l_eff = min(segs[i + 1].s_end_m - segs[i + 1].s_start_m, 250.0)
            co = float(-(l_eff / ((0.5 * (sa[-1] + sb[-1])) ** 2)) * dv)
        tot_dt += dt
        tot_var += var
        out.append(SegDelta(s.segment_id, s.segment_type, s.s_start_m, s.s_end_m, dt, float(np.sqrt(var)), dv, co))
    return tot_dt, float(np.sqrt(tot_var)), out


def estimate_observable_longitudinal_ratios(
    speed_ms: np.ndarray,
    accel_ms2: np.ndarray,
    rho_air: float = 1.225,
    min_speed_span_ms: float = 10.0,
    max_condition_number: float = 1e8,
) -> LongitudinalDynamicsResult:
    """
    Estimates mass-normalised (P/m, CdA/m, c_rr*g) on full-throttle straights.
    Enforces numerical rank/conditioning AND physical parameter validity:
      P/m > 0, CdA/m > 0, c_rr*g >= 0.
    Abstains on any rank-deficient, ill-conditioned, or physically invalid fit.
    """
    v = np.asarray(speed_ms, dtype=np.float64)
    a = np.asarray(accel_ms2, dtype=np.float64)
    if v.ndim != 1 or a.ndim != 1 or len(v) != len(a) or len(v) < 3 or not (np.all(np.isfinite(v)) and np.all(np.isfinite(a))):
        return LongitudinalDynamicsResult(abstained=True, abstention_reasons=["INVALID_OR_INSUFFICIENT_SAMPLES"])
    if np.any(v <= 0.0) or not np.isfinite(rho_air) or rho_air <= 0.0:
        return LongitudinalDynamicsResult(abstained=True, abstention_reasons=["NON_POSITIVE_PHYSICAL_INPUT"])

    span = float(np.max(v) - np.min(v))
    X = np.column_stack([1.0 / np.maximum(v, 10.0), -0.5 * rho_air * (v ** 2), -np.ones_like(v)])
    rank = int(np.linalg.matrix_rank(X))
    cond = float(np.linalg.cond(X))

    reasons: List[str] = []
    if rank < 3:
        reasons.append("RANK_DEFICIENT_DESIGN_MATRIX")
    if not np.isfinite(cond) or cond > max_condition_number:
        reasons.append("ILL_CONDITIONED_DESIGN_MATRIX")
    if span < min_speed_span_ms:
        reasons.append("INSUFFICIENT_SPEED_EXCITATION")

    if reasons:
        return LongitudinalDynamicsResult(
            abstained=True, abstention_reasons=reasons,
            matrix_rank=rank, condition_number=cond, speed_span_ms=span,
        )

    theta, _, _, _ = np.linalg.lstsq(X, a, rcond=None)
    p_over_m, cda_over_m, crr_g = float(theta[0]), float(theta[1]), float(theta[2])

    # Physical validity constraints (fixes Audit 3 Defect #3)
    phys_reasons: List[str] = []
    if p_over_m <= 0.0:
        phys_reasons.append("NON_POSITIVE_POWER_TO_MASS")
    if cda_over_m <= 0.0:
        phys_reasons.append("NON_POSITIVE_DRAG_TO_MASS")
    if crr_g < 0.0:
        phys_reasons.append("NEGATIVE_ROLLING_RESISTANCE")
    if phys_reasons:
        return LongitudinalDynamicsResult(
            abstained=True,
            abstention_reasons=["PHYSICALLY_INVALID_PARAMETER_ESTIMATE"] + phys_reasons,
            matrix_rank=rank, condition_number=cond, speed_span_ms=span,
        )

    return LongitudinalDynamicsResult(
        abstained=False, abstention_reasons=[],
        power_to_mass_w_per_kg=p_over_m,
        cda_to_mass_m2_per_kg=cda_over_m,
        crr_g_ms2=crr_g,
        matrix_rank=rank, condition_number=cond, speed_span_ms=span,
    )
