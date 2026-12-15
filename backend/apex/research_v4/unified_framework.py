"""Module 10: Unified Probabilistic Framework — V4.1 Audited & Fail-Closed.

V4.1 Audit Corrections (P0 #1, #2, #3, #4, #5):
1. Attacker & Defender Skills Both Injected (#1):
   Extracts BOTH `attacking_log_odds` for `attacker_id` and `defending_log_odds` for `defender_id`
   (gracefully handling unseen drivers via `get_driver_profile()`), and injects BOTH into
   `encounter_engine` AND `race_sim`!
2. Genuine Parameter Uncertainty Only (#2):
   Consumes the genuine bootstrap ensemble from `encounter_engine.predict_outcomes(..., return_ensemble=True)`.
   If genuine ensemble estimates are unavailable, FAILS CLOSED: sets `epistemic_uncertainty_available=False`,
   `abstained=True`, and never fabricates artificial ±0.03 offsets!
3. Deep Causal Validation Across ALL Inputs (#3):
   Calls `enforce_deep_causal_boundary()` across `encounter_features` (including nested dicts/arrays),
   `ctx.metadata`, `defender_stint_laps`, `defender_stint_times_s`, and REQUIRED `stint_observation_ts_s`
   in `CAUSAL_LIVE_FORECAST` mode!
4. Explicit M1 vs M2 Distinction (#4):
   Primary multi-horizon probabilities come explicitly from **M2 (`DefensiveCompetingRiskModel`)**
   so overtaking probabilities stay coherent with pit-stop & SC aborts on a single simplex.
   Optionally accepts M1 (`CoherentMultiHorizonOvertakeModel`) as a separate diagnostic cross-check
   (`standalone_m1_diagnostic`) reporting discrepancy vs M2 without conflating the two models!
5. Honest Mathematical Dependency & Shared-Evidence Analysis (#5):
   Removes overstated "zero double-counting / causal factorization" claims. Explicitly emits
   `dependency_audit` documenting shared covariates (e.g., `defender_tyre_age` entering both M6 pit
   hazard and M2 on-track grip hazard) and noting that `external_pit_hazard_override` is a post-hoc
   proportional-simplex IIA hazard graft rather than an exact joint likelihood factorization.
"""
from __future__ import annotations
from typing import Any
import numpy as np
from apex.research_v4.competing_risk_defence import DefensiveCompetingRiskModel
from apex.research_v4.contracts import ForecastContext, InferenceMode, enforce_deep_causal_boundary
from apex.research_v4.driver_behaviour import HierarchicalDriverBehaviourModel
from apex.research_v4.explainability_uncertainty import ExplainabilityAndUncertaintyEngine
from apex.research_v4.multi_horizon_overtake import CoherentMultiHorizonOvertakeModel, HORIZON_NAMES
from apex.research_v4.opponent_strategy import OpponentStrategyInferenceEngine
from apex.research_v4.race_outcome_sim import CoupledRaceOutcomeSimulator, DriverRaceState, FieldSimConfig
from apex.research_v4.tyre_cliff_forecaster import StateSpaceTyreCliffForecaster


