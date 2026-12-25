from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.processing.circuits import CircuitIntelligenceEngine
from apex.processing.drivers_constructors import DriverConstructorIntelligence
from apex.processing.encounters import CompetitiveEncounterEngine
from apex.processing.incidents import IncidentIntelligenceEngine
from apex.processing.overtakes import OvertakeIntelligenceEngine

logger = logging.getLogger(__name__)


class AnalyticalProcessingPipeline:
    """Discovers acquired races and runs reproducible analytical extraction end-to-end."""

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()
        self.encounters = CompetitiveEncounterEngine(self.sqlite, self.duck)
        self.overtakes = OvertakeIntelligenceEngine(self.sqlite, self.duck)
        self.incidents = IncidentIntelligenceEngine(self.sqlite, self.duck)
        self.circuits = CircuitIntelligenceEngine(self.sqlite, self.duck)
        self.driver_con = DriverConstructorIntelligence(self.duck)

    def run_all(self, season: Optional[int] = None) -> Dict[str, Any]:
        where = "AND l.season = ?" if season is not None else ""
        params = [season] if season is not None else []
        races = self.duck.query(
            f"""
            SELECT DISTINCT l.season, l.round_number, r.race_name, r.circuit_id
            FROM laps l
            JOIN races r ON l.season = r.season AND l.round_number = r.round_number
            WHERE l.session_code = 'R' {where}
            ORDER BY l.season, l.round_number
            """,
            params,
        )

        self.sqlite.record_heartbeat("proc-worker-1", "processing", "RUNNING", "discovering_races", {"races": len(races)})

        summary: List[Dict[str, Any]] = []
        failed_races: List[Dict[str, Any]] = []
        n_drv = 0
        try:
            for r in races:
                s, rnd, rname, cid = int(r["season"]), int(r["round_number"]), str(r["race_name"]), str(r["circuit_id"])
                self.sqlite.record_heartbeat("proc-worker-1", "processing", "RUNNING", f"process:{s}:{rnd:02d}")
                try:
                    tel_df = None
                    if self.duck.telemetry_path(s, rnd, "R").exists():
                        tel_df = self.duck.query_telemetry_parquet(s, rnd, "R")

                    n_enc = self.encounters.process_race(s, rnd, cid, tel_df)
                    n_ovt = self.overtakes.process_race(s, rnd, cid, tel_df)
                    n_inc = self.incidents.process_race(s, rnd, cid, tel_df)
                    n_crn = self.circuits.build_corner_metrics_for_race(s, rnd, cid, tel_df) if tel_df is not None else 0

                    tier = "FULLY_SUPPORTED" if tel_df is not None and not tel_df.empty else "PARTIALLY_SUPPORTED"
                    self.sqlite.upsert_coverage(
                        s, rnd, rname, cid, "R", "analytics_bundle", "AVAILABLE",
                        n_enc + n_ovt + n_inc, 20, 20, None, tier, "apex_processing",
                        f"Encounters={n_enc}, Overtakes={n_ovt}, Incidents={n_inc}, Corners={n_crn}"
                    )
                    summary.append(
                        {
                            "season": s,
                            "round": rnd,
                            "race": rname,
                            "encounters": n_enc,
                            "overtakes": n_ovt,
                            "incidents": n_inc,
                            "corners": n_crn,
                            "has_telemetry": tel_df is not None and not tel_df.empty,
                        }
                    )
                    logger.info("Processed %d R%02d (%s): enc=%d ovt=%d inc=%d crn=%d", s, rnd, rname, n_enc, n_ovt, n_inc, n_crn)
                except Exception as exc:
                    err_msg = str(exc)[:300]
                    logger.exception("Failed processing %d R%02d (%s): %s", s, rnd, rname, err_msg)
                    self.sqlite.upsert_coverage(
                        s, rnd, rname, cid, "R", "analytics_bundle", "FAILED",
                        0, 20, 0, None, "DEGRADED", "apex_processing",
                        f"Processing failed: {err_msg[:200]}"
                    )
                    failed_races.append({"season": s, "round": rnd, "race": rname, "error": err_msg})

            try:
                n_drv = self.driver_con.build_driver_profiles(season)
            except Exception as exc:
                logger.exception("Failed building driver profiles: %s", exc)
                failed_races.append({"season": season, "round": 0, "race": "driver_profiles", "error": str(exc)[:300]})
        finally:
            self.sqlite.record_heartbeat(
                "proc-worker-1",
                "processing",
                "IDLE",
                None,
                {
                    "races_processed": len(summary),
                    "races_failed": len(failed_races),
                    "driver_profiles": n_drv,
                },
            )
        return {
            "races_processed": len(summary),
            "races_failed": len(failed_races),
            "failed_races": failed_races,
            "driver_profiles": n_drv,
            "details": summary,
        }
