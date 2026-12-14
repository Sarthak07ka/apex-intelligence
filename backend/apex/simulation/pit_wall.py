from __future__ import annotations

from typing import Any, Dict, List, Optional

import pandas as pd

from apex.db.duck_store import DuckStore
from apex.models.backtester import HistoricalBacktester
from apex.simulation.strategy_engine import StrategySimulator


class VirtualPitWallEngine:
    """Combines point-in-time reconstruction, predictive models, and counterfactual strategy ranking."""

    def __init__(self, duck: Optional[DuckStore] = None) -> None:
        self.duck = duck or DuckStore()
        self.simulator = StrategySimulator(self.duck)
        self.backtester = HistoricalBacktester(duck=self.duck)

    def get_pit_wall_briefing(
        self, season: int, round_number: int, lap_number: int, driver_code: str
    ) -> Dict[str, Any]:
        driver_code = driver_code.upper()
        laps_df = self.duck.query_df(
            """
            SELECT * FROM laps
            WHERE season=? AND round_number=? AND session_code='R' AND lap_number <= ?
            ORDER BY lap_number, position
            """,
            [season, round_number, lap_number],
        )
        race_info = self.duck.query(
            "SELECT * FROM races WHERE season=? AND round_number=?", [season, round_number]
        )
        if laps_df.empty or not race_info:
            return {"supported": False, "reason": "No lap records available up to requested lap."}

        total_laps = int(race_info[0]["total_laps"] or 58)
        cur_lap = laps_df[laps_df["lap_number"] == lap_number]
        drv_cur = cur_lap[cur_lap["driver_code"] == driver_code]
        if drv_cur.empty:
            return {"supported": False, "reason": f"Driver {driver_code} not active on lap {lap_number}."}

        drow = drv_cur.iloc[0]
        cur_pos = int(drow["position"]) if pd.notna(drow["position"]) else 10
        cur_comp = str(drow["compound"] or "MEDIUM").upper()
        cur_age = int(drow["tyre_life"]) if pd.notna(drow["tyre_life"]) else 1

        # Point-in-time overtake & outcome forecasts at lap_number
        bt = self.backtester.run_lap_backtest(season, round_number, lap_number, freeze_record=False)
        threats = [
            f for f in bt.get("overtake_forecasts", []) if f["defender"] == driver_code
        ]
        opportunities = [
            f for f in bt.get("overtake_forecasts", []) if f["attacker"] == driver_code
        ]

        # Generate and rank 4 candidate tactical options from lap_number
        remaining = max(1, total_laps - lap_number)
        alt_comp = "HARD" if cur_comp != "HARD" else "MEDIUM"
        options_specs = [
            ("STAY_OUT", "Stay Out (No immediate stop)", []),
            ("BOX_NOW_HARD", f"Box Lap {lap_number + 1} -> {alt_comp}", [{"pit_lap": lap_number + 1, "next_compound": alt_comp}]),
            ("EXTEND_4_LAPS", f"Extend +4 Laps (Box L{min(total_laps - 1, lap_number + 4)} -> SOFT)", [{"pit_lap": min(total_laps - 1, lap_number + 4), "next_compound": "SOFT"}] if remaining > 5 else []),
            ("UNDERCUT_NOW", f"Aggressive Undercut L{lap_number + 1} -> MEDIUM", [{"pit_lap": lap_number + 1, "next_compound": "MEDIUM"}]),
        ]

        ranked_options: List[Dict[str, Any]] = []
        for opt_id, label, stops in options_specs:
            sim = self.simulator.simulate_race_strategy(
                season=season,
                round_number=round_number,
                driver_code=driver_code,
                pit_stops=stops,
                from_lap=lap_number,
                n_monte_carlo=120,
            )
            if sim.get("supported"):
                ranked_options.append(
                    {
                        "option_id": opt_id,
                        "label": label,
                        "pit_stops": stops,
                        "expected_total_time_s": sim["expected_total_time_s"],
                        "time_p10_s": sim["time_p10_s"],
                        "time_p90_s": sim["time_p90_s"],
                        "expected_position": sim["expected_position"],
                        "prob_gain_positions": sim["prob_gain_positions"],
                        "prob_lose_positions": sim["prob_lose_positions"],
                        "assumptions": sim["assumptions"],
                    }
                )

        ranked_options.sort(key=lambda o: o["expected_total_time_s"])
        best_t = ranked_options[0]["expected_total_time_s"] if ranked_options else 0.0
        for o in ranked_options:
            o["delta_to_best_s"] = round(o["expected_total_time_s"] - best_t, 2)

        # Undercut / Overcut traffic window check (where would driver rejoin with ~21.5s pit loss?)
        pit_loss_est = ranked_options[0]["assumptions"]["pit_loss_s"] if ranked_options else 21.5
        drv_gap = float(drow["gap_to_leader_s"]) if pd.notna(drow["gap_to_leader_s"]) else 0.0
        rejoin_gap = drv_gap + pit_loss_est
        rejoin_traffic = []
        for _, r in cur_lap.iterrows():
            g = r.get("gap_to_leader_s")
            if pd.notna(g) and abs(float(g) - rejoin_gap) <= 3.0 and str(r["driver_code"]) != driver_code:
                rejoin_traffic.append(
                    {
                        "driver_code": str(r["driver_code"]),
                        "position": int(r["position"]) if pd.notna(r["position"]) else None,
                        "gap_at_rejoin_s": round(float(g) - rejoin_gap, 2),
                    }
                )

        return {
            "supported": True,
            "season": season,
            "round_number": round_number,
            "race_name": str(race_info[0]["race_name"]),
            "lap_number": lap_number,
            "total_laps": total_laps,
            "driver_code": driver_code,
            "situation": {
                "position": cur_pos,
                "compound": cur_comp,
                "tyre_age": cur_age,
                "gap_to_leader_s": drv_gap,
                "interval_ahead_s": float(drow["interval_s"]) if pd.notna(drow["interval_s"]) else None,
                "last_lap_ms": float(drow["lap_time_ms"]) if pd.notna(drow["lap_time_ms"]) else None,
            },
            "opportunities": opportunities,
            "threats": threats,
            "rejoin_traffic_cars": rejoin_traffic,
            "ranked_strategies": ranked_options,
        }
