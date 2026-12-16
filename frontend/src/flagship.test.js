import test from 'node:test';
import assert from 'node:assert/strict';
import {
  interpolateReplayFrame,
  replayChunkBounds,
  SecondsReplayCache,
  extractRaceTimelineMarkers,
} from './replayController.js';
import {
  wilson95,
  classifyCornerSupport,
  evaluateLayerState,
  SCIENTIFIC_LAYERS,
  teamColor,
  compoundBadge,
} from './contracts/researchOverlays.js';
import {
  fetchCircuits,
  fetchCircuitDetail,
  fetchReplayChunk,
  fetchTelemetryCompare,
  ApiError,
} from './api.js';
import { demoCircuitDetail, buildDemoCompareTelemetry } from './fixtures.js';

test('interpolateReplayFrame interpolates smooth heading & positions ONLY across valid consecutive observations', () => {
  const frames = [
    {
      t: 100.0,
      cars: [
        { d: 'VER', c: 'red_bull', p: 1, l: 5, comp: 'SOFT', age: 5, x: 0, y: 0, spd: 200, prov: 'observed' },
        { d: 'LEC', c: 'ferrari', p: 2, l: 5, comp: 'MEDIUM', age: 5, x: null, y: null, spd: null, prov: 'unavailable' },
      ],
    },
    {
      t: 102.0,
      cars: [
        { d: 'VER', c: 'red_bull', p: 1, l: 5, comp: 'SOFT', age: 5, x: 20, y: 40, spd: 220, prov: 'observed' },
        { d: 'LEC', c: 'ferrari', p: 2, l: 5, comp: 'MEDIUM', age: 5, x: 10, y: 20, spd: 215, prov: 'observed' },
      ],
    },
  ];
  const mid = interpolateReplayFrame(frames, 101.0, 3.0);
  const ver = mid.cars.find((c) => c.d === 'VER');
  const lec = mid.cars.find((c) => c.d === 'LEC');
  assert.equal(ver.x, 10);
  assert.equal(ver.y, 20);
  assert.equal(ver.spd, 210);
  assert.equal(ver.unavailable, false);
  assert.ok(Math.abs(ver.headingRad - Math.atan2(20, 40)) < 1e-6);

  // LEC was unavailable at t0=100; MUST NEVER fabricate coordinates at t=101!
  assert.equal(lec.unavailable, true);
  assert.equal(lec.x, null);
  assert.equal(lec.y, null);

  // Excessive time gap > maxGapS stops interpolation cleanly
  const gapped = interpolateReplayFrame(
    [
      { t: 10, cars: [{ d: 'VER', x: 0, y: 0, spd: 180, prov: 'observed' }] },
      { t: 25, cars: [{ d: 'VER', x: 100, y: 100, spd: 250, prov: 'observed' }] },
    ],
    15,
    3.0,
  );
  assert.equal(gapped.cars[0].x, 0);
});

test('SecondsReplayCache aborts obsolete chunk requests on race switch and prefetches next window', async () => {
  const calls = [];
  let aborted = false;
  let release;
  const cache = new SecondsReplayCache(
    ({ raceKey, startS, endS, signal }) => {
      calls.push(`${raceKey}:${startS}-${endS}`);
      signal.addEventListener('abort', () => {
        aborted = true;
      });
      if (raceKey === '2024-1' && startS === 0) {
        return new Promise((r) => {
          release = r;
        });
      }
      return Promise.resolve({ start_s: startS, end_s: endS, frames: [] });
    },
    { maxWindows: 4 },
  );

  cache.setRace('2024-1');
  const p = cache.loadChunk(replayChunkBounds(50, 0, 600, 120), 1.0);
  await Promise.resolve();
  cache.setRace('2024-2');
  assert.equal(aborted, true);
  release({ frames: [] });
  await assert.rejects(p, { name: 'AbortError' });

  await cache.fetchAround(10, 0, 300, 120, 1.0);
  assert.ok(calls.includes('2024-2:0-120'));
  assert.ok(calls.includes('2024-2:120-240'));
});

