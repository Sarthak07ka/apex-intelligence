"""Selected Azerbaijan 2023 race exchanges corroborated by public reporting."""
REPORT = ("https://www.formula1.com/en/latest/article/perez-leads-red-bull-one-two-in-dramatic-"
          "azerbaijan-gp-to-cut-verstappens.3UgBHOtrbFlmDdYEixNuDR")
SC_DEBRIEF = ("https://www.formula1.com/en/latest/article/monday-morning-debrief-would-perez-"
              "have-beaten-verstappen-in-baku-without.6lkZhaamvgi0paYenD1OdP")
CLASSIFICATION = "https://www.fia.com/events/fia-formula-one-world-championship/season-2023/azerbaijan-grand-prix/race-classification"
PASS = "corroborated_on_track_pass"
PIT = "corroborated_pit_cycle_exchange"

# The Norris/Hülkenberg late candidates are intentionally omitted because two
# provider records plausibly concern the single report-described pass.
CASES = {
    ("11:09:29.331", 1, 16, 1): (PASS, None, "Start/finish straight", None,
        "Verstappen took the lead from Leclerc using DRS."),
    ("11:13:09.561", 11, 16, 2): (PASS, None, "Turn 1", 1,
        "Pérez passed Leclerc for second after his earlier unsuccessful run."),
    ("11:21:59.348", 11, 1, 1): (PIT, None, None, None,
        "Pérez ultimately inherited the lead through the different pit timings around the safety car."),
    ("11:30:30.042", 1, 16, 2): (PASS, 14, "Run towards Turn 3", None,
        "Verstappen regained second from Leclerc after the safety-car restart."),
    ("11:30:40.948", 14, 55, 4): (PASS, 14, "Turn 4", 4,
        "Alonso opportunistically passed Sainz on the restart."),
    ("11:30:21.121", 18, 63, 6): (PASS, 14, None, None,
        "The report describes Stroll gaining the place on Russell after the restart."),
    ("11:32:00.291", 44, 63, 7): (PASS, 15, None, None,
        "The report describes Hamilton gaining the place on Russell on the subsequent lap."),
    ("11:40:47.734", 44, 18, 6): (PASS, None, "Run towards Turn 1", None,
        "Stroll lost momentum at Turn 16 and Hamilton used the slipstream to take sixth."),
    ("12:36:19.893", 4, 31, 9): (PIT, None, None, None,
        "Norris inherited ninth when Ocon finally stopped."),
}


def reference(candidate):
    date = candidate.get("date", "")
    if not date.startswith("2023-04-30T"):
        return None
    key = (date[11:23], candidate.get("overtaking_driver_number"),
           candidate.get("overtaken_driver_number"), candidate.get("position"))
    if key not in CASES:
        return None
    kind, lap, location, turn, detail = CASES[key]
    return kind, "corroborated", {
        "url": REPORT, "supporting_sources": [REPORT], "reported_lap": lap,
        "reported_location": location, "reported_turn": turn, "detail": detail,
        "timestamp_basis": "provider candidate; external report corroborates action",
    }
