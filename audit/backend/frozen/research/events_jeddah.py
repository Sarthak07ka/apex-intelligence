"""Selected Jeddah 2023 adjudications against Formula 1 and FIA race reporting."""
REPORT = ("https://www.formula1.com/en/latest/article/perez-fends-off-verstappen-to-win-action-packed"
          "-saudi-arabian-gp-as-alonso.329xV14gKVrf1iU6dOkISI.329xV14gKVrf1iU6dOkISI")
FIA = "https://www.fia.com/news/f1-perez-wins-jeddah-verstappen-recovers-p2-alonso-third"
PASS = "corroborated_on_track_pass"
PIT = "corroborated_pit_cycle_exchange"
CASES = {
    ("17:08:47.649", 11, 14, 1): (PASS, "Main straight approaching Turn 1", "Pérez retook the lead from Alonso on track."),
    ("17:16:55.031", 16, 44, 7): (PASS, None, "Leclerc advanced past Hamilton with DRS assistance."),
    ("17:21:38.401", 1, 44, 8): (PASS, None, "Verstappen passed Hamilton to take eighth."),
    ("17:24:38.851", 55, 18, 4): (PIT, None, "Sainz gained the place on Stroll through the pit sequence."),
    ("17:24:46.694", 16, 18, 5): (PIT, None, "Leclerc gained the place on Stroll through the pit sequence."),
    ("17:40:31.786", 44, 55, 5): (PASS, "Turn 1 sequence", "Hamilton converted a run on Sainz into fifth after the restart."),
    ("17:43:12.252", 1, 63, 3): (PASS, "Approach to final corner", "Verstappen overtook Russell for third."),
    ("17:45:03.657", 1, 14, 2): (PASS, "Main straight", "Verstappen overtook Alonso for second."),
    ("18:25:04.801", 81, 2, 15): (PASS, None, "Piastri passed Sargeant for fifteenth on the final lap."),
}


def reference(candidate):
    date = candidate.get("date", "")
    if not date.startswith("2023-03-19T"):
        return None
    key = (date[11:23], candidate.get("overtaking_driver_number"),
           candidate.get("overtaken_driver_number"), candidate.get("position"))
    case = CASES.get(key)
    if case is None:
        return None
    classification, location, detail = case
    return classification, "corroborated", {
        "url": REPORT, "reported_location": location, "detail": detail,
        "timestamp_basis": "provider candidate; external report corroborates action",
    }
