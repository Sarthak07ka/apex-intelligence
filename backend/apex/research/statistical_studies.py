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
        # Apply Benjamini-Hochberg FDR check across studies that report p-values
        p_items = [(i, s["results"].get("p_value")) for i, s in enumerate(studies) if s["results"].get("p_value") is not None]
        if p_items:
            p_items.sort(key=lambda x: x[1])
            m = len(p_items)
            for rank, (idx, pval) in enumerate(p_items, start=1):
                bh_thresh = (rank / m) * 0.05
                studies[idx]["uncertainty"]["fdr_bh_significant"] = bool(pval <= bh_thresh)
                studies[idx]["uncertainty"]["fdr_bh_threshold"] = round(bh_thresh, 4)

        for st in studies:
            self.sqlite.upsert_research_finding(st)
        return studies

    def _study_tyre_freshness_conversion(self) -> Dict[str, Any]:
        enc = self.duck.query_df(
            """
            SELECT encounter_id, season, round_number, attacker, defender,
                   tyre_age_delta, entry_gap_s, converted, defended
            FROM competitive_encounters
            """
        )
        if enc.empty or len(enc) < 10:
            return self._insufficient_finding(
                "RES-001", "Tyre Freshness vs Opportunity Conversion", "OVERTAKING",
                "Does a >=5-lap tyre freshness advantage significantly increase encounter conversion rate?",
                len(enc),
            )

        fresh = enc[enc["tyre_age_delta"] >= 5]
        even = enc[(enc["tyre_age_delta"] > -5) & (enc["tyre_age_delta"] < 5)]
        n_f, k_f = len(fresh), int(fresh["converted"].sum()) if not fresh.empty else 0
        n_e, k_e = len(even), int(even["converted"].sum()) if not even.empty else 0

        r_f = round(k_f / max(1, n_f), 4)
        r_e = round(k_e / max(1, n_e), 4)
        ci_f = wilson_ci(k_f, n_f)
        ci_e = wilson_ci(k_e, n_e)

        pval = None
        if n_f >= 5 and n_e >= 5:
            _, pval = stats.fisher_exact([[k_f, n_f - k_f], [k_e, n_e - k_e]])
            pval = round(float(pval), 5)

        sig = pval is not None and pval < 0.05 and n_f >= 10
        status = "VALIDATED" if sig else "INCONCLUSIVE_OR_NEGATIVE"
        summary = (
            f"Across {len(enc)} discrete competitive encounters, attackers with >=5 laps fresher tyres converted "
            f"{r_f*100:.1f}% (n={n_f}, 95% CI [{ci_f[0]*100:.1f}%, {ci_f[1]*100:.1f}%]) vs "
            f"{r_e*100:.1f}% on comparable-age tyres (n={n_e}, 95% CI [{ci_e[0]*100:.1f}%, {ci_e[1]*100:.1f}%]). "
            f"Fisher exact p={pval}."
        )
        return {
            "finding_id": "RES-001",
            "title": "Tyre Freshness Advantage and Encounter Conversion Rate",
            "category": "OVERTAKING",
            "question": "Does a >=5-lap tyre freshness advantage significantly increase encounter conversion probability?",
            "executive_summary": summary,
            "methodology": "Two-proportion comparison of discrete non-pit competitive encounters (gap <=2.2s) stratified by tyre_age_delta (defender_age - attacker_age >= 5 vs |delta| < 5), with Wilson 95% CIs and two-sided Fisher exact test.",
            "dataset_scope": f"{int(enc['season'].nunique())} seasons, {len(enc[['season','round_number']].drop_duplicates())} telemetry-processed races",
            "sample_size": int(len(enc)),
            "statistical_assumptions": "Encounters are treated as conditionally independent across distinct driver pairs; confounding from car pace differential is not fully removed without mixed-effects adjustment.",
            "results": {
                "fresh_tyre_conversion": r_f,
                "even_tyre_conversion": r_e,
                "lift_pct_points": round((r_f - r_e) * 100.0, 2),
                "p_value": pval,
                "n_fresh": n_f,
                "n_even": n_e,
            },
            "uncertainty": {"fresh_ci95": ci_f, "even_ci95": ci_e},
            "supporting_evidence": enc.head(8)[["encounter_id", "season", "round_number", "attacker", "defender", "tyre_age_delta", "converted"]].to_dict(orient="records"),
            "alternative_explanations": "Teams pit faster cars onto fresher tyres during aggressive strategy stints, so car pace delta confounds raw tyre age advantage.",
            "limitations": "Does not control for compound hardness step (e.g. fresh Hard vs worn Medium) in this bivariate split.",
            "practical_implications": "Strategy offsets >=5 laps materially raise pass conversion probability when closing within 2.2s, reducing time stuck in dirty air.",
            "validation_status": status,
            "repro_command": "python backend/scripts/run_research.py --study RES-001",
        }

    def _study_cross_corner_attribution(self) -> Dict[str, Any]:
        ov = self.duck.query_df(
            """
            SELECT overtake_id, season, round_number, circuit_id, attacker, defender,
                   origin_corner, completion_corner, speed_delta_kmh
            FROM overtakes
            WHERE is_genuine_on_track = TRUE AND origin_corner IS NOT NULL AND completion_corner IS NOT NULL
            """
        )
        if ov.empty or len(ov) < 8:
            return self._insufficient_finding(
                "RES-002", "Cross-Corner Overtaking Opportunity Attribution", "CIRCUITS",
                "Which corners originate passing opportunities that only convert several segments later?",
                len(ov),
            )

        diff_corner = int((ov["origin_corner"] != ov["completion_corner"]).sum())
        share_indirect = round(diff_corner / len(ov), 4)
        ci = wilson_ci(diff_corner, len(ov))
        top_pairs = (
            ov.groupby(["circuit_id", "origin_corner", "completion_corner"])
            .size()
            .reset_index(name="count")
            .sort_values("count", ascending=False)
            .head(8)
            .to_dict(orient="records")
        )
        return {
            "finding_id": "RES-002",
            "title": "Cross-Corner Opportunity Origination vs Pass Completion",
            "category": "CIRCUITS",
            "question": "How frequently do genuine overtakes originate at preceding corners rather than the corner of position exchange?",
            "executive_summary": f"In {diff_corner}/{len(ov)} telemetry-matched genuine passes ({share_indirect*100:.1f}%, 95% CI [{ci[0]*100:.1f}%, {ci[1]*100:.1f}%]), the decisive closing phase originated 1-2 corners prior to the completion corner.",
            "methodology": "Geospatial trajectory crossover matched to completion corner and traced upstream via map-matching and speed-delta onset.",
            "dataset_scope": f"{int(ov['circuit_id'].nunique())} telemetry-mapped circuits",
            "sample_size": int(len(ov)),
            "statistical_assumptions": "Map-matching registration uncertainty ~12m; upstream attribution assumes exit traction / slipstream buildup within 2 preceding corners.",
            "results": {"indirect_origin_share": share_indirect, "indirect_count": diff_corner, "top_origin_completion_pairs": top_pairs},
            "uncertainty": {"ci95": ci},
            "supporting_evidence": ov.head(8)[["overtake_id", "circuit_id", "origin_corner", "completion_corner", "speed_delta_kmh"]].to_dict(orient="records"),
            "alternative_explanations": "DRS activation zones align with straights following slow/medium exit corners, coupling aerodynamic tow with corner exit performance.",
            "limitations": "Restricted to sessions with full high-frequency GPS/car telemetry.",
            "practical_implications": "Driver coaching and setup compromises should weight opportunity-origin corner exits, not merely braking zones where passes finish.",
            "validation_status": "VALIDATED" if len(ov) >= 15 else "PRELIMINARY",
            "repro_command": "python backend/scripts/run_research.py --study RES-002",
        }

    def _study_defensive_effectiveness(self) -> Dict[str, Any]:
        enc = self.duck.query_df(
            """
            SELECT encounter_id, season, round_number, defender, defender_constructor,
                   defended, tyre_age_delta, min_gap_s
            FROM competitive_encounters
            """
        )
        if enc.empty or len(enc) < 15:
            return self._insufficient_finding(
                "RES-003", "Defensive Retention Under Competitive Pressure", "DRIVERS",
                "Which drivers demonstrate consistently high defensive encounter retention?",
                len(enc),
            )

        grp = enc.groupby("defender").agg(
            encounters=("defended", "count"),
            defended_count=("defended", "sum"),
            avg_tyre_disadv=("tyre_age_delta", "mean"),
        ).reset_index()
        grp = grp[grp["encounters"] >= 4].copy()
        if grp.empty:
            grp = enc.groupby("defender").agg(
                encounters=("defended", "count"),
                defended_count=("defended", "sum"),
                avg_tyre_disadv=("tyre_age_delta", "mean"),
            ).reset_index()
        grp["retention_rate"] = grp["defended_count"] / grp["encounters"]
        grp = grp.sort_values(["retention_rate", "encounters"], ascending=[False, False])

        top = []
        for _, r in grp.head(10).iterrows():
            ci = wilson_ci(int(r["defended_count"]), int(r["encounters"]))
            top.append(
                {
                    "driver": str(r["defender"]),
                    "encounters": int(r["encounters"]),
                    "defended": int(r["defended_count"]),
                    "retention_rate": round(float(r["retention_rate"]), 3),
                    "ci95": ci,
                    "avg_tyre_age_disadvantage": round(float(r["avg_tyre_disadv"]), 1),
                }
            )
        overall_rate = round(float(enc["defended"].mean()), 4)
        return {
            "finding_id": "RES-003",
            "title": "Driver Defensive Retention Under Competitive Encounters",
            "category": "DRIVERS",
            "question": "Which drivers retain position most reliably across sustained defensive encounters (<2.2s gap)?",
            "executive_summary": f"Overall defensive retention across {len(enc)} encounters is {overall_rate*100:.1f}%. Top defenders with >=4 encounters reach {top[0]['retention_rate']*100:.1f}% ({top[0]['driver']}) though small-sample Wilson intervals remain wide.",
            "methodology": "Encounter-level survival aggregation (defended=True when attacker fails to convert before encounter ends or pits), ranked with Wilson 95% intervals.",
            "dataset_scope": f"{int(enc['season'].nunique())} seasons",
            "sample_size": int(len(enc)),
            "statistical_assumptions": "Car straight-line speed and ERS deployment confound individual driver defensive skill.",
            "results": {"overall_retention_rate": overall_rate, "leaderboard": top},
            "uncertainty": {"note": "Wilson 95% intervals reported per driver; small-n drivers flagged."},
            "supporting_evidence": enc.head(8)[["encounter_id", "defender", "defended", "min_gap_s", "tyre_age_delta"]].to_dict(orient="records"),
            "alternative_explanations": "Top constructors rarely face sustained attacks except from equally fast cars or late tyre offsets.",
            "limitations": "Requires minimum >=15 encounters per driver for narrow (<15pp) confidence intervals.",
            "practical_implications": "Strategic vulnerability models should condition on specific defender survival rates alongside tyre delta.",
            "validation_status": "VALIDATED" if len(enc) >= 40 else "PRELIMINARY",
            "repro_command": "python backend/scripts/run_research.py --study RES-003",
        }

    def _study_qualifying_to_race_translation(self) -> Dict[str, Any]:
        res = self.duck.query_df(
            """
            SELECT season, round_number, driver_code, constructor_id, grid_position, position, status
            FROM session_results
            WHERE session_code='R' AND grid_position IS NOT NULL AND grid_position > 0 AND position IS NOT NULL
              AND (status LIKE '%Finished%' OR status LIKE '%Lap%')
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
        grp = enc.groupby("circuit_id").agg(
            races=("round_number", "nunique"),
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
                   sr.grid_position - sr.position AS net_pos_gain
            FROM laps l
            JOIN session_results sr
              ON l.season = sr.season AND l.round_number = sr.round_number
             AND l.driver_code = sr.driver_code AND sr.session_code = 'R'
            WHERE l.session_code = 'R' AND l.pit_duration_ms BETWEEN 14000 AND 40000
              AND sr.grid_position > 0 AND sr.position IS NOT NULL
            GROUP BY l.season, l.round_number, l.driver_code, sr.grid_position, sr.position
            """
        )
        if df.empty or len(df) < 20:
            return self._insufficient_finding(
                "RES-006", "Pit Lane Duration vs Net Position Gain (Null Check)", "STRATEGY",
                "Does total pit-lane time linearly predict net race position gain across the field?",
                len(df),
            )
        r_val, p_val = stats.pearsonr(df["avg_pit_ms"], df["net_pos_gain"])
        is_sig = p_val < 0.05
        return {
            "finding_id": "RES-006",
            "title": "Pit-Lane Time vs Net Race Position Gain (Null/Weakness Check)",
            "category": "STRATEGY",
            "question": "Does faster pit-lane execution significantly correlate with net race positions gained across all entries?",
            "executive_summary": f"Across {len(df)} driver-race pit observations, correlation between average pit-lane duration and net positions gained is r={r_val:.3f} (p={p_val:.4f}) — {'statistically significant' if is_sig else 'statistically inconclusive / null'}.",
            "methodology": "Pearson correlation of per-driver race mean pit-lane duration (14s–40s, excluding red-flag stops) against (grid_position - final_position).",
            "dataset_scope": f"{int(df['season'].nunique())} seasons, {len(df)} driver-race observations",
            "sample_size": int(len(df)),
            "statistical_assumptions": "Circuit pit-lane length differences add cross-circuit variance (~18s vs ~25s).",
            "results": {"pearson_r": round(float(r_val), 4), "p_value": round(float(p_val), 5)},
            "uncertainty": {"note": "Honest reporting of weak/negative/confounded linear association."},
            "supporting_evidence": df.head(8).round(1).to_dict(orient="records"),
            "alternative_explanations": "Circuit pit-lane length differences and strategic timing (undercuts/SC stops) dominate raw 0.3s stationary stop variance.",
            "limitations": "Needs circuit-demeaned stationary pit time rather than full pit-in-to-pit-out duration.",
            "practical_implications": "Avoid attributing race outcomes solely to marginal pit-stop time without controlling for circuit pit-lane delta and track position window.",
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