test('extractRaceTimelineMarkers extracts neutralisation bands, overtakes and pit stops accurately', () => {
  const raceDetail = {
    min_time_s: 0,
    max_time_s: 3600,
    race_control: [
      { event_time_s: 500, category: 'SafetyCar', message: 'SAFETY CAR DEPLOYED', lap_number: 12 },
      { event_time_s: 740, category: 'Flag', flag: 'GREEN', message: 'TRACK CLEAR', lap_number: 16 },
    ],
    overtakes: [
      { overtake_id: 'o1', is_genuine_on_track: true, event_time_s: 1200, lap_number: 25, attacker: 'VER', defender: 'LEC' },
      { overtake_id: 'o2', is_genuine_on_track: false, event_time_s: 1400, lap_number: 28, attacker: 'NOR', defender: 'PIA' },
    ],
  };
  const laps = [
    { lap_number: 1, position: 1, lap_start_time_s: 0, is_pit_in_lap: false },
    { lap_number: 12, position: 2, lap_start_time_s: 480, is_pit_in_lap: true, driver_code: 'HAM', compound: 'MEDIUM', pit_duration_ms: 21500 },
  ];
  const tl = extractRaceTimelineMarkers(raceDetail, laps);
  assert.equal(tl.neutralisations.length, 1);
  assert.equal(tl.neutralisations[0].type, 'SC');
  assert.equal(tl.neutralisations[0].end_s, 740);
  assert.equal(tl.overtakes.length, 1);
  assert.equal(tl.pitStops.length, 1);
  assert.equal(tl.lapStartByNum.get(12), 480);

  // Verify cumulative fallback when backend /laps omits lap_start_time_s (live v1 API)
  const tlNoStart = extractRaceTimelineMarkers(
    { min_time_s: 10, max_time_s: 300, max_lap: 3 },
    [
      { lap_number: 1, position: 1, lap_time_ms: 90000, sector1_ms: 30000, sector2_ms: 30000 },
      { lap_number: 2, position: 1, lap_time_ms: 92000, sector1_ms: 31000, sector2_ms: 30000 },
    ],
  );
  assert.equal(tlNoStart.lapStartByNum.get(1), 10);
  assert.equal(tlNoStart.lapStartByNum.get(2), 100);
  assert.ok(tlNoStart.sectorFracsByLap.get(1)[1] > 0.3 && tlNoStart.sectorFracsByLap.get(1)[1] < 0.4);
});

test('Research overlay contracts enforce Wilson95 bounds, abstention floors, and explicit demo/N/A honesty', () => {
  const ci = wilson95(12, 40);
  assert.ok(ci.low > 0.15 && ci.rate === 0.3 && ci.high < 0.47);
  assert.equal(wilson95(0, 0), null);

  assert.equal(classifyCornerSupport(0, 0).status, 'ABSTAINED_INSUFFICIENT_DATA');
  assert.equal(classifyCornerSupport(80, 10).status, 'ABSTAINED_INSUFFICIENT_DATA');
  assert.equal(classifyCornerSupport(350, 40).status, 'PROVISIONAL_LOW_N');
  assert.equal(classifyCornerSupport(1200, 40).status, 'SUPPORTED');

  assert.equal(SCIENTIFIC_LAYERS.length, 11);
  assert.equal(evaluateLayerState('speed_profile', demoCircuitDetail, { demo: true }).status, 'DEMO_FIXTURE');
  assert.equal(
    evaluateLayerState('speed_profile', { circuit: { geometry: [{ x: 0, y: 0, speed: 0 }] }, corner_stats: [] }, { demo: false }).available,
    false,
  );
  assert.equal(teamColor('ferrari'), '#E8002D');
  assert.equal(compoundBadge('SOFT').short, 'S');
});

test('Consolidated API adapters validate shapes & buildDemoCompareTelemetry produces independent traces', async () => {
  const circuits = await fetchCircuits({
    fetcher: async () => ({ ok: true, json: async () => ({ circuits: [{ circuit_id: 'spa', has_geometry: true }] }) }),
  });
  assert.equal(circuits[0].circuit_id, 'spa');

  await assert.rejects(
    fetchCircuitDetail('spa', { fetcher: async () => ({ ok: true, json: async () => ({ wrong: 1 }) }) }),
    ApiError,
  );

  let lastUrl = '';
  await fetchTelemetryCompare(2024, 1, {
    drivers: ['ver', 'lec'],
    lapNumber: 12,
    fetcher: async (u) => {
      lastUrl = u;
      return { ok: true, json: async () => ({ supported: true, series: {} }) };
    },
  });
  assert.equal(lastUrl, '/api/v1/races/2024/1/telemetry/compare?drivers=VER&drivers=LEC&lap_number=12');

  await fetchReplayChunk(2024, 1, {
    startS: 120,
    endS: 240,
    stepS: 1.0,
    fetcher: async () => ({ ok: true, json: async () => ({ start_s: 120, end_s: 240, frames: [] }) }),
  });

  const demoCmp = buildDemoCompareTelemetry('CRA', 'CRB', 2);
  assert.notDeepEqual(demoCmp.series.CRA.speed_kmh, demoCmp.series.CRB.speed_kmh);
});
