"""Research Programme A — Telemetry-Based Vehicle Physics & Inverse Dynamics.

Mathematical Formulation:
1. Regularized Savitzky-Golay Kinematic Estimator:
   Given noisy telemetry samples (t_k, x_k, y_k, v_k) at sampling interval dt:
   - Smooths (x(t), y(t), v(t)) with polynomial order p=3, window W, propagating measurement
     variance sigma_v^2 through exact linear Savitzky-Golay filter weights w_deriv:
         Var(a_x) = sigma_v^2 * ||w_deriv||_2^2
   - Estimates signed path curvature via exact differential geometry:
         kappa(t) = (x' y'' - y' x'') / (x'^2 + y'^2)^(3/2)
     and lateral acceleration a_y(t) = v(t)^2 * kappa(t), with delta-method variance propagation.
2. Mass-Normalized Constrained Inverse Dynamics (Longitudinal Force Balance):
   On flat track (grade theta=0) with throttle >= 98% and non-slip traction (v > v_trac):
         a_x(v) = (P_eff / m) * (1 / v) - k_drag * v^2 - c_rr * g
   where:
     - P_eff / m  [W/kg]   = identifiable specific effective wheel power (ICE + MGU-K - drivetrain loss)
     - k_drag     [1/m]    = (0.5 * rho * C_D * A) / m  (mass-normalized aero drag proxy)
     - c_rr       [dimless]= rolling resistance coefficient (bounded [0.008, 0.030])
   Solved via bounded constrained least squares (`scipy.optimize.lsq_linear`) with bootstrap SEs.
   IDENTIFIABILITY BOUNDARY: Individual mass m, frontal area A, drag coefficient C_D, air density rho,
   and internal combustion vs MGU-K split are STRICTLY UNIDENTIFIABLE from public telemetry alone;
   only the ratios (P_eff/m) and (0.5*rho*C_D*A/m) are identifiable under constant-mass/zero-grade assumptions!
3. Speed-Dependent Curvature Grip Envelope (Aero Downforce Proxy):
   Upper-quantile (95th percentile) lateral acceleration envelope across speed bins:
         a_{y,max}(v) = mu_0 * g + k_down * v^2
   where k_down = mu_tyre * (0.5 * rho * C_L * A) / m [1/m] is a coupled tyre-friction x aero-load proxy
   (explicitly marked PROXY_ONLY_CONFOUNDED: cannot separate tyre compound grip mu from aero C_L!).
4. Corner-Specific Time-Loss Decomposition (Exact Additive Identity):
   Compares car A vs reference car B over distance grid s in [s_entry, s_exit] partitioned at
   apex window [s_apex - w, s_apex + w]:
         dt_total = integral (1/v_A(s) - 1/v_B(s)) ds = dt_entry + dt_apex + dt_exit
   Guaranteed exact additive conservation |dt_entry + dt_apex + dt_exit - dt_total| < 1e-12.
5. Energy Deployment / Derating Pattern Inference (2026+ 290-355 km/h MGU-K Taper & Clipping):
   Tests for a piecewise slope break in specific power P_spec(v) = v * (a_x + k_drag * v^2 + c_rr * g)
   across high-speed full-throttle straights (240..345 km/h). Explicitly tagged PROXY_ONLY_CONFOUNDED
   because lift-and-coast, active aero transitions, or wind gusts can mimic electrical derating.
"""
from __future__ import annotations
import math
from dataclasses import dataclass
from typing import Any
import numpy as np
from scipy.optimize import lsq_linear
from scipy.signal import savgol_coeffs, savgol_filter
from apex.science_v5.contracts import DataProvenance, IdentifiabilityStatus, IdentifiedParameter

G_ACCEL = 9.80665


@dataclass
class TelemetryLapInput:
    time_s: np.ndarray
    distance_m: np.ndarray
    x_m: np.ndarray
    y_m: np.ndarray
    speed_mps: np.ndarray
    throttle_frac: np.ndarray  # [0, 1]
    brake_frac: np.ndarray     # [0, 1]
    provenance: str = DataProvenance.SYNTHETIC_TEST_FIXTURE.value


