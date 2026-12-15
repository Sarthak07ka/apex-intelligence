from __future__ import annotations
import math, unittest
import numpy as np
from apex.science_v5.contracts import IdentifiabilityStatus
from apex.science_v5.vehicle_physics import G_ACCEL, TelemetryLapInput, VehiclePhysicsEngine


class TestV5ProgrammeAVehiclePhysics(unittest.TestCase):
    def test_01_kinematic_smoother_beats_raw_fd_under_gps_noise_and_recovers_exact_circle(self):
        # Constant-speed circular cornering R=100m, v=50 m/s -> exact kappa=0.01 m^-1, a_y=25.0 m/s^2!
        rng = np.random.default_rng(11)
        dt = 0.1
        t = np.arange(0, 10.0, dt)
        R, v_true = 100.0, 50.0
        omega = v_true / R
        x_true = R * np.cos(omega * t)
        y_true = R * np.sin(omega * t)
        x_obs = x_true + rng.normal(0.0, 0.18, len(t))
        y_obs = y_true + rng.normal(0.0, 0.18, len(t))
        v_obs = np.full(len(t), v_true) + rng.normal(0.0, 0.25, len(t))

        lap = TelemetryLapInput(t, v_true * t, x_obs, y_obs, v_obs, np.ones(len(t)), np.zeros(len(t)))
        eng = VehiclePhysicsEngine(sg_window=15, sg_polyorder=3)
        kin = eng.estimate_kinematics(lap, speed_noise_sd_mps=0.25)
        self.assertEqual(kin["status"], "OK")
        # Evaluate interior avoiding boundary edge effects
        sl = slice(12, -12)
        sg_ax_err = float(np.sqrt(np.mean((kin["ax_smooth_mps2"][sl] - 0.0) ** 2)))
        fd_ax_err = float(np.sqrt(np.mean((kin["baseline_raw_fd"]["ax_mps2"][sl] - 0.0) ** 2)))
        sg_ay_err = float(np.sqrt(np.mean((kin["ay_smooth_mps2"][sl] - 25.0) ** 2)))
        fd_ay_err = float(np.sqrt(np.mean((kin["baseline_raw_fd"]["ay_mps2"][sl] - 25.0) ** 2)))
        self.assertLess(sg_ax_err, fd_ax_err * 0.5)
        self.assertLess(sg_ay_err, fd_ay_err * 0.5)
        self.assertAlmostEqual(float(np.mean(kin["ay_smooth_mps2"][sl])), 25.0, delta=0.8)

    def test_02_inverse_longitudinal_dynamics_recovers_specific_power_and_drag_proxy(self):
        rng = np.random.default_rng(22)
        # True identifiable physics: P_eff/m = 920 W/kg, k_drag = 0.00105 m^-1, c_rr = 0.015
        v = np.linspace(45.0, 79.0, 80)
        ax_true = 920.0 / v - 0.00105 * (v ** 2) - 0.015 * G_ACCEL
        ax_obs = ax_true + rng.normal(0.0, 0.12, len(v))
        eng = VehiclePhysicsEngine()
        res = eng.fit_inverse_longitudinal_dynamics(v, ax_obs, np.ones(len(v)), np.zeros(len(v)), np.zeros(len(v)))
        self.assertEqual(res["status"], "OK")
        self.assertTrue(res["beats_baseline"])
        self.assertAlmostEqual(res["specific_power_W_per_kg"]["value"], 920.0, delta=35.0)
        self.assertAlmostEqual(res["drag_proxy_inv_m"]["value"], 0.00105, delta=0.00018)
        self.assertEqual(res["drag_proxy_inv_m"]["identifiability"], IdentifiabilityStatus.PROXY_ONLY_CONFOUNDED.value)

    def test_03_aero_downforce_envelope_corner_time_loss_conservation_and_2026_derating(self):
        rng = np.random.default_rng(33)
        eng = VehiclePhysicsEngine()
        # Synthetic speed-dependent cornering grip: a_y_max = 1.6*g + 0.0045 * v^2
        vc = rng.uniform(22.0, 78.0, 260)
        ay_max = 1.6 * G_ACCEL + 0.0045 * (vc ** 2)
        ay = ay_max * rng.uniform(0.65, 1.0, 260)
        ax = np.concatenate([rng.uniform(-4.8 * G_ACCEL, -2.0 * G_ACCEL, 60), rng.uniform(0.5 * G_ACCEL, 1.6 * G_ACCEL, 60), np.zeros(140)])
        brk = np.concatenate([np.ones(60), np.zeros(200)])
        thr = np.concatenate([np.zeros(60), np.ones(60), np.full(140, 0.5)])
        ggv = eng.fit_aero_downforce_and_ggv_envelope(vc, ax, ay, brk, thr)
        self.assertTrue(ggv["beats_constant_grip_baseline"])
        self.assertGreater(ggv["aero_downforce_grip_proxy_k_down_inv_m"], 0.0025)

        # Exact additive corner time-loss conservation identity
        s = np.linspace(0.0, 300.0, 301)
        vb = 40.0 + 25.0 * np.abs((s - 150.0) / 150.0)
        va = vb - np.where(s > 170.0, 3.5, 0.5)  # Car A loses most time on exit traction!
        dec = eng.decompose_corner_time_loss(s, va, vb, s_entry=20.0, s_apex=150.0, s_exit=280.0)
        self.assertLess(dec["additive_conservation_error_s"], 1e-11)
        self.assertEqual(dec["dominant_loss_phase"], "EXIT_TRACTION")
        self.assertGreater(dec["dt_total_s"], 0.0)

        # 2026 FIA 290 km/h MGU-K derating onset detection
        vk = np.linspace(235.0, 342.0, 60)
        vm = vk / 3.6
        p_true = 930.0 - 6.5 * np.maximum(0.0, vk - 290.0)  # 2026 MGU-K taper starting at 290 km/h!
        ax_str = (p_true / vm) - 0.0010 * (vm ** 2) - 0.015 * G_ACCEL + rng.normal(0.0, 0.06, len(vm))
        der = eng.detect_energy_derating_pattern(vm, ax_str, np.ones(len(vm)), k_drag_proxy=0.0010)
        self.assertTrue(der["derating_or_clipping_detected"])
        self.assertAlmostEqual(der["estimated_onset_speed_kph"], 290.0, delta=10.0)
        self.assertEqual(der["identifiability"], IdentifiabilityStatus.PROXY_ONLY_CONFOUNDED.value)
