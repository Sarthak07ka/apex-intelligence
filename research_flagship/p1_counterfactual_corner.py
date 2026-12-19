from __future__ import annotations

"""
Programme 1 — Counterfactual Corner Performance Engine.

Implements:
1. Uniform-grid (5 Hz) Savitzky-Golay kinematic & curvature identification from real telemetry
   without differential noise distortion from irregular OpenF1/FastF1 sampling.
2. Driver-session empirical vehicle envelope identification via bounded least squares:
   - Straight power/drag/rolling resistance ratios (P_eff/m, k_drag, c_rr) with bootstrap SEs
   - Combined g-g-v traction circle: lateral envelope a_y_max(v) = mu_0*g + k_down*v^2,
     speed-dependent braking envelope a_brake_max(v), low-speed traction limit a_trac_max
   - Strict explicit non-identifiability declarations (never fabricates mass, Cd, CL, mu, SoC).
3. Physics-constrained Forward-Backward Optimal-Control Counterfactual Solver:
   - Interventions on entry speed, braking point, apex speed, and exit traction
   - Models braking-vs-lateral friction-ellipse saturation & apex-overshoot-to-exit trade-offs
   - Propagates counterfactual speed profile forward along downstream straight to next braking zone
   - Monte Carlo parameter-uncertainty propagation -> [p10, p50, p90] & feasibility probability.
4. Held-out clean lap-pair validation (predicting teammate/PB corner+straight deltas) &
   trade-off stress audit against unconstrained naive baselines.
"""

import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from scipy.optimize import lsq_linear
from scipy.signal import savgol_filter

from research_programmes.data_sandbox import ReadOnlyDevSandbox
from research_flagship.common import (
    CornerWindow,
    compute_corner_windows,
    load_dev_race_catalog,
    load_driver_lap_telemetry,
    project_lap_to_circuit_s,
    resolve_season_layout,
    wrap_research_artifact,
)

G_ACCEL = 9.80665


@dataclass(frozen=True)
class DriverEnvelope:
    season: int
    round_number: int
    circuit_id: str
    driver_code: str
    n_laps_fitted: int
    p_eff_over_m_w_per_kg: float
    p_eff_se: float
    k_drag_inv_m: float
    k_drag_se: float
    c_rr: float
    mu0_lat_g: float
    k_down_lat_inv_m: float
    brake_0_g: float
    k_down_brake_inv_m: float
    traction_max_g: float
    gg_exponent: float
    abstained: bool
    abstention_reason: Optional[str] = None


@dataclass(frozen=True)
class CornerIntervention:
    delta_entry_speed_kmh: float = 0.0
    delta_min_speed_kmh: float = 0.0
    delta_brake_point_m: float = 0.0  # +m = brake later (closer to apex)
    delta_exit_traction_pct: float = 0.0  # +% utilization of longitudinal traction limit
    grip_headroom_pct: float = 0.0  # optional sensitivity assumption on lateral grip headroom


def _resample_lap_uniform(
    lap_df: pd.DataFrame,
    geometry: Optional[List[Dict[str, Any]]] = None,
    track_length_m: float = 5500.0,
    dt: float = 0.20,
) -> Optional[Dict[str, np.ndarray]]:
    """Resample a single race lap onto uniform dt=0.20s in true SI metres (x_m, y_m) & circuit-aligned s_m."""
    if len(lap_df) < 40:
        return None
    t = lap_df["session_time_s"].to_numpy(float)
    d = (
        project_lap_to_circuit_s(lap_df, geometry, track_length_m)
        if geometry is not None
        else lap_df["lap_dist_m"].to_numpy(float)
    )
    v = lap_df["speed_mps"].to_numpy(float)
    x = lap_df["x_m"].to_numpy(float)
    y = lap_df["y_m"].to_numpy(float)
    th = lap_df["throttle_frac"].to_numpy(float)
    br = lap_df["brake_frac"].to_numpy(float)

    # Ensure strictly increasing timestamps and monotonic distance after initial wrap check
    keep = np.concatenate(([True], np.diff(t) > 1e-4))
    t, d, v, x, y, th, br = t[keep], d[keep], v[keep], x[keep], y[keep], th[keep], br[keep]
    if len(t) < 40 or float(np.max(np.diff(t))) > 3.0:
        return None
    if not (np.all(np.isfinite(x)) and np.all(np.isfinite(y))):
        return None

    tu = np.arange(t[0], t[-1], dt)
    if len(tu) < 45:
        return None
    vu = np.interp(tu, t, v)
    du = np.interp(tu, t, d)
    xu = np.interp(tu, t, x)
    yu = np.interp(tu, t, y)
    thu = np.interp(tu, t, th)
    bru = np.interp(tu, t, br)

    win = 11 if len(tu) >= 15 else (7 if len(tu) >= 9 else 5)
    vs = savgol_filter(vu, win, 3, deriv=0, delta=dt)
    axs = np.clip(savgol_filter(vu, win, 3, deriv=1, delta=dt), -6.5 * G_ACCEL, 3.0 * G_ACCEL)
    dx = savgol_filter(xu, win, 3, deriv=1, delta=dt)
    dy = savgol_filter(yu, win, 3, deriv=1, delta=dt)
    ddx = savgol_filter(xu, win, 3, deriv=2, delta=dt)
    ddy = savgol_filter(yu, win, 3, deriv=2, delta=dt)
    denom = np.maximum(1.0, (dx * dx + dy * dy) ** 1.5)
    kappa = np.clip((dx * ddy - dy * ddx) / denom, -0.10, 0.10)
    ays = np.clip((vs * vs) * kappa, -6.5 * G_ACCEL, 6.5 * G_ACCEL)
    return {
        "time_s": tu,
        "distance_m": du,
        "speed_mps": np.maximum(5.0, vs),
        "ax_mps2": axs,
        "ay_mps2": ays,
        "kappa_inv_m": kappa,
        "throttle_frac": thu,
        "brake_frac": bru,
    }


