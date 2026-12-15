from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.config import settings
from apex.db.sqlite_store import SQLiteStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("derive_circuit_geometry")


def derive_sampled_geometry(
    season: int, round_number: int, circuit_id: str, circuit_name: str, country: str, locality: str
) -> Dict[str, Any]:
    pq = settings.parquet_dir / "telemetry" / f"season={season}" / f"round={round_number:02d}" / "R.parquet"
    if not pq.exists():
        raise FileNotFoundError(f"Telemetry parquet missing for {season} R{round_number}: {pq}")

    con = duckdb.connect()
    # Select the fastest green-flag flying lap (single lap duration 75-118s, >= 190 valid XY points, min speed >= 45 km/h)
    candidates = con.execute(
        f"""
        SELECT driver_code, lap_number, COUNT(*) AS n_pts,
               AVG(speed_kmh) AS avg_spd, MIN(speed_kmh) AS min_spd
        FROM read_parquet('{pq}')
        WHERE x IS NOT NULL AND y IS NOT NULL AND speed_kmh IS NOT NULL AND lap_number BETWEEN 5 AND 50
        GROUP BY driver_code, lap_number
        HAVING COUNT(*) >= 190 AND MIN(speed_kmh) >= 45.0
           AND (MAX(session_time_s) - MIN(session_time_s)) BETWEEN 75.0 AND 118.0
        ORDER BY AVG(speed_kmh) DESC, COUNT(*) DESC
        LIMIT 1
        """
    ).fetchone()
    if not candidates:
        candidates = con.execute(
            f"""
            SELECT driver_code, lap_number, COUNT(*) AS n_pts,
                   AVG(speed_kmh) AS avg_spd, MIN(speed_kmh) AS min_spd
            FROM read_parquet('{pq}')
            WHERE x IS NOT NULL AND y IS NOT NULL AND speed_kmh IS NOT NULL AND lap_number >= 2
            GROUP BY driver_code, lap_number
            HAVING COUNT(*) >= 180
            ORDER BY COUNT(*) DESC, AVG(speed_kmh) DESC
            LIMIT 1
            """
        ).fetchone()

    drv, lap_no = str(candidates[0]), int(candidates[1])
    df = con.execute(
        f"""
        SELECT session_time_s, speed_kmh, x, y
        FROM read_parquet('{pq}')
        WHERE driver_code = ? AND lap_number = ? AND x IS NOT NULL AND y IS NOT NULL AND speed_kmh IS NOT NULL
        ORDER BY session_time_s
        """,
        [drv, lap_no],
    ).df()
    con.close()

    pts = df[["x", "y"]].to_numpy(dtype=float)
    spd = df["speed_kmh"].to_numpy(dtype=float)
    diffs = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    # Guard against single-sample OpenF1 coordinate jumps (>95 m per tick = 950 tenth-meters)
    step_m = np.where(diffs < 950.0, diffs / 10.0, 0.0)
    cum_m = np.concatenate([[0.0], np.cumsum(step_m)])
    total_len = float(cum_m[-1])

    # Downsample trajectory cleanly to ~260 ordered points
    step = max(1, len(pts) // 260)
    geom = [
        {
            "x": round(float(pts[i, 0]), 1),
            "y": round(float(pts[i, 1]), 1),
            "d": round(float(cum_m[i]), 1),
            "speed": round(float(spd[i]), 1),
        }
        for i in range(0, len(pts), step)
    ]

    # Identify observable corners from smoothed curvature peaks & braking/speed local minima
    dx = np.gradient(pts[:, 0])
    dy = np.gradient(pts[:, 1])
    ang = np.unwrap(np.arctan2(dy, dx))
    ds = np.maximum(np.hypot(dx, dy) / 10.0, 1.0)
    curv = np.abs(np.gradient(ang)) / ds

    sp_s = pd.Series(spd).rolling(5, center=True, min_periods=1).mean().to_numpy()
    curv_s = pd.Series(curv).rolling(5, center=True, min_periods=1).mean().to_numpy()

    corners: List[Dict[str, Any]] = []
    min_spacing_m = 135.0
    for i in range(4, len(pts) - 4):
        is_spd_min = (sp_s[i] <= sp_s[i - 3 : i].min()) and (sp_s[i] <= sp_s[i + 1 : i + 4].min()) and (sp_s[i] < 245.0)
        is_curv_pk = (curv_s[i] >= curv_s[i - 3 : i + 4].max()) and (curv_s[i] > 0.011) and (sp_s[i] < 280.0)
        if not (is_spd_min or is_curv_pk):
            continue
        d_i = float(cum_m[i])
        if corners and (d_i - corners[-1]["distance_m"]) < min_spacing_m:
            # Keep the slower / sharper apex within the same chicane-free zone
            if sp_s[i] < corners[-1]["_spd"] and (d_i - corners[-1]["distance_m"]) < 65.0:
                corners[-1].update(
                    {
                        "x": round(float(pts[i, 0]), 1),
                        "y": round(float(pts[i, 1]), 1),
                        "distance_m": round(d_i, 1),
                        "angle_deg": round(float(np.degrees(curv_s[i] * 30.0)), 1),
                        "_spd": float(sp_s[i]),
                    }
                )
            continue
        corners.append(
            {
                "number": len(corners) + 1,
                "letter": "",
                "x": round(float(pts[i, 0]), 1),
                "y": round(float(pts[i, 1]), 1),
                "distance_m": round(d_i, 1),
                "angle_deg": round(float(np.degrees(curv_s[i] * 30.0)), 1),
                "_spd": float(sp_s[i]),
            }
        )

    for idx, c in enumerate(corners, start=1):
        c["number"] = idx
        c.pop("_spd", None)

    return {
        "circuit_id": circuit_id,
        "layout_version": f"{season}.tel",
        "season_from": season,
        "season_to": season,
        "circuit_name": circuit_name,
        "country": country,
        "locality": locality,
        "length_m": round(total_len, 1),
        "rotation_deg": 0.0,
        "source": "telemetry_sampled_racing_line",
        "registration_uncertainty_m": 15.0,
        "overtaking_assistance_type": "ACTIVE_AERO_MOM" if season >= 2026 else "DRS",
        "geometry": geom,
        "corners": corners,
        "sectors": [],
        "pit_lane": [],
        "drs_zones": [],
    }


def main() -> None:
    sqlite = SQLiteStore()
    targets: List[Tuple[int, int, str, str, str, str]] = [
        (2026, 14, "madring", "Madring Circuit", "Spain", "Madrid"),
        (2026, 16, "sepang", "Sepang International Circuit", "Malaysia", "Kuala Lumpur"),
    ]
    for season, rnd, cid, cname, country, locality in targets:
        circ = derive_sampled_geometry(season, rnd, cid, cname, country, locality)
        sqlite.upsert_circuit(circ)
        logger.info(
            "Registered %s (%s): length_m=%.1f geom_pts=%d corners=%d",
            cid,
            circ["layout_version"],
            circ["length_m"],
            len(circ["geometry"]),
            len(circ["corners"]),
        )


if __name__ == "__main__":
    main()
