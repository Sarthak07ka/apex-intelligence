from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.processing.drivers_constructors import DriverConstructorIntelligence


class ResearchCopilotEngine:
    """
    Structured, evidence-grounded APEX Research Copilot.
    Queries actual DuckDB/SQLite analytical endpoints and cites exact observations,
    never fabricating unsupported race events or causal claims.
    """

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()
        self.drv_con = DriverConstructorIntelligence(self.duck)

    def ask(
        self,
        question: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        ctx = context or {}
        q_low = question.lower().strip()
        season = ctx.get("season")
        round_number = ctx.get("round_number")
        driver_ctx = ctx.get("driver_code")
        circuit_ctx = ctx.get("circuit_id")

        # Extract 3-letter driver codes mentioned in question
        known_drivers = {
            r["driver_code"]
            for r in self.duck.query("SELECT DISTINCT driver_code FROM session_results")
        }
        mentioned_drivers = [
            tok.upper()
            for tok in re.findall(r"\b[A-Za-z]{3}\b", question)
            if tok.upper() in known_drivers
        ]
        if not mentioned_drivers and driver_ctx:
            mentioned_drivers = [str(driver_ctx).upper()]

        # Extract year if mentioned
        year_match = re.search(r"\b(202[2-7])\b", question)
        if year_match:
            season = int(year_match.group(1))

        citations: List[Dict[str, Any]] = []
        actions: List[Dict[str, str]] = []
        answer_parts: List[str] = []
        limitations: List[str] = []

        # Route 1: Defensive / Overtaking / Position loss question
        if any(k in q_low for k in ("defend", "defensive", "overtake", "pass", "lose", "position", "autopsy")):
            if mentioned_drivers:
                drv = mentioned_drivers[0]
                ov_counts = self.duck.query(
                    """
                    SELECT COUNT(*) AS total,
                           SUM(CASE WHEN is_genuine_on_track THEN 1 ELSE 0 END) AS genuine
                    FROM overtakes
                    WHERE (attacker = ? OR defender = ?)
                      AND (? IS NULL OR season = ?)
                      AND (? IS NULL OR round_number = ?)
                    """,
                    [drv, drv, season, season, round_number, round_number],
                )
                ov_total = int((ov_counts[0].get("total") or 0) if ov_counts else 0)
                ov_genuine = int((ov_counts[0].get("genuine") or 0) if ov_counts else 0)
                ov_rows = self.duck.query(
                    """
                    SELECT overtake_id, season, round_number, lap_number, attacker, defender,
                           event_class, is_genuine_on_track, completion_corner, origin_corner,
                           tyre_age_delta, speed_delta_kmh, confidence
                    FROM overtakes
                    WHERE (attacker = ? OR defender = ?)
                      AND (? IS NULL OR season = ?)
                      AND (? IS NULL OR round_number = ?)
                    ORDER BY is_genuine_on_track DESC, season DESC, round_number DESC, lap_number ASC
                    LIMIT 8
                    """,
                    [drv, drv, season, season, round_number, round_number],
                )
                enc_rows = self.duck.query(
                    """
                    SELECT COUNT(*) AS n,
                           SUM(CASE WHEN defender = ? AND defended THEN 1 ELSE 0 END) AS def_ok,
                           SUM(CASE WHEN defender = ? THEN 1 ELSE 0 END) AS def_tot,
                           SUM(CASE WHEN attacker = ? AND converted THEN 1 ELSE 0 END) AS att_ok,
                           SUM(CASE WHEN attacker = ? THEN 1 ELSE 0 END) AS att_tot
                    FROM competitive_encounters
                    WHERE (attacker = ? OR defender = ?)
                      AND (? IS NULL OR season = ?)
                    """,
                    [drv, drv, drv, drv, drv, drv, season, season],
                )
                es = enc_rows[0] if enc_rows else {}
                answer_parts.append(
                    f"**{drv} Encounter & Overtake Evidence** ({f'Season {season}' if season else 'All acquired seasons'}): "
                    f"Defended {es.get('def_ok') or 0}/{es.get('def_tot') or 0} encounters; converted {es.get('att_ok') or 0}/{es.get('att_tot') or 0} attacks."
                )
                if ov_rows:
                    showing_note = f" (showing top {len(ov_rows)})" if ov_total > len(ov_rows) else ""
                    answer_parts.append(
                        f"Found {ov_total} classified position-exchange events ({ov_genuine} genuine on-track){showing_note}."
                    )
                    for o in ov_rows[:4]:
                        tyre_delta_str = (
                            f"{int(o['tyre_age_delta']):+d}L" if o.get("tyre_age_delta") is not None else "N/A"
                        )
                        conf_str = f"{float(o['confidence']):.2f}" if o.get("confidence") is not None else "N/A"
                        citations.append(
                            {
                                "type": "OVERTAKE",
                                "id": o["overtake_id"],
                                "summary": f"{o['season']} R{o['round_number']:02d} L{o['lap_number']}: {o['attacker']} > {o['defender']} [{o['event_class']}] (Corner {o['completion_corner'] or 'N/A'}, Tyre delta {tyre_delta_str}, conf {conf_str})",
                            }
                        )
                    actions.append({"label": f"Inspect {ov_rows[0]['overtake_id']} in Autopsy Studio", "route": f"/autopsy/{ov_rows[0]['overtake_id']}"})
                else:
                    limitations.append(f"No telemetry-processed overtakes recorded yet for {drv} in the selected scope.")

        # Route 2: Driver comparison
        if any(k in q_low for k in ("compare", "vs", "driver", "pace", "braking", "exit")) and len(mentioned_drivers) >= 1:
            drvs = mentioned_drivers[:2]
            placeholders = ", ".join(["?"] * len(drvs))
            profs = self.duck.query(
                f"""
                SELECT * FROM driver_profiles
                WHERE driver_code IN ({placeholders})
                  AND (? IS NULL OR season = ?)
                ORDER BY season DESC
                LIMIT 6
                """,
                [*drvs, season, season],
            )
            if profs:
                for p in profs[:4]:
                    fmt = lambda val, spec: f"{val:{spec}}" if isinstance(val, (int, float)) else "N/A"
                    answer_parts.append(
                        f"**{p['driver_code']} ({p['season']}, {p['constructor_id']})**: Race Pace Z={fmt(p.get('race_pace_z'), '+.2f')}, Quali Z={fmt(p.get('qualifying_pace_z'), '+.2f')}, Consistency={fmt(p.get('consistency_score'), '.2f')}, Tyre Mgmt={fmt(p.get('tyre_management_score'), '.2f')} (n={p.get('sample_laps', 0)} clean laps, ±{fmt(p.get('uncertainty_radius'), '.2f')})."
                    )
                    citations.append({"type": "DRIVER_PROFILE", "id": f"{p['season']}:{p['driver_code']}", "summary": f"{p['driver_code']} {p['season']} DNA profile"})
                actions.append({"label": "Open Driver Intelligence", "route": "/drivers"})

        # Route 3: Constructor weaknesses
        if any(k in q_low for k in ("constructor", "team", "weakness", "strategy", "strateg")):
            weak_list = self.drv_con.get_constructor_weaknesses(season)
            matched = [
                w
                for w in weak_list
                if re.search(rf"\b{re.escape(w['constructor_id'].replace('_', ' ').lower())}\b", q_low)
                or re.search(rf"\b{re.escape(w['constructor_name'].lower())}\b", q_low)
            ]
            target_list = matched if matched else weak_list[:3]
            for w in target_list:
                w_desc = "; ".join(x["metric"] for x in w["identified_weaknesses"]) or "No statistically flagged recurring weakness above threshold."
                answer_parts.append(
                    f"**{w['constructor_name']}**: {w['race_entries']} race entries, avg Grid P{w['avg_grid']} -> Finish P{w['avg_finish']}, DNF {w['dnf_rate']*100:.1f}%. Flagged patterns: {w_desc}"
                )
                citations.append({"type": "CONSTRUCTOR", "id": w["constructor_id"], "summary": f"{w['constructor_name']} weakness audit"})
            actions.append({"label": "Open Constructor Explorer", "route": "/constructors"})

        # Route 4: Predictive models / forecasts / backtest
        if any(k in q_low for k in ("model", "predict", "forecast", "brier", "auc", "calibration", "backtest")):
            models = self.sqlite.list_models()
            op = [m for m in models if m["stage"] == "OPERATIONAL"]
            for m in op:
                met = m["metrics"]
                answer_parts.append(
                    f"**Operational Model `{m['model_id']}` ({m['target']})**: {m['model_family']}, Leakage Audit={'PASS' if m['leakage_audit_passed'] else 'FAIL'}, Metrics={ {k: v for k, v in met.items() if k in ('roc_auc','brier_score','mae_ms','ece')} }."
                )
                citations.append({"type": "MODEL_REGISTRY", "id": m["model_id"], "summary": f"Operational {m['target']} model"})
            actions.append({"label": "Open Prediction Tournament", "route": "/tournament"})

        # Route 5: Research findings fallback / general research search
        if not answer_parts or any(k in q_low for k in ("research", "finding", "study", "tyre", "corner", "circuit", "anomaly")):
            findings = self.sqlite.list_research_findings()
            for f in findings[:3]:
                answer_parts.append(f"**{f['finding_id']} — {f['title']}** [{f['validation_status']}]: {f['executive_summary']}")
                citations.append({"type": "RESEARCH_FINDING", "id": f["finding_id"], "summary": f["title"]})
            actions.append({"label": "Open Research Library", "route": "/research"})

        if not answer_parts:
            answer_parts.append(
                "No directly matching records were found in the currently acquired scope. Try specifying a driver code (e.g. VER, HAM, NOR, LEC), season (2022–2026), constructor, or predictive model query."
            )
            limitations.append("Query did not match an acquired driver, constructor, or research entity.")

        return {
            "question": question,
            "context": ctx,
            "answer": "\n\n".join(answer_parts),
            "citations": citations,
            "recommended_actions": actions,
            "limitations": limitations,
            "provenance": "Grounded directly in APEX DuckDB + SQLite analytical stores (zero synthetic fabrication).",
        }
