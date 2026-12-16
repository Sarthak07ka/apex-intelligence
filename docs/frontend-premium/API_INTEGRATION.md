# Frontend API integration register

| Workspace | Contract | Handling |
|---|---|---|
| Overview | GET /api/v1/races; GET /api/v1/races/{season}/{round} | race_results / metadata; abort on session change |
| Atlas | GET /api/v1/circuits; detail; corner detail | existing verified shape adapters; no false geometry |
| Replay | race detail/laps/replay; telemetry/compare; autopsy | preserved cache, prefetch, observation gaps and cancellation |
| Performance | race detail; GET /api/v1/races/{season}/{round}/telemetry/compare | repeated drivers query, optional lap_number; null channels and gaps |
| Racecraft | GET /api/v1/overtakes?season=&round_number=&genuine_only=false; autopsy | classifications and raw evidence; abort stale session |
| Strategy | POST /api/v1/strategy/simulate | exact SimulationRequest; one pit stop; 200 runs; canceled on change; research simulation only |
| Research | GET /api/v1/research/findings; finding graph; predictive/models | fail closed, source/status visible |
| Operations | observatory/coverage; observatory/status; predictive/models | read-only artifact view |

Historical integration is wired, not certified end-to-end: backend was offline. No missing endpoint is replaced by synthetic historical values. New backend deployment must supply approved development data and existing registry. No frontend change grants model approval.
