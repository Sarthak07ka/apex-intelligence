"""Configurable 2022-2026 Historical Evaluation Splitter & Subset-Aware Holdout Ledger.

Addresses Independent Review Findings #1 and #4:
- Finding #1 (Zero Hardcoded Calendar Assertions):
  All race counts, circuit lists, team/driver counts, and season ranges are derived
  directly from the supplied historical dataset via `derive_dataset_metadata(df)`.
  Regulation-era boundaries are passed explicitly (e.g., via `era_map` or `era_boundary_season`)
  rather than hardcoded to unverified calendar claims.
- Finding #4 (Persistent Holdout Protection Across Restarts, Reordering, Renaming & Subsets):
  `HoldoutIsolationLedger` computes order-invariant and filename-invariant race-set signatures
  AND persists every touched `race_id` in `holdout_touch_races`, detecting:
    (a) Exact holdout re-evaluation across process restarts, shuffled rows, or renamed files
    (b) Overlapping race-subset / superset re-evaluation (when overlap >= overlap_threshold OR
        any race in the subset exceeds max_allowed_touches)!
"""
from __future__ import annotations
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import sqlite3
from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd


@dataclass(frozen=True)
class HistoricalSplit:
    split_id: str
    scheme: str
    train_idx: np.ndarray
    cal_idx: np.ndarray
    test_idx: np.ndarray
    train_races: tuple[str, ...]
    cal_races: tuple[str, ...]
    test_races: tuple[str, ...]
    holdout_signature: str


def derive_dataset_metadata(
    df: pd.DataFrame,
    era_map: dict[int, str] | None = None,
    era_boundary_season: int | None = None,
    race_col: str = "race_id",
) -> dict[str, Any]:
    """Derive all season/race/circuit/team/driver counts purely from the supplied dataset."""
    per_season: dict[str, dict[str, Any]] = {}
    if "season" in df.columns:
        for s_val, grp in df.groupby(df["season"].astype(int)):
            s_int = int(s_val)
            if era_map is not None and s_int in era_map:
                era_lbl = str(era_map[s_int])
            elif era_boundary_season is not None:
                era_lbl = f"POST_{era_boundary_season}_ERA" if s_int >= era_boundary_season else f"PRE_{era_boundary_season}_ERA"
            else:
                era_lbl = "UNSPECIFIED_ERA_SUPPLY_AUTHORITATIVE_ERA_MAP"
            per_season[str(s_int)] = {
                "era_label": era_lbl,
                "observed_rows": int(len(grp)),
                "observed_races": int(grp[race_col].nunique()) if race_col in grp.columns else 0,
                "observed_circuits": int(grp["circuit_id"].nunique()) if "circuit_id" in grp.columns else None,
                "observed_drivers": int(grp["driver_id"].nunique()) if "driver_id" in grp.columns else None,
                "observed_constructors": int(grp["constructor_id"].nunique()) if "constructor_id" in grp.columns else None,
            }
    return {
        "metadata_source": "DERIVED_FROM_SUPPLIED_DATASET",
        "total_rows": int(len(df)),
        "total_unique_races": int(df[race_col].nunique()) if race_col in df.columns else 0,
        "seasons": per_season,
    }


