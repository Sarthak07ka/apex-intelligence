# Definitive workstation execution checkpoint

The branch began at 1a58997989fbefaeb2f7dd17f372aa4eea67fcaa on top of reconciliation/backend. The narrow API base is apex.api.workstation_main:app. The active entry is frontend/src/main.jsx. The prior UI remains in Git. The data boundary is the physically isolated development archive. This checkpoint used the existing 90 permitted race catalogues and did not perform a prediction, retraining, evaluation, or holdout query.

## Integration and evidence

| Area | Verified implementation | Limits |
| --- | --- | --- |
| Shared workspace | Hierarchical navigation, keyboard workspace search, historic links, durable race and investigation context | Archive selection is race-only in the verified snapshot |
| Track and telemetry | Season-matched circuit geometry, inferred event overlays, bounded replay, up to three source-labeled trajectories, linked charts, segment export | Provider coordinates and distance-relative delta. Missing or conflicting samples are omitted. No authoritative track limits or instantaneous full-field order |
| Racecraft | Four collections, selectable classification and evidence nodes, recorded sources, linked replay and telemetry | Detector categories, reconstructions and hypotheses remain separate from observed evidence |
| Tyres and field | Stint exploration, per-race cohort distributions, descriptive stint trajectories, race-scoped encounter tyre cohorts, matched driver laps, constructor pace and result status | Traffic and operating conditions are unresolved confounders. Result status alone cannot determine mechanical failure |
| Historical points | Reported driver and constructor race and sprint points with season coverage | Archive subtotals, without verification against official championship standings |
| Strategy | Recorded stints and a separate illustrative one-stop experiment with input-based pit-loss sensitivity | No ranked operational pit window, traffic model, neutralisation, undercut or multi-stop simulation |
| Predictive | Effective readiness, archived development intervals and calibration, descriptive encounters alongside the horizon assumptions | No independent approval, no multi-horizon probability series, no prospective or individually timestamped prediction ledger |
| Scientific evidence | Development-only conformal tyre study, a V5 sample-lap proxy study and a failed driver attribution benchmark | The archived tyre model loses to persistence. Physics proxies are conditional on model assumptions. No causal attribution |

## Defect register

| Priority | Finding | Correction and regression evidence |
| --- | --- | --- |
| High | Unavailable race or lap context could look like a valid selection | URL and catalogue checks show unavailable races and specific lap notices. Browser exercises unavailable corner registration and the explicitly selected bundled extract |
| High | Archived passes included grid and other position changes under a generic title | The surfaced archive label states the record scope. A recorded on-track item is preferred when present. The evidence graph distinguishes original classifications, inferences and hypotheses |
| High | Turn suffix variants could receive the same numeric event count | Reject ambiguous numeric-to-registered-anchor assignments. Report the unassigned count and distinguish unavailable observation coverage |
| High | A single lap produced a zero delta line | The page requests a comparison and suppresses the delta series. Browser removes the second driver to verify this |
| Medium | An independently reviewed mobile deep link clipped the active section | The secondary strip scrolls to its active button. Browser checks its bounding box |
| Medium | Mobile event selection only changed content below the fold | Selecting the row reveals and focuses the evidence pane. Browser verifies focus |
| Medium | Escape in the modal also closed the underlying drawer | Dismissals use distinct dialog and drawer state. Browser verifies both Escape operations |
| Medium | Lazy-loading left shared map and title styles absent on non-telemetry routes | Shared style import moved to the shell. A clean-load screenshot verifies the map and title on the briefing |
| Medium | Browser timings vary significantly across endpoint payloads | Captured timings are local navigation-to-ready diagnostics. Python acquisition capacity and live service responsiveness were outside this verification |

## Outstanding release dependencies

1. An approved row-level prospective or development forecast export with prediction timestamps, model version, feature provenance, frozen outcome linkage and recorded calibration. Preserve current operational gates until independent release approval.
2. Version-matched authoritative geometry and finer position observations for reliable lateral geometry and further spatial analysis. Thirty-seven race registrations exist in the verified snapshot. Unversioned geometry is ineligible.
3. Timestamped and quality-audited timing, pit, retirement and weather channels for stronger historical replay and fleet-level investigations. Additional qualifying, practice and sprint telemetry requires permitted partitions.
4. Validated, scope-checked datasets and benchmarks for cross-season causal or counterfactual work, tyre–racecraft interactions, championship forecasts, strategy optimization, technical reliability, new-regulation transfer and autonomous discovery. Treat modelling stubs and general scientific source as separate from available product capabilities.
5. A permitted live timing provider and isolated disconnect/recovery evidence for any public live mode. The workstation currently operates from local historical archives.

## Visual review

The actual INVISE site was reviewed in Chrome on desktop and mobile. APEX adopted stronger focal hierarchy, contrasting material tones and clear motion when changing workspaces or selections. APEX uses real circuit positions and data graphics as the main visuals. The visual iterations corrected mobile tab clipping, low chart-label readability, evidence placement, focus restoration, and first-load shared styles. Desktop and mobile screenshots and a machine-readable run log accompany the review files. The main browser suite used Chromium. A [reduced-motion WebKit smoke check](webkit-results.json) also passed six major environments at 390 × 844.

## Recorded verification

The final run recorded **27 rendered workspaces**, **42 Chromium checks** and no uncaught browser errors. Nineteen frontend tests and nine backend tests passed. The production JavaScript entry is 89.64 kB gzip. The local Chromium development run took 31–838 ms from navigation to the workspace-specific readiness probe. These are single workstation measurements and include local API loading. See [browser measurements](browser-results.json) and the [completion registry](completion.json).