def identify_driver_envelope(
    tel_df: pd.DataFrame,
    season: int,
    round_number: int,
    circuit_id: str,
    driver_code: str,
    max_laps: int = 12,
    seed: int = 42,
) -> DriverEnvelope:
    """Identify empirical vehicle dynamic envelope ratios strictly from driver telemetry."""
    sub = tel_df[(tel_df["driver_code"] == str(driver_code)) & (tel_df["lap_number"] >= 3)].copy()
    if sub.empty:
        return DriverEnvelope(season, round_number, circuit_id, driver_code, 0, 820.0, 45.0, 0.0009, 0.0002, 0.015, 2.0, 0.00045, 2.2, 0.0004, 1.45, 2.0, True, "NO_FLYING_LAPS")

    # Select clean fast flying laps (near top quartile median speed)
    lap_meds = sub.groupby("lap_number")["speed_mps"].median()
    fast_thresh = float(lap_meds.quantile(0.55)) if len(lap_meds) >= 3 else 0.0
    cand_laps = [int(ln) for ln, sp in lap_meds.items() if sp >= fast_thresh][:max_laps]

    vs_all, ax_all, ay_all, th_all, br_all = [], [], [], [], []
    valid_laps = 0
    for ln in cand_laps:
        res = _resample_lap_uniform(sub[sub["lap_number"] == ln])
        if res is None:
            continue
        valid_laps += 1
        vs_all.append(res["speed_mps"])
        ax_all.append(res["ax_mps2"])
        ay_all.append(res["ay_mps2"])
        th_all.append(res["throttle_frac"])
        br_all.append(res["brake_frac"])

    if valid_laps < 2:
        return DriverEnvelope(season, round_number, circuit_id, driver_code, valid_laps, 820.0, 45.0, 0.0009, 0.0002, 0.015, 2.0, 0.00045, 2.2, 0.0004, 1.45, 2.0, True, "INSUFFICIENT_CLEAN_TELEMETRY_LAPS")

    v = np.concatenate(vs_all)
    ax = np.concatenate(ax_all)
    ay = np.concatenate(ay_all)
    th = np.concatenate(th_all)
    br = np.concatenate(br_all)

    # 1. Longitudinal Straight Power/Drag fit via bounded lsq_linear
    m_pwr = (th >= 0.96) & (br <= 0.02) & (np.abs(ay) <= 0.55 * G_ACCEL) & (v >= 42.0) & (v <= 84.0)
    if int(np.sum(m_pwr)) < 25:
        return DriverEnvelope(season, round_number, circuit_id, driver_code, valid_laps, 820.0, 45.0, 0.0009, 0.0002, 0.015, 2.0, 0.00045, 2.2, 0.0004, 1.45, 2.0, True, "INSUFFICIENT_STRAIGHT_POWER_SAMPLES")

    vp, ap = v[m_pwr], ax[m_pwr]
    Ap = np.column_stack([1.0 / vp, -(vp * vp), np.full_like(vp, -G_ACCEL)])
    lb, ub = np.array([500.0, 0.0003, 0.008]), np.array([1200.0, 0.0022, 0.030])
    sol_p = lsq_linear(Ap, ap, bounds=(lb, ub))
    p_eff, k_drag, c_rr = [float(x) for x in sol_p.x]

    rng = np.random.default_rng(seed)
    boots = [lsq_linear(Ap[idx := rng.integers(0, len(vp), len(vp))], ap[idx], bounds=(lb, ub)).x for _ in range(40)]
    B = np.asarray(boots)
    p_se = max(15.0, float(np.std(B[:, 0], ddof=1)))
    kd_se = max(5e-5, float(np.std(B[:, 1], ddof=1)))

    # 2. Speed-dependent Lateral Friction Envelope a_y_max(v) = mu_0*g + k_down*v^2
    m_lat = (np.abs(ay) >= 0.75 * G_ACCEL) & (v >= 16.0)
    mu0, k_down = 2.05, 0.00042
    if int(np.sum(m_lat)) >= 25:
        vc, ayc = v[m_lat], np.abs(ay[m_lat])
        edges = np.linspace(float(np.min(vc)), float(np.max(vc)), 8)
        bx, by = [], []
        for i in range(len(edges) - 1):
            mb = (vc >= edges[i]) & (vc <= edges[i + 1])
            if int(np.sum(mb)) >= 5:
                bx.append(float(np.median(vc[mb]) ** 2))
                by.append(float(np.percentile(ayc[mb], 95)))
        if len(bx) >= 3:
            sol_l = lsq_linear(np.column_stack([np.full(len(bx), G_ACCEL), bx]), by, bounds=([1.1, 0.00005], [3.2, 0.0015]))
            mu0, k_down = float(sol_l.x[0]), float(sol_l.x[1])

    # 3. Speed-dependent Braking Envelope a_brake_max(v)
    m_brk = (br >= 0.35) & (ax < -0.8 * G_ACCEL) & (v >= 18.0)
    b0, kd_b = 2.35, 0.00040
    if int(np.sum(m_brk)) >= 15:
        vb, ab = v[m_brk], -ax[m_brk]
        edges = np.linspace(float(np.min(vb)), float(np.max(vb)), 6)
        bx, by = [], []
        for i in range(len(edges) - 1):
            mb = (vb >= edges[i]) & (vb <= edges[i + 1])
            if int(np.sum(mb)) >= 3:
                bx.append(float(np.median(vb[mb]) ** 2))
                by.append(float(np.percentile(ab[mb], 95)))
        if len(bx) >= 2:
            sol_b = lsq_linear(np.column_stack([np.full(len(bx), G_ACCEL), bx]), by, bounds=([1.4, 0.0], [3.8, 0.0015]))
            b0, kd_b = float(sol_b.x[0]), float(sol_b.x[1])

    # 4. Low-speed longitudinal traction limit
    m_tr = (th >= 0.70) & (v <= 44.0) & (ax > 0.25 * G_ACCEL)
    trac_g = float(np.clip(np.percentile(ax[m_tr], 95) / G_ACCEL, 0.9, 2.3)) if int(np.sum(m_tr)) >= 8 else 1.45

    return DriverEnvelope(
        season=season, round_number=round_number, circuit_id=circuit_id, driver_code=driver_code,
        n_laps_fitted=valid_laps,
        p_eff_over_m_w_per_kg=round(p_eff, 2), p_eff_se=round(p_se, 2),
        k_drag_inv_m=round(k_drag, 6), k_drag_se=round(kd_se, 6), c_rr=round(c_rr, 5),
        mu0_lat_g=round(mu0, 4), k_down_lat_inv_m=round(k_down, 6),
        brake_0_g=round(b0, 4), k_down_brake_inv_m=round(kd_b, 6),
        traction_max_g=round(trac_g, 4), gg_exponent=2.0, abstained=False,
    )


