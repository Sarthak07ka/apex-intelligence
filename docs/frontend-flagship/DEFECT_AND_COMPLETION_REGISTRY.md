# APEX Flagship Interactive Experiences — Defect & Completion Registry

**Branch:** `frontend/flagship-experiences` (branched from `799ece23c37cd3a2ab349baa07b8a17af8e73f4f`, preserving `0ae9d51` backend untouched)  
**Design Direction:** Immersive Race Control (`#090E14` Obsidian, `#151E28` Graphite, `#F22D40` Racing Red, `#F1F4F7` Primary Text, `#8292A5` Secondary Text)

## 1. Mandatory Three-Cycle Independent Review Log

| Review Stage | Focus | Confirmed Findings / Defects | Corrective Resolution |
|---|---|---|---|
| **Cycle 1** | Architecture, Data Contracts & Initial Browser Audit | (1) Unscoped global `aside { position: fixed; inset: 0 auto 0 0 }` in `style.css` pinned Timing Tower & Corner Inspector over the sidebar navigation.<br>(2) `Chase` camera faded slowly from high Orbit through fog because `OrbitControls.update()` fought `camera.lookAt` (`step_39_shot_1.png`).<br>(3) Multi-part F1 car geometry emitted ~35 draw calls/car (`198 draws` with 4 cars).<br>(4) `Exit Demo` left synthetic R99 option in dropdown.<br>(5) Vite single-chunk >950 kB + cross-port sandbox proxy blocked. | Replaced `<aside>` drawers with `<div>` containers, added direct `lookAt` + snap on tracking cameras (`chase`/`follow`/`trackside`), merged car geometry via `BufferGeometryUtils.mergeGeometries` (~3 draws/car), cleared stale demo dropdown on exit, and split `three` & `lucide` chunks in `vite.config.js`. |
| **Cycle 2** | Historical Data Integration (`127.0.0.1:5173`), Visual Quality & Camera Modes | (1) **Circuit Atlas PASSED** on Silverstone, Monaco & Sakhir Comparison (`59–60 FPS`, `16–87 draws`, zero overlap at `1440×900` & `1280×800`).<br>(2) **Race Replay chase/overhead/trackside cameras & 20-car Timing Tower PASSED** (`58–60 FPS`).<br>(3) **Defect:** Clicking live overtake (`OVT-2024-01-L03-RUS-LEC`) crashed React (`Minified React error #31`) because `/api/v1/overtakes/{id}/autopsy` returns `stages` as `{stage, corner, time_s, detail}` objects.<br>(4) **Defect:** `L-1 / L+1 / S1 / S2 / S3` jump buttons were no-ops because `/api/v1/races/{s}/{r}/laps` omits `lap_start_time_s`. | Added structured `autopsy.stages` card rendering with `@time_s` seek buttons & `alternative_explanations`; implemented cumulative `lap_time_ms` + `sector1_ms`/`sector2_ms` extraction inside `extractRaceTimelineMarkers()` when `lap_start_time_s` is absent; added unit tests for both. |
| **Cycle 3** | End-to-End Regression, Live Autopsy, Race Switching & Responsive Audit | (1) **Autopsy PASSED:** `RUS -> LEC` autopsy & telemetry sync loaded with zero React/console errors.<br>(2) **Race Switching PASSED:** Switching `R01 Bahrain` → `R12 British GP` cleared stale Bahrain state cleanly.<br>(3) **Polish:** `L+1` landed at exact `t=97.8s` boundary where lap readout remained `1`; `Silverstone T3` had `30` completed passes vs `25` local encounters, displaying `100.0%` Wilson clamp. | Added `+1.2s` entry offset for `jumpLap(ln >= 2)` so lap counter updates cleanly; updated Wilson display to surface `Ratio 30/25 (upstream arrivals)` whenever `genuine_overtakes > encounters`. |

## 2. Measured Browser Performance & Viewport Matrix

Measured live in headless Chromium (`dd18c989`) via `[data-testid="atlas-perf-badge"]` and `[data-testid="replay-perf-badge"]`:

| Experience & Scene | Viewport | Measured FPS | Frame Time (ms) | Draw Calls | Horizontal Overflow |
|---|---|---:|---:|---:|---|
| **Circuit Atlas** (Silverstone · Overtaking Origins + Corner T3) | `1440×900` | **60–62 FPS** | `16.5–16.7 ms` | `24–87` | `0 px` |
| **Circuit Atlas** (Monaco + Sakhir Comparison Overlay) | `1280×800` | **60 FPS** | `18.2 ms` | `16` | `0 px` |
| **Race Replay** (`2024 Bahrain GP` · 20 Live F1 Cars · Chase) | `1440×900` | **59 FPS** | `15.9 ms` | `121` | `0 px` |
| **Race Replay** (`2024 Bahrain GP` · Overhead / Trackside) | `1440×900` | **58–60 FPS** | `17.1–17.5 ms` | `83–143` | `0 px` |
| **Race Replay** (`2024 British GP` · Autopsy + Dual Telemetry) | `1280×800` / `1920×1080` | **58–59 FPS** | `16.0–16.8 ms` | `104–121` | `0 px` |

## 3. Acceptance Checklist & Known Limitations

- **Circuit Atlas:** 27 backend circuits selectable, interactive 3D rendering, Orbit/Overhead/Track Explore/Corner Focus cameras, corner selection & `[` / `]` stepping, cross-corner opportunity arcs, 11 modular scientific overlay layers, layout comparison overlay, honest missing `z` elevation / pit-lane / speed-on-`mv1` disclosures, measured FPS/draws.
- **Race Replay Studio:** Multi-driver historical playback (`20` live cars), heading-aware smooth interpolation strictly across valid observations (`<= 3s` gap), 6 camera modes, collapsible Timing Tower synced to Driver 1 + Driver 2 telemetry compare, synchronized `Speed / Throttle / Brake / Gear / RPM / Delta` traces, timeline SC/VSC neutralisations, clickable overtake pips & Autopsy drawer, clean race-switch abort & buffer eviction, explicit Demo Mode toggle.
- **Known Backend/Upstream Limitations:** Circuit `z` elevation, `pit_lane_json`, and `drs_zones_json` remain unpopulated (`[]` / `0`) in the current SQLite `circuits_registry`, and several `mv1` surveys store `speed = 0.0` (surface layer remains honest; `2022.v1` or `Entry vs Exit` corner metrics hold empirical speeds). Replaying `frontend/browser-test.cjs` requires Playwright + Chromium outside the Node runtime bundle.
