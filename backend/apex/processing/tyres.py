from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from apex.db.duck_store import DuckStore

FUEL_CORRECTION_MS_PER_LAP = 60.0  # ~1.7 kg/lap * 0.035s/kg standard F1 fuel burn mass effect


class TyreIntelligenceEngine:
    """Historical stint degradation analysis (fuel-adjusted) and uncertainty-aware tyre forecasting."""

    def __init__(self, duck: Optional[DuckStore] = None) -> None:
        self.duck = duck or DuckStore()

    def analyze_race_stints(self, season: int, round_number: int) -> List[Dict[str, Any]]:
        laps = self.duck.query_df(
            """
            SELECT driver_code, constructor_id, lap_number, stint, compound, tyre_life,
                   lap_time_ms, is_pit_in_lap, is_pit_out_lap, track_status, is_accurate
            FROM laps
            WHERE season=? AND round_number=? AND session_code='R'
              AND lap_time_ms IS NOT NULL
            ORDER BY driver_code, lap_number
            """,
            [season, round_number],
        )
        if laps.empty:
            return []

        # Median race green-flag pace baseline for outlier filtering
        clean_all = laps[(~laps["is_pit_in_lap"]) & (~laps["is_pit_out_lap"]) & (laps["track_status"] == "1")]
        if clean_all.empty:
            return []
        race_med_ms = float(clean_all["lap_time_ms"].median())

        stints_out: List[Dict[str, Any]] = []
        # Group by driver_code, stint (fallback stint=1 if missing)
        laps["stint_eff"] = laps["stint"].fillna(1).astype(int)
        for (drv, stint_id), grp in laps.groupby(["driver_code", "stint_eff"]):
            g = grp.sort_values("lap_number")
            comp = str(g["compound"].dropna().iloc[0]) if g["compound"].notna().any() else "UNKNOWN"
            con_id = str(g["constructor_id"].iloc[0])
            clean = g[
                (~g["is_pit_in_lap"])
                & (~g["is_pit_out_lap"])
                & (g["track_status"] == "1")
                & (g["lap_time_ms"] < race_med_ms * 1.07)
            ].copy()

            lap_start = int(g["lap_number"].min())
            lap_end = int(g["lap_number"].max())
            stint_len = lap_end - lap_start + 1

            deg_raw = None
            deg_fuel_adj = None
            base_pace = None
            r2 = None
            cliff_detected = False

            if len(clean) >= 4:
                ages = clean["tyre_life"].fillna(pd.Series(np.arange(1, len(clean) + 1), index=clean.index)).to_numpy(dtype=float)
                times = clean["lap_time_ms"].to_numpy(dtype=float)
                # Fuel-adjusted lap time: remove fuel weight benefit over race distance
                fuel_adj_times = times + (clean["lap_number"].to_numpy(dtype=float) - lap_start) * FUEL_CORRECTION_MS_PER_LAP

                slope_raw, intercept_raw = np.polyfit(ages, times, 1)
                slope_adj, _ = np.polyfit(ages, fuel_adj_times, 1)
                preds = slope_raw * ages + intercept_raw
                ss_res = float(np.sum((times - preds) ** 2))
                ss_tot = float(np.sum((times - np.mean(times)) ** 2)) + 1e-9
                r2 = round(max(0.0, 1.0 - ss_res / ss_tot), 3)
                deg_raw = round(float(slope_raw), 1)
                deg_fuel_adj = round(float(slope_adj), 1)
                base_pace = round(float(np.percentile(times, 15)), 1)

                # Detect nonlinear drop-off ("cliff") if last 2 laps degrade > 2.2x earlier slope
                if len(times) >= 7:
                    late_excess = float(np.mean(fuel_adj_times[-2:]) - np.mean(fuel_adj_times[-5:-2]))
                    if late_excess > max(650.0, abs(slope_adj) * 4.5):
                        cliff_detected = True

            stints_out.append(
                {
                    "driver_code": str(drv),
                    "constructor_id": con_id,
                    "stint": int(stint_id),
                    "compound": comp,
                    "lap_start": lap_start,
                    "lap_end": lap_end,
                    "stint_length": stint_len,
                    "clean_laps": len(clean),
                    "base_pace_ms": base_pace,
                    "deg_raw_ms_per_lap": deg_raw,
                    "deg_fuel_adjusted_ms_per_lap": deg_fuel_adj,
                    "fit_r2": r2,
                    "cliff_detected": cliff_detected,
                    "laps": [
                        {
                            "lap_number": int(r["lap_number"]),
                            "tyre_life": int(r["tyre_life"]) if pd.notna(r["tyre_life"]) else None,
                            "lap_time_ms": round(float(r["lap_time_ms"]), 1),
                            "is_clean": bool(
                                (not r["is_pit_in_lap"])
                                and (not r["is_pit_out_lap"])
                                and (r["track_status"] == "1")
                                and (r["lap_time_ms"] < race_med_ms * 1.07)
                            ),
                        }
                        for _, r in g.iterrows()
                    ],
                }
            )
        return stints_out

    def get_compound_benchmarks(self, circuit_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Aggregates empirical fuel-adjusted degradation slopes across historical races."""
        where = "AND r.circuit_id = ?" if circuit_id else ""
        params = [circuit_id] if circuit_id else []
        rows = self.duck.query(
            f"""
            SELECT l.season, l.round_number, r.circuit_id, l.driver_code, l.stint, l.compound,
                   l.lap_number, l.tyre_life, l.lap_time_ms
            FROM laps l
            JOIN races r ON l.season = r.season AND l.round_number = r.round_number
            WHERE l.session_code = 'R'
              AND l.compound IN ('SOFT', 'MEDIUM', 'HARD', 'INTERMEDIATE', 'WET')
              AND l.is_pit_in_lap = FALSE AND l.is_pit_out_lap = FALSE
              AND l.track_status = '1'
              AND l.lap_time_ms IS NOT NULL
              {where}
            ORDER BY l.season, l.round_number, l.driver_code, l.stint, l.lap_number
            """,
            params,
        )
        if not rows:
            return []
        df = pd.DataFrame(rows)
        # Filter outliers per race (>1.07 * median)
        meds = df.groupby(["season", "round_number"])["lap_time_ms"].transform("median")
        df = df[df["lap_time_ms"] < meds * 1.07].copy()

        slopes_by_comp: Dict[str, List[float]] = {}
        max_ages: Dict[str, List[int]] = {}
        for (_, _, _, _, _), grp in df.groupby(["season", "round_number", "driver_code", "stint", "compound"]):
            if len(grp) < 5 or grp["tyre_life"].isna().all():
                continue
            comp = str(grp["compound"].iloc[0])
            ages = grp["tyre_life"].to_numpy(dtype=float)
            lnum = grp["lap_number"].to_numpy(dtype=float)
            adj_t = grp["lap_time_ms"].to_numpy(dtype=float) + (lnum - lnum[0]) * FUEL_CORRECTION_MS_PER_LAP
            slope, _ = np.polyfit(ages, adj_t, 1)
            if -100.0 < slope < 450.0:
                slopes_by_comp.setdefault(comp, []).append(float(slope))
                max_ages.setdefault(comp, []).append(int(ages.max()))

        out = []
        for comp, s_list in sorted(slopes_by_comp.items()):
            arr = np.array(s_list)
            out.append(
                {
                    "compound": comp,
                    "sample_stints": len(s_list),
                    "deg_p50_ms_per_lap": round(float(np.median(arr)), 1),
                    "deg_p25_ms_per_lap": round(float(np.percentile(arr, 25)), 1),
                    "deg_p75_ms_per_lap": round(float(np.percentile(arr, 75)), 1),
                    "typical_max_stint_laps": int(np.median(max_ages[comp])),
                }
            )
        return out

    def forecast_stint(
        self,
        compound: str,
        current_tyre_age: int,
        base_lap_ms: float,
        horizon_laps: int = 15,
        circuit_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        benchmarks = {b["compound"]: b for b in self.get_compound_benchmarks(circuit_id)}
        b = benchmarks.get(compound.upper())
        if not b:
            # Fallback across all circuits
            benchmarks_all = {x["compound"]: x for x in self.get_compound_benchmarks(None)}
            b = benchmarks_all.get(compound.upper())

        # Honest fallback priors only if compound unobserved in DB; clamp deg_slope >= 0 so
        # cars never accelerate past the tyre cliff on noisy negative empirical slopes.
        raw_p50 = b["deg_p50_ms_per_lap"] if b else {"SOFT": 95.0, "MEDIUM": 58.0, "HARD": 36.0}.get(compound.upper(), 60.0)
        deg_p50 = max(0.0, float(raw_p50))
        deg_lo = max(0.0, float(b["deg_p25_ms_per_lap"])) if b else deg_p50 * 0.65
        deg_hi = max(deg_lo, float(b["deg_p75_ms_per_lap"])) if b else deg_p50 * 1.45
        typical_max = b["typical_max_stint_laps"] if b else {"SOFT": 18, "MEDIUM": 28, "HARD": 38}.get(compound.upper(), 25)

        trajectory = []
        for k in range(1, horizon_laps + 1):
            age = current_tyre_age + k
            # Nonlinear wear acceleration beyond 85% of typical max stint length
            cliff_mult = 1.0 + max(0.0, (age - typical_max * 0.85) / 8.0) ** 1.4 * 0.35
            net_deg = deg_p50 * cliff_mult - FUEL_CORRECTION_MS_PER_LAP
            pred_ms = base_lap_ms + net_deg * k
            spread = max(120.0, abs(deg_hi - deg_lo) * k * 0.85 + 90.0 * np.sqrt(k))
            trajectory.append(
                {
                    "offset_lap": k,
                    "tyre_age": age,
                    "predicted_ms": round(float(pred_ms), 1),
                    "ci_low_ms": round(float(pred_ms - spread), 1),
                    "ci_high_ms": round(float(pred_ms + spread), 1),
                }
            )

        remaining_competitive = max(0, typical_max - current_tyre_age)
        return {
            "compound": compound.upper(),
            "current_tyre_age": current_tyre_age,
            "empirical_stints_used": b["sample_stints"] if b else 0,
            "provenance": "empirical_historical_model" if b else "prior_fallback",
            "deg_fuel_adjusted_p50_ms": deg_p50,
            "remaining_competitive_laps_est": remaining_competitive,
            "trajectory": trajectory,
        }
