# Matched teammate race pace

The study compares observed race pace within the same team, race and numbered lap. Both drivers must use the same dry compound, and their recorded lap starts must be within 30 seconds of each other. This limits common track evolution, compound differences and misleading comparisons between drivers who are well out of phase. It does not measure isolated driver ability or a tyre-degradation curve.

The primary contrast restricts estimated tyre ages to within one lap of each other. The source's starting tyre age plus laps since stint start defines estimated age. A separate exploratory contrast requires an age gap of at least four laps and orients the difference as younger minus older. Both contrasts use paired median lap-duration differences. No regression or average pools across teams.

Laps one through three, known caution and neutralisation windows, separately reported pit-stop laps and their neighbours, source pit-out laps, and both ends of each stint are removed. Cautions are screened using both source race-lap numbers and the recorded time. A red flag or safety car deployment remains excluded through an observed restart or ending message plus a 60-second buffer. Duplicate lap identities, absent or conflicting stint labels, and unavailable start or duration values are excluded. Dry tyre compound does not establish dry track conditions.

For the ±1-lap comparison, 1,000 deterministic resamples use nonoverlapping blocks of up to five consecutive paired laps. Blocks split at gaps and changes in either driver's stint. A percentile sensitivity interval is returned only when there are at least four full blocks. This provides an internal serial-dependence sensitivity check conditional on the selected race and laps. It supplies neither a multiple-comparison adjustment nor a population confidence interval. Gaps and stint boundaries can shorten blocks; keep the cluster count alongside each interval.

## Reproduced data

| Race | Source laps | Eligible laps | Same-age matched lap pairs | Team pairs |
| --- | ---: | ---: | ---: | ---: |
| Bahrain 2023 | 1,058 | 817 | 196 | 8 |
| Monaco 2024 | 1,237 | 1,098 | 332 | 6 |

Bahrain 2023's six eligible team-level age-gap contrasts contained 44 lap pairs, with individual team sample sizes between one and 18. In all six, the median younger-tyre lap was faster than its older-tyre match. Monaco's single eligible age-gap contrast contained 48 paired laps and had a median younger-minus-older difference of approximately −0.074 s. The Bahrain source pit message channel was empty even though other evidence establishes stops, so the Bahrain screen relies on stint boundaries and the pit-out flag. Event-level traffic, fuel, team instructions, and the allocation of tyre age to each driver remain uncontrolled in both races. The reproducible findings support a better controlled follow-up; they do not quantify a causal tyre advantage.

OpenF1 channel definitions provide the source basis. Raw race rows are held locally; the CLI produces an aggregate artifact with a race-index revision and source counts. [OpenF1 laps and stints](https://openf1.org/docs/#laps)

```sh
.venv/bin/python -m research.pace 2023 1
.venv/bin/python -m research.pace 2024 8
.venv/bin/python -m unittest discover -s research/tests -p test_pace.py
```
