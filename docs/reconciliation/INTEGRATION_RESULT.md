# Reconciliation result and reproducibility

Source ancestry: `a14444ac75348d2746e61f017b5aa8b26af0ed68` -> `a48432104892a91ea26df20aaef97aaa9f5ddd9e`. The read-only report was committed first as `31b03db`. This branch retains the integrated backend, finalizer idempotency fix and prior audit remediations. No model was retrained, no statistical validation was rerun, and no audit holdout rows were queried for this integration.

Changes: conservative model readiness registry and API fields; explicit circuit geometry verification flags; SQL-bound development partition reads for V4.1/V5 validation; corrected audit gate labels; machine-readable OpenAPI snapshot. Persistent holdout ledgers were not modified. The V5 script's missing `dev_validation_holdout_ledger.sqlite` remains an independent review blocker. Seven locally reported fitted model binaries are not in Git and cannot be reproduced from a clean checkout. No attempt was made to reconstruct or access the sealed holdout.

Non-exposure-consuming regression command: `APEX_DATA_DIR=/tmp/apex-reconcile-tests APEX_REGISTRY_DIR=$PWD/registry PYTHONPATH=$PWD/backend python -m pytest backend/tests -q`. Result: **98 passed** (118 library warnings). The tests use synthetic/isolated fixtures and do not establish real-world predictive validity. OpenAPI generation: `PYTHONPATH=$PWD/backend python -c 'from apex.api.main import app; print(len(app.openapi()["paths"]))'` -> 50 paths. The provided `openapi.json` is the generated contract.

Release status: **HOLD**, pending independent review of exposure history, holdout access, corner registration, real-world overtake adjudication, missing fitted artifacts and final model acceptance. The historical coverage counts and provider caveats are in `READ_ONLY_RECONCILIATION.md`.
