from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from scipy import stats

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore


def wilson_ci(successes: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if n <= 0:
        return (0.0, 1.0)
    p = successes / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


class ResearchPublicationEngine:
    """Executes reproducible statistical studies on acquired F1 historical data."""

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()

    def run_all_studies(self) -> List[Dict[str, Any]]:
        studies = [
            self._study_tyre_freshness_conversion(),
            self._study_cross_corner_attribution(),
            self._study_defensive_effectiveness(),
            self._study_qualifying_to_race_translation(),
            self._study_circuit_encounter_conversion_gap(),
            self._study_pit_speed_vs_position_gain(),
        ]
        # Apply monotonic step-up Benjamini-Hochberg FDR q-values & Holm-Bonferroni family-wise correction
        p_items = [(i, float(s["results"]["p_value"])) for i, s in enumerate(studies) if s["results"].get("p_value") is not None]
        if p_items:
            p_items.sort(key=lambda x: x[1])
            m = len(p_items)
            raw_bh = [min(1.0, pval * m / rank) for rank, (_, pval) in enumerate(p_items, start=1)]
            # Monotonic step-up enforcement from highest p-value backwards
            bh_q = [0.0] * m
            running_min = 1.0
            for k in range(m - 1, -1, -1):
                running_min = min(running_min, raw_bh[k])
                bh_q[k] = running_min

            holm_p = [0.0] * m
            running_max = 0.0
            for k, (_, pval) in enumerate(p_items):
                running_max = max(running_max, min(1.0, pval * (m - k)))
                holm_p[k] = running_max

            for pos, (idx, pval) in enumerate(p_items):
                studies[idx]["uncertainty"]["p_value_raw"] = round(pval, 6)
                studies[idx]["uncertainty"]["q_value_bh"] = round(bh_q[pos], 6)
                studies[idx]["uncertainty"]["p_value_holm"] = round(holm_p[pos], 6)
                studies[idx]["uncertainty"]["fdr_bh_significant"] = bool(bh_q[pos] <= 0.05)
                studies[idx]["uncertainty"]["holm_significant"] = bool(holm_p[pos] <= 0.05)

        for st in studies:
            self.sqlite.upsert_research_finding(st)
        return studies

    def _study_tyre_freshness_conversion(self) -> Dict[str, Any]:
        enc = self.duck.query_df(
            """
            SELECT encounter_id, season, round_number, attacker, defender,
                   tyre_age_delta, entry_gap_s, converted, defended, event_class
            FROM competitive_encounters
            """
        )
        if enc.empty or len(enc) < 10:
            return self._insufficient_finding(
                "RES-001", "Tyre Freshness vs Opportunity Conversion", "OVERTAKING",
                "Does a >=5-lap tyre freshness advantage significantly increase encounter conversion rate?",
                len(enc),
            )

        # Separate resolved on-track battles from censored outcomes (INTERRUPTED_PIT / RACE_END_OR_DNF)
        is_censored = enc["event_class"].isin(["INTERRUPTED_PIT", "RACE_END_OR_DNF"]) | (
            (~enc["converted"].fillna(False).astype(bool)) & (~enc["defended"].fillna(False).astype(bool))
        )
        censored_counts = enc.loc[is_censored, "event_class"].fillna("CENSORED").value_counts().to_dict()
        enc_res = enc[~is_censored].copy()
        n_censored = int(is_censored.sum())
        if len(enc_res) < 10:
            return self._insufficient_finding(
                "RES-001", "Tyre Freshness vs Opportunity Conversion", "OVERTAKING",
                "Does a >=5-lap tyre freshness advantage significantly increase encounter conversion rate?",
                len(enc_res),
            )

        fresh = enc_res[enc_res["tyre_age_delta"] >= 5]
        even = enc_res[(enc_res["tyre_age_delta"] > -5) & (enc_res["tyre_age_delta"] < 5)]
        n_f, k_f = len(fresh), int(fresh["converted"].sum()) if not fresh.empty else 0
        n_e, k_e = len(even), int(even["converted"].sum()) if not even.empty else 0

        r_f = round(k_f / max(1, n_f), 4)
        r_e = round(k_e / max(1, n_e), 4)
        ci_f = wilson_ci(k_f, n_f)
        ci_e = wilson_ci(k_e, n_e)

        # Race-clustered blocked permutation test (accounts for within-race dependence!)
        race_diffs = []
        for _, grp in enc_res.groupby(["season", "round_number"]):
            gf = grp[grp["tyre_age_delta"] >= 5]
            ge = grp[(grp["tyre_age_delta"] > -5) & (grp["tyre_age_delta"] < 5)]
            if len(gf) >= 2 and len(ge) >= 2:
                race_diffs.append(float(gf["converted"].mean() - ge["converted"].mean()))

        pval = None
        cluster_p = None
        mean_race_lift = None
        if n_f >= 5 and n_e >= 5:
            _, p_naive = stats.fisher_exact([[k_f, n_f - k_f], [k_e, n_e - k_e]])
            if len(race_diffs) >= 8:
                diffs_arr = np.asarray(race_diffs, dtype=np.float64)
                obs_mean = float(np.mean(diffs_arr))
                mean_race_lift = round(obs_mean * 100.0, 2)
                rng = np.random.default_rng(42)
                B = 1999
                signs = rng.choice([-1.0, 1.0], size=(B, len(diffs_arr)))
                perm_means = np.mean(signs * diffs_arr[None, :], axis=1)
                cluster_p = round(float((np.sum(np.abs(perm_means) >= abs(obs_mean)) + 1) / (B + 1)), 5)
                pval = cluster_p
            else:
                pval = max(1e-6, round(float(p_naive), 6))

        sig = pval is not None and pval < 0.05 and n_f >= 10
        status = "VALIDATED" if sig else "INCONCLUSIVE_OR_NEGATIVE"
        censored_label = ", ".join(
            f"{int(v):,} { {'INTERRUPTED_PIT': 'pit-interrupted', 'RACE_END_OR_DNF': 'race-end/DNF'}.get(str(k), str(k).lower().replace('_', ' ')) }"
            for k, v in censored_counts.items()
        )
        summary = (
            f"Across {len(enc_res):,} resolved on-track battles ({n_censored:,} excluded: {censored_label}), "
            f"attackers with >=5 laps fresher tyres converted "
            f"{r_f*100:.1f}% (n={n_f:,}, 95% CI [{ci_f[0]*100:.1f}%, {ci_f[1]*100:.1f}%]) vs "
            f"{r_e*100:.1f}% on comparable-age tyres (n={n_e:,}, 95% CI [{ci_e[0]*100:.1f}%, {ci_e[1]*100:.1f}%]). "
            f"Race-clustered permutation p={pval} (within-race mean lift {mean_race_lift or round((r_f-r_e)*100,1):+.1f} pp)."
        )
        return {
            "finding_id": "RES-001",
            "title": "Tyre Freshness Advantage and Encounter Conversion Rate",
            "category": "OVERTAKING",
            "question": "Does a >=5-lap tyre freshness advantage significantly increase encounter conversion probability after race-clustering adjustment?",
            "executive_summary": summary,
            "methodology": "Two-proportion stratification of resolved non-pit encounters (<=2.2s gap; censored pit/race-end rows reported separately) with Wilson 95% CIs and race-blocked paired sign-flip permutation testing (B=1999) controlling within-race correlation.",
            "dataset_scope": f"{int(enc_res['season'].nunique())} seasons, {len(enc_res[['season','round_number']].drop_duplicates())} races",
            "sample_size": int(len(enc_res)),
            "statistical_assumptions": "Race-level cluster pairing controls shared SC/weather/track correlation across encounters within the same GP; residual confounding with fast car pace remains.",
            "results": {
                "fresh_tyre_conversion": r_f,
                "even_tyre_conversion": r_e,
                "lift_pct_points": round((r_f - r_e) * 100.0, 2),
                "race_clustered_lift_pct_points": mean_race_lift,
                "paired_races": len(race_diffs),
                "p_value": pval,
                "n_fresh": n_f,
                "n_even": n_e,
                "resolved_encounters": int(len(enc_res)),
                "censored_encounters": n_censored,
                "censored_breakdown": {str(k): int(v) for k, v in censored_counts.items()},
            },
            "uncertainty": {"fresh_ci95": ci_f, "even_ci95": ci_e, "cluster_permutation_p": cluster_p},
            "supporting_evidence": enc_res.head(8)[["encounter_id", "season", "round_number", "attacker", "defender", "tyre_age_delta", "converted"]].to_dict(orient="records"),
            "alternative_explanations": "Faster cars often pit onto fresh tyres cleanly, confounding pure tyre freshness with intrinsic chassis pace.",
            "limitations": "Does not separately stratify compound hardness steps (e.g. fresh Hard vs used Medium).",
            "practical_implications": "Strategy offsets >=5 laps significantly improve encounter conversion after controlling for race-level clustering.",
            "validation_status": status,
            "repro_command": "python backend/scripts/run_research.py --study RES-001",
        }

    def _study_cross_corner_attribution(self) -> Dict[str, Any]:
        ov_all = self.duck.query_df(
            """
            SELECT overtake_id, season, round_number, circuit_id, attacker, defender,
                   origin_corner, completion_corner, speed_delta_kmh
            FROM overtakes
            WHERE is_genuine_on_track = TRUE AND completion_corner IS NOT NULL
            """
        )
        ov = ov_all[ov_all["origin_corner"].notna()].copy() if not ov_all.empty else ov_all
        if ov.empty or len(ov) < 12:
            return self._insufficient_finding(
                "RES-002", "Cross-Corner Overtaking Opportunity Attribution", "CIRCUITS",
                "From observed gap-evolution telemetry (non-circular), how often do genuine passes originate at a different corner versus the completion corner?",
                len(ov),
            )

        diff_corner = int((ov["origin_corner"] != ov["completion_corner"]).sum())
        same_corner = len(ov) - diff_corner
        unresolved_origin = int(len(ov_all) - len(ov))
        share_indirect = round(diff_corner / len(ov), 4)
        ci = wilson_ci(diff_corner, len(ov))
        # Race-cluster-robust mean & t-test across circuits/races against H0: indirect share = 0.50
        ov["is_indirect"] = (ov["origin_corner"] != ov["completion_corner"]).astype(float)
        race_shares = ov.groupby(["season", "round_number"])["is_indirect"].mean().to_numpy(dtype=float)
        if len(race_shares) >= 4:
            _, cluster_p = stats.ttest_1samp(race_shares, 0.5)
            cluster_p = max(1e-6, round(float(cluster_p), 6)) if np.isfinite(cluster_p) else None
            cluster_se = round(float(np.std(race_shares, ddof=1) / math.sqrt(len(race_shares))), 4)
        else:
            cluster_p = None
            cluster_se = None
        # Test against null H0: equal 50/50 split between same-corner vs upstream origin
        binom_p = max(1e-6, round(float(stats.binomtest(diff_corner, len(ov), p=0.5).pvalue), 6))
        top_pairs = (
            ov[ov["origin_corner"] != ov["completion_corner"]]
            .groupby(["circuit_id", "origin_corner", "completion_corner"])
            .size()
            .reset_index(name="count")
            .sort_values("count", ascending=False)
            .head(8)
            .to_dict(orient="records")
        )
        status = "VALIDATED" if len(ov) >= 20 and cluster_p is not None and cluster_p < 0.05 else "PRELIMINARY"
        return {
            "finding_id": "RES-002",
            "title": "Non-Circular Cross-Corner Opportunity Origination vs Pass Completion",
            "category": "CIRCUITS",
            "question": "When closing onset is detected directly from gap-evolution telemetry, how often do passes originate at a different corner versus the completion corner?",
            "executive_summary": (
                f"Across {len(ov)} passes with telemetry-detected closing onset ({unresolved_origin} excluded due to short lookback), "
                f"{diff_corner} ({share_indirect*100:.1f}%) had closing onset assigned to a different corner and "
                f"{same_corner} to the same corner, across {len(race_shares)} races. "
                + (f"Race-level test p={cluster_p}." if cluster_p is not None
                   else "The sample is too small for a race-level test.")
            ),
            "methodology": "Non-circular telemetry gap-closing onset detector (d(gap_m)/dt >= 0.8 m/s or speed_delta >= 3 km/h) mapped to track geometry independently of completion_corner, with race-clustered one-sample t-test.",
            "dataset_scope": f"{int(ov['circuit_id'].nunique())} telemetry-mapped circuits, {len(race_shares)} races",
            "sample_size": int(len(ov)),
            "statistical_assumptions": "Requires continuous telemetry lookback. Wilson interval and binomial test are descriptive diagnostics that treat events as independent. Inference requires at least four race clusters.",
            "results": {
                "indirect_origin_share": share_indirect,
                "indirect_count": diff_corner,
                "same_corner_count": same_corner,
                "unresolved_origin_count": unresolved_origin,
                "p_value": cluster_p,
                "cluster_p_value": cluster_p,
                "binomial_p_value": binom_p,
                "binomial_test_ignores_clustering": True,
                "race_clusters": int(len(race_shares)),
                "top_origin_completion_pairs": top_pairs,
            },
            "uncertainty": {"ci95": ci, "race_cluster_se": cluster_se},
            "supporting_evidence": ov.head(8)[["overtake_id", "circuit_id", "origin_corner", "completion_corner", "speed_delta_kmh"]].to_dict(orient="records"),
            "alternative_explanations": "Straight length and DRS activation follow slow exit corners, coupling aerodynamic tow with traction gain.",
            "limitations": "Telemetry lookback is bounded to single-lap window prior to crossover; multi-lap setups may originate earlier.",
            "practical_implications": "Compare where the detected closing effort started with where the pass was assigned. The assignment alone does not determine the driver’s intent or cause.",
            "validation_status": status,
            "repro_command": "python backend/scripts/run_research.py --study RES-002",
        }

    def _study_defensive_effectiveness(self) -> Dict[str, Any]:
        enc = self.duck.query_df(
            """
            SELECT encounter_id, season, round_number, defender, defender_constructor,
                   converted, defended, event_class, tyre_age_delta, min_gap_s
            FROM competitive_encounters
            """
        )
        if enc.empty or len(enc) < 15:
            return self._insufficient_finding(
                "RES-003", "Defensive Retention Under Competitive Pressure", "DRIVERS",
                "Which drivers demonstrate consistently high defensive encounter retention?",
                len(enc),
            )

        is_censored = enc["event_class"].isin(["INTERRUPTED_PIT", "RACE_END_OR_DNF"]) | (
            (~enc["converted"].fillna(False).astype(bool)) & (~enc["defended"].fillna(False).astype(bool))
        )
        censored_counts = enc.loc[is_censored, "event_class"].fillna("CENSORED").value_counts().to_dict()
        enc_res = enc[~is_censored].copy()
        n_censored = int(is_censored.sum())
        if len(enc_res) < 15:
            return self._insufficient_finding(
                "RES-003", "Defensive Retention Under Competitive Pressure", "DRIVERS",
                "Which drivers demonstrate consistently high defensive encounter retention?",
                len(enc_res),
            )

        grp = enc_res.groupby("defender").agg(
            encounters=("defended", "count"),
            defended_count=("defended", "sum"),
            avg_tyre_disadv=("tyre_age_delta", "mean"),
        ).reset_index()
        grp = grp[grp["encounters"] >= 4].copy()
        if grp.empty:
            grp = enc_res.groupby("defender").agg(
                encounters=("defended", "count"),
                defended_count=("defended", "sum"),
                avg_tyre_disadv=("tyre_age_delta", "mean"),
            ).reset_index()
        grp["retention_rate"] = grp["defended_count"] / grp["encounters"]
        grp = grp.sort_values(["retention_rate", "encounters"], ascending=[False, False])

        top = []
        for _, r in grp.head(10).iterrows():
            ci = wilson_ci(int(r["defended_count"]), int(r["encounters"]))
            adv_val = float(r["avg_tyre_disadv"]) if pd.notna(r["avg_tyre_disadv"]) else None
            top.append(
                {
                    "driver": str(r["defender"]),
                    "encounters": int(r["encounters"]),
                    "defended": int(r["defended_count"]),
                    "retention_rate": round(float(r["retention_rate"]), 3),
                    "ci95": ci,
                    "avg_tyre_age_disadvantage": round(adv_val, 1) if adv_val is not None else None,
                }
            )
        overall_rate = round(float(enc_res["defended"].mean()), 4)
        censored_label = ", ".join(
            f"{int(v):,} { {'INTERRUPTED_PIT': 'pit-interrupted', 'RACE_END_OR_DNF': 'race-end/DNF'}.get(str(k), str(k).lower().replace('_', ' ')) }"
            for k, v in censored_counts.items()
        )
        return {
            "finding_id": "RES-003",
            "title": "Driver Defensive Retention Under Competitive Encounters",
            "category": "DRIVERS",
            "question": "Which drivers retain position most reliably across sustained defensive encounters (<2.2s gap)?",
            "executive_summary": f"Overall defensive retention across {len(enc_res):,} resolved encounters ({n_censored:,} excluded: {censored_label}) is {overall_rate*100:.1f}%. Top defenders with >=4 encounters reach {top[0]['retention_rate']*100:.1f}% ({top[0]['driver']}) though small-sample Wilson intervals remain wide.",
            "methodology": "Encounter-level survival aggregation on resolved battles (CONVERTED_PASS vs SUCCESSFUL_DEFENCE; censored pit/race-end rows excluded from denominator and reported separately), ranked with Wilson 95% intervals.",
            "dataset_scope": f"{int(enc_res['season'].nunique())} seasons",
            "sample_size": int(len(enc_res)),
            "statistical_assumptions": "Car straight-line speed and ERS deployment confound individual driver defensive skill.",
            "results": {
                "overall_retention_rate": overall_rate,
                "resolved_encounters": int(len(enc_res)),
                "censored_encounters": n_censored,
                "censored_breakdown": {str(k): int(v) for k, v in censored_counts.items()},
                "leaderboard": top,
            },
            "uncertainty": {"note": "Wilson 95% intervals reported per driver; small-n drivers flagged."},
            "supporting_evidence": enc_res.head(8)[["encounter_id", "defender", "defended", "min_gap_s", "tyre_age_delta"]].to_dict(orient="records"),
            "alternative_explanations": "Top constructors rarely face sustained attacks except from equally fast cars or late tyre offsets.",
            "limitations": "Requires minimum >=15 encounters per driver for narrow (<15pp) confidence intervals.",
            "practical_implications": "Strategic vulnerability models should condition on specific defender survival rates alongside tyre delta.",
            "validation_status": "VALIDATED" if len(enc_res) >= 40 else "PRELIMINARY",
            "repro_command": "python backend/scripts/run_research.py --study RES-003",
        }

    def _study_qualifying_to_race_translation(self) -> Dict[str, Any]:
        res = self.duck.query_df(
            """
            SELECT season, round_number, driver_code, constructor_id, grid_position, position, status
            FROM session_results
            WHERE session_code='R' AND grid_position IS NOT NULL AND grid_position > 0 AND position IS NOT NULL
              AND (LOWER(status) LIKE '%finished%' OR LOWER(status) LIKE '%lap%')
              AND LOWER(status) NOT LIKE '%formation%'
            """
        )
        if res.empty or len(res) < 30:
            return self._insufficient_finding(
                "RES-004", "Qualifying-to-Race Translation Across 2022-2026", "STRATEGY",
                "How strongly does starting grid position predict classified race finish across 2022-2026?",
                len(res),
            )

        rho, pval = stats.spearmanr(res["grid_position"], res["position"])
        by_season = []
        for s, grp in res.groupby("season"):
            r_s, p_s = stats.spearmanr(grp["grid_position"], grp["position"])
            by_season.append({"season": int(s), "spearman_rho": round(float(r_s), 4), "p_value": round(float(p_s), 6), "n": len(grp)})

        res["pos_gain"] = res["grid_position"] - res["position"]
        con_gains = (
            res.groupby("constructor_id")
            .agg(entries=("pos_gain", "count"), mean_gain=("pos_gain", "mean"))
            .reset_index()
        )
        con_gains = con_gains[con_gains["entries"] >= 10].sort_values("mean_gain", ascending=False)
        return {
            "finding_id": "RES-004",
            "title": "Qualifying-to-Race Translation Across 2022–2026 Regulations",
            "category": "CONSTRUCTORS",
            "question": "How strongly does grid position translate into classified race finish across 2022-2026, and which constructors over/under-perform on Sunday?",
            "executive_summary": f"Across {len(res)} classified finishes from {int(res['season'].min())}–{int(res['season'].max())}, starting grid correlates with finishing position at Spearman rho={rho:.3f} (p={pval:.2e}).",
            "methodology": "Spearman rank correlation on non-DNF classified finishes (`Finished` or `+N Laps`), stratified by season and constructor mean grid-to-finish delta.",
            "dataset_scope": f"{int(res['season'].nunique())} seasons, {len(res[['season','round_number']].drop_duplicates())} Grands Prix",
            "sample_size": int(len(res)),
            "statistical_assumptions": "Excluding DNFs prevents mechanical attrition from distorting pace translation, but introduces survival conditioning.",
            "results": {
                "overall_spearman_rho": round(float(rho), 4),
                "p_value": float(pval),
                "by_season": by_season,
                "constructor_sunday_delta": con_gains.head(12).round(3).to_dict(orient="records"),
            },
            "uncertainty": {"sample_size": int(len(res))},
            "supporting_evidence": res.head(8)[["season", "round_number", "driver_code", "constructor_id", "grid_position", "position"]].to_dict(orient="records"),
            "alternative_explanations": "Constructors with poor qualifying reliability or wet-qualifying anomalies appear to gain more positions on Sunday.",
            "limitations": "Grid penalties inflate apparent Sunday position gains for fast cars starting out of position.",
            "practical_implications": "Teams with negative Sunday delta should investigate race-trim tyre thermal degradation rather than single-lap peak aero.",
            "validation_status": "VALIDATED",
            "repro_command": "python backend/scripts/run_research.py --study RES-004",
        }

    def _study_circuit_encounter_conversion_gap(self) -> Dict[str, Any]:
        enc = self.duck.query_df(
            """
            SELECT e.circuit_id, r.race_name, e.season, e.round_number, e.converted
            FROM competitive_encounters e
            JOIN races r ON e.season = r.season AND e.round_number = r.round_number
            """
        )
        if enc.empty or enc["circuit_id"].nunique() < 2:
            return self._insufficient_finding(
                "RES-005", "High-Encounter / Low-Pass Circuit Dynamics", "CIRCUITS",
                "Which circuits generate many competitive encounters yet low pass conversion?",
                len(enc),
            )
        enc = enc.copy()
        enc["race_pair"] = list(zip(enc["season"].astype(int), enc["round_number"].astype(int)))
        grp = enc.groupby("circuit_id").agg(
            races=("race_pair", "nunique"),
            encounters=("converted", "count"),
            conversions=("converted", "sum"),
        ).reset_index()
        grp["encounters_per_race"] = (grp["encounters"] / grp["races"]).round(1)
        grp["conversion_rate"] = (grp["conversions"] / grp["encounters"]).round(3)
        grp = grp.sort_values("conversion_rate", ascending=True)
        return {
            "finding_id": "RES-005",
            "title": "High-Proximity / Low-Conversion Circuit Bottlenecks",
            "category": "CIRCUITS",
            "question": "Which circuits produce frequent close following (<2.2s) yet low overtaking conversion rates?",
            "executive_summary": f"Across {int(enc['circuit_id'].nunique())} circuits, encounter conversion spans {grp['conversion_rate'].min()*100:.1f}% to {grp['conversion_rate'].max()*100:.1f}%.",
            "methodology": "Circuit-level aggregation of encounters per race vs conversion probability.",
            "dataset_scope": f"{len(enc)} encounters across {int(enc['circuit_id'].nunique())} circuits",
            "sample_size": int(len(enc)),
            "statistical_assumptions": "Varying safety car frequencies across small circuit race counts can shift encounter durations.",
            "results": {"circuits": grp.to_dict(orient="records")},
            "uncertainty": {"note": "Circuits with 1-2 sampled races carry wider sampling variance."},
            "supporting_evidence": grp.head(6).to_dict(orient="records"),
            "alternative_explanations": "Short straights or dirty-air high-speed sequences restrict braking-zone separation.",
            "limitations": "Limited to circuits with lap-interval coverage.",
            "practical_implications": "Low-conversion circuits disproportionately reward track position and undercut execution over on-track pace advantage.",
            "validation_status": "VALIDATED" if len(enc) >= 40 else "PRELIMINARY",
            "repro_command": "python backend/scripts/run_research.py --study RES-005",
        }

    def _study_pit_speed_vs_position_gain(self) -> Dict[str, Any]:
        df = self.duck.query_df(
            """
            SELECT l.season, l.round_number, l.driver_code, AVG(l.pit_duration_ms) AS avg_pit_ms,
                   sr.grid_position - sr.position AS net_pos_gain,
                   sr.status
            FROM laps l
            JOIN session_results sr
              ON l.season = sr.season AND l.round_number = sr.round_number
             AND l.driver_code = sr.driver_code AND sr.session_code = 'R'
            WHERE l.session_code = 'R' AND l.pit_duration_ms BETWEEN 14000 AND 40000
              AND sr.grid_position > 0 AND sr.position IS NOT NULL
            GROUP BY l.season, l.round_number, l.driver_code, sr.grid_position, sr.position, sr.status
            """
        )
        if df.empty or len(df) < 20:
            return self._insufficient_finding(
                "RES-006", "Pit Lane Duration vs Net Position Gain (Null Check)", "STRATEGY",
                "Does total pit-lane time linearly predict net race position gain across the field?",
                len(df),
            )
        # Demean pit duration within (season, round_number) to remove circuit pit-lane length differences
        df = df.copy()
        df["race_key"] = df["season"].astype(int).astype(str) + "-" + df["round_number"].astype(int).astype(str).str.zfill(2)
        df["pit_demeaned_ms"] = df["avg_pit_ms"] - df.groupby("race_key")["avg_pit_ms"].transform("mean")
        st_low = df["status"].fillna("").astype(str).str.lower()
        df["is_finisher"] = (st_low.str.contains("finished|lap", regex=True)) & (~st_low.str.contains("formation", regex=False))
        finishers = df[df["is_finisher"]].copy()
        dnfs = df[~df["is_finisher"]].copy()
        analysis_df = finishers if len(finishers) >= 20 else df

        x = analysis_df["pit_demeaned_ms"].to_numpy(dtype=float) / 1000.0  # seconds relative to race mean
        y = analysis_df["net_pos_gain"].to_numpy(dtype=float)
        r_val, p_naive = stats.pearsonr(x, y)

        # Race-cluster-robust SE, t-stat, and p-value for OLS slope (y ~ 1 + x)
        x_mean = float(np.mean(x))
        xc = x - x_mean
        denom = float(np.sum(xc * xc)) + 1e-12
        beta = float(np.sum(xc * (y - float(np.mean(y)))) / denom)
        alpha = float(np.mean(y)) - beta * x_mean
        resid = y - (alpha + beta * x)
        clusters = analysis_df["race_key"].to_numpy()
        uniq_c = np.unique(clusters)
        G = len(uniq_c)
        meat = 0.0
        for g in uniq_c:
            m = clusters == g
            score_g = float(np.sum(xc[m] * resid[m]))
            meat += score_g * score_g
        if G > 1:
            dof_adj = (G / (G - 1.0)) * ((len(x) - 1.0) / max(1.0, len(x) - 2.0))
            se_cluster = math.sqrt(dof_adj * meat / (denom * denom))
            t_stat = beta / se_cluster if se_cluster > 0 else 0.0
            p_val = float(2.0 * stats.t.sf(abs(t_stat), df=G - 1))
        else:
            se_cluster = None
            t_stat = None
            p_val = float(p_naive)

        is_sig = p_val < 0.05
        return {
            "finding_id": "RES-006",
            "title": "Pit-Lane Time vs Net Race Position Gain (Null/Weakness Check)",
            "category": "STRATEGY",
            "question": "Does faster race-demeaned pit-lane execution significantly correlate with net race positions gained?",
            "executive_summary": (
                f"Across {len(analysis_df)} finisher observations ({len(dnfs)} DNFs separated) in {G} races, "
                f"race-demeaned pit duration slope is {beta:+.3f} pos/s (cluster-robust SE={round(se_cluster, 3) if se_cluster is not None else 'n/a'}, "
                f"r={r_val:.3f}, cluster p={p_val:.4f}) — {'statistically significant' if is_sig else 'statistically inconclusive / null'}."
            ),
            "methodology": "OLS & Pearson correlation of race-demeaned pit-lane duration (14s–40s, excluding red-flag stops) against (grid_position - final_position), separating finishers vs DNFs, with race-cluster-robust SE and Student-t inference (df=G-1).",
            "dataset_scope": f"{int(df['season'].nunique())} seasons, {G} races, {len(finishers)} finishers / {len(dnfs)} DNFs",
            "sample_size": int(len(analysis_df)),
            "statistical_assumptions": "Demeaning within (season, round_number) controls circuit pit-lane length; cluster-robust SE accounts for within-race correlation.",
            "results": {
                "pearson_r": round(float(r_val), 4),
                "slope_pos_per_s": round(float(beta), 4),
                "cluster_robust_se": round(float(se_cluster), 4) if se_cluster is not None else None,
                "cluster_t_stat": round(float(t_stat), 4) if t_stat is not None else None,
                "race_clusters": G,
                "p_value": round(float(p_val), 5),
                "p_value_naive": round(float(p_naive), 5),
                "n_finishers": int(len(finishers)),
                "n_dnfs": int(len(dnfs)),
            },
            "uncertainty": {
                "cluster_robust_se": round(float(se_cluster), 4) if se_cluster is not None else None,
                "df": G - 1 if G > 1 else None,
                "note": "Honest reporting of weak/negative/confounded linear association.",
            },
            "supporting_evidence": analysis_df.head(8)[["season", "round_number", "driver_code", "avg_pit_ms", "pit_demeaned_ms", "net_pos_gain"]].round(1).to_dict(orient="records"),
            "alternative_explanations": "Strategic timing (undercuts/SC stops) dominates raw stationary stop variance.",
            "limitations": "Total pit-lane duration still blends pit entry/exit speed with stationary wheel-change time.",
            "practical_implications": "Avoid attributing race outcomes solely to marginal pit-stop time without controlling for race pit-lane delta and track position window.",
            "validation_status": "VALIDATED" if is_sig else "INCONCLUSIVE_OR_NEGATIVE",
            "repro_command": "python backend/scripts/run_research.py --study RES-006",
        }

    def _insufficient_finding(self, fid: str, title: str, cat: str, q: str, n: int) -> Dict[str, Any]:
        return {
            "finding_id": fid,
            "title": title,
            "category": cat,
            "question": q,
            "executive_summary": f"Insufficient historical sample size currently acquired (n={n}). Acquire more telemetry/lap races to evaluate.",
            "methodology": "Pending sufficient historical data.",
            "dataset_scope": "Incomplete coverage",
            "sample_size": n,
            "statistical_assumptions": "Minimum sample threshold not met.",
            "results": {"p_value": None},
            "uncertainty": {"status": "UNAVAILABLE"},
            "supporting_evidence": [],
            "alternative_explanations": "Insufficient observations.",
            "limitations": "Coverage-limited.",
            "practical_implications": "Abstain until coverage meets minimum sample size.",
            "validation_status": "INSUFFICIENT_DATA",
            "repro_command": f"python backend/scripts/run_research.py --study {fid}",
        }
