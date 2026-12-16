/** Timestamp replay primitives. Never fabricates positions across missing telemetry gaps. */
const ms = (v) => (typeof v === 'number' ? v : Date.parse(v));

export function priorObservation(samples, at, maxAgeMs = 750) {
  const time = ms(at);
  if (!Number.isFinite(time) || !Number.isFinite(maxAgeMs) || maxAgeMs < 0) return null;
  let best = null;
  let bestTime = -Infinity;
  for (const sample of samples || []) {
    const t = ms(sample.observed_at);
    if (t <= time && t > bestTime) {
      best = sample;
      bestTime = t;
    }
  }
  return best && time - bestTime <= maxAgeMs ? { ...best, age_ms: time - bestTime } : null;
}

export function windowBounds(at, start, end, spanMs = 60000) {
  const a = ms(at);
  const s = ms(start);
  const e = ms(end);
  if (![a, s, e, spanMs].every(Number.isFinite) || e <= s || spanMs <= 0 || spanMs > 300000) {
    throw new Error('Invalid replay bounds');
  }
  const index = Math.floor((Math.min(Math.max(a, s), e - 1) - s) / spanMs);
  const from = s + index * spanMs;
  return {
    start: new Date(from).toISOString(),
    end: new Date(Math.min(e, from + spanMs)).toISOString(),
    index,
  };
}

export class ReplayWindowCache {
  constructor(loader, { maxWindows = 6 } = {}) {
    if (!Number.isInteger(maxWindows) || maxWindows < 1) throw new Error('Invalid cache size');
    this.loader = loader;
    this.maxWindows = maxWindows;
    this.race = null;
    this.generation = 0;
    this.cache = new Map();
    this.pending = new Map();
  }

  setRace(race) {
    if (race === this.race) return;
    this.clear();
    this.race = race;
  }

  clear() {
    this.generation++;
    for (const p of this.pending.values()) p.controller.abort();
    this.pending.clear();
    this.cache.clear();
  }

  async load(bounds, params = {}) {
    const key = JSON.stringify([this.race, bounds.start, bounds.end, params]);
    if (this.cache.has(key)) return this.cache.get(key);
    if (this.pending.has(key)) return this.pending.get(key).promise;
    const controller = new AbortController();
    const generation = this.generation;
    const race = this.race;
    const promise = Promise.resolve()
      .then(() => this.loader({ race, ...bounds, ...params, signal: controller.signal }))
      .then((value) => {
        if (generation !== this.generation || controller.signal.aborted) {
          throw new DOMException('Obsolete replay window', 'AbortError');
        }
        this.cache.set(key, value);
        while (this.cache.size > this.maxWindows) this.cache.delete(this.cache.keys().next().value);
        return value;
      })
      .finally(() => {
        if (this.pending.get(key)?.controller === controller) this.pending.delete(key);
      });
    this.pending.set(key, { controller, promise });
    return promise;
  }

  async buffer(at, start, end, spanMs = 60000, params = {}) {
    const current = windowBounds(at, start, end, spanMs);
    const result = await this.load(current, params);
    const adjacent = [ms(current.start) - 1, ms(current.end)].filter((t) => t >= ms(start) && t < ms(end));
    await Promise.allSettled(adjacent.map((t) => this.load(windowBounds(t, start, end, spanMs), params)));
    return result;
  }
}

// ---------------------------------------------------------------------------
// Continuous Session-Seconds Replay Window Manager & Causal Frame Interpolator
// ---------------------------------------------------------------------------

export function replayChunkBounds(tS, minS, maxS, spanS = 120) {
  if (![tS, minS, maxS, spanS].every(Number.isFinite) || maxS <= minS || spanS <= 0) {
    throw new Error('Invalid replay chunk bounds');
  }
  const clamped = Math.min(Math.max(tS, minS), Math.max(minS, maxS - 0.001));
  const index = Math.floor((clamped - minS) / spanS);
  const startS = Math.floor(minS + index * spanS);
  const endS = Math.min(Math.ceil(maxS), startS + spanS);
  return { startS, endS, index };
}

export class SecondsReplayCache {
  constructor(loader, { maxWindows = 10 } = {}) {
    this.loader = loader;
    this.maxWindows = maxWindows;
    this.raceKey = null;
    this.generation = 0;
    this.cache = new Map();
    this.pending = new Map();
  }

  setRace(raceKey) {
    if (raceKey === this.raceKey) return;
    this.clear();
    this.raceKey = raceKey;
  }

  clear() {
    this.generation++;
    for (const p of this.pending.values()) p.controller.abort();
    this.pending.clear();
    this.cache.clear();
  }

