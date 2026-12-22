import pandas as pd

from apex.db.duck_store import DuckStore
from apex.processing.corner_study import build_corner_study


def test_corner_study_distinguishes_zero_missing_and_unassigned(tmp_path):
    duck = DuckStore(tmp_path / "study.duckdb", tmp_path / "parquet")
    duck.upsert_df("corner_metrics", pd.DataFrame([
        {"season": 2024, "round_number": 1, "circuit_id": "spa", "corner_number": 2, "passages_count": 100},
        {"season": 2024, "round_number": 1, "circuit_id": "spa", "corner_number": 3, "passages_count": 50},
    ]))
    duck.upsert_df("overtakes", pd.DataFrame([
        {"overtake_id": ident, "season": year, "round_number": rnd, "circuit_id": "spa",
         "is_genuine_on_track": genuine, "origin_corner": 3, "completion_corner": corner, "confidence": .9}
        for ident, year, rnd, corner, genuine in [
            ("sample", 2024, 1, 2, True),
            ("outside_sample", 2024, 2, 2, True),
            ("unassigned", 2024, 1, None, True),
            ("pit_cycle", 2024, 1, 3, False),
            ("another_season", 2025, 1, 3, True),
        ]
    ]))
    study = build_corner_study(duck, {"circuit_id": "spa", "corners": [{"number": 4}]}, 2024)
    by_corner = {row["corner_number"]: row for row in study["corners"]}
    assert study["sampled_sessions"] == 1
    assert study["unassigned_overtakes"] == 1
    assert by_corner[2]["name"] == "Eau Rouge"
    assert by_corner[2]["assigned_overtakes"] == 2
    assert by_corner[2]["overtakes_per_1000_passages"] == 10
    assert by_corner[3]["assigned_overtakes"] == 0
    assert by_corner[3]["overtakes_per_1000_passages"] == 0
    assert by_corner[4]["assigned_overtakes"] is None
    assert by_corner[4]["overtakes_per_1000_passages"] is None


def test_corner_study_within_race_events_do_not_validate_across_races(tmp_path):
    from apex.db.sqlite_store import SQLiteStore
    from apex.research.statistical_studies import ResearchPublicationEngine

    duck = DuckStore(tmp_path / "research.duckdb", tmp_path / "parquet")
    duck.upsert_df("overtakes", pd.DataFrame([
        {"overtake_id": str(i), "season": 2024, "round_number": 1, "circuit_id": "spa",
         "origin_corner": 4, "completion_corner": 5, "is_genuine_on_track": True}
        for i in range(30)
    ]))
    finding = ResearchPublicationEngine(SQLiteStore(tmp_path / "ops.db"), duck)._study_cross_corner_attribution()
    assert finding["validation_status"] == "PRELIMINARY"
    assert finding["results"]["race_clusters"] == 1
    assert finding["results"]["p_value"] is None