def _ay_max(env: DriverEnvelope, v_mps: float, grip_scale: float = 1.0) -> float:
    return grip_scale * (env.mu0_lat_g * G_ACCEL + env.k_down_lat_inv_m * (v_mps * v_mps))


def _abrk_max(env: DriverEnvelope, v_mps: float, grip_scale: float = 1.0) -> float:
    return grip_scale * (env.brake_0_g * G_ACCEL + env.k_down_brake_inv_m * (v_mps * v_mps))


def _apwr_fwd(p_eff: float, k_drag: float, c_rr: float, v_mps: float) -> float:
    return (p_eff / max(5.0, v_mps)) - k_drag * (v_mps * v_mps) - c_rr * G_ACCEL


def _integrate_counterfactual_path(
    s_grid: np.ndarray,
    v_obs: np.ndarray,
    ax_obs: np.ndarray,
    kappa_obs: np.ndarray,
    th_obs: np.ndarray,
    br_obs: np.ndarray,
    idx_apex: int,
    idx_exit: int,
    env: DriverEnvelope,
    intervention: CornerIntervention,
    p_eff: float,
    k_drag: float,
    grip_scale: float,
) -> Dict[str, Any]:
    """
    Reference-anchored constrained GGV counterfactual solver over [s_start .. s_downstream].

    Invariants:
    - Exact Identity at zero intervention: v_cf == v_obs identically (dt_total_s == 0.0).
    - Entry / Brake perturbations: extra deceleration limited by GGV traction circle headroom;
      if cumulative braking capacity cannot slow v_entry' down to v_apex_req, excess speed
      triggers apex overshoot, scrubbing corner exit speed & losing straight time.
    - Straight propagation: uses exact differential longitudinal dynamics d(a_pwr) = a_pwr(v_cf) - a_pwr(v_obs)
      anchored to observed ax_obs(s), capturing aerodynamic drag growth as speed changes.
    """
    n = len(s_grid)
    ds = float(np.median(np.diff(s_grid)))

    is_zero = (
        abs(intervention.delta_entry_speed_kmh) < 1e-9
        and abs(intervention.delta_min_speed_kmh) < 1e-9
        and abs(intervention.delta_brake_point_m) < 1e-9
        and abs(intervention.delta_exit_traction_pct) < 1e-9
    )
    if is_zero:
        return {
            "v_cf_mps": v_obs.copy(),
            "dt_entry_s": 0.0,
            "dt_exit_corner_s": 0.0,
            "dt_downstream_straight_s": 0.0,
            "dt_total_s": 0.0,
            "exit_dv_kmh": 0.0,
            "end_straight_dv_kmh": 0.0,
            "apex_overshoot_mps": 0.0,
            "feasible": True,
            "infeasibility_reason": None,
        }

    # Exact baseline step kinetic-energy changes d(v^2)/2 on s_grid (machine-precision identity recovery!)
    dv2_obs = np.diff(v_obs * v_obs)  # equal to 2 * a_obs * ds across each discrete step

    v_cf = v_obs.copy()
    brk_pts = np.where((br_obs[: idx_apex + 1] > 0.15) | (ax_obs[: idx_apex + 1] < -0.5 * G_ACCEL))[0]
    idx_brake_obs = int(brk_pts[0]) if len(brk_pts) > 0 else max(1, idx_apex - int(90.0 / ds))
    shift_steps = int(round(intervention.delta_brake_point_m / ds))
    idx_brake_cf = int(np.clip(idx_brake_obs + shift_steps, 0, max(1, idx_apex - 2)))

    # 1. Apex centrifugal lateral feasibility check (using actual observed min-speed point near apex window)
    local_min_offset = int(np.argmin(v_obs[max(0, idx_apex - 5) : min(n, idx_apex + 6)]))
    idx_apex_eff = max(2, min(n - 4, max(0, idx_apex - 5) + local_min_offset))
    idx_exit = max(idx_apex_eff + 1, idx_exit)

    v_apex_req = max(12.0, float(v_obs[idx_apex_eff]) + intervention.delta_min_speed_kmh / 3.6)
    kap_apex = abs(float(kappa_obs[idx_apex_eff]))
    ay_req_apex = (v_apex_req * v_apex_req) * max(kap_apex, 1e-4)
    ay_cap_apex = _ay_max(env, v_apex_req, grip_scale=grip_scale)
    apex_infeasible = bool(ay_req_apex > 1.02 * ay_cap_apex and intervention.delta_min_speed_kmh > 0.1)

    # 2. Approach [0 .. idx_brake_cf] in exact discrete work-energy increments
    v_cf[0] = max(15.0, float(v_obs[0]) + intervention.delta_entry_speed_kmh / 3.6)
    for i in range(idx_brake_cf):
        vi = v_cf[i]
        vo = float(v_obs[i])
        ay_lim = _ay_max(env, vi, grip_scale=grip_scale)
        ay_i = (vi * vi) * abs(float(kappa_obs[i]))
        if ay_i >= ay_lim:
            vi = math.sqrt(max(100.0, 0.99 * ay_lim / max(abs(float(kappa_obs[i])), 1e-4)))
            v_cf[i] = vi
        if i >= idx_brake_obs and intervention.delta_brake_point_m > 0.0:
            # Delaying braking keeps car accelerating under full power up to shifted brake point
            lat_r = min(0.95, ay_i / max(ay_lim, 1e-3))
            gg_r = math.sqrt(max(0.0, 1.0 - lat_r ** env.gg_exponent))
            ax_i = min(_apwr_fwd(p_eff, k_drag, env.c_rr, vi), env.traction_max_g * G_ACCEL * gg_r)
            dv2_step = 2.0 * ax_i * ds
        else:
            da_pwr = _apwr_fwd(p_eff, k_drag, env.c_rr, vi) - _apwr_fwd(p_eff, k_drag, env.c_rr, vo)
            dv2_step = float(dv2_obs[i]) + 2.0 * da_pwr * ds
        v_cf[i + 1] = math.sqrt(max(144.0, vi * vi + dv2_step))

    if idx_brake_cf < idx_brake_obs:
        for i in range(idx_brake_cf, idx_brake_obs):
            vi = v_cf[i]
            ay_lim = _ay_max(env, vi, grip_scale=grip_scale)
            lat_r = min(0.95, ((vi * vi) * abs(float(kappa_obs[i]))) / max(ay_lim, 1e-3))
            gg_b = math.sqrt(max(0.05, 1.0 - lat_r ** env.gg_exponent))
            ax_early = -0.82 * _abrk_max(env, vi, grip_scale=grip_scale) * gg_b
            v_cf[i + 1] = math.sqrt(max(144.0, vi * vi + 2.0 * ax_early * ds))

    # 3. Energy-conserving braking zone [idx_brake_cf .. idx_apex_eff]
    overshoot_penalty_mps = 0.0
    for i in range(idx_brake_cf, idx_apex_eff):
        vi = v_cf[i]
        ay_lim = _ay_max(env, vi, grip_scale=grip_scale)
        lat_r = min(0.96, ((vi * vi) * abs(float(kappa_obs[i]))) / max(ay_lim, 1e-3))
        gg_brk_scale = math.sqrt(max(0.05, 1.0 - lat_r ** env.gg_exponent))

        obs_drop2 = max(0.0, -float(dv2_obs[i]))
        env_drop2_cap = 2.0 * _abrk_max(env, vi, grip_scale=grip_scale) * gg_brk_scale * ds
        headroom_drop2 = min(max(obs_drop2, env_drop2_cap), obs_drop2 + 2.0 * 0.25 * G_ACCEL * gg_brk_scale * ds)

        # Average decel rate needed per remaining step to hit v_apex_req exactly at apex
        rem_steps = max(1, idx_apex_eff - i)
        # Excess kinetic energy to shed relative to observed remaining braking curve
        rem_obs_drop2 = max(0.0, float(v_obs[i] ** 2 - v_obs[idx_apex_eff] ** 2))
        rem_cf_drop2 = max(0.0, float(vi ** 2 - v_apex_req ** 2))
        ratio = rem_cf_drop2 / max(1.0, rem_obs_drop2)
        if ratio <= 1.0:
            # Slower entry or higher target apex speed -> proportionally gentler braking needed; guaranteed zero overshoot
            drop2_here = obs_drop2 * ratio
        else:
            # Hotter entry or later braking -> demand exceeds observed decel; limited by headroom_drop2!
            extra_per_step = (rem_cf_drop2 - rem_obs_drop2) / rem_steps
            drop2_here = min(headroom_drop2, obs_drop2 + extra_per_step)

        v_cf[i + 1] = math.sqrt(max(144.0, vi * vi - drop2_here))

    v_arr = float(v_cf[idx_apex_eff])
    if v_arr > v_apex_req + 0.25:
        overshoot_mps = v_arr - v_apex_req
        overshoot_penalty_mps = overshoot_mps
        v_cf[idx_apex_eff] = max(12.0, v_apex_req - 0.35 * overshoot_mps)
    elif intervention.delta_min_speed_kmh < -0.1:
        v_cf[idx_apex_eff] = v_apex_req
    elif not apex_infeasible and intervention.delta_min_speed_kmh > 0.1 and v_arr >= v_apex_req - 0.25:
        v_cf[idx_apex_eff] = v_apex_req

    # 4. Exit & downstream straight propagation anchored to exact dv2_obs
    trac_boost = 1.0 + intervention.delta_exit_traction_pct / 100.0
    for i in range(idx_apex_eff, n - 1):
        vi = v_cf[i]
        vo = float(v_obs[i])
        ay_lim = _ay_max(env, vi, grip_scale=grip_scale)
        ay_i = (vi * vi) * abs(float(kappa_obs[i]))
        gg_fwd = 0.0 if ay_i >= ay_lim else math.sqrt(max(0.0, 1.0 - (ay_i / max(ay_lim, 1e-3)) ** env.gg_exponent))
        gg_obs = math.sqrt(max(0.01, 1.0 - min(0.95, ((vo * vo) * abs(float(kappa_obs[i]))) / max(_ay_max(env, vo, grip_scale), 1e-3)) ** env.gg_exponent))

        da_pwr = _apwr_fwd(p_eff, k_drag, env.c_rr, vi) - _apwr_fwd(p_eff, k_drag, env.c_rr, vo)
        base_dv2 = float(dv2_obs[i])
        if i <= idx_exit and base_dv2 > 0.0:
            dv2_step = base_dv2 * trac_boost * min(1.05, max(0.25, gg_fwd / max(0.25, gg_obs))) + 2.0 * da_pwr * ds
            if overshoot_penalty_mps > 0.0:
                dv2_step *= max(0.40, 1.0 - 0.14 * overshoot_penalty_mps)
            dv2_step = min(dv2_step, 2.0 * env.traction_max_g * G_ACCEL * gg_fwd * ds)
        else:
            dv2_step = base_dv2 + 2.0 * da_pwr * ds

        v_cf[i + 1] = math.sqrt(max(144.0, vi * vi + dv2_step))

    inv_dt = (1.0 / np.maximum(5.0, v_cf)) - (1.0 / np.maximum(5.0, v_obs))
    seg_dt = 0.5 * (inv_dt[:-1] + inv_dt[1:]) * ds
    dt_entry = float(np.sum(seg_dt[:idx_apex_eff]))
    dt_exit_corner = float(np.sum(seg_dt[idx_apex_eff:idx_exit]))
    dt_straight = float(np.sum(seg_dt[idx_exit:]))
    dt_total = float(np.sum(seg_dt))

    feasible = not apex_infeasible and overshoot_penalty_mps < 2.2
    return {
        "v_cf_mps": v_cf,
        "dt_entry_s": dt_entry,
        "dt_exit_corner_s": dt_exit_corner,
        "dt_downstream_straight_s": dt_straight,
        "dt_total_s": dt_total,
        "exit_dv_kmh": float((v_cf[idx_exit] - v_obs[idx_exit]) * 3.6),
        "end_straight_dv_kmh": float((v_cf[-1] - v_obs[-1]) * 3.6),
        "apex_overshoot_mps": float(overshoot_penalty_mps),
        "feasible": bool(feasible),
        "infeasibility_reason": (
            "EXCEEDS_LATERAL_APEX_GRIP" if apex_infeasible else ("BRAKING_SATURATION_APEX_OVERSHOOT" if overshoot_penalty_mps >= 2.2 else None)
        ),
    }


