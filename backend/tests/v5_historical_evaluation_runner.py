#!/usr/bin/env python3
"""Executable V5 Mathematical Conformance & Real-Historical-Data Evaluation Runner.

Usage:
  1. Standalone closed-form mathematical invariant verification (zero external data):
       PYTHONPATH=backend python3 tests/v5_historical_evaluation_runner.py
  2. Real historical telemetry physics evaluation (Programme A):
       PYTHONPATH=backend python3 tests/v5_historical_evaluation_runner.py --telemetry-csv lap_telemetry.csv
  3. Real historical driver-constructor bipartite identifiability & separation audit (Programme C):
       PYTHONPATH=backend python3 tests/v5_historical_evaluation_runner.py --panel-csv driver_constructor_panel.csv
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from apex.science_v5.autonomous_discovery import compute_e_value_from_cohens_d
from apex.science_v5.championship_intelligence import CalendarEvent, ChampionshipIntelligenceSimulator, ConstructorSpec, DriverSpec
from apex.science_v5.driver_constructor_separation import DriverConstructorSeparationModel
from apex.science_v5.vehicle_physics import TelemetryLapInput, VehiclePhysicsEngine


def run_closed_form_v5_invariants() -> dict[str, bool]:
    checks: dict[str, bool] = {}

    # 1. Exact corner time-loss additive conservation (Programme A)
    s = np.linspace(0.0, 200.0, 201)
    dec = VehiclePhysicsEngine().decompose_corner_time_loss(s, np.full(201, 40.0), np.full(201, 50.0), 0.0, 100.0, 200.0)
    # Analytical integral: 200 * (1/40 - 1/50) = 200 * (0.025 - 0.020) = 1.000000 s!
    checks["corner_time_loss_exact_integral"] = abs(dec["dt_total_s"] - 1.0) < 1e-6 and dec["additive_conservation_error_s"] < 1e-11

    # 2. Exact VanderWeele-Ding E-value at d=1.0 -> RR=exp(0.91)=2.484323 -> E = 4.404
    checks["e_value_vanderweele_exact"] = abs(compute_e_value_from_cohens_d(1.0) - 4.404) < 0.01

    # 3. Exact Bipartite Graph Rank Formula: 2 disconnected 2-driver teams -> 2 components, nullspace=2, rank=4
    df_2 = pd.DataFrame([
        {"driver_id": "D1", "constructor_id": "T1", "season": 2026},
        {"driver_id": "D2", "constructor_id": "T1", "season": 2026},
        {"driver_id": "D3", "constructor_id": "T2", "season": 2026},
        {"driver_id": "D4", "constructor_id": "T2", "season": 2026},
    ])
    aud = DriverConstructorSeparationModel().audit_bipartite_identifiability(df_2)
    checks["bipartite_disconnected_rank_exact"] = (aud["connected_components"] == 2 and aud["unregularized_fe_rank"] == 4)

    # 4. Exact Championship Points & WDC/WCC Conservation (Programme F)
    cs = [ConstructorSpec(f"T{i}", 0.1 * i) for i in range(1, 7)]
    ds = [DriverSpec(f"T{i}_{j}", f"T{i}", 0.05 * j) for i in range(1, 7) for j in (0, 1)]
    cal = [CalendarEvent(1, "C1", "HIGH_SPEED", has_sprint=True), CalendarEvent(2, "C2", "STREET", has_sprint=False)]
    ch = ChampionshipIntelligenceSimulator().simulate_season(cs, ds, cal, n_trials=100, seed=7)["mathematical_invariants"]
    checks["championship_points_and_wdc_wcc_exact"] = (
        ch["max_session_points_conservation_err"] < 1e-6
        and ch["max_wdc_wcc_accounting_identity_err"] < 1e-6
        and ch["wdc_doubly_stochastic_max_err"] < 1e-6
    )
    return checks


def main() -> None:
    parser = argparse.ArgumentParser(description="APEX V5 Motorsport Science Conformance & Real-Data Runner")
    parser.add_argument("--telemetry-csv", default=None, help="Real lap telemetry CSV [time_s,distance_m,x_m,y_m,speed_mps,throttle_frac,brake_frac]")
    parser.add_argument("--panel-csv", default=None, help="Real driver-constructor panel CSV [race_id,season,circuit_id,constructor_id,driver_id,pace_residual_s]")
    args = parser.parse_args()

    inv = run_closed_form_v5_invariants()
    out: dict[str, object] = {"closed_form_invariants": inv, "all_invariants_passed": all(inv.values())}

    if args.telemetry_csv:
        df = pd.read_csv(args.telemetry_csv)
        lap = TelemetryLapInput(
            df["time_s"].values, df["distance_m"].values, df["x_m"].values, df["y_m"].values,
            df["speed_mps"].values, df["throttle_frac"].values, df["brake_frac"].values, provenance="OBSERVED",
        )
        eng = VehiclePhysicsEngine()
        kin = eng.estimate_kinematics(lap)
        if kin["status"] == "OK":
            inv_d = eng.fit_inverse_longitudinal_dynamics(kin["v_smooth_mps"], kin["ax_smooth_mps2"], lap.throttle_frac, lap.brake_frac, kin["ay_smooth_mps2"])
            ggv = eng.fit_aero_downforce_and_ggv_envelope(kin["v_smooth_mps"], kin["ax_smooth_mps2"], kin["ay_smooth_mps2"], lap.brake_frac, lap.throttle_frac)
            out["real_telemetry_physics"] = {"inverse_dynamics": inv_d, "aero_ggv": ggv}
        else:
            out["real_telemetry_physics"] = kin

    if args.panel_csv:
        pdf = pd.read_csv(args.panel_csv)
        mdl = DriverConstructorSeparationModel()
        out["real_panel_separation"] = {
            "identifiability": mdl.audit_bipartite_identifiability(pdf),
            "fit": mdl.fit(pdf),
            "prior_sensitivity": mdl.run_prior_sensitivity_analysis(pdf),
        }

    print(json.dumps(out, indent=2, default=str))
    if not out["all_invariants_passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
