# Scientific, event, geometry and simulation adversarial assessment

The frozen cb934bf source was read without editing it. The executed suite uses synthetic edge cases and does not establish historical detector accuracy. Fifteen tests executed, thirteen passed and two expected failures confirmed defects. Historical copied event artifacts were separately inventoried by historical_inventory.py.

## Confirmed findings

### SCI-01 | P1 | Invalid event timestamp can acquire corroborated confidence

Source frozen/research/events.py:115–137. classify parses seconds but does not reject None before its Monaco text-prefix rules. The string `2024-05-26T14:52:INVALID` with attacker 77, defender 2, reported position 13 is returned as corroborated_on_track_pass. Expected rejection or unresolved status is absent. Run test_invalid_timestamp_cannot_get_corroborated_pass. This corrupts the historical event certainty boundary if malformed input reaches classification. Correct by requiring finite timezone-aware timestamp and source event identity before any reviewer lookup. Retain this test without expectedFailure after correcting. A downstream caller may currently filter malformed values, but this public classifier itself accepts them and no independent invariant ensures all future callers filter them.

### SCI-02 | P1 | A minute-wide case rule corroborates multiple distinct packets

Source frozen/research/events.py:123–137. For the same reviewed Bottas–Sargeant P13 story, packets at 14:52:01 and 14:52:59 both acquire corroborated_on_track_pass. The report corroborates a historical action, not every matching packet within the minute. Run test_minute_report_must_not_verify_two_distinct_packets. Expected a unique exact reviewed candidate plus explicit unresolved duplicate or episode-level merge. This can inflate pass counts and propagate report-derived confidence to timing corrections. Correction should use reviewed stable candidate keys with an episode-level deduplication rule and maintain a separate report-event linkage. The test demonstrates susceptibility, not that the supplied stored Monaco artifact currently contains both injected packets.

## Executed category matrix

| Category | Status | Evidence and scope |
| --- | --- | --- |
| Invalid event timestamps | CONFIRMED DEFECT | SCI-01 expected failure |
| Pit-induced false passes, unreviewed events | PASS | Generic pit-window exchange classified pit_cycle_candidate |
| Timing correction duplicate corroboration | CONFIRMED DEFECT | SCI-02 expected failure |
| Unseen session | PASS | Generic event abstains as unresolved |
| Conflicting tyre stints | PASS | Multiple coverings return None |
| Missing/sparse retrospective samples | PASS | Bounded near lookup refuses stale sample |
| Retrospective future-nearest lookup | PASS | near can use future evidence; at cannot. Valid for offline autopsy, unsafe for predictive reuse without as-of interface |
| Silent synthetic source substitution | PASS | Missing cache returns empty plus missing status; no generated rows |
| Unknown pit geometry | PASS | Matcher abstains without independently supplied pit context |
| Invalid coordinates | PASS | Nonfinite query rejected |
| Geometry scale convention | PASS | Progress changes with native scale; normalized fraction remains stable |
| Surveyed corner accuracy | BLOCKED | Need independently registered survey/turn boundaries and complete historical traces; copied source provides approximate anchor design only |
| Simulator zero-noise compatibility | PASS | Matches legacy deterministic total delta |
| Simulator reproducibility and labeling | PASS | Seed repeatability, returned uncalibrated assumption status |
| Simulator numerical dependence | PASS | Empirical AR(1) and tyre-state correlations match declared synthetic parameters |
| Simulator invalid uncertainty input | PASS | Nonfinite spread and unit AR coefficient rejected |
| Real strategy probability calibration | BLOCKED | Need independently labelled pit-loss/traffic/weather and strategy alternatives with chronological evaluation; assumptions alone cannot supply those data |
| Historical event population accuracy | BLOCKED | Need independent authorized footage/full timing adjudication of sampled positives and controls; report-selected cases cannot establish recall |

## Historical claims

HISTORICAL_INVENTORY.json records per-file source candidate and incident counts and duplicate IDs for copied historical evidence. Reported corroboration refers to selected source-linked cases. All incident timestamps may be unavailable by design and must remain unavailable instead of being inferred from notice times. Venue-specific case maps are not a general historical incident detector. Candidate lists with many unresolved classifications and documented selected-case validation do not establish false-positive rates, recall, calibration or generalisation.

## Proposed correction

proposed_classifier.py is an isolated wrapper demonstration. It refuses malformed timestamps before classification and can enforce exact reviewed Monaco candidate keys. It is not integrated with the active project. Promotion requires an actual reviewed set of stable keys rather than the synthetic fixtures used here.

## Reproduce

From the shared workspace use `PYTHONDONTWRITEBYTECODE=1 outputs/apex/.venv/bin/python outputs/APEX_AUDIT/science/test_science.py`. Run historical_inventory.py similarly. Dependencies are the existing project's NumPy/SciPy Python environment. No network or live database mutation is required.
