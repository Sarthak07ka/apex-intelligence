from __future__ import annotations
import math, unittest
import numpy as np
import pandas as pd
from apex.research_v4.competing_risk_defence import DefensiveCompetingRiskModel
from apex.research_v4.contracts import CausalBoundaryViolation, ForecastContext, InferenceMode
from apex.research_v4.multi_horizon_overtake import CoherentMultiHorizonOvertakeModel, HORIZON_NAMES


def _synth_multi_horizon_df(n: int = 500, seed: int = 101) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for _ in range(n):
        gap = float(rng.uniform(0.15, 1.45))
        cl = float(rng.uniform(-0.3, 2.5))
        td = float(rng.integers(-6, 14))
        rp = float(rng.uniform(-0.9, 0.5))
        aid = int(gap <= 1.0)
        ex = float(rng.uniform(-5.0, 11.0))
        pz = float(rng.uniform(0.1, 1.0))
        tr = int(rng.random() < 0.2)
        wt = int(rng.random() < 0.1)
        ev_step = 0
        cens = 4 if rng.random() > 0.12 else int(rng.integers(1, 4))
        for u in range(1, cens + 1):
            base_u = [-2.2, -1.5, -1.1, -0.8][u - 1]
            logit = base_u - (1.8 if u == 1 else 0.9) * gap + 0.7 * cl + 0.10 * td - 0.55 * rp * u + 0.65 * aid + 0.08 * ex + 0.8 * pz - 0.4 * tr
            if rng.random() < (1.0 / (1.0 + math.exp(-logit))):
                ev_step = u
                break
        rows.append({
            "gap_s": gap, "closing_rate_mps": cl, "tyre_age_delta": td, "relative_pace_delta_s": rp,
            "overtaking_aid_eligible": aid, "corner_exit_speed_delta_kph": ex,
            "passing_zone_ahead_score": pz, "traffic_ahead_flag": tr, "wet_track_flag": wt,
            "event_horizon_step": ev_step, "censored_after_step": cens,
        })
    return pd.DataFrame(rows)


def _synth_competing_defence_df(n: int = 480, seed: int = 202, include_attacker_skill: bool = True) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        gap = float(rng.uniform(0.2, 1.4))
        cl = float(rng.uniform(-0.3, 2.3))
        td = float(rng.integers(-5, 13))
        def_age = int(rng.integers(3, 32))
        aid = int(gap <= 1.0)
        a_skill = float(rng.normal(0.0, 0.75))
        d_skill = float(rng.normal(0.0, 0.75))
        p_pass = 1.0 / (1.0 + math.exp(-(-0.6 - 1.5 * gap + 0.85 * cl + 0.12 * td + 0.6 * aid + 0.9 * a_skill - 0.85 * d_skill)))
        p_pit = 1.0 / (1.0 + math.exp(-(-3.2 + 0.14 * def_age)))
        u = rng.random()
        if u < 0.16:
            cause, dur = "CENSORED", int(rng.integers(1, 5))
        elif u < 0.16 + 0.84 * p_pit:
            cause, dur = "PIT_STOP_ABORT", int(rng.integers(1, 5))
        elif u < 0.16 + 0.84 * (p_pit + (1 - p_pit) * 0.06):
            cause, dur = "SC_OR_INCIDENT_ABORT", int(rng.integers(1, 5))
        elif rng.random() < p_pass:
            cause, dur = "PASS_CONVERTED", 1 if gap < 0.5 else int(rng.integers(2, 5))
        else:
            cause, dur = "DEFENDED_RETAINED", int(rng.integers(2, 5))
        row = {
            "race_id": f"RACE_{1 + (i // 40):02d}",
            "gap_s": gap, "closing_rate_mps": cl, "tyre_age_delta": td, "defender_tyre_age": def_age,
            "overtaking_aid_eligible": aid, "defender_skill_index": d_skill,
            "duration_steps": dur, "event_cause": cause,
        }
        if include_attacker_skill:
            row["attacker_skill_index"] = a_skill
        rows.append(row)
    return pd.DataFrame(rows)


class TestV4MultiHorizonAndCompetingRisk(unittest.TestCase):
    def test_01_multi_horizon_strict_monotonicity_causal_guard_and_beats_climatology(self):
        df = _synth_multi_horizon_df(500)
        mdl = CoherentMultiHorizonOvertakeModel()
        mdl.fit(df.iloc[:340])
        bench = mdl.benchmark_vs_baselines(df.iloc[340:])
        self.assertEqual(bench["coherent_model_monotonicity_violations"], 0)
        for h in HORIZON_NAMES:
            self.assertGreater(bench["per_horizon"][h]["coherent_bss_vs_clim"], 0.10)

        ctx = ForecastContext(InferenceMode.CAUSAL_LIVE_FORECAST, forecast_ts_s=500.0, season=2026, circuit_id="BAH")
        bad_feat = {**df.iloc[350].to_dict(), "observation_ts_s": 499.0, "future_pit_lap": 24}
        with self.assertRaises(CausalBoundaryViolation):
            mdl.predict_horizons(bad_feat, ctx=ctx)

    def test_02_competing_risk_4_causes_simplex_duality_external_pit_override_and_ipcw(self):
        df = _synth_competing_defence_df(480)
        mdl = DefensiveCompetingRiskModel(max_steps=4, n_boot_ensemble=10)
        mdl.fit(df.iloc[:320], race_col="race_id")
        out = mdl.predict_outcomes(df.iloc[330].to_dict(), external_pit_hazard_override=[0.35, 0.25, 0.15, 0.10], return_ensemble=True)
        self.assertLess(out["max_simplex_conservation_error"], 1e-6)
        self.assertAlmostEqual(out["cumulative_incidence"]["PIT_STOP_ABORT"][0], 0.35, places=5)
        self.assertTrue(out["epistemic_ensemble_available"])
        for k in range(4):
            self.assertAlmostEqual(out["defensive_retention_marginal"][k] + out["cumulative_incidence"]["PASS_CONVERTED"][k], 1.0, places=5)

        ev = mdl.evaluate_ipcw_vs_aalen_johansen(df.iloc[320:])
        self.assertTrue(ev["PASS_CONVERTED"]["beats_baseline"])
        self.assertTrue(ev["PIT_STOP_ABORT"]["beats_baseline"])
        self.assertEqual(ev["_ipcw_assumptions"]["ece_weighting"], "IPCW_WEIGHTED_ECE")
