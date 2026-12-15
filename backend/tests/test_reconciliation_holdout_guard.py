from pathlib import Path
import json

import pytest

from apex.models.tournament import PredictionTournamentEngine


class ForbiddenDuck:
    def query_df(self, *_args, **_kwargs):
        raise AssertionError("Audit data was read before the training guard")


def test_tournament_fails_before_any_read_when_audit_manifest_exists(tmp_path: Path) -> None:
    frozen = [f"2025-{rnd:02d}" for rnd in (23, 24)] + [f"2026-{rnd:02d}" for rnd in range(1, 24)]
    (tmp_path / "codex_audit_holdout.json").write_text(json.dumps({"quarantined_races": frozen}))
    engine = object.__new__(PredictionTournamentEngine)
    engine.registry_dir = tmp_path
    engine.duck = ForbiddenDuck()
    with pytest.raises(RuntimeError, match="retraining is blocked"):
        engine.run_all()