class VehiclePhysicsEngine:
    """Physically constrained vehicle dynamics inverse-modelling & telemetry physics engine."""

    UNIDENTIFIABLE_ENGINEERING_PARAMS = (
        "vehicle_mass_kg (fuel load varies continuously and is undisclosed)",
        "individual_drag_coefficient_C_D_and_frontal_area_A (only C_D*A/m ratio appears)",
        "individual_downforce_C_L_vs_tyre_friction_mu (only mu*C_L*A/m product appears in a_y(v))",
        "battery_state_of_charge_MJ_and_ICE_vs_MGUK_exact_split",
        "brake_bias_hydraulic_pressure_and_suspension_ride_height_map",
    )

    def __init__(self, sg_window: int = 11, sg_polyorder: int = 3, max_phys_accel_g: float = 6.5):
        if sg_window % 2 == 0 or sg_window <= sg_polyorder + 1:
            raise ValueError("sg_window must be odd and > sg_polyorder + 1")
        self.sg_window = sg_window
        self.sg_polyorder = sg_polyorder
        self.max_phys_accel_g = max_phys_accel_g

    def estimate_kinematics(self, lap: TelemetryLapInput, speed_noise_sd_mps: float = 0.25) -> dict[str, Any]:
        """Savitzky-Golay kinematic state smoother with exact linear variance propagation."""
        n = len(lap.time_s)
        if n < self.sg_window:
            return {"status": "ABSTAIN_INSUFFICIENT_SAMPLES", "n": n}
        dt = float(np.median(np.diff(lap.time_s)))
        if dt <= 0 or float(np.max(np.diff(lap.time_s))) > 5.0 * dt:
            return {"status": "ABSTAIN_NONUNIFORM_OR_GAP_TIMESTAMPS", "dt_median_s": dt}

        w = min(self.sg_window, n if n % 2 == 1 else n - 1)
        v_s = savgol_filter(lap.speed_mps, w, self.sg_polyorder, deriv=0, delta=dt)
        ax_s = savgol_filter(lap.speed_mps, w, self.sg_polyorder, deriv=1, delta=dt)
        dx = savgol_filter(lap.x_m, w, self.sg_polyorder, deriv=1, delta=dt)
        dy = savgol_filter(lap.y_m, w, self.sg_polyorder, deriv=1, delta=dt)
        ddx = savgol_filter(lap.x_m, w, self.sg_polyorder, deriv=2, delta=dt)
        ddy = savgol_filter(lap.y_m, w, self.sg_polyorder, deriv=2, delta=dt)

        denom = np.maximum(1e-3, (dx * dx + dy * dy) ** 1.5)
        kappa = (dx * ddy - dy * ddx) / denom
        # Physical curvature bound (tightest F1 hairpin radius ~10m -> |kappa| <= 0.12 m^-1)
        kappa = np.clip(kappa, -0.12, 0.12)
        ay_s = np.clip((v_s ** 2) * kappa, -self.max_phys_accel_g * G_ACCEL, self.max_phys_accel_g * G_ACCEL)
        ax_s = np.clip(ax_s, -self.max_phys_accel_g * G_ACCEL, 3.0 * G_ACCEL)

        # Exact variance propagation for SG 1st derivative: Var(a_x) = sigma_v^2 * sum(c_i^2)
        c1 = savgol_coeffs(w, self.sg_polyorder, deriv=1, delta=dt)
        ax_se = float(speed_noise_sd_mps * math.sqrt(float(np.sum(c1 ** 2))))

        # Simple baseline: raw finite-difference acceleration & 3-point curvature
        ax_raw = np.gradient(lap.speed_mps, lap.time_s)
        dx_r, dy_r = np.gradient(lap.x_m, lap.time_s), np.gradient(lap.y_m, lap.time_s)
        ddx_r, ddy_r = np.gradient(dx_r, lap.time_s), np.gradient(dy_r, lap.time_s)
        kappa_r = np.clip((dx_r * ddy_r - dy_r * ddx_r) / np.maximum(1e-3, (dx_r ** 2 + dy_r ** 2) ** 1.5), -0.15, 0.15)
        ay_raw = (lap.speed_mps ** 2) * kappa_r

        return {
            "status": "OK",
            "dt_s": round(dt, 5),
            "v_smooth_mps": v_s,
            "ax_smooth_mps2": ax_s,
            "ay_smooth_mps2": ay_s,
            "curvature_inv_m": kappa,
            "ax_propagated_sd_mps2": round(ax_se, 4),
            "baseline_raw_fd": {"ax_mps2": ax_raw, "ay_mps2": ay_raw, "curvature_inv_m": kappa_r},
            "identifiability": IdentifiabilityStatus.POINT_IDENTIFIED.value,
        }

    def fit_inverse_longitudinal_dynamics(
        self,
        v_mps: np.ndarray,
        ax_mps2: np.ndarray,
        throttle_frac: np.ndarray,
        brake_frac: np.ndarray,
        ay_mps2: np.ndarray,
        v_traction_floor_mps: float = 44.0,  # ~158 km/h above low-gear traction limit
        v_derate_ceiling_mps: float = 80.0,  # ~288 km/h below 2026 290 km/h MGU-K derating onset!
        grade_rad: np.ndarray | None = None,
        n_boot: int = 120,
        seed: int = 42,
    ) -> dict[str, Any]:
        """Constrained least-squares inverse solver for mass-normalized specific power & aero drag proxy.

        Model on straight-line full-throttle power-limited regime (v in [v_trac, v_derate]):
            a_x = (P_eff/m) * (1/v) - k_drag * v^2 - c_rr * g
        Bounds:
            P_eff/m in [400, 1400] W/kg (e.g. 750 kW / 800 kg ~ 937 W/kg)
            k_drag  in [0.0002, 0.0025] m^-1 (e.g. 0.5*1.225*0.95*1.4/800 ~ 0.00102 m^-1)
            c_rr    in [0.008, 0.030]
        """
        mask = (
            (throttle_frac >= 0.97)
            & (brake_frac <= 0.02)
            & (np.abs(ay_mps2) <= 0.45 * G_ACCEL)
            & (v_mps >= v_traction_floor_mps)
            & (v_mps <= v_derate_ceiling_mps)
        )
        n_ok = int(np.sum(mask))
        if n_ok < 15:
            return {"status": "ABSTAIN_INSUFFICIENT_POWER_LIMITED_SAMPLES", "n_samples": n_ok}

        vm = v_mps[mask]
        # Compensate for longitudinal gravity component g*sin(theta) when elevation grade is supplied
        am = ax_mps2[mask] + (G_ACCEL * np.sin(grade_rad[mask]) if grade_rad is not None else 0.0)
        A = np.column_stack([1.0 / vm, -(vm ** 2), np.full(n_ok, -G_ACCEL)])
        lb = np.array([400.0, 0.0002, 0.008])
        ub = np.array([1400.0, 0.0025, 0.030])
        sol = lsq_linear(A, am, bounds=(lb, ub))
        p_spec, k_drag, c_rr = [float(x) for x in sol.x]
        pred = A @ sol.x
        rmse = float(np.sqrt(np.mean((am - pred) ** 2)))

        # Bootstrap uncertainty
        rng = np.random.default_rng(seed)
        boots = []
        for _ in range(n_boot):
            idx = rng.integers(0, n_ok, size=n_ok)
            bs = lsq_linear(A[idx], am[idx], bounds=(lb, ub)).x
            boots.append(bs)
        B = np.asarray(boots)
        p_se, k_se = float(np.std(B[:, 0], ddof=1)), float(np.std(B[:, 1], ddof=1))

        # Baseline: constant-acceleration mean on straight (ignores 1/v power drop & v^2 drag)
        base_rmse = float(np.sqrt(np.mean((am - float(np.mean(am))) ** 2)))

        return {
            "status": "OK",
            "n_samples": n_ok,
            "specific_power_W_per_kg": IdentifiedParameter(
                "P_eff_over_m", round(p_spec, 3), round(p_se, 3),
                (round(float(np.percentile(B[:, 0], 2.5)), 3), round(float(np.percentile(B[:, 0], 97.5)), 3)),
                IdentifiabilityStatus.POINT_IDENTIFIED, "W/kg",
                "Identifiable ratio assuming flat track, zero headwind, full deployment, constant mass; individual power & mass are unidentifiable.",
            ).__dict__,
            "drag_proxy_inv_m": IdentifiedParameter(
                "0.5_rho_Cd_A_over_m", round(k_drag, 6), round(k_se, 6),
                (round(float(np.percentile(B[:, 1], 2.5)), 6), round(float(np.percentile(B[:, 1], 97.5)), 6)),
                IdentifiabilityStatus.PROXY_ONLY_CONFOUNDED, "1/m",
                "Confounded with ambient air density rho, headwind, active-aero flap state, and undisclosed fuel mass.",
            ).__dict__,
            "rolling_resistance_coeff": round(c_rr, 5),
            "model_rmse_mps2": round(rmse, 4),
            "constant_accel_baseline_rmse_mps2": round(base_rmse, 4),
            "beats_baseline": bool(rmse < base_rmse),
            "zero_grade_assumed": bool(grade_rad is None),
            "unidentifiable_parameters": list(self.UNIDENTIFIABLE_ENGINEERING_PARAMS),
        }

    def fit_aero_downforce_and_ggv_envelope(self, v_mps: np.ndarray, ax_mps2: np.ndarray, ay_mps2: np.ndarray, brake_frac: np.ndarray, throttle_frac: np.ndarray) -> dict[str, Any]:
        """Speed-dependent lateral grip envelope (downforce proxy), braking efficiency & traction limits."""
        abs_ay = np.abs(ay_mps2)
        corner_mask = (abs_ay >= 0.8 * G_ACCEL) & (v_mps >= 18.0)
        if int(np.sum(corner_mask)) < 20:
            return {"status": "ABSTAIN_INSUFFICIENT_CORNERING_SAMPLES"}

        vc, ayc = v_mps[corner_mask], abs_ay[corner_mask]
        edges = np.linspace(float(np.min(vc)), float(np.max(vc)), 9)
        bin_v2, bin_q95 = [], []
        for i in range(len(edges) - 1):
            m = (vc >= edges[i]) & (vc <= edges[i + 1])
            if int(np.sum(m)) >= 4:
                bin_v2.append(float(np.median(vc[m]) ** 2))
                bin_q95.append(float(np.percentile(ayc[m], 95)))
        if len(bin_v2) < 3:
            return {"status": "ABSTAIN_INSUFFICIENT_SPEED_BINS"}

        X_env = np.column_stack([np.full(len(bin_v2), G_ACCEL), np.array(bin_v2)])
        y_env = np.array(bin_q95)
        sol = lsq_linear(X_env, y_env, bounds=([0.5, 0.0], [3.0, 0.02]))
        mu0, k_down = float(sol.x[0]), float(sol.x[1])
        env_rmse = float(np.sqrt(np.mean((y_env - X_env @ sol.x) ** 2)))
        const_grip_rmse = float(np.sqrt(np.mean((y_env - float(np.mean(y_env))) ** 2)))

        # Effective braking efficiency & low-speed traction limitation
        brake_mask = (brake_frac >= 0.5) & (ax_mps2 < -1.0 * G_ACCEL)
        trac_mask = (throttle_frac >= 0.85) & (v_mps <= 42.0) & (ax_mps2 > 0.3 * G_ACCEL)
        peak_brake_g = float(np.percentile(-ax_mps2[brake_mask], 95) / G_ACCEL) if np.any(brake_mask) else None
        mean_brake_g = float(np.mean(-ax_mps2[brake_mask]) / G_ACCEL) if np.any(brake_mask) else None
        peak_trac_g = float(np.percentile(ax_mps2[trac_mask], 95) / G_ACCEL) if np.any(trac_mask) else None
        peak_comb_g = float(np.percentile(np.hypot(ax_mps2, ay_mps2), 98) / G_ACCEL)

        return {
            "status": "OK",
            "mechanical_grip_proxy_mu0": round(mu0, 4),
            "aero_downforce_grip_proxy_k_down_inv_m": round(k_down, 6),
            "envelope_identifiability": IdentifiabilityStatus.PROXY_ONLY_CONFOUNDED.value,
            "envelope_rmse_mps2": round(env_rmse, 4),
            "constant_grip_baseline_rmse_mps2": round(const_grip_rmse, 4),
            "beats_constant_grip_baseline": bool(env_rmse < const_grip_rmse),
            "effective_braking_peak_g": round(peak_brake_g, 3) if peak_brake_g is not None else None,
            "effective_braking_mean_g": round(mean_brake_g, 3) if mean_brake_g is not None else None,
            "traction_limit_low_speed_g": round(peak_trac_g, 3) if peak_trac_g is not None else None,
            "ggv_p98_combined_g": round(peak_comb_g, 3),
        }

    def decompose_corner_time_loss(
        self,
        s_grid: np.ndarray,
        v_car_a_mps: np.ndarray,
        v_car_b_mps: np.ndarray,
        s_entry: float,
        s_apex: float,
        s_exit: float,
        apex_half_width_m: float = 20.0,
    ) -> dict[str, Any]:
        """Exact additive corner time-loss decomposition: dt_total == dt_entry + dt_apex + dt_exit.

        Positive dt means Car A is SLOWER (loses time) relative to Reference Car B.
        """
        m = (s_grid >= s_entry) & (s_grid <= s_exit)
        if int(np.sum(m)) < 6:
            return {"status": "ABSTAIN_INSUFFICIENT_CORNER_POINTS"}
        sc = s_grid[m]
        va = np.maximum(5.0, v_car_a_mps[m])
        vb = np.maximum(5.0, v_car_b_mps[m])
        # Exact trapezoidal piecewise integration over sub-intervals [sc[i], sc[i+1]]
        ds = np.diff(sc)
        mid_s = 0.5 * (sc[:-1] + sc[1:])
        inv_diff = (1.0 / va) - (1.0 / vb)
        seg_dt = 0.5 * (inv_diff[:-1] + inv_diff[1:]) * ds

        a_lo, a_hi = s_apex - apex_half_width_m, s_apex + apex_half_width_m
        dt_entry = float(np.sum(seg_dt[mid_s < a_lo]))
        dt_apex = float(np.sum(seg_dt[(mid_s >= a_lo) & (mid_s <= a_hi)]))
        dt_exit = float(np.sum(seg_dt[mid_s > a_hi]))
        dt_total = float(np.sum(seg_dt))
        cons_err = abs((dt_entry + dt_apex + dt_exit) - dt_total)

        return {
            "status": "OK",
            "dt_entry_braking_s": round(dt_entry, 6),
            "dt_apex_min_speed_s": round(dt_apex, 6),
            "dt_exit_traction_s": round(dt_exit, 6),
            "dt_total_s": round(dt_total, 6),
            "additive_conservation_error_s": round(cons_err, 12),
            "dominant_loss_phase": max(
                (("ENTRY_BRAKING", dt_entry), ("APEX_MIN_SPEED", dt_apex), ("EXIT_TRACTION", dt_exit)),
                key=lambda kv: abs(kv[1]),
            )[0],
            "identifiability": IdentifiabilityStatus.POINT_IDENTIFIED.value,
        }

    def detect_energy_derating_pattern(
        self,
        v_mps: np.ndarray,
        ax_mps2: np.ndarray,
        throttle_frac: np.ndarray,
        k_drag_proxy: float,
        c_rr: float = 0.015,
        min_speed_kph: float = 230.0,
    ) -> dict[str, Any]:
        """Detect high-speed electrical derating / MGU-K clipping onset on full-throttle straights.

        Reconstructs implied specific wheel power P_spec(v) = v * (a_x + k_drag * v^2 + c_rr * g)
        and tests a piecewise hinge model P_spec(v) = P0 - slope * max(0, v - v_onset) against a
        constant-power null via F-test. Grounded in 2026 FIA Technical Regulations where standard
        MGU-K 350 kW output tapers from 290 km/h to 355 km/h (vs ~337 km/h under Overtake Mode).
        """
        v_kph = v_mps * 3.6
        m = (throttle_frac >= 0.98) & (v_kph >= min_speed_kph)
        if int(np.sum(m)) < 14:
            return {"status": "ABSTAIN_INSUFFICIENT_HIGH_SPEED_STRAIGHT_SAMPLES"}

        vm, am, vk = v_mps[m], ax_mps2[m], v_kph[m]
        p_spec = vm * (am + k_drag_proxy * (vm ** 2) + c_rr * G_ACCEL)
        n = len(p_spec)
        rss_null = float(np.sum((p_spec - float(np.mean(p_spec))) ** 2))

        best_rss, best_v_onset, best_p0, best_slope = rss_null, None, float(np.mean(p_spec)), 0.0
        for v_cand in np.linspace(max(min_speed_kph + 15.0, float(np.min(vk)) + 10.0), float(np.max(vk)) - 10.0, 25):
            hinge = np.maximum(0.0, vk - v_cand)
            if np.sum(hinge > 0) < 4:
                continue
            X = np.column_stack([np.ones(n), -hinge])
            sol = lsq_linear(X, p_spec, bounds=([200.0, 0.0], [1600.0, 50.0]))
            rss = float(np.sum((p_spec - X @ sol.x) ** 2))
            if rss < best_rss:
                best_rss, best_v_onset, best_p0, best_slope = rss, float(v_cand), float(sol.x[0]), float(sol.x[1])

        f_stat = ((rss_null - best_rss) / 1.0) / max(1e-9, best_rss / max(1, n - 2))
        detected = bool(best_v_onset is not None and f_stat > 12.0 and best_slope > 1.5)
        return {
            "status": "OK",
            "derating_or_clipping_detected": detected,
            "estimated_onset_speed_kph": round(best_v_onset, 2) if detected and best_v_onset is not None else None,
            "baseline_specific_power_W_per_kg": round(best_p0, 2),
            "power_taper_slope_W_per_kg_per_kph": round(best_slope, 3),
            "f_statistic_vs_constant_power": round(f_stat, 2),
            "identifiability": IdentifiabilityStatus.PROXY_ONLY_CONFOUNDED.value,
            "confounding_note": "Cannot distinguish MGU-K derating/super-clipping from headwind shifts, active-aero transition, or engine derating without confidential ERS telemetry.",
        }

    def build_performance_fingerprint(self, inv_dyn: dict[str, Any], aero_ggv: dict[str, Any], derating: dict[str, Any]) -> dict[str, Any]:
        """Structured driver/constructor physics fingerprint preserving identifiability tags."""
        return {
            "power_to_mass_proxy_W_per_kg": inv_dyn.get("specific_power_W_per_kg", {}).get("value"),
            "drag_to_mass_proxy_inv_m": inv_dyn.get("drag_proxy_inv_m", {}).get("value"),
            "mechanical_grip_proxy_mu0": aero_ggv.get("mechanical_grip_proxy_mu0"),
            "downforce_grip_proxy_inv_m": aero_ggv.get("aero_downforce_grip_proxy_k_down_inv_m"),
            "braking_peak_g": aero_ggv.get("effective_braking_peak_g"),
            "traction_low_speed_g": aero_ggv.get("traction_limit_low_speed_g"),
            "energy_derating_onset_kph": derating.get("estimated_onset_speed_kph"),
            "epistemic_warning": "Composite physical proxies; never interpret as disclosed car mass, C_D, C_L, or battery SoC.",
        }
