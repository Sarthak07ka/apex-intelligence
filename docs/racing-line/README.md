# Racing Line Analysis

Run `npm ci --prefix frontend` followed by `npm run dev --prefix frontend -- --host 127.0.0.1`. The Performance Laboratory opens on Racing Line Analysis. Compare up to three distinct archived laps. Choose a registered corner, drag across a chart, or type segment limits in metres. The reset control restores the full range.

The bundled extract contains nine historical Bahrain 2024 race laps from VER, PER and SAI, 1,646 telemetry rows in total. Coordinates and channels come from the APEX development archive. Tyre metadata comes from its lap table and geometry from the preserved Bahrain race-detail response. To reproduce, run `python docs/racing-line/export_bahrain.py <development-archive-root> <race-detail-json>` from the repository root in an environment with DuckDB. The query uses read-only copies and pins race, session, driver and lap. The extract provides a bounded local analysis workflow while general race selection requires a compatible sample-level API.

Speed and throttle layers use fixed scales. Brake windows show consecutive off/on sample brackets. Segment summaries retain missingness, and plotted connections and time interpolation are bounded by both elapsed time and distance. Distance is relative to each trace’s first stored sample. It includes acquisition offsets and supports approximate elapsed comparisons. Corner speed uses the matched travelled distance near a registration anchor. The archive cannot substantiate precise lateral offsets, physical apex locations, brake pressure or an exact braking point. Comparing soft and hard laps is descriptive and does not isolate a tyre effect.

Tests run with `node --test frontend/src/*.test.js`. The production build runs with `npm run build --prefix frontend`.