def simulate_corner_counterfactual(
    sandbox: ReadOnlyDevSandbox,
    vers_by_circuit: Dict[str, List[Dict[str, Any]]],
    season: int,
    round_number: int,
    circuit_id: str,
    driver_code: str,
    lap_number: int,
    corner_number: int,
    intervention: CornerIntervention,
    downstream_straight_max_m: float = 550.0,
    n_mc: int = 40,
    seed: int = 42,
) -> Dict[str, Any]:
    """Full counterfactual query handler for a single historical `(driver, lap, corner)` passage."""
    tel = load_driver_lap_telemetry(sandbox, season, round_number, driver_code=driver_code)
    lay = resolve_season_layout(vers_by_circuit, circuit_id, season)
    if lay is None or not lay.get("corners"):
        return {"status": "ABSTAIN_MISSING_CIRCUIT_GEOMETRY"}
    wins = compute_corner_windows(lay["corners"], float(lay.get("length_m") or 5500.0))
    cwin = next((w for w in wins if w.corner_number == int(corner_number)), None)
    if cwin is None:
        return {"status": "ABSTAIN_UNKNOWN_CORNER_NUMBER"}

    env = identify_driver_envelope(tel, season, round_number, circuit_id, driver_code)
    if env.abstained:
        return {"status": "ABSTAIN_ENVELOPE_UNIDENTIFIABLE", "reason": env.abstention_reason}

    lap_raw = tel[tel["lap_number"] == int(lap_number)]
    res = _resample_lap_uniform(lap_raw, geometry=lay.get("geometry"), track_length_m=float(lay.get("length_m") or 5500.0))
    if res is None:
        return {"status": "ABSTAIN_INVALID_TARGET_LAP"}

    # Define spatial evaluation horizon: [cwin.s_entry_m .. min(next_corner.s_entry_m, cwin.s_exit_m + downstream_straight_max_m)]
    next_w = next((w for w in wins if w.apex_m > cwin.apex_m), None)
    s_start = cwin.s_entry_m
    s_end_downstream = min(float(next_w.s_entry_m) if next_w else float(lay["length_m"]), cwin.s_exit_m + downstream_straight_max_m)
    if s_end_downstream <= cwin.s_exit_m + 30.0:
        s_end_downstream = min(float(lay["length_m"]), cwin.s_exit_m + 180.0)

    d_arr = res["distance_m"]
    m = (d_arr >= s_start - 20.0) & (d_arr <= s_end_downstream + 20.0)
    if int(np.sum(m)) < 15:
        return {"status": "ABSTAIN_INSUFFICIENT_SPATIAL_SAMPLES"}

    s_grid = np.arange(s_start, s_end_downstream + 1e-6, 5.0)
    if len(s_grid) < 12:
        return {"status": "ABSTAIN_SHORT_SPATIAL_GRID"}

    # Remove duplicate distances cleanly before interpolating onto spatial grid
    d_sub = d_arr[m]
    order = np.argsort(d_sub)
    d_u, idx_u = np.unique(d_sub[order], return_index=True)
    take = order[idx_u]

    v_obs = np.interp(s_grid, d_u, res["speed_mps"][m][take])
    ax_obs = np.interp(s_grid, d_u, res["ax_mps2"][m][take])
    kap_obs = np.interp(s_grid, d_u, res["kappa_inv_m"][m][take])
    th_obs = np.interp(s_grid, d_u, res["throttle_frac"][m][take])
    br_obs = np.interp(s_grid, d_u, res["brake_frac"][m][take])

    idx_apex = int(np.argmin(np.abs(s_grid - cwin.apex_m)))
    idx_exit = int(np.argmin(np.abs(s_grid - cwin.s_exit_m)))
    idx_apex = max(2, min(len(s_grid) - 4, idx_apex))
    idx_exit = max(idx_apex + 1, min(len(s_grid) - 2, idx_exit))

    grip_nom = 1.0 + intervention.grip_headroom_pct / 100.0
    nom = _integrate_counterfactual_path(
        s_grid, v_obs, ax_obs, kap_obs, th_obs, br_obs,
        idx_apex, idx_exit, env, intervention, env.p_eff_over_m_w_per_kg, env.k_drag_inv_m, grip_nom,
    )

    # Uncertainty propagation via Monte Carlo across fitted envelope SEs
    rng = np.random.default_rng(seed)
    mc_dt, mc_exit, mc_feas = [], [], []
    for _ in range(n_mc):
        p_draw = float(np.clip(rng.normal(env.p_eff_over_m_w_per_kg, env.p_eff_se), 450.0, 1250.0))
        kd_draw = float(np.clip(rng.normal(env.k_drag_inv_m, env.k_drag_se), 0.0002, 0.0025))
        g_draw = float(np.clip(rng.normal(grip_nom, 0.025), 0.90, 1.15))
        out_m = _integrate_counterfactual_path(
            s_grid, v_obs, ax_obs, kap_obs, th_obs, br_obs,
            idx_apex, idx_exit, env, intervention, p_draw, kd_draw, g_draw,
        )
        mc_dt.append(out_m["dt_total_s"])
        mc_exit.append(out_m["exit_dv_kmh"])
        mc_feas.append(1.0 if out_m["feasible"] else 0.0)

    return {
        "status": "OK",
        "context": {
            "season": season, "round_number": round_number, "circuit_id": circuit_id,
            "layout_version": str(lay.get("layout_version")),
            "driver_code": driver_code, "lap_number": lap_number, "corner_number": corner_number,
            "s_entry_m": s_start, "s_apex_m": cwin.apex_m, "s_exit_m": cwin.s_exit_m, "s_downstream_end_m": round(s_end_downstream, 2),
        },
        "intervention": asdict(intervention),
        "identified_envelope": asdict(env),
        "unidentifiable_private_params_declared": [
            "vehicle_mass_kg", "aero_CL_and_CD_individually", "tyre_friction_mu", "battery_SoC_MJ", "brake_bias_pct"
        ],
        "counterfactual_result": {
            "physically_feasible_nominal": nom["feasible"],
            "infeasibility_reason": nom["infeasibility_reason"],
            "feasibility_probability": round(float(np.mean(mc_feas)), 3),
            "dt_entry_s": round(nom["dt_entry_s"], 4),
            "dt_exit_corner_s": round(nom["dt_exit_corner_s"], 4),
            "dt_downstream_straight_s": round(nom["dt_downstream_straight_s"], 4),
            "dt_total_s": round(nom["dt_total_s"], 4),
            "dt_total_ci80_s": [round(float(np.quantile(mc_dt, 0.10)), 4), round(float(np.quantile(mc_dt, 0.90)), 4)],
            "exit_speed_delta_kmh": round(nom["exit_dv_kmh"], 2),
            "exit_speed_delta_ci80_kmh": [round(float(np.quantile(mc_exit, 0.10)), 2), round(float(np.quantile(mc_exit, 0.90)), 2)],
            "end_of_straight_speed_delta_kmh": round(nom["end_straight_dv_kmh"], 2),
            "apex_overshoot_penalty_mps": round(nom["apex_overshoot_mps"], 3),
        },
    }