class UnifiedApexPredictor:
    def __init__(
        self,
        tyre_engine: StateSpaceTyreCliffForecaster,
        opponent_engine: OpponentStrategyInferenceEngine,
        encounter_engine: DefensiveCompetingRiskModel,
        driver_engine: HierarchicalDriverBehaviourModel | None = None,
        explain_engine: ExplainabilityAndUncertaintyEngine | None = None,
        race_sim: CoupledRaceOutcomeSimulator | None = None,
        standalone_m1_engine: CoherentMultiHorizonOvertakeModel | None = None,
    ):
        self.tyres = tyre_engine
        self.opponent = opponent_engine
        self.encounter = encounter_engine
        self.drivers = driver_engine
        self.explain = explain_engine
        self.race_sim = race_sim or CoupledRaceOutcomeSimulator()
        self.standalone_m1 = standalone_m1_engine

    def predict_coherent_battle_and_race(
        self,
        ctx: ForecastContext,
        attacker_id: str,
        defender_id: str,
        defender_stint_laps: np.ndarray,
        defender_stint_times_s: np.ndarray,
        encounter_features: dict[str, Any],
        current_lap: int,
        total_laps: int,
        defender_tyre_age: int,
        defender_compound_softness: int,
        gap_behind_defender_s: float,
        gap_ahead_of_defender_s: float,
        stint_observation_ts_s: np.ndarray | None = None,
        m1_standalone_features: dict[str, Any] | None = None,
        grid_states: list[DriverRaceState] | None = None,
        n_sim_trials: int = 250,
    ) -> dict[str, Any]:
        # 1. Deep Fail-Closed Causal Boundary Validation (payload, metadata, stint laps/times & timestamps!)
        causal_audit = enforce_deep_causal_boundary(
            encounter_features,
            ctx,
            require_timestamps=True,
            stint_laps=defender_stint_laps,
            stint_times_s=defender_stint_times_s,
            stint_observation_ts_s=stint_observation_ts_s,
            current_lap=current_lap,
        )
        if m1_standalone_features is not None:
            enforce_deep_causal_boundary(m1_standalone_features, ctx, require_timestamps=False)

        # 2. Tyre State-Space Filter (M5)
        filt = self.tyres.filter_stint(defender_stint_laps, defender_stint_times_s, total_laps=total_laps)
        tyre_fc = self.tyres.forecast_future_laps(filt, last_lap_number=current_lap, total_laps=total_laps, horizon_laps=4)
        pace_dropoff = max(0.0, float(filt["final_deg_slope_s_per_lap"]) * max(1, defender_tyre_age - 8))

        # 3. Opponent Strategy Inference (M6)
        opp = self.opponent.infer_pit_window(
            current_lap=current_lap, total_laps=total_laps, rival_tyre_age=defender_tyre_age,
            compound_softness=defender_compound_softness, recent_pace_dropoff_s=pace_dropoff,
            gap_behind_rival_s=gap_behind_defender_s, gap_ahead_of_rival_s=gap_ahead_of_defender_s,
            horizon_laps=4,
        )

        # 4. Attacker & Defender Behavioural Skills (M3 — handles unseen drivers gracefully!)
        att_skill = float(encounter_features.get("attacker_skill_index", 0.0))
        def_skill = float(encounter_features.get("defender_skill_index", 0.0))
        driver_skill_sources = {"attacker_source": "encounter_features_input", "defender_source": "encounter_features_input"}
        if self.drivers is not None and self.drivers._theta is not None:
            ap = self.drivers.get_driver_profile(attacker_id)
            dp = self.drivers.get_driver_profile(defender_id)
            # Only overwrite if caller did not explicitly override skill or always inject driver model posterior
            if "attacker_skill_index" not in encounter_features or encounter_features.get("use_driver_engine_skills", True):
                att_skill = float(ap["attacking_log_odds"])
                driver_skill_sources["attacker_source"] = "M3_UNSEEN_PRIOR" if ap["is_unseen_driver"] else "M3_POSTERIOR"
            if "defender_skill_index" not in encounter_features or encounter_features.get("use_driver_engine_skills", True):
                def_skill = float(dp["defending_log_odds"])
                driver_skill_sources["defender_source"] = "M3_UNSEEN_PRIOR" if dp["is_unseen_driver"] else "M3_POSTERIOR"

        # 5. Primary Multi-Horizon Competing-Risk Encounter Joint Distribution (M2)
        enc_in = {**encounter_features, "attacker_skill_index": att_skill, "defender_skill_index": def_skill}
        cr_out = self.encounter.predict_outcomes(enc_in, external_pit_hazard_override=opp["step_hazards"], return_ensemble=True)
        pass_cifs = cr_out["cumulative_incidence"]["PASS_CONVERTED"]
        multi_horizon_overtake = {
            "source_model": "M2_COMPETING_RISK_SURVIVAL_WITH_M6_PIT_GRAFT",
            "next_corner": pass_cifs[0],
            "next_sector": pass_cifs[1],
            "next_lap": pass_cifs[2],
            "next_3_laps": pass_cifs[3],
        }

        # Optional explicit M1 Standalone Diagnostic Cross-Check (NEVER silently substituted for M2!)
        m1_diag = None
        if self.standalone_m1 is not None and m1_standalone_features is not None:
            m1_pred = self.standalone_m1.predict_horizons(m1_standalone_features, ctx=ctx, require_timestamps=False)
            diffs = {h: round(m1_pred["horizons"][h] - multi_horizon_overtake[h], 5) for h in HORIZON_NAMES}
            m1_diag = {
                "m1_horizons": m1_pred["horizons"],
                "m1_minus_m2_discrepancy": diffs,
                "max_abs_discrepancy": round(max(abs(v) for v in diffs.values()), 5),
                "interpretation": "M1 models cause-ignoring marginal overtaking hazard; M2 models competing-risk CIF accounting for PIT_STOP_ABORT and SC_OR_INCIDENT_ABORT. M1 >= M2 is expected when pit/SC abort hazard is non-zero.",
            }

        # 6. Genuine Uncertainty Decomposition & Fail-Closed Abstention Gate (M8)
        genuine_ens = cr_out.get("genuine_bootstrap_pass_ensemble")
        if self.explain is not None:
            x_vec = np.array([float(enc_in[c]) for c in self.explain.feature_names], dtype=float)
            abstention = self.explain.evaluate_abstention_gate(
                x_vec,
                np.asarray(genuine_ens, dtype=float) if genuine_ens is not None else None,
                completeness_ratio=ctx.data_completeness,
            )
        else:
            # Fail closed if no explainability/abstention engine OR no genuine ensemble is available
            if genuine_ens is None:
                abstention = {
                    "abstained": True,
                    "reasons": ["GENUINE_EPISTEMIC_UNCERTAINTY_UNAVAILABLE"],
                    "uncertainty": {"epistemic_uncertainty_available": False, "epistemic_sd": None},
                }
            else:
                abstention = {
                    "abstained": bool(ctx.data_completeness < 0.75),
                    "reasons": ["COMPLETENESS_BELOW_THRESHOLD"] if ctx.data_completeness < 0.75 else [],
                    "uncertainty": ExplainabilityAndUncertaintyEngine([]).decompose_uncertainty(np.asarray(genuine_ens, dtype=float)),
                }

        # 7. Optional Coupled Race Outcome Distribution (M4 — explicitly tagged illustrative unless calibrated!)
        race_out = None
        if grid_states:
            synced_grid = []
            for d in grid_states:
                if d.driver_id == attacker_id:
                    synced_grid.append(DriverRaceState(**{**d.__dict__, "attacking_skill": att_skill}))
                elif d.driver_id == defender_id:
                    synced_grid.append(DriverRaceState(**{**d.__dict__, "defending_skill": def_skill}))
                else:
                    synced_grid.append(d)
            race_out = self.race_sim.simulate(synced_grid, FieldSimConfig(current_lap=current_lap, total_laps=total_laps), n_trials=n_sim_trials)

        dependency_audit = {
            "exact_joint_causal_factorization_claimed": False,
            "shared_upstream_covariates": {
                "defender_tyre_age": ["M5_tyre_filter_dropoff", "M6_opponent_pit_hazard", "M2_on_track_pass_and_defend_hazards"],
                "gap_s": ["M6_undercut_pressure", "M2_encounter_hazards"],
            },
            "pit_hazard_integration_mechanism": "M6 pit hazard replaces M2 internal PIT_STOP_ABORT hazard via proportional simplex rescaling (IIA approximation); pit probabilities are NOT multiplied, but shared tyre-age conditioning across M6 and M2 non-pit hazards is approximate rather than an exact joint likelihood.",
            "injected_driver_skills": {"attacker_skill_index": round(att_skill, 4), "defender_skill_index": round(def_skill, 4), **driver_skill_sources},
        }

        bundle = {
            "context": {"mode": ctx.mode.value, "forecast_ts_s": ctx.forecast_ts_s, "provenance": ctx.provenance, "completeness": ctx.data_completeness},
            "causal_audit": causal_audit,
            "dependency_audit": dependency_audit,
            "abstention_gate": abstention,
            "tyre_state_space": {"filtered_deg_slope_s_per_lap": round(filt["final_deg_slope_s_per_lap"], 4), "forecast": tyre_fc},
            "opponent_strategy": opp,
            "multi_horizon_overtaking": multi_horizon_overtake,
            "standalone_m1_diagnostic": m1_diag,
            "competing_risk_encounter": cr_out,
            "race_outcome_distribution": race_out,
        }
        bundle["coherence_audit"] = audit_coherence_invariants(bundle)
        return bundle