def compute_holdout_signature(df: pd.DataFrame, test_idx: np.ndarray, race_col: str = "race_id") -> str:
    """Order-invariant and filename-invariant canonical signature of a race-level holdout."""
    sub = df.iloc[test_idx]
    races = sorted(sub[race_col].astype(str).unique().tolist())
    # Include sorted per-race row counts so identical race sets with shuffled rows hash identically
    counts = [f"{r}:{int((sub[race_col].astype(str) == r).sum())}" for r in races]
    payload = "races=" + ",".join(counts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def _ordered_unique_races(df: pd.DataFrame, race_col: str = "race_id", order_col: str = "race_chronological_order") -> list[str]:
    if order_col in df.columns:
        sub = df[[race_col, order_col]].drop_duplicates().sort_values([order_col, race_col])
        return sub[race_col].astype(str).tolist()
    if "season" in df.columns and "round_number" in df.columns:
        sub = df[[race_col, "season", "round_number"]].drop_duplicates().sort_values(["season", "round_number", race_col])
        return sub[race_col].astype(str).tolist()
    return sorted(df[race_col].astype(str).unique().tolist())


def verify_split_isolation(
    df: pd.DataFrame, split: HistoricalSplit, race_col: str = "race_id",
    order_col: str = "race_chronological_order", require_chronological: bool = True,
) -> dict[str, Any]:
    tr_set, cal_set, te_set = set(split.train_idx.tolist()), set(split.cal_idx.tolist()), set(split.test_idx.tolist())
    row_overlap = bool((tr_set & cal_set) or (tr_set & te_set) or (cal_set & te_set))
    r_tr = set(df.iloc[split.train_idx][race_col].astype(str).unique())
    r_cal = set(df.iloc[split.cal_idx][race_col].astype(str).unique())
    r_te = set(df.iloc[split.test_idx][race_col].astype(str).unique())
    race_overlap = bool((r_tr & r_cal) or (r_tr & r_te) or (r_cal & r_te))

    chrono_ok = True
    if require_chronological and order_col in df.columns and len(split.train_idx) and len(split.test_idx):
        max_tr = float(df.iloc[split.train_idx][order_col].max())
        min_te = float(df.iloc[split.test_idx][order_col].min())
        if len(split.cal_idx):
            min_cal = float(df.iloc[split.cal_idx][order_col].min())
            max_cal = float(df.iloc[split.cal_idx][order_col].max())
            chrono_ok = bool(max_tr < min_cal and max_cal < min_te)
        else:
            chrono_ok = bool(max_tr < min_te)
    return {"passed": (not row_overlap) and (not race_overlap) and chrono_ok, "row_overlap": row_overlap, "race_overlap": race_overlap, "chronological_order_ok": chrono_ok}


def build_rolling_origin_splits(
    df: pd.DataFrame, min_train_races: int = 6, cal_races: int = 2, test_races: int = 4, step_races: int = 4,
    race_col: str = "race_id", order_col: str = "race_chronological_order",
) -> list[HistoricalSplit]:
    races = _ordered_unique_races(df, race_col=race_col, order_col=order_col)
    n_r = len(races)
    splits: list[HistoricalSplit] = []
    start_tr_end, fold = min_train_races, 1
    while start_tr_end + cal_races + test_races <= n_r:
        tr_r = tuple(races[:start_tr_end])
        cal_r = tuple(races[start_tr_end : start_tr_end + cal_races])
        te_r = tuple(races[start_tr_end + cal_races : start_tr_end + cal_races + test_races])
        tr_i = np.where(df[race_col].astype(str).isin(tr_r))[0]
        cal_i = np.where(df[race_col].astype(str).isin(cal_r))[0]
        te_i = np.where(df[race_col].astype(str).isin(te_r))[0]
        splits.append(HistoricalSplit(f"ROLLING_ORIGIN_F{fold:02d}", "ROLLING_ORIGIN", tr_i, cal_i, te_i, tr_r, cal_r, te_r, compute_holdout_signature(df, te_i, race_col)))
        start_tr_end += max(1, step_races); fold += 1
    return splits


def build_leave_one_circuit_out_splits(
    df: pd.DataFrame, cal_frac_of_dev_races: float = 0.20,
    circuit_col: str = "circuit_id", race_col: str = "race_id", order_col: str = "race_chronological_order",
) -> list[HistoricalSplit]:
    circuits = sorted(df[circuit_col].astype(str).unique().tolist())
    splits: list[HistoricalSplit] = []
    for circ in circuits:
        te_mask = df[circuit_col].astype(str) == circ
        te_i = np.where(te_mask)[0]
        dev_races = _ordered_unique_races(df.loc[~te_mask], race_col=race_col, order_col=order_col)
        if len(dev_races) < 3 or len(te_i) == 0:
            continue
        n_cal = max(1, int(round(len(dev_races) * cal_frac_of_dev_races)))
        tr_r, cal_r = tuple(dev_races[:-n_cal]), tuple(dev_races[-n_cal:])
        te_r = tuple(sorted(df.iloc[te_i][race_col].astype(str).unique().tolist()))
        tr_i = np.where(df[race_col].astype(str).isin(tr_r))[0]
        cal_i = np.where(df[race_col].astype(str).isin(cal_r))[0]
        splits.append(HistoricalSplit(f"LOCO_{circ}", "LEAVE_ONE_CIRCUIT_OUT", tr_i, cal_i, te_i, tr_r, cal_r, te_r, compute_holdout_signature(df, te_i, race_col)))
    return splits


def build_regulation_era_transfer_split(
    df: pd.DataFrame, source_seasons: tuple[int, ...] = (2022, 2023, 2024, 2025),
    target_season: int = 2026, target_train_frac: float = 0.45, target_cal_frac: float = 0.20,
    race_col: str = "race_id", order_col: str = "race_chronological_order",
) -> dict[str, Any]:
    src_mask = df["season"].astype(int).isin(source_seasons)
    tgt_mask = df["season"].astype(int) == int(target_season)
    src_idx = np.where(src_mask)[0]
    tgt_races = _ordered_unique_races(df.loc[tgt_mask], race_col=race_col, order_col=order_col)
    if len(src_idx) == 0 or len(tgt_races) < 3:
        raise ValueError(f"Need source rows and >= 3 chronological races in target season {target_season}; got src={len(src_idx)}, tgt_races={len(tgt_races)}.")
    n_t = len(tgt_races)
    n_tr = max(1, int(round(n_t * target_train_frac)))
    n_cal = max(1, int(round(n_t * target_cal_frac)))
    if n_tr + n_cal >= n_t:
        n_cal = 1; n_tr = max(1, n_t - 2)
    t_tr_r, t_cal_r, t_te_r = tuple(tgt_races[:n_tr]), tuple(tgt_races[n_tr : n_tr + n_cal]), tuple(tgt_races[n_tr + n_cal :])
    t_tr_i = np.where(tgt_mask & df[race_col].astype(str).isin(t_tr_r))[0]
    t_cal_i = np.where(tgt_mask & df[race_col].astype(str).isin(t_cal_r))[0]
    t_te_i = np.where(tgt_mask & df[race_col].astype(str).isin(t_te_r))[0]
    return {
        "source_seasons": list(source_seasons), "target_season": int(target_season),
        "source_train_idx": src_idx, "target_train_idx": t_tr_i, "target_cal_idx": t_cal_i, "target_holdout_idx": t_te_i,
        "target_train_races": t_tr_r, "target_cal_races": t_cal_r, "target_holdout_races": t_te_r,
        "holdout_signature": compute_holdout_signature(df, t_te_i, race_col),
    }


class HoldoutIsolationLedger:
    """Persistent SQLite ledger guarding against exact AND overlapping-race-subset holdout reuse."""

    DDL = """
    CREATE TABLE IF NOT EXISTS holdout_touch_ledger (
        touch_id INTEGER PRIMARY KEY AUTOINCREMENT,
        model_family TEXT NOT NULL,
        holdout_signature TEXT NOT NULL,
        model_id TEXT NOT NULL,
        model_version TEXT NOT NULL,
        race_count INTEGER NOT NULL,
        touched_at_utc TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS holdout_touch_races (
        touch_id INTEGER NOT NULL REFERENCES holdout_touch_ledger(touch_id),
        model_family TEXT NOT NULL,
        race_id TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_touch_races_fam_race ON holdout_touch_races(model_family, race_id);
    CREATE INDEX IF NOT EXISTS idx_touch_races_race ON holdout_touch_races(race_id);
    """

    def __init__(self, db_path: str | Path, *, create: bool = True):
        self.db_path = Path(db_path)
        self._create = create
        if create:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            with closing(self._connect()) as c, c:
                c.executescript(self.DDL)
        else:
            if not self.db_path.is_file():
                raise FileNotFoundError(f"Existing holdout exposure ledger is required: {self.db_path}")
            with closing(sqlite3.connect(self.db_path.resolve().as_uri() + "?mode=ro", uri=True)) as c:
                c.execute("SELECT touch_id, holdout_signature FROM holdout_touch_ledger LIMIT 0")
                c.execute("SELECT touch_id, race_id FROM holdout_touch_races LIMIT 0")

    def _connect(self) -> sqlite3.Connection:
        if self._create:
            return sqlite3.connect(str(self.db_path), timeout=30.0)
        # Keep non-creating mode on reopen to prevent a removed file being replaced.
        return sqlite3.connect(self.db_path.resolve().as_uri() + "?mode=rw", uri=True, timeout=30.0)

    def record_touch(
        self,
        model_family: str,
        holdout_signature: str,
        model_id: str,
        model_version: str,
        race_ids: set[str] | list[str] | None = None,
        max_allowed_touches: int = 3,
        overlap_ratio_threshold: float = 0.50,
        *,
        reserve_only: bool = False,
    ) -> dict[str, Any]:
        r_set = sorted(set(str(r) for r in (race_ids or [])))
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            prev_exact = int(c.execute(
                "SELECT COUNT(*) FROM holdout_touch_ledger WHERE holdout_signature = ?",
                (holdout_signature,),
            ).fetchone()[0])

            # Check overlapping-race-subset reuse across ALL previous touches for this model_family!
            overlapping_prior_touches = 0
            max_race_touches = 0
            overused_races: list[str] = []
            if r_set:
                prior_ids = [r[0] for r in c.execute(
                    "SELECT touch_id FROM holdout_touch_ledger", ()
                ).fetchall()]
                cur_set = set(r_set)
                for tid in prior_ids:
                    prev_races = {r[0] for r in c.execute("SELECT race_id FROM holdout_touch_races WHERE touch_id = ?", (tid,)).fetchall()}
                    if prev_races:
                        inter = len(cur_set & prev_races)
                        overlap = inter / max(1, min(len(cur_set), len(prev_races)))
                        if overlap >= overlap_ratio_threshold:
                            overlapping_prior_touches += 1
                for rid in r_set:
                    cnt = int(c.execute(
                        "SELECT COUNT(*) FROM holdout_touch_races WHERE race_id = ?",
                        (rid,),
                    ).fetchone()[0])
                    max_race_touches = max(max_race_touches, cnt)
                    if cnt >= max_allowed_touches:
                        overused_races.append(rid)

            effective_prior_touches = max(prev_exact, overlapping_prior_touches)
            limit_exceeded = effective_prior_touches >= max_allowed_touches or bool(overused_races)
            touch_recorded = not reserve_only or not limit_exceeded
            if touch_recorded:
                cur = c.execute(
                    "INSERT INTO holdout_touch_ledger(model_family, holdout_signature, model_id, model_version, race_count, touched_at_utc) VALUES (?,?,?,?,?,?)",
                    (model_family, holdout_signature, model_id, model_version, len(r_set), now),
                )
                if r_set:
                    c.executemany(
                        "INSERT INTO holdout_touch_races(touch_id, model_family, race_id) VALUES (?,?,?)",
                        [(int(cur.lastrowid), model_family, rid) for rid in r_set],
                    )

        return {
            "holdout_signature": holdout_signature,
            "previous_exact_touches": prev_exact,
            "previous_overlapping_subset_touches": overlapping_prior_touches,
            "effective_touch_number": effective_prior_touches + 1,
            "max_allowed_touches": max_allowed_touches,
            "overused_races": overused_races,
            "limit_exceeded": limit_exceeded,
            "touch_recorded": touch_recorded,
        }