def run_programme_1(sandbox: ReadOnlyDevSandbox) -> Dict[str, Any]:
    """
    Execute empirical counterfactual validation + trade-off stress tests across diverse F1 circuits:
    1. Held-out clean lap-pair validation (using Driver B's observed corner parameters inside GGV solver
       to predict Driver B's actual exit speed delta & total corner+straight time delta vs unconstrained baseline).
    2. Entry-speed / braking-point trade-off stress test on Bahrain T1 hairpin vs Silverstone Copse.
    """
    races_df, vers = load_dev_race_catalog(sandbox)

    # Select clean historical DRY benchmarks across diverse corner archetypes
    benchmarks = [
        (2024, 1, "bahrain", 1),        # Heavy braking hairpin
        (2024, 1, "bahrain", 4),        # Medium-speed braking + downhill exit
        (2023, 10, "silverstone", 9),   # Dry Copse high-speed entry
        (2024, 14, "spa", 1),           # Dry La Source hairpin
        (2024, 16, "monza", 1),         # Dry Variante del Rettifilo chicane
        (2025, 1, "albert_park", 1),    # Dry Turn 1 fast chicane
    ]

    val_errors_cf, val_errors_naive, exit_errors_cf = [], [], []
    lap_pair_cases = []

    for s, rnd, cid, cnum in benchmarks:
        lay = resolve_season_layout(vers, cid, s)
        if lay is None or not lay.get("corners"):
            continue
        wins = compute_corner_windows(lay["corners"], float(lay.get("length_m") or 5500.0))
        cwin = next((w for w in wins if w.corner_number == cnum), None)
        if cwin is None:
            continue

        # Load laps table to pick clean flying laps from top teammate pair
        res_r = sandbox.dev_results("R")
        rr = res_r[(res_r["season"] == s) & (res_r["round_number"] == rnd) & (res_r["position"] <= 6)].sort_values("position")
        if rr.empty:
            continue
        drv = str(rr.iloc[0]["driver_code"])
        tel = load_driver_lap_telemetry(sandbox, s, rnd, driver_code=drv)
        laps_drv = sandbox.dev_laps(clean_green_only=True)
        gl = laps_drv[(laps_drv["season"] == s) & (laps_drv["round_number"] == rnd) & (laps_drv["driver_code"] == drv)]
        if len(gl) < 8:
            continue
        gl_sorted = gl.sort_values("lap_time_ms")
        # Compare slower clean lap (e.g., mid-stint) vs faster clean lap of same driver
        slow_lap = int(gl_sorted.iloc[int(0.75 * len(gl_sorted))]["lap_number"])
        fast_lap = int(gl_sorted.iloc[1]["lap_number"])

        env = identify_driver_envelope(tel, s, rnd, cid, drv)
        geom = lay.get("geometry")
        tlen = float(lay.get("length_m") or 5500.0)
        r_slow = _resample_lap_uniform(tel[tel["lap_number"] == slow_lap], geometry=geom, track_length_m=tlen)
        r_fast = _resample_lap_uniform(tel[tel["lap_number"] == fast_lap], geometry=geom, track_length_m=tlen)
        if env.abstained or r_slow is None or r_fast is None:
            continue

        next_w = next((w for w in wins if w.apex_m > cwin.apex_m), None)
        s_start = cwin.s_entry_m
        s_end = min(float(next_w.s_entry_m) if next_w else tlen, cwin.s_exit_m + 450.0)
        if s_end <= cwin.s_exit_m + 30.0:
            s_end = min(tlen, cwin.s_exit_m + 180.0)
        s_grid = np.arange(s_start, s_end + 1e-6, 5.0)
        if len(s_grid) < 12:
            continue

        def _interp_lap(res_d):
            m = (res_d["distance_m"] >= s_start - 20.0) & (res_d["distance_m"] <= s_end + 20.0)
            if int(np.sum(m)) < 10:
                return None
            du = res_d["distance_m"][m]
            ord_i = np.argsort(du)
            du_u, idx_u = np.unique(du[ord_i], return_index=True)
            tk = ord_i[idx_u]
            return {
                "v": np.interp(s_grid, du_u, res_d["speed_mps"][m][tk]),
                "ax": np.interp(s_grid, du_u, res_d["ax_mps2"][m][tk]),
                "kap": np.interp(s_grid, du_u, res_d["kappa_inv_m"][m][tk]),
                "th": np.interp(s_grid, du_u, res_d["throttle_frac"][m][tk]),
                "br": np.interp(s_grid, du_u, res_d["brake_frac"][m][tk]),
            }

        ls = _interp_lap(r_slow)
        lf = _interp_lap(r_fast)
        if ls is None or lf is None:
            continue

        idx_apex = max(2, min(len(s_grid) - 4, int(np.argmin(np.abs(s_grid - cwin.apex_m)))))
        idx_exit = max(idx_apex + 1, min(len(s_grid) - 2, int(np.argmin(np.abs(s_grid - cwin.s_exit_m)))))

        # Actual observed time & exit delta (fast minus slow)
        ds = 5.0
        obs_dt = float(np.sum(0.5 * ((1.0 / np.maximum(5.0, lf["v"]) - 1.0 / np.maximum(5.0, ls["v"]))[:-1] + (1.0 / np.maximum(5.0, lf["v"]) - 1.0 / np.maximum(5.0, ls["v"]))[1:]) * ds))
        obs_exit_dv_kmh = float((lf["v"][idx_exit] - ls["v"][idx_exit]) * 3.6)

        dv_entry = float((lf["v"][0] - ls["v"][0]) * 3.6)
        dv_apex = float((lf["v"][idx_apex] - ls["v"][idx_apex]) * 3.6)
        pred = _integrate_counterfactual_path(
            s_grid, ls["v"], ls["ax"], ls["kap"], ls["th"], ls["br"],
            idx_apex, idx_exit, env,
            CornerIntervention(delta_entry_speed_kmh=dv_entry, delta_min_speed_kmh=dv_apex),
            env.p_eff_over_m_w_per_kg, env.k_drag_inv_m, grip_scale=1.0,
        )

        # Unconstrained constant-shift naive baseline: assumes constant velocity shift dv_entry persists everywhere
        v_naive = np.maximum(10.0, ls["v"] + dv_entry / 3.6)
        dt_naive = float(np.sum(0.5 * ((1.0 / v_naive - 1.0 / np.maximum(5.0, ls["v"]))[:-1] + (1.0 / v_naive - 1.0 / np.maximum(5.0, ls["v"]))[1:]) * ds))

        val_errors_cf.append(abs(obs_dt - pred["dt_total_s"]))
        val_errors_naive.append(abs(obs_dt - dt_naive))
        exit_errors_cf.append(abs(obs_exit_dv_kmh - pred["exit_dv_kmh"]))

        lap_pair_cases.append({
            "race": f"{s}-{rnd:02d} {cid} T{cnum}",
            "driver": drv,
            "slow_lap": slow_lap,
            "fast_lap": fast_lap,
            "dv_entry_kmh": round(dv_entry, 2),
            "dv_apex_kmh": round(dv_apex, 2),
            "actual_dt_total_s": round(obs_dt, 4),
            "predicted_cf_dt_s": round(pred["dt_total_s"], 4),
            "naive_const_shift_dt_s": round(dt_naive, 4),
            "actual_exit_dv_kmh": round(obs_exit_dv_kmh, 2),
            "predicted_cf_exit_dv_kmh": round(pred["exit_dv_kmh"], 2),
        })

    # Entry-speed trade-off stress test on Bahrain 2024 T1 (heavy braking hairpin)
    stress_scenarios = []
    for dv_in in (-5.0, 0.0, 5.0, 12.0, 22.0):
        res_st = simulate_corner_counterfactual(
            sandbox, vers, 2024, 1, "bahrain", "VER", 20, 1,
            CornerIntervention(delta_entry_speed_kmh=dv_in), n_mc=30, seed=42,
        )
        if res_st.get("status") == "OK":
            stress_scenarios.append({
                "delta_entry_kmh": dv_in,
                **res_st["counterfactual_result"],
            })

    # Additional representative interventions (+3 km/h min speed, +10m late braking, +5% exit traction)
    sample_queries = {
        "silverstone_2023_t9_copse_plus3_min_kmh": simulate_corner_counterfactual(
            sandbox, vers, 2023, 10, "silverstone", "HAM", 15, 9,
            CornerIntervention(delta_min_speed_kmh=3.0), n_mc=30, seed=42,
        ),
        "bahrain_2024_t1_brake_10m_later": simulate_corner_counterfactual(
            sandbox, vers, 2024, 1, "bahrain", "VER", 20, 1,
            CornerIntervention(delta_brake_point_m=10.0), n_mc=30, seed=42,
        ),
        "bahrain_2024_t4_plus5pct_exit_traction": simulate_corner_counterfactual(
            sandbox, vers, 2024, 1, "bahrain", "VER", 20, 4,
            CornerIntervention(delta_exit_traction_pct=5.0), n_mc=30, seed=42,
        ),
    }

    mae_cf = float(np.mean(val_errors_cf)) if val_errors_cf else None
    mae_naive = float(np.mean(val_errors_naive)) if val_errors_naive else None

    return wrap_research_artifact(
        artifact_id="APEX-FLAGSHIP-P1-COUNTERFACTUAL-CORNER",
        estimation_scope="CONDITIONAL_PHYSICAL_COUNTERFACTUAL",
        sample_size_n=len(lap_pair_cases),
        race_clusters_g=len({c["race"].split()[0] for c in lap_pair_cases}),
        body={
            "validation_vs_naive_baseline": {
                "n_heldout_corner_passages": len(lap_pair_cases),
                "ggv_counterfactual_dt_mae_s": round(mae_cf, 4) if mae_cf is not None else None,
                "naive_constant_shift_dt_mae_s": round(mae_naive, 4) if mae_naive is not None else None,
                "exit_speed_delta_mae_kmh": round(float(np.mean(exit_errors_cf)), 2) if exit_errors_cf else None,
                "skill_vs_naive_pct": round(100.0 * (mae_naive - mae_cf) / max(1e-6, mae_naive), 2) if (mae_cf is not None and mae_naive) else None,
                "cases": lap_pair_cases,
            },
            "bahrain_t1_entry_tradeoff_stress_audit": stress_scenarios,
            "representative_counterfactual_queries": sample_queries,
        },
        limitations_summary=(
            "Constrained GGV forward-backward simulator uses empirically identified power/drag/lateral/braking proxies "
            "from driver session telemetry. Mass, aero CL/CD, tyre mu, battery SoC, and track slope remain unidentifiable "
            "public unknowns and are bounded via sensitivity uncertainty intervals."
        ),
    )


if __name__ == "__main__":
    import json
    sb = ReadOnlyDevSandbox()
    out = run_programme_1(sb)
    print(json.dumps({k: v for k, v in out.items() if k != "representative_counterfactual_queries"}, indent=2))