def audit_coherence_invariants(bundle: dict[str, Any]) -> dict[str, Any]:
    """Programmatic verifier asserting numerical probability coherence across the unified bundle."""
    checks: dict[str, bool] = {}
    mh = bundle["multi_horizon_overtaking"]
    h_vals = [mh["next_corner"], mh["next_sector"], mh["next_lap"], mh["next_3_laps"]]
    checks["horizon_monotonicity"] = all(0.0 <= h_vals[i] <= h_vals[i + 1] <= 1.0 for i in range(3))

    cr = bundle["competing_risk_encounter"]
    checks["encounter_simplex_conservation"] = cr["max_simplex_conservation_error"] < 1e-5

    duality_err = max(
        abs((cr["defensive_retention_marginal"][k] + cr["cumulative_incidence"]["PASS_CONVERTED"][k]) - 1.0)
        for k in range(len(cr["steps"]))
    )
    checks["attack_defence_duality_exact"] = duality_err < 1e-5

    opp_h1 = bundle["opponent_strategy"]["step_hazards"][0]
    enc_pit1 = cr["cumulative_incidence"]["PIT_STOP_ABORT"][0]
    checks["opponent_pit_hazard_consistent"] = abs(enc_pit1 - opp_h1) < 1e-4

    # Verify epistemic uncertainty is either genuinely computed from bootstrap OR failed closed via abstention!
    ab = bundle["abstention_gate"]
    ep_avail = ab.get("uncertainty", {}).get("epistemic_uncertainty_available", False)
    checks["epistemic_uncertainty_genuine_or_abstained"] = bool(ep_avail or ab.get("abstained", False))

    ro = bundle.get("race_outcome_distribution")
    if ro and ro.get("status") == "OK":
        checks["doubly_stochastic_race_matrix"] = (ro["doubly_stochastic_max_row_err"] < 1e-6 and ro["doubly_stochastic_max_col_err"] < 1e-6)
        checks["win_le_podium_le_points"] = all(
            d["win_prob"] <= d["podium_prob"] + 1e-6 and d["podium_prob"] <= d["points_prob"] + 1e-6
            for d in ro["drivers"]
        )
    return {"all_invariants_satisfied": all(checks.values()), "checks": checks}
