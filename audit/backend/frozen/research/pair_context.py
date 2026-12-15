"""Conservative identity inference for the car ahead from independent timing channels."""
from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
import argparse
import json
import math
import os
import tempfile

from research.encounters import numeric_gap, race_mask
from research.session_index import ROOT, index_path, open_read, utc_us

MAX_POSITION_AGE = 15_000_000
MAX_GAP_AGE = 2_750_000
CONSISTENCY_S = .35


def prior_state(series, t, age):
    times, rows = series
    i = bisect_right(times,t)-1
    return rows[i] if i >= 0 and t-times[i] <= age else None


def infer_ahead(driver, timestamp, interval, positions, gaps):
    """Require a unique neighbouring rank and independent gap-to-leader agreement."""
    current = prior_state(positions.get(driver, ([],[])), timestamp, MAX_POSITION_AGE)
    if not current or not isinstance(current.get("position"),int) or current["position"] < 2:
        return None
    own_gap = numeric_gap(interval)
    if own_gap is None:
        return None
    target_rank = current["position"]-1
    others = []
    for other, series in positions.items():
        if other == driver:
            continue
        item = prior_state(series,timestamp,MAX_POSITION_AGE)
        if item and item.get("position") == target_rank:
            others.append(other)
    if len(others) != 1:
        return None
    ahead = others[0]
    ranked_gap = prior_state(gaps.get(ahead, ([],[])), timestamp, MAX_GAP_AGE)
    if not ranked_gap:
        return None
    leader_gap = ranked_gap.get("gap_to_leader")
    if isinstance(leader_gap,bool) or not isinstance(leader_gap,(int,float)) or not math.isfinite(leader_gap):
        return None
    disagreement = interval["gap_to_leader"]-leader_gap-own_gap
    if leader_gap < 0 or abs(disagreement) > CONSISTENCY_S:
        return None
    return ahead, round(disagreement,6)


def race_study(season,round_number):
    with closing(open_read(index_path(season,round_number))) as db:
        source = dict(db.execute("SELECT * FROM identity").fetchone())
        control = [(r["time_us"],json.loads(r["payload"])) for r in db.execute(
            "SELECT * FROM samples WHERE endpoint='race_control' AND time_us IS NOT NULL ORDER BY time_us")]
        start,end,cautions = race_mask(control)
        if start is None or end is None or end <= start:
            raise ValueError("Observed race bounds are required")
        indexed = {}
        raw = defaultdict(list)
        for row in db.execute("SELECT endpoint,driver,time_us,payload FROM samples "
                              "WHERE endpoint IN ('position','intervals','laps') AND time_us IS NOT NULL "
                              "AND driver>0 ORDER BY endpoint,driver,time_us,rowid"):
            item = json.loads(row["payload"])
            key = row["endpoint"],row["driver"]
            times,rows = indexed.setdefault(key,([],[]))
            times.append(row["time_us"])
            rows.append(item)
            if key[0] == "intervals":
                raw[key[1]].append((row["time_us"],item))
    positions = {driver:series for (kind,driver),series in indexed.items() if kind == "position"}
    gaps = {driver:series for (kind,driver),series in indexed.items() if kind == "intervals"}
    eligible = paired = 0
    pairs = defaultdict(int)
    for driver,rows in raw.items():
        # At most one supported source observation per car per 5-second bin.
        seen = set()
        for at,row in rows:
            if not start <= at < end:
                continue
            gap = numeric_gap(row)
            if gap is None or gap > 1:
                continue
            lap = prior_state(indexed.get(("laps",driver),([],[])),at,180_000_000)
            if (not lap or lap.get("is_pit_out_lap") is not False
                    or not isinstance(lap.get("lap_number"),int) or lap["lap_number"] <= 1
                    or lap["lap_number"] in cautions):
                continue
            duration = lap.get("lap_duration")
            if (not isinstance(duration,(int,float)) or not math.isfinite(duration) or duration <= 0
                    or at >= utc_us(lap["date_start"]) + round(duration*1_000_000)):
                continue
            bucket = (at-start)//5_000_000
            if bucket in seen:
                continue
            seen.add(bucket)
            eligible += 1
            pair = infer_ahead(driver,at,row,positions,gaps)
            if pair:
                paired += 1
                pairs[driver,pair[0]] += 1
    return {"race":source,"evidence":"inferred_pair_timing_context","eligible_close_bins":eligible,
            "identified_bins":paired,"identity_support_fraction":paired/eligible if eligible else None,
            "pairs":[{"following_driver":a,"ahead_driver":b,"bins":n} for (a,b),n in sorted(pairs.items())],
            "scope":"5-second driver bins. Recent rank and numeric leader-gap consistency are required.",
            "limitations":["Rank messages are sparse, so this is a selected coverage diagnostic.",
                           "Pit-in state and same-racing-lap pair identity are not established by these checks.",
                           "These are provisional inferred identities, not labelled encounter outcomes or measured passage rates."]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("season",type=int)
    parser.add_argument("round",type=int)
    args=parser.parse_args()
    result=race_study(args.season,args.round)
    path=ROOT/"data"/f"{args.season}_{args.round}_pairs.json"
    with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,delete=False) as draft:
        name=draft.name
        json.dump(result,draft,indent=2,allow_nan=False)
    os.replace(name,path)
    print(path,result["eligible_close_bins"],result["identified_bins"])
