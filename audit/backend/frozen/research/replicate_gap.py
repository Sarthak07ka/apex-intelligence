"""Replicate the unchanged close-gap models on audit-declared additional races."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

from research.predict_gap import VERSION, evaluate, race_examples
from research.session_index import ROOT, index_path


def replicate(model_path, holdouts):
    content = model_path.read_bytes()
    report = json.loads(content)
    if report.get("version") != VERSION:
        raise ValueError("Unexpected frozen model version")
    excluded = {tuple(race) for split in report["splits"].values() for race in split}
    cutoff = max(race["started_at"] for rows in report["training_data"].values() for race in rows)
    runs = []
    for race in sorted(set(holdouts)):
        if race in excluded:
            raise ValueError("Additional test races must not overlap the original split")
        observations = race_examples(index_path(*race))
        if observations["started_at"] <= cutoff:
            raise ValueError("Additional tests must be after calibration")
        runs.append({"sample": {k:v for k,v in observations.items() if k not in
                                {"x","y","persistence","phase"}},
                     "models": evaluate(observations, report["fit"])})
    return {"frozen_model_sha256": hashlib.sha256(content).hexdigest(),
            "version": VERSION, "status": "research_replication_only", "races": runs,
            "limitations": "Frozen fit; test is still source timing, not an independently adjudicated pass."}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("races", nargs="+")
    args = cli.parse_args()
    result = replicate(ROOT/"data/predictive_gap.json",
                       [tuple(map(int,r.split("-"))) for r in args.races])
    path = ROOT/"data/predictive_gap_replication.json"
    with tempfile.NamedTemporaryFile(mode="w",dir=path.parent,delete=False) as draft:
        name=draft.name
        json.dump(result,draft,indent=2,allow_nan=False)
    os.replace(name,path)
    for row in result["races"]:
        print(row["sample"]["race"], [(k,round(v["brier"],5)) for k,v in row["models"].items()
                                      if k != "diagnostics_by_phase_at_issue"])
