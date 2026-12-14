from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.models.features import audit_zero_leakage, build_overtake_dataset
from apex.models.overtake_model import chronological_race_split, compute_ece


def test_zero_leakage_causality_invariance() -> None:
    rows = []
    res = []
    for rnd in (1, 2, 3):
        for ln in range(1, 26):
            for pos, drv in [(1, "VER"), (2, "NOR"), (3, "LEC")]:
                rows.append(
                    {
                        "season": 2024,
                        "round_number": rnd,
                        "session_code": "R",
                        "driver_code": drv,
                        "lap_number": ln,
                        "position": pos if not (ln > 16 and pos <= 2) else (3 - pos),
                        "lap_time_ms": 89000.0 + pos * 150.0,
                        "compound": "MEDIUM",
                        "tyre_life": ln,
                        "stint": 1,
                        "is_pit_in_lap": False,
                        "is_pit_out_lap": False,
                        "track_status": "1",
                        "interval_s": 0.8 if pos > 1 else 0.0,
                    }
                )
        for pos, drv in [(1, "VER"), (2, "NOR"), (3, "LEC")]:
            res.append({"season": 2024, "round_number": rnd, "driver_code": drv, "grid_position": pos, "position": pos})

    laps_df = pd.DataFrame(rows)
    res_df = pd.DataFrame(res)
    audit = audit_zero_leakage(laps_df, res_df, cutoff_lap=12)
    assert audit["passed"] is True
    assert audit["max_feature_perturbation_delta"] == 0.0

    ds = build_overtake_dataset(laps_df, res_df)
    tr, va, te = chronological_race_split(ds)
    assert set(tr["race_key"]).isdisjoint(set(te["race_key"]))
    assert set(va["race_key"]).isdisjoint(set(te["race_key"]))


def test_ece_calibration_bounds() -> None:
    y = np.array([0, 0, 1, 1, 0, 1, 0, 1])
    p_perfect = np.array([0.0, 0.0, 1.0, 1.0, 0.0, 1.0, 0.0, 1.0])
    assert compute_ece(y, p_perfect) == 0.0
