"""Hand-reviewed Bahrain 2023 cases, matched to exact provider candidate keys."""
REPORT = ("https://www.formula1.com/en/latest/article/verstappen-leads-1-2-in-bahrain-season"
          "-opener-as-leclerc-retires-and-alonso.40788dU0VkiLz0gxRPo7n1")
PIT_SUMMARY = "https://www.formula1.com/en/results/2023/races/1141/bahrain/pit-stop-summary"
CLASSIFICATION = ("https://www.fia.com/events/fia-formula-one-world-championship/"
                  "season-2023/bahrain-grand-prix/race-classification")

# Keys: UTC time stem (including milliseconds), attacker, defender, new position.
# Lap numbers, completion locations and the outcomes below come from the race report,
# with pit times and retirement classification independently cross-checked.
CASES = {
    ("15:31:04.783", 14, 77, 6): ("corroborated_on_track_pass", 17, "Turn 4", 4,
        "Alonso passed Bottas into Turn 4.", (REPORT,)),
    ("15:32:44.453", 63, 77, 7): ("corroborated_on_track_pass", 18, "Turn 4", 4,
        "Russell passed Bottas at the same turn on the following lap.", (REPORT,)),
    ("15:45:19.173", 11, 16, 2): ("corroborated_on_track_pass", 26, "Turn 1", 1,
        "Pérez completed the pass on Leclerc into Turn 1.", (REPORT,)),
    ("15:56:07.912", 18, 63, 7): ("corroborated_on_track_pass", 32, None, None,
        "Stroll passed Russell after Russell's stop, with warmer tyres reported.", (REPORT, PIT_SUMMARY)),
    ("16:06:16.026", 14, 44, 5): ("corroborated_on_track_pass", 38, "Turn 10", 10,
        "Alonso completed the pass down the inside of Turn 10.", (REPORT,)),
    ("16:16:30.671", 2, 21, 13): ("corroborated_on_track_pass", 44, None, None,
        "Sargeant passed De Vries for P13.", (REPORT,)),
    ("16:18:14.497", 14, 55, 3): ("corroborated_on_track_pass", 45, "after Turn 10", None,
        "Race report attributes the run on Sainz to Alonso's Turn 10 exit and DRS.", (REPORT,)),
    ("15:03:47.219", 14, 44, 5): ("opening_lap_position_change", 1, None, None,
        "Opening-lap timing change. The contemporary report places Hamilton ahead after the Turn 4 contact.",
        (REPORT,)),
    ("15:23:42.384", 14, 44, 6): ("corroborated_pit_cycle_exchange", None, None, None,
        "Hamilton's first pit entry was recorded at 15:23:40 UTC.", (PIT_SUMMARY, REPORT)),
    ("15:25:27.632", 14, 55, 4): ("corroborated_pit_cycle_exchange", None, None, None,
        "Sainz's first pit entry was recorded at 15:25:17 UTC.", (PIT_SUMMARY, REPORT)),
    ("15:58:35.893", 14, 16, 3): ("corroborated_pit_cycle_exchange", None, None, None,
        "Leclerc's second pit entry promoted the yet-to-stop Alonso to third.", (PIT_SUMMARY, REPORT)),
    ("16:04:07.169", 14, 44, 5): ("temporary_on_track_exchange", 37, "Turn 4", 4,
        "Alonso briefly took the place but lost it on the exit.", (REPORT,)),
    ("16:09:57.928", 14, 16, 4): ("corroborated_retirement_exchange", None, None, None,
        "Leclerc slowed to a stop and retired, promoting Alonso. Timing update precedes the VSC message.",
        (REPORT, CLASSIFICATION)),
}


def reference(candidate):
    timestamp = candidate.get("date", "")
    if not timestamp.startswith("2023-03-05T"):
        return None
    key = (timestamp[11:23], candidate["overtaking_driver_number"],
           candidate["overtaken_driver_number"], candidate.get("position"))
    case = CASES.get(key)
    if case is None:
        return None
    classification, lap, name, turn, detail, refs = case
    return classification, "corroborated", {
        "url": refs[0], "supporting_sources": list(refs), "reported_location": name,
        "reported_turn": turn, "reported_lap": lap, "detail": detail,
    }
