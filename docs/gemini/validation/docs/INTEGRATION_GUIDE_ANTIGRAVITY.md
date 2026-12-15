# Integration & GitHub Branch Instructions (For Antigravity & Codex)

## 1. Compatibility & Non-Destructive Integration
- Lives cleanly under `backend/apex/validation/` and `scripts/apex_validate.py`.
- Zero edits to V3, V4.1 (`backend/apex/research_v4/`), V5 (`backend/apex/science_v5/`), or Antigravity's application routes/frontend.
- Depends strictly on `numpy`, `scipy`, `pandas`, `scikit-learn`, `networkx`, and Python stdlib (`sqlite3`, `hashlib`, `argparse`, `json`).

## 2. Committing onto `research/validation` in GitHub
Because this execution sandbox operates strictly offline (`NO_EGRESS`) without authenticated GitHub credentials, push the verified archive onto `research/validation` from your local clone of `https://github.com/sarthakkanodiaugtbm2030-sudo/apex-intelligence` without touching `main`:

```bash
git fetch origin
git checkout -b research/validation origin/main

unzip /path/to/APEX_GEMINI_INDEPENDENT_VALIDATION_FRAMEWORK.zip -d /tmp/val_unpack
cp -r /tmp/val_unpack/apex_independent_validation_framework/backend/apex/validation backend/apex/
cp -r /tmp/val_unpack/apex_independent_validation_framework/scripts .
mkdir -p validation_framework_artifacts
cp -r /tmp/val_unpack/apex_independent_validation_framework/{docs,schemas,example_reports,tests} validation_framework_artifacts/

# Verify tests locally before pushing
PYTHONPATH=backend python3 -m unittest discover -s validation_framework_artifacts/tests -p 'test_val_*.py' -v

git status
git add backend/apex/validation scripts/apex_validate.py validation_framework_artifacts/
git commit -m "Add independent scientific validation framework (frozen criteria v1.0.0)"
git push -u origin research/validation
```

## 3. Running Against Real 2022–2026 Observed F1 Datasets
1. Export model predictions + baseline predictions matching the column schema in `schemas/apex_validation_schemas.json`.
2. Generate the canonical dataset attestation during Antigravity's real-data export using `build_observed_data_attestation(df, source_provider="OPENF1", extraction_timestamp_utc=...)` and save inside `metadata.json` under `"observed_data_attestation"`.
3. Execute the standalone CLI with persistent registry and holdout ledger:

```bash
python3 scripts/apex_validate.py validate \
  --family overtaking_multi_horizon \
  --input-csv /path/to/observed_2022_2026_holdout.csv \
  --model-id apex_overtake_v4_1 \
  --model-version 4.1.0 \
  --provenance OBSERVED \
  --metadata-json /path/to/attestation_metadata.json \
  --registry-db /path/to/apex_model_registry.db \
  --holdout-ledger-db /path/to/apex_holdout_ledger.db \
  --out-dir /path/to/validation_reports/
```