  async loadChunk(bounds, stepS = 1.0) {
    const key = `${this.raceKey}:${bounds.startS}:${bounds.endS}:${stepS}`;
    if (this.cache.has(key)) {
      const val = this.cache.get(key);
      this.cache.delete(key);
      this.cache.set(key, val);
      return val;
    }
    if (this.pending.has(key)) return this.pending.get(key).promise;
    const controller = new AbortController();
    const generation = this.generation;
    const raceKey = this.raceKey;
    const promise = Promise.resolve()
      .then(() => this.loader({ raceKey, startS: bounds.startS, endS: bounds.endS, stepS, signal: controller.signal }))
      .then((value) => {
        if (generation !== this.generation || controller.signal.aborted) {
          throw new DOMException('Obsolete replay chunk', 'AbortError');
        }
        this.cache.set(key, value);
        while (this.cache.size > this.maxWindows) this.cache.delete(this.cache.keys().next().value);
        return value;
      })
      .finally(() => {
        if (this.pending.get(key)?.controller === controller) this.pending.delete(key);
      });
    this.pending.set(key, { controller, promise });
    return promise;
  }

  async fetchAround(tS, minS, maxS, spanS = 120, stepS = 1.0) {
    const cur = replayChunkBounds(tS, minS, maxS, spanS);
    const data = await this.loadChunk(cur, stepS);
    // Prefetch next chunk in background so continuous playback never stutters
    const nextStart = cur.endS;
    if (nextStart < maxS) {
      const nxt = replayChunkBounds(nextStart + 0.5, minS, maxS, spanS);
      void this.loadChunk(nxt, stepS).catch(() => {});
    }
    return data;
  }
}

/**
 * Resolve every car's state at continuous timestamp tS without fabricating missing gaps.
 * Only smoothly interpolates (x, y, spd) between adjacent frames f0 <= tS <= f1 when
 * both observations carry valid coordinates and dt <= maxGapS.
 */
export function interpolateReplayFrame(frames, tS, maxGapS = 3.0) {
  if (!Array.isArray(frames) || frames.length === 0 || !Number.isFinite(tS)) {
    return { t: tS, cars: [], gap: true, frameIndex: -1 };
  }
  // Binary search rightmost frame with f.t <= tS
  let lo = 0;
  let hi = frames.length - 1;
  if (tS < frames[0].t - maxGapS || tS > frames[hi].t + maxGapS) {
    return { t: tS, cars: [], gap: true, frameIndex: -1 };
  }
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (frames[mid].t <= tS) lo = mid;
    else hi = mid - 1;
  }
  const f0 = frames[lo];
  const f1 = frames[Math.min(frames.length - 1, lo + 1)];
  const dt = f1.t - f0.t;
  const canLerp = f1 !== f0 && dt > 0 && dt <= maxGapS;
  const alpha = canLerp ? Math.min(1, Math.max(0, (tS - f0.t) / dt)) : 0;

  const map1 = new Map();
  for (const c of f1.cars || []) map1.set(c.d, c);

  // Also grab next valid lookahead index for stable heading when near exact keyframe
  const fPrev = frames[Math.max(0, lo - 1)];
  const mapPrev = new Map();
  for (const c of fPrev.cars || []) mapPrev.set(c.d, c);

  const outCars = [];
  for (const c0 of f0.cars || []) {
    const c1 = map1.get(c0.d);
    const cp = mapPrev.get(c0.d);
    const has0 = Number.isFinite(c0.x) && Number.isFinite(c0.y) && c0.prov !== 'unavailable';
    const has1 = c1 && Number.isFinite(c1.x) && Number.isFinite(c1.y) && c1.prov !== 'unavailable';

    if (!has0) {
      outCars.push({ ...c0, x: null, y: null, unavailable: true, headingRad: null });
      continue;
    }

    let x = c0.x;
    let y = c0.y;
    let spd = c0.spd ?? null;
    let prov = c0.prov || 'observed';
    let headingRad = null;

    if (canLerp && has1) {
      x = c0.x + (c1.x - c0.x) * alpha;
      y = c0.y + (c1.y - c0.y) * alpha;
      if (Number.isFinite(c0.spd) && Number.isFinite(c1.spd)) {
        spd = c0.spd + (c1.spd - c0.spd) * alpha;
      }
      const dx = c1.x - c0.x;
      const dy = c1.y - c0.y;
      if (Math.hypot(dx, dy) > 0.25) headingRad = Math.atan2(dx, dy);
    }
    if (headingRad === null && cp && Number.isFinite(cp.x) && Number.isFinite(cp.y) && cp.prov !== 'unavailable') {
      const dx = c0.x - cp.x;
      const dy = c0.y - cp.y;
      if (Math.hypot(dx, dy) > 0.25) headingRad = Math.atan2(dx, dy);
    }

    outCars.push({
      ...c0,
      x,
      y,
      spd: spd !== null ? Number(spd.toFixed(1)) : null,
      prov,
      unavailable: false,
      headingRad,
    });
  }
  outCars.sort((a, b) => (a.p == null ? 999 : a.p) - (b.p == null ? 999 : b.p));
  return { t: Number(tS.toFixed(2)), cars: outCars, gap: false, frameIndex: lo };
}

/**
 * Extract synchronized neutralisation periods (SC/VSC/Red), pit-in stops, and genuine overtakes
 * onto a unified session-second timeline for interactive scrubbing.
 */
