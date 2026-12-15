"""Selected Melbourne 2023 examples cross-checked against contemporary reports."""
REPORT = ("https://www.formula1.com/en/latest/article/verstappen-takes-first-ever-australian-gp-win-amid"
          "-huge-drama-in-melbourne.1G5wUCOWxmWQyNeB4hPXTx.1G5wUCOWxmWQyNeB4hPXTx")
FIA = "https://www.fia.com/news/f1-verstappen-wins-incident-packed-australian-grand-prix-ahead-hamilton-and-alonso"
DECISION = (
    "https://www.fia.com/sites/default/files/decision-document/"
    "2023%20Australian%20Grand%20Prix%20-%20Offence%20-%20Car%2055%20-%20Causing%20a%20collision.pdf"
)
CLASSIFICATION = (
    "https://www.fia.com/sites/default/files/decision-document/"
    "2023%20Australian%20Grand%20Prix%20-%20Final%20Race%20Classification.pdf"
)
PASS = "corroborated_on_track_pass"
PIT = "corroborated_pit_cycle_exchange"
RESET = "corroborated_restart_order_reset"
CONTACT = "collision_related_exchange"

# Exact provider key disambiguates repeat exchanges. Null lap and corner values
# are intentional when the independent source gives only a sequence or a region.
CASES = {
    ("05:14:58.582", 44, 63, 1): (
        PIT, None, None, None, "Hamilton inherited the lead during Russell's safety-car pit stop.", (FIA, REPORT)),
    ("05:40:27.908", 1, 44, 1): (
        PASS, None, "Back straight towards Turn 9", None,
        "Verstappen reclaimed the lead from Hamilton using DRS.", (FIA, REPORT)),
    ("05:42:09.766", 63, 10, 4): (
        PASS, None, "Turn 11", 11, "Russell passed Gasly on the outside of Turn 11.", (REPORT,)),
    ("05:55:15.554", 11, 81, 10): (
        PASS, None, "Turn 9", 9, "Pérez passed Piastri for tenth.", (REPORT,)),
    ("05:58:41.239", 55, 10, 4): (
        PASS, None, "Turn 3", 3, "Sainz passed Gasly for fourth into Turn 3.", (REPORT,)),
    ("06:23:51.331", 11, 4, 8): (
        PASS, 43, "Back straight", None, "Pérez passed Norris for eighth.", (FIA, REPORT)),
    ("06:25:25.596", 11, 27, 7): (
        PASS, 44, None, None,
        "Pérez passed Hülkenberg. FIA and Formula 1 narrative reports give different corner numbers.",
        (FIA, REPORT)),
    ("06:35:07.027", 4, 27, 8): (
        PASS, None, "Turn 11 exit sequence", None, "Norris passed Hülkenberg after Turn 11.", (REPORT,)),
    ("07:00:15.134", 55, 14, 4): (
        CONTACT, 57, "Turn 1", 1, "The stewards attributed the order exchange to Sainz hitting Alonso.",
        (DECISION, CLASSIFICATION)),
    ("07:33:09.331", 14, 55, 3): (
        RESET, None, None, None,
        "The final safety-car restart restored Alonso ahead of Sainz using the earlier running order.",
        (FIA, REPORT)),
    ("07:33:17.424", 11, 27, 6): (
        RESET, None, None, None,
        "The final restart order put Pérez ahead of Hülkenberg after the suspended standing restart.",
        (FIA, REPORT)),
    ("07:33:20.065", 4, 27, 7): (
        RESET, None, None, None,
        "The final restart order put Norris ahead of Hülkenberg; the timing record is not a pass.",
        (FIA, REPORT)),
}


def reference(candidate):
    date = candidate.get("date", "")
    if not date.startswith("2023-04-02T"):
        return None
    key = (date[11:23], candidate.get("overtaking_driver_number"),
           candidate.get("overtaken_driver_number"), candidate.get("position"))
    if key not in CASES:
        return None
    classification, lap, location, turn, detail, sources = CASES[key]
    return classification, "corroborated", {
        "url": sources[0], "supporting_sources": list(sources), "reported_lap": lap,
        "reported_location": location, "reported_turn": turn, "detail": detail,
        "timestamp_basis": "provider candidate; external references corroborate action",
    }
