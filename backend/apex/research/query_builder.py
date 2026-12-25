from __future__ import annotations

from typing import Any, Dict, List, Optional

from apex.db.duck_store import DuckStore


class ResearchQueryBuilder:
    """Safe, parameterized analytical query engine for custom user-built motorsport investigations."""

    def __init__(self, duck: Optional[DuckStore] = None) -> None:
        self.duck = duck or DuckStore()

    def execute_query(
        self,
        dataset: str = "encounters",
        season: Optional[int] = None,
        circuit_id: Optional[str] = None,
        driver: Optional[str] = None,
        constructor_id: Optional[str] = None,
        compound: Optional[str] = None,
        min_confidence: float = 0.0,
        limit: int = 100,
    ) -> Dict[str, Any]:
        limit = max(1, min(500, int(limit)))
        where: List[str] = ["1=1"]
        params: List[Any] = []

        if dataset == "encounters":
            if season is not None:
                where.append("e.season = ?")
                params.append(season)
            if circuit_id:
                where.append("e.circuit_id = ?")
                params.append(circuit_id)
            if driver:
                where.append("(e.attacker = ? OR e.defender = ?)")
                params.extend([driver.upper(), driver.upper()])
            if constructor_id:
                where.append("(e.attacker_constructor = ? OR e.defender_constructor = ?)")
                params.extend([constructor_id, constructor_id])
            if compound:
                where.append("(e.attacker_compound = ? OR e.defender_compound = ?)")
                params.extend([compound.upper(), compound.upper()])
            if min_confidence > 0:
                where.append("e.confidence >= ?")
                params.append(min_confidence)

            sql_where = " AND ".join(where)
            rows = self.duck.query(
                f"""
                SELECT e.encounter_id, e.season, e.round_number, r.race_name, e.circuit_id,
                       e.attacker, e.defender, e.lap_start, e.lap_end, e.min_gap_s,
                       e.closing_rate_sps, e.attacker_compound, e.defender_compound,
                       e.tyre_age_delta, e.origin_corner, e.conversion_corner,
                       e.converted, e.defended, e.event_class, e.confidence
                FROM competitive_encounters e
                LEFT JOIN races r ON e.season = r.season AND e.round_number = r.round_number
                WHERE {sql_where}
                ORDER BY e.season DESC, e.round_number DESC, e.lap_start ASC
                LIMIT ?
                """,
                [*params, limit],
            )
            agg = self.duck.query(
                f"""
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN e.converted THEN 1 ELSE 0 END) AS converted,
                       AVG(e.min_gap_s) AS avg_min_gap_s,
                       AVG(e.tyre_age_delta) AS avg_tyre_delta
                FROM competitive_encounters e
                WHERE {sql_where}
                """,
                params,
            )
            a = agg[0] if agg else {"total": 0, "converted": 0}
            tot = int(a["total"] or 0)
            summary = {
                "sample_size": tot,
                "conversion_rate": round(int(a["converted"] or 0) / tot, 4) if tot > 0 else None,
                "avg_min_gap_s": round(float(a["avg_min_gap_s"]), 3) if a.get("avg_min_gap_s") is not None else None,
                "avg_tyre_age_delta": round(float(a["avg_tyre_delta"]), 2) if a.get("avg_tyre_delta") is not None else None,
            }
            return {
                "dataset": "competitive_encounters",
                "filters": {"season": season, "circuit_id": circuit_id, "driver": driver, "constructor_id": constructor_id, "compound": compound, "min_confidence": min_confidence},
                "summary": summary,
                "rows": rows,
                "limitations": "Filtered strictly to acquired telemetry/lap-supported races; missing observations are not imputed.",
            }

        elif dataset == "overtakes":
            if season is not None:
                where.append("o.season = ?")
                params.append(season)
            if circuit_id:
                where.append("o.circuit_id = ?")
                params.append(circuit_id)
            if driver:
                where.append("(o.attacker = ? OR o.defender = ?)")
                params.extend([driver.upper(), driver.upper()])
            if constructor_id:
                where.append("(o.attacker_constructor = ? OR o.defender_constructor = ?)")
                params.extend([constructor_id, constructor_id])
            if compound:
                where.append("o.attacker_compound = ?")
                params.append(compound.upper())
            if min_confidence > 0:
                where.append("o.confidence >= ?")
                params.append(min_confidence)

            sql_where = " AND ".join(where)
            rows = self.duck.query(
                f"""
                SELECT o.overtake_id, o.season, o.round_number, r.race_name, o.circuit_id,
                       o.lap_number, o.attacker, o.defender, o.new_position, o.event_class,
                       o.is_genuine_on_track, o.origin_corner, o.completion_corner,
                       o.speed_delta_kmh, o.tyre_age_delta, o.drs_or_assist, o.confidence
                FROM overtakes o
                LEFT JOIN races r ON o.season = r.season AND o.round_number = r.round_number
                WHERE {sql_where}
                ORDER BY o.season DESC, o.round_number DESC, o.lap_number ASC
                LIMIT ?
                """,
                [*params, limit],
            )
            summary = self.duck.query(
                f"""
                SELECT COUNT(*) AS sample_size,
                       COUNT(*) FILTER (WHERE o.is_genuine_on_track) AS genuine_count
                FROM overtakes o
                WHERE {sql_where}
                """,
                params,
            )[0]
            return {
                "dataset": "overtakes",
                "filters": {"season": season, "circuit_id": circuit_id, "driver": driver, "constructor_id": constructor_id, "compound": compound, "min_confidence": min_confidence},
                "summary": summary,
                "rows": rows,
                "limitations": "Includes non-genuine classifications (PIT_CYCLE, OPENING_LAP, SC_VSC) when unfiltered.",
            }

        else:  # incidents
            if season is not None:
                where.append("i.season = ?")
                params.append(season)
            if circuit_id:
                where.append("i.circuit_id = ?")
                params.append(circuit_id)
            if driver:
                where.append("i.driver_code = ?")
                params.append(driver.upper())
            if constructor_id:
                where.append("i.constructor_id = ?")
                params.append(constructor_id)
            if min_confidence > 0:
                where.append("i.confidence >= ?")
                params.append(min_confidence)
            sql_where = " AND ".join(where)
            rows = self.duck.query(
                f"""
                SELECT i.*, r.race_name
                FROM incidents i
                LEFT JOIN races r ON i.season = r.season AND i.round_number = r.round_number
                WHERE {sql_where}
                ORDER BY i.season DESC, i.round_number DESC, i.lap_number ASC
                LIMIT ?
                """,
                [*params, limit],
            )
            summary = self.duck.query(
                f"SELECT COUNT(*) AS sample_size FROM incidents i WHERE {sql_where}",
                params,
            )[0]
            return {
                "dataset": "incidents",
                "filters": {"season": season, "circuit_id": circuit_id, "driver": driver, "constructor_id": constructor_id, "min_confidence": min_confidence},
                "summary": summary,
                "rows": rows,
                "limitations": "Derived from FIA race control messages and official classification statuses.",
            }