export function extractRaceTimelineMarkers(raceDetail, laps = []) {
  const minT = Number(raceDetail?.min_time_s ?? 0);
  const maxT = Math.max(minT + 60, Number(raceDetail?.max_time_s ?? 5400));

  // Neutralisation intervals from race_control messages
  const rc = [...(raceDetail?.race_control || [])]
    .filter((m) => Number.isFinite(Number(m.event_time_s)))
    .sort((a, b) => Number(a.event_time_s) - Number(b.event_time_s));

  const neutralisations = [];
  let active = null;
  for (const m of rc) {
    const ts = Number(m.event_time_s);
    const msg = `${m.category || ''} ${m.flag || ''} ${m.message || ''}`.toUpperCase();
    const isRedStart = msg.includes('RED FLAG') || m.flag === 'RED';
    const isVscStart = msg.includes('VIRTUAL SAFETY CAR DEPLOYED') || (msg.includes('VSC') && msg.includes('DEPLOYED'));
    const isScStart = (msg.includes('SAFETY CAR DEPLOYED') && !msg.includes('VIRTUAL')) || (m.category === 'SafetyCar' && msg.includes('DEPLOYED'));
    const isEnd =
      msg.includes('TRACK CLEAR') ||
      msg.includes('GREEN LIGHT') ||
      msg.includes('SAFETY CAR IN THIS LAP') ||
      msg.includes('VSC ENDING') ||
      m.flag === 'GREEN';

    if ((isRedStart || isVscStart || isScStart) && !active) {
      active = {
        type: isRedStart ? 'RED' : isVscStart ? 'VSC' : 'SC',
        start_s: ts,
        end_s: Math.min(maxT, ts + 240),
        lap: m.lap_number ?? null,
        message: m.message || m.category,
      };
    } else if (isEnd && active && ts > active.start_s) {
      active.end_s = ts;
      neutralisations.push(active);
      active = null;
    }
  }
  if (active) neutralisations.push(active);

  const overtakes = (raceDetail?.overtakes || [])
    .filter((o) => o.is_genuine_on_track && Number.isFinite(Number(o.event_time_s)))
    .map((o) => ({
      id: o.overtake_id,
      t_s: Number(o.event_time_s),
      lap: o.lap_number,
      attacker: o.attacker,
      defender: o.defender,
      origin_corner: o.origin_corner,
      completion_corner: o.completion_corner,
      confidence: o.confidence,
    }));

  // Map lap timestamps cleanly from lap_start_time_s OR cumulative lap_time_ms + sector fractions
  const lapStartByNum = new Map();
  const lapDurByNum = new Map();
  const sectorFracsByLap = new Map();
  const pitStops = [];

  for (const l of laps || []) {
    const ln = Number(l.lap_number);
    if (l.lap_number != null) {
      if (l.lap_start_time_s != null && Number.isFinite(Number(l.lap_start_time_s))) {
        const cur = lapStartByNum.get(ln);
        const val = Number(l.lap_start_time_s);
        if (cur === undefined || val < cur) lapStartByNum.set(ln, val);
      }
      if (l.lap_time_ms != null && Number.isFinite(Number(l.lap_time_ms))) {
        const durS = Number(l.lap_time_ms) / 1000.0;
        if (!lapDurByNum.has(ln) || Number(l.position) === 1) {
          lapDurByNum.set(ln, durS);
        }
        if (
          !sectorFracsByLap.has(ln) &&
          Number.isFinite(Number(l.sector1_ms)) &&
          Number.isFinite(Number(l.sector2_ms)) &&
          durS > 0
        ) {
          const s1 = Number(l.sector1_ms) / 1000.0;
          const s2 = Number(l.sector2_ms) / 1000.0;
          sectorFracsByLap.set(ln, [
            0.01,
            Math.min(0.95, Math.max(0.05, s1 / durS)),
            Math.min(0.98, Math.max(0.1, (s1 + s2) / durS)),
          ]);
        }
      }
    }
    if (l.is_pit_in_lap) {
      pitStops.push({
        driver: l.driver_code,
        lap: ln,
        compound: l.compound,
        duration_ms: l.pit_duration_ms ?? null,
      });
    }
  }

  // Fill cumulative lap start times whenever source laps omitted lap_start_time_s
  if (lapStartByNum.size === 0 && lapDurByNum.size > 0) {
    const sortedLaps = [...lapDurByNum.keys()].sort((a, b) => a - b);
    let cursor = minT;
    for (const ln of sortedLaps) {
      lapStartByNum.set(ln, Number(cursor.toFixed(2)));
      cursor += lapDurByNum.get(ln);
    }
  } else if (lapStartByNum.size === 0 && maxT > minT) {
    const estMaxLap = Math.max(1, Number(raceDetail?.max_lap || 50));
    const avgLap = (maxT - minT) / estMaxLap;
    for (let ln = 1; ln <= estMaxLap; ln++) {
      lapStartByNum.set(ln, Number((minT + (ln - 1) * avgLap).toFixed(2)));
    }
  }

  return { minT, maxT, neutralisations, overtakes, lapStartByNum, sectorFracsByLap, pitStops };
}
