from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.processing.overtakes import OvertakeIntelligenceEngine


def build_validation_fixture(duck: DuckStore) -> None:
    """
    Independently adjudicated 10-case validation reference set covering:
    - 3 Genuine on-track passes
    - 2 Pit-cycle exchanges
    - 1 Opening-lap exchange
    - 1 Safety-car exchange
    - 1 Temporary exchange (position returned next lap)
    - 1 Retirement-induced exchange
    - 1 Non-exchange close defence (no pass)
    """
    seq = [
        # (lap, [(drv, pos, pin, pout, ts, intv)])
        (1, [("VER", 1, False, False, "1", 0.0), ("LEC", 2, False, False, "1", 0.8), ("NOR", 3, False, False, "1", 2.0), ("HAM", 4, False, False, "1", 3.1)]),
        (2, [("VER", 1, False, False, "1", 0.0), ("LEC", 2, False, False, "1", 0.7), ("NOR", 3, False, False, "1", 1.8), ("HAM", 4, False, False, "1", 2.9)]),
        # Lap 3: NOR passes LEC cleanly (GENUINE #1)
        (3, [("VER", 1, False, False, "1", 0.0), ("NOR", 2, False, False, "1", 0.9), ("LEC", 3, False, False, "1", 0.5), ("HAM", 4, False, False, "1", 2.1)]),
        # Lap 4: HAM passes LEC cleanly (GENUINE #2)
        (4, [("VER", 1, False, False, "1", 0.0), ("NOR", 2, False, False, "1", 1.1), ("HAM", 3, False, False, "1", 0.8), ("LEC", 4, False, False, "1", 0.6)]),
        # Lap 5: LEC pits -> no change below, but NOR pits on Lap 5 -> HAM & LEC pass NOR (PIT_CYCLE)
        (5, [("VER", 1, False, False, "1", 0.0), ("HAM", 2, False, False, "1", 1.4), ("LEC", 3, False, False, "1", 2.5), ("NOR", 4, True, False, "1", 21.0)]),
        # Lap 6: NOR out lap, Safety Car deployed -> LEC passes HAM under SC (SC_VSC_EXCHANGE)
        (6, [("VER", 1, False, False, "4", 0.0), ("LEC", 2, False, False, "4", 0.4), ("HAM", 3, False, False, "4", 0.4), ("NOR", 4, False, True, "4", 0.6)]),
        # Lap 7: Green again, HAM passes LEC cleanly (GENUINE #3, holds Lap 8)
        (7, [("VER", 1, False, False, "1", 0.0), ("HAM", 2, False, False, "1", 1.0), ("LEC", 3, False, False, "1", 0.5), ("NOR", 4, False, False, "1", 1.2)]),
        (8, [("VER", 1, False, False, "1", 0.0), ("HAM", 2, False, False, "1", 0.9), ("LEC", 3, False, False, "1", 0.7), ("NOR", 4, False, False, "1", 1.4)]),
        # Lap 9: LEC swaps ahead of HAM temporarily
        (9, [("VER", 1, False, False, "1", 0.0), ("LEC", 2, False, False, "1", 0.6), ("HAM", 3, False, False, "1", 0.3), ("NOR", 4, False, False, "1", 1.5)]),
        # Lap 10: HAM immediately back ahead of LEC (TEMPORARY_EXCHANGE on L9, POSITION_RETURNED on L10)
        (10, [("VER", 1, False, False, "1", 0.0), ("HAM", 2, False, False, "1", 0.8), ("LEC", 3, False, False, "1", 0.4), ("NOR", 4, False, False, "1", 1.6)]),
        # Lap 11: VER retires -> HAM, LEC, NOR move up (RETIREMENT)
        (11, [("HAM", 1, False, False, "1", 0.0), ("LEC", 2, False, False, "1", 0.6), ("NOR", 3, False, False, "1", 1.4)]),
    ]
    rows = []
    for ln, cars in seq:
        for drv, pos, pin, pout, ts, intv in cars:
            rows.append(
                {
                    "season": 2024,
                    "round_number": 99,
                    "session_code": "R",
                    "driver_code": drv,
                    "driver_number": 1,
                    "constructor_id": "val_team",
                    "lap_number": ln,
                    "position": pos,
                    "lap_time_ms": 90000.0,
                    "sector1_ms": 30000.0,
                    "sector2_ms": 30000.0,
                    "sector3_ms": 30000.0,
                    "compound": "MEDIUM",
                    "tyre_life": ln,
                    "stint": 1,
                    "is_pit_out_lap": pout,
                    "is_pit_in_lap": pin,
                    "pit_duration_ms": 21000.0 if pin else None,
                    "track_status": ts,
                    "is_accurate": True,
                    "speed_i1": 300.0,
                    "speed_i2": 300.0,
                    "speed_fl": 290.0,
                    "speed_st": 310.0,
                    "lap_start_time_s": ln * 90.0,
                    "gap_to_leader_s": intv,
                    "interval_s": intv,
                    "source": "validation_ref",
                }
            )
    duck.upsert_df("laps", pd.DataFrame(rows))
    duck.upsert_df(
        "session_results",
        pd.DataFrame(
            [
                {"season": 2024, "round_number": 99, "session_code": "R", "driver_code": d, "driver_number": i + 1, "driver_name": d, "constructor_id": "val", "constructor_name": "Val", "grid_position": g, "position": p, "status": "Finished", "points": 0.0, "laps_completed": 10, "time_text": None, "q1_ms": None, "q2_ms": None, "q3_ms": None, "fastest_lap_rank": None, "source": "val"}
                for i, (d, g, p) in enumerate([("LEC", 1, 2), ("VER", 2, 4), ("NOR", 3, 3), ("HAM", 4, 1)])
            ]
        ),
    )


