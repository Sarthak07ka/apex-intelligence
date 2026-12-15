"""Final audit races must never enter the development prediction exporter."""
import pandas as pd
import pytest
from scripts.export_development_predictions import split


def _races():
    rows=[]
    for s, rounds in [(2024, range(1,6)),(2025, range(1,6)),(2025, range(12,17))]:
        for r in rounds:
            rows.append({'season':s,'round_number':r,'race_key':f'{s}-{r:02d}'})
    return pd.DataFrame(rows)


def test_development_splits_are_race_disjoint_and_chronological():
    tr,cal,te=split(_races())
    assert set(tr.race_key).isdisjoint(cal.race_key)
    assert set(tr.race_key).isdisjoint(te.race_key)
    assert set(cal.race_key).isdisjoint(te.race_key)
    assert tr.season.max()==2024 and cal.round_number.max()<=11 and te.round_number.min()>=12


def test_sealed_race_fails_closed():
    df=pd.concat([_races(),pd.DataFrame([{'season':2025,'round_number':23,'race_key':'2025-23'}])],ignore_index=True)
    with pytest.raises(AssertionError):
        split(df)
