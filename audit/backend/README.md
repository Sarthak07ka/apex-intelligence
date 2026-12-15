# Independent APEX audit package

Read CRITICAL_AUDIT.md first. The release verdict is HOLD against frozen commit cb934bf8cf12b1465fcc618ec6d81cae831e6dc8. This is the focused critical-defect audit requested after the broad audit was narrowed.

## Reproduce

Use Python 3.12 and install requirements-audit.txt into a separate virtual environment, then run:

    python run_audit.py

The seven isolated suites execute 71 checks. Twelve are marked expectedFailure to reproduce confirmed defects. Several ordinary tests assert the observed unsafe behavior, so ordinary passes do not imply absence of defects. Four tests exercise candidate guards separately. No correction was installed. Existing logs are retained alongside the reproducible suites.

BASELINE.json identifies the original committed-source hashes and private evidence hashes. PACKAGE_MANIFEST.json hashes every included package file except itself. The full raw-cache and analytical-index databases were never frozen. Private copied catalog/archive databases and event windows remain in the local audit workspace but are omitted from this portable package. Their aggregate measurements and hashes are retained. The five included predictive artifacts are derived evaluation reports. They are not verified trained model releases.

inspect_evidence.py requires the private evidence omitted from the ZIP and therefore is an optional local-only command. run_audit.py requires only included files. Historical metrics and the original evidence hash verification are recorded in HISTORICAL_EVIDENCE.json and logs/historical_evidence.txt.

## Final integrated audit dependencies

1. Provide immutable permitted raw cache files, complete index snapshots and publication manifests bound to a source commit. Rerun all partition hashes, identities and model predictions against them.
2. Provide authorized independent footage/timing adjudication of a representative positive and negative event sample. Blind review and measure agreement before calculating detector accuracy.
3. Provide surveyed or independently registered historical corner references and known pit-lane labels to test physical corner accuracy.
4. Use a provider-authorized live test account and controlled transport to test expiry, refresh, disconnect, reconnect offsets and recovery. Never place credentials in this package.
5. Freeze a new external race holdout before tuning. Record access, dataset hashes and model producer identity. Validate uncertainty under race dependence and missingness.
6. Re-audit the final Antigravity/Gemini integrated checkpoint after these findings are corrected. This frozen intermediate audit does not certify concurrent changes.