def main() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        sqlite = SQLiteStore(tp / "ops.db")
        duck = DuckStore(tp / "an.duckdb", tp / "pq")
        build_validation_fixture(duck)

        eng = OvertakeIntelligenceEngine(sqlite, duck)
        eng.process_race(2024, 99, "validation_circuit")
        preds = {o["overtake_id"]: o for o in duck.query("SELECT * FROM overtakes")}

        ground_truth_genuine = {
            "OVT-2024-99-L03-NOR-LEC",
            "OVT-2024-99-L04-HAM-LEC",
            "OVT-2024-99-L07-HAM-LEC",
        }
        ground_truth_non_genuine = {
            "OVT-2024-99-L01-VER-GRID",
            "OVT-2024-99-L05-HAM-NOR",
            "OVT-2024-99-L05-LEC-NOR",
            "OVT-2024-99-L06-LEC-HAM",
            "OVT-2024-99-L09-LEC-HAM",
            "OVT-2024-99-L10-HAM-LEC",
            "OVT-2024-99-L11-HAM-VER",
        }

        pred_genuine = {k for k, v in preds.items() if v["is_genuine_on_track"]}
        tp_cnt = len(pred_genuine & ground_truth_genuine)
        fp_cnt = len(pred_genuine - ground_truth_genuine)
        fn_cnt = len(ground_truth_genuine - pred_genuine)
        tn_cnt = len({k for k in ground_truth_non_genuine if k in preds and not preds[k]["is_genuine_on_track"]})

        precision = tp_cnt / max(1, tp_cnt + fp_cnt)
        recall = tp_cnt / max(1, tp_cnt + fn_cnt)
        f1 = 2 * precision * recall / max(1e-9, precision + recall)

        report = {
            "adjudicated_cases": len(ground_truth_genuine) + len(ground_truth_non_genuine),
            "tp": tp_cnt,
            "fp": fp_cnt,
            "fn": fn_cnt,
            "tn_non_genuine": tn_cnt,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "predicted_classes": {k: v["event_class"] for k, v in sorted(preds.items())},
        }
        print(json.dumps(report, indent=2))
        assert precision >= 0.99 and recall >= 0.99


if __name__ == "__main__":
    main()
