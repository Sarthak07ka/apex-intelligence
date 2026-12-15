"""Create blinded review packets and estimate accuracy only after complete adjudication."""
import argparse
from collections import defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import random

from research.session_index import index_path, iso_utc, open_read

WINDOW_US = 10_000_000
LABELS = {"pass", "no_pass", "unresolved"}


def stratified_sample(windows, seed, per_stratum):
    """One independent draw within each detector-positive/negative time-window stratum."""
    seed_rng = random.Random(seed)
    groups = defaultdict(list)
    for key, positive in sorted(windows.items()):
        groups[positive].append(key)
    packet, private = [], []
    for detector_result in sorted(groups):
        group = groups[detector_result]
        selected = seed_rng.sample(group, min(per_stratum, len(group)))
        for key in selected:
            season, round_number, start = key
            uid = hashlib.sha256(f"{seed}:{season}:{round_number}:{start}".encode()).hexdigest()[:20]
            packet.append({"id": uid, "race": f"{season}-{round_number}", "start": iso_utc(start),
                           "end": iso_utc(start+WINDOW_US), "label": None, "evidence_url": None})
            private.append({"id": uid, "stratum": str(detector_result).lower(),
                            "population": len(group), "sample_size": len(selected)})
    packet.sort(key=lambda row: row["id"])
    private.sort(key=lambda row: row["id"])
    return packet, private


def population(races):
    windows = {}
    for season, round_number in races:
        with closing(open_read(index_path(season, round_number))) as db:
            summary = db.execute("SELECT state,stored_count FROM partitions WHERE endpoint='overtakes' AND driver=0").fetchone()
            if summary is None or summary["state"] not in {"ready","empty"}:
                raise ValueError(f"{season}-{round_number}: provider overtake channel unavailable")
            # Require observed race bounds. Do not infer a start from the first positive.
            control = [(row[0],json.loads(row[1])) for row in db.execute(
                "SELECT time_us,payload FROM samples WHERE endpoint='race_control' "
                "AND time_us IS NOT NULL ORDER BY time_us")]
            start = next((t for t,row in control if row.get("message")=="SESSION STARTED"),None)
            end = next((t for t,row in control if row.get("flag")=="CHEQUERED"),None)
            if start is None or end is None or end <= start:
                raise ValueError(f"{season}-{round_number}: race time bounds unavailable")
            positive = {(row[0]-start)//WINDOW_US for row in db.execute(
                "SELECT time_us FROM samples WHERE endpoint='overtakes' AND time_us>=? AND time_us<?",(start,end))}
            for i,t in enumerate(range(start,end-WINDOW_US+1,WINDOW_US)):
                windows[season,round_number,t] = i in positive
    return windows


def score(packet, private):
    review = {row["id"]:row for row in packet}
    keys = {row["id"] for row in private}
    if len(review) != len(packet) or len(keys) != len(private) or review.keys() != keys:
        raise ValueError("Review and private sample IDs must match uniquely")
    unresolved = [key for key,row in review.items() if row.get("label") not in {"pass","no_pass"}
                  or not (row.get("evidence_url") or "").startswith("https://")]
    if unresolved:
        return {"status":"adjudication_incomplete","reviewed":len(review)-len(unresolved),
                "requested":len(review),"precision":None,"recall":None}
    confusion = dict.fromkeys(("tp","fp","tn","fn"),0.0)
    for row in private:
        predicted = row["stratum"] == "true"
        actual = review[row["id"]]["label"] == "pass"
        cell = ("tp" if actual else "fp") if predicted else ("fn" if actual else "tn")
        confusion[cell] += row["population"]/row["sample_size"]
    tp,fp,fn = (confusion[k] for k in ("tp","fp","fn"))
    return {"status":"complete_sample","reviewed":len(review),"weighted_population":confusion,
            "precision":tp/(tp+fp) if tp+fp else None,"recall":tp/(tp+fn) if tp+fn else None,
            "unit":"ten-second race windows; this estimates window classification, not individual pass counts",
            "limitations":"Independent footage or timing adjudication required; race clustering and sampling uncertainty must be reported before promoting."}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_subparsers(dest="mode",required=True)
    sample=modes.add_parser("sample")
    sample.add_argument("--races",nargs="+",required=True)
    sample.add_argument("--seed",type=int,required=True)
    sample.add_argument("--per-stratum",type=int,default=40)
    sample.add_argument("--out",type=Path,required=True)
    evaluate=modes.add_parser("score")
    evaluate.add_argument("packet",type=Path)
    evaluate.add_argument("private",type=Path)
    args=parser.parse_args()
    if args.mode == "score":
        print(json.dumps(score(json.loads(args.packet.read_text()),json.loads(args.private.read_text())),indent=2))
        return
    if args.per_stratum < 1:
        parser.error("--per-stratum must be positive")
    races=[tuple(map(int,value.split("-"))) for value in args.races]
    packet, private=stratified_sample(population(races),args.seed,args.per_stratum)
    args.out.mkdir(parents=True,exist_ok=False)
    for name,rows in (("blinded_review",packet),("private_sampling_key",private)):
        (args.out/f"{name}.json").write_text(json.dumps(rows,indent=2,allow_nan=False)+"\n")
    print(f"Created {len(packet)} unlabelled windows in {args.out}")


if __name__ == "__main__":
    main()
