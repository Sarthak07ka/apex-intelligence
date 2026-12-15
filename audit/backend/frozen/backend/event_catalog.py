"""Paginated discovery of reviewed local event artifacts with explicit coverage."""
import json
import re


def event_catalog(root, kind, query):
    if kind not in {"overtakes", "incidents"}:
        raise ValueError("Unknown event collection")

    def arg(key, default=None):
        return query.get(key, [default])[0]

    limit, offset = int(arg("limit",50)), int(arg("offset",0))
    if not 1 <= limit <= 200 or not 0 <= offset <= 20_000:
        raise ValueError("limit must be 1–200 and offset 0–20000")
    race_filter = arg("race")
    if race_filter is not None and not re.fullmatch(r"20\d{2}-\d{1,2}", race_filter):
        raise ValueError("race must be YYYY-round")
    driver = int(arg("driver")) if arg("driver") is not None else None
    if driver is not None and driver <= 0:
        raise ValueError("driver must be a positive car number")
    selected = arg("classification")
    records = []
    coverage = []
    for file in sorted(root.glob("*_events.json")):
        match = re.fullmatch(r"(20\d{2})_(\d{1,2})_events\.json", file.name)
        if not match:
            continue
        race = f"{int(match[1])}-{int(match[2])}"
        if race_filter and race_filter != race:
            continue
        data = json.loads(file.read_text())
        if (int(data["season"]), int(data["round"])) != tuple(map(int,match.groups())):
            raise ValueError("Event artifact race identity mismatch")
        items = data.get(kind)
        if not isinstance(items,list):
            continue
        coverage.append({"race": race, "records_in_artifact": len(items)})
        for item in items:
            if selected and item.get("classification") != selected:
                continue
            involved = (item.get("attacker"),item.get("defender")) if kind == "overtakes" else item.get("drivers", [])
            if driver is not None and driver not in involved:
                continue
            # Autopsy arrays are only served by a single-event route.
            records.append({**{k:v for k,v in item.items() if k != "autopsy"},
                            "race":race, "detail":f"/api/v1/races/{race}/events/{item['id']}"})
    records.sort(key=lambda row:(tuple(map(int,row["race"].split("-"))), row.get("timestamp") or "",row["id"]))
    return {"events":records[offset:offset+limit], "total":len(records), "coverage":coverage,
            "next_offset":offset+limit if offset+limit < len(records) else None,
            "available":bool(coverage),"scope":"Local investigation artifacts only. Missing race artifacts and zero matching rows are distinct."}
