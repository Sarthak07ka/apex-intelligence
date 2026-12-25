from __future__ import annotations

from collections import defaultdict
from typing import Any

from apex.db.duck_store import DuckStore

CORNER_NAMES = {
    "spa": {1: "La Source", 2: "Eau Rouge", 3: "Raidillon", 5: "Les Combes"},
    "silverstone": {
        1: "Abbey", 2: "Farm", 3: "Village", 4: "The Loop", 5: "Aintree",
        6: "Brooklands", 7: "Luffield", 8: "Woodcote", 9: "Copse",
        10: "Maggotts", 12: "Becketts", 14: "Chapel", 15: "Stowe",
        16: "Vale", 17: "Club",
    },
}


def build_corner_study(
    duck: DuckStore, circuit: dict[str, Any], season: int | None, session_code: str = "R"
) -> dict:
    circuit_id = circuit["circuit_id"]
    params = [circuit_id] if season is None else [circuit_id, season]
    scope = "circuit_id = ?" if season is None else "circuit_id = ? AND season = ?"
    # Check whether overtakes carries a session_code column before adding SQL predicate
    ovt_cols = {row.get("name") for row in duck.query("PRAGMA table_info('overtakes')")}
    if "session_code" in ovt_cols:
        ovt_scope = f"{scope} AND session_code = ?"
        ovt_params = [*params, session_code]
    else:
        ovt_scope = scope
        ovt_params = params

    exposure = duck.query(
        f"""
        SELECT season, round_number, corner_number, passages_count
        FROM corner_metrics WHERE {scope} AND passages_count > 0
        """,
        params,
    )
    pass_counts = duck.query(
        f"""
        SELECT season, round_number, completion_corner AS corner_number,
               COUNT(*) AS passes, COUNT(confidence) AS confidence_n, AVG(confidence) AS confidence
        FROM overtakes WHERE {ovt_scope} AND is_genuine_on_track = TRUE
        GROUP BY season, round_number, completion_corner
        """,
        ovt_params,
    )
    counts_by_corner = defaultdict(list)
    for row in pass_counts:
        counts_by_corner[row["corner_number"]].append(row)
    exposure_by_corner = defaultdict(dict)
    for row in exposure:
        exposure_by_corner[row["corner_number"]][row["season"], row["round_number"]] = row["passages_count"]

    names = CORNER_NAMES.get(circuit_id, {})
    numbers = {int(c["number"]) for c in circuit.get("corners", [])}
    numbers.update(number for number in counts_by_corner if number is not None)
    numbers.update(exposure_by_corner)
    numbers.update(names)
    corners = []
    for number in sorted(numbers):
        passes = counts_by_corner[number]
        sessions = exposure_by_corner[number]
        passages = sum(sessions.values())
        assigned = sum(row["passes"] for row in passes)
        rated = sum(
            row["passes"] for row in passes if (row["season"], row["round_number"]) in sessions
        )
        confidence_rows = [row for row in passes if row["confidence"] is not None]
        confidence_weight = sum(row["confidence_n"] for row in confidence_rows)
        corners.append({
            "corner_number": number,
            "name": names.get(number),
            "assigned_overtakes": assigned if passages or assigned else None,
            "sampled_sessions": len(sessions),
            "sampled_passages": passages,
            "overtakes_in_sampled_sessions": rated if passages else None,
            "overtakes_per_1000_passages": round(1000 * rated / passages, 2) if passages else None,
            "mean_attribution_confidence": (
                round(sum(row["confidence"] * row["confidence_n"] for row in confidence_rows) / confidence_weight, 3)
                if confidence_weight else None
            ),
        })
    unassigned = sum(row["passes"] for row in counts_by_corner[None])
    attributed = sum(
        row["passes"]
        for corner_key, rows in counts_by_corner.items()
        if corner_key is not None
        for row in rows
    )
    return {
        "circuit_id": circuit_id,
        "season": season,
        "session_code": session_code,
        "sampled_sessions": len({(row["season"], row["round_number"]) for row in exposure}),
        "attributed_corner_overtakes": attributed,
        "unassigned_overtakes": unassigned,
        "straight_or_unattributed_overtakes": unassigned,
        "scope_note": (
            f"Scoped to session_code={session_code}. Corner-zone passes sit within 260m of a registered "
            "apex; straight-segment passes and passes without telemetry remain in straight_or_unattributed_overtakes."
        ),
        "corners": corners,
    }
