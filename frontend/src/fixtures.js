// Isolated deterministic development fixtures. Never presented as historical Formula 1 evidence.
export const drivers = [
  { number: 11, code: 'CRA', name: 'Car A (Demo)', constructor: 'red_bull_racing', color: '#3671C6', compound: 'MEDIUM', age: 8 },
  { number: 22, code: 'CRB', name: 'Car B (Demo)', constructor: 'ferrari', color: '#F22D40', compound: 'SOFT', age: 4 },
  { number: 44, code: 'CRC', name: 'Car C (Demo)', constructor: 'mclaren', color: '#FF8000', compound: 'HARD', age: 14 },
  { number: 63, code: 'CRD', name: 'Car D (Demo)', constructor: 'mercedes', color: '#27F4D2', compound: 'MEDIUM', age: 9 },
];

export const points = Array.from({ length: 240 }, (_, i) => {
  const t = (i / 239) * Math.PI * 2;
  const r = 1 + 0.19 * Math.sin(t * 3) + 0.13 * Math.cos(t * 5);
  return {
    X: Number((430 + 300 * Math.cos(t) * r).toFixed(2)),
    Y: Number((230 + 145 * Math.sin(t) * r).toFixed(2)),
    x: Number(((300 * Math.cos(t) * r) * 6).toFixed(1)),
    y: Number(((145 * Math.sin(t) * r) * 6).toFixed(1)),
    d: Number((i * 21.5).toFixed(1)),
    speed: Math.round(185 + 95 * Math.sin(t * 3 + 0.4) + 35 * Math.cos(t * 5)),
  };
});

export const layout = {
  geometry: { type: 'synthetic_development_line', points, units: 'source_coordinate_units' },
  registered_corners: [],
  evidence: 'synthetic_development_fixture',
};

export const samples = Array.from({ length: 120 }, (_, i) => ({
  observed_at: new Date(Date.UTC(2000, 0, 1, 0, 0, i)).toISOString(),
  driver: 11,
  observation: {
    speed: Math.round(210 + 65 * Math.sin(i * 0.14) + 25 * Math.cos(i * 0.5)),
    throttle: Math.round(55 + 45 * Math.sin(i * 0.14)),
    brake: i % 28 < 7 ? 100 : 0,
    n_gear: 3 + (i % 5),
  },
}));

export const telemetry = {
  channel: 'car_data',
  start: samples[0].observed_at,
  end: '2000-01-01T00:02:00Z',
  samples,
  next_offset: null,
  evidence: 'synthetic_development_fixture',
};

export const cases = [
  {
    id: 'DEV-01',
    title: 'Approach & overlap',
    offset: 28,
    detail: 'Two fictional cars approach a constrained section. Inspect the sampled speed difference; this does not establish closing speed.',
  },
  {
    id: 'DEV-02',
    title: 'Exit opportunity',
    offset: 65,
    detail: 'Development scenario for comparing throttle recovery and trajectory. No historical pass or cause is asserted.',
  },
  {
    id: 'DEV-03',
    title: 'Evidence gap',
    offset: 96,
    detail: 'A deliberately incomplete observation illustrates uncertainty. A gap must remain visible rather than be interpolated.',
  },
];

// Rich synthetic Circuit Detail & Corner fixtures for explicit Demo Atlas validation
const demoCorners = [1, 2, 3, 4, 5, 6, 7, 8].map((num, idx) => {
  const p = points[Math.floor((idx / 8) * points.length)];
  return {
    number: num,
    letter: '',
    x: p.x,
    y: p.y,
    distance_m: p.d,
    angle_deg: Math.round(45 + idx * 35),
  };
});

export const demoCircuitDetail = {
  evidence: 'synthetic_development_fixture',
  circuit: {
    circuit_id: 'demo_proving_ground',
    circuit_name: 'APEX Synthetic Proving Ground (Demo)',
    country: 'Development',
    locality: 'Synthetic Fixture',
    layout_version: 'demo.v1',
    length_m: 5160,
    source: 'synthetic_development_fixture',
    geometry_validation_status: 'SYNTHETIC_DEMO_FIXTURE',
    overtaking_assistance_type: 'DRS',
    geometry: points.map((p) => ({ x: p.x, y: p.y, d: p.d, speed: p.speed })),
    corners: demoCorners,
    sectors: [
      { sector: 1, start_m: 0, end_m: 1720 },
      { sector: 2, start_m: 1720, end_m: 3440 },
      { sector: 3, start_m: 3440, end_m: 5160 },
    ],
    pit_lane: [],
    drs_zones: [],
  },
  corner_stats: demoCorners.map((c, idx) => ({
    corner_number: c.number,
    passages: 1200 + idx * 90,
    encounters: 45 + (idx % 4) * 18,
    genuine_overtakes: 12 + (idx % 3) * 6,
    failed_opportunities: 20 + (idx % 4) * 5,
    creations: 28 + ((7 - idx) % 4) * 8,
    incidents: idx % 3 === 0 ? 4 : 1,
    entry_speed_p50: 255 - idx * 7,
    min_speed_p50: 112 + (idx % 4) * 28,
    exit_speed_p50: 196 + (idx % 3) * 24,
    braking_peak_g: Number((2.1 + (idx % 4) * 0.9).toFixed(2)),
  })),
  overtake_edges: [
    { origin_corner: 2, completion_corner: 4, pass_count: 18, avg_speed_delta: 16.4 },
    { origin_corner: 6, completion_corner: 8, pass_count: 14, avg_speed_delta: 19.1 },
    { origin_corner: 8, completion_corner: 1, pass_count: 11, avg_speed_delta: 21.8 },
  ],
  encounter_edges: [
    { origin_corner: 2, conversion_corner: 4, total_encounters: 54, converted_count: 18, avg_closing_rate: 0.42, avg_confidence: 0.85 },
  ],
  fingerprint: {
    supported: true,
    dimensions: {
      low_speed_corner_pct: 25,
      medium_speed_corner_pct: 50,
      high_speed_corner_pct: 25,
      braking_severity_score: 72,
    },
  },
  historical_races: [{ season: 2024, round_number: 1, race_name: 'Demo Proving Race (Synthetic)', race_date: '2024-01-01', status: 'DEMO' }],
};

// Build 180 seconds of synthetic multi-car replay frames + a deliberate gap for CRA at t=96..104s
export const demoReplayFrames = Array.from({ length: 181 }, (_, s) => {
  const lap = Math.floor(s / 45) + 1;
  const cars = drivers.map((drv, i) => {
    // Deliberate telemetry blackout gap for DEV-03 (CRA at t = 96..103s)
    if (i === 0 && s >= 96 && s <= 103) {
      return {
        d: drv.code,
        c: drv.constructor,
        p: i + 1,
        l: lap,
        comp: drv.compound,
        age: drv.age + lap - 1,
        gap: 0,
        int: 0,
        x: null,
        y: null,
        spd: null,
        prov: 'unavailable',
      };
    }
    const offsetFrac = ((s * (1.0 + (i === 1 ? 0.008 : 0)) / 45 - i * 0.035) % 1 + 1) % 1;
    const idx = Math.floor(offsetFrac * (points.length - 1));
    const pt = points[idx];
    return {
      d: drv.code,
      c: drv.constructor,
      p: i === 1 && s > 72 ? 1 : i === 0 && s > 72 ? 2 : i + 1,
      l: lap,
      comp: drv.compound,
      age: drv.age + lap - 1,
      gap: Number((i * 1.15).toFixed(2)),
      int: i === 0 ? 0 : Number((1.15 - (i === 1 ? Math.min(1.1, s * 0.015) : 0)).toFixed(2)),
      x: pt.x,
      y: pt.y,
      spd: Math.round(pt.speed + (i === 1 ? 12 : 0)),
      prov: 'synthetic_fixture',
    };
  });
  return { t: s, cars };
});

export const demoRaceDetail = {
  evidence: 'synthetic_development_fixture',
  race: {
    season: 2024,
    round_number: 99,
    race_name: 'Synthetic Proving Grand Prix (Demo)',
    circuit_id: 'demo_proving_ground',
    total_laps: 4,
  },
  circuit: demoCircuitDetail.circuit,
  has_telemetry: true,
  min_time_s: 0,
  max_time_s: 180,
  max_lap: 4,
  race_control: [
    { event_time_s: 112, category: 'SafetyCar', flag: 'YELLOW', lap_number: 3, message: 'VIRTUAL SAFETY CAR DEPLOYED (DEMO)' },
    { event_time_s: 138, category: 'Flag', flag: 'GREEN', lap_number: 4, message: 'VSC ENDING / TRACK CLEAR (DEMO)' },
  ],
  overtakes: [
    {
      overtake_id: 'DEMO-OVT-1',
      season: 2024,
      round_number: 99,
      lap_number: 2,
      event_time_s: 72,
      attacker: 'CRB',
      defender: 'CRA',
      is_genuine_on_track: true,
      origin_corner: 2,
      completion_corner: 4,
      speed_delta_kmh: 18.4,
      tyre_age_delta: 4,
      confidence: 0.91,
      autopsy: {
        evidence_tier: 'SYNTHETIC_DEMO_FIXTURE',
        origin_detection_method: 'gap_closing_rate_demo',
        stages: ['Exit T2 closing delta', 'Slipstream T3-T4 braking zone', 'Pass completed T4'],
        alternative_explanations: ['Synthetic fixture only — not historical F1 telemetry'],
      },
    },
  ],
  incidents: [],
  race_results: drivers.map((d, i) => ({ position: i + 1, driver_code: d.code, constructor_id: d.constructor })),
};

export function buildDemoCompareTelemetry(d1 = 'CRA', d2 = 'CRB', lap = 2) {
  const n = 120;
  const dist = Array.from({ length: n }, (_, i) => Number((i * (5160 / (n - 1))).toFixed(1)));
  const makeSeries = (phaseShift, ampDelta) => {
    const spd = dist.map((_, i) => Math.round(205 + 75 * Math.sin(i * 0.16 + phaseShift) + ampDelta + 25 * Math.cos(i * 0.42)));
    const thr = spd.map((v) => Math.min(100, Math.max(0, Math.round((v - 110) * 0.72))));
    const brk = thr.map((v) => (v < 18 ? 1 : 0));
    const gear = spd.map((v) => Math.min(8, Math.max(2, Math.round(v / 39))));
    const rpm = gear.map((g, i) => Math.round(8800 + (spd[i] % 42) * 85 + g * 120));
    return { spd, thr, brk, gear, rpm };
  };
  const s1 = makeSeries(0, 0);
  const s2 = makeSeries(0.08, 9);
  // Compute genuine time delta integral from independent synthetic velocity profiles
  let t1 = 0;
  let t2 = 0;
  const delta2 = [0];
  for (let i = 1; i < n; i++) {
    const dd = dist[i] - dist[i - 1];
    t1 += dd / Math.max(20, s1.spd[i] / 3.6);
    t2 += dd / Math.max(20, s2.spd[i] / 3.6);
    delta2.push(Number((t2 - t1).toFixed(3)));
  }
  return {
    supported: true,
    evidence: 'synthetic_development_fixture',
    reference_driver: d1,
    corners: demoCorners,
    series: {
      [d1]: { lap_number: lap, distance_m: dist, speed_kmh: s1.spd, throttle_pct: s1.thr, brake: s1.brk, gear: s1.gear, rpm: s1.rpm, delta_to_ref_s: dist.map(() => 0) },
      [d2]: { lap_number: lap, distance_m: dist, speed_kmh: s2.spd, throttle_pct: s2.thr, brake: s2.brk, gear: s2.gear, rpm: s2.rpm, delta_to_ref_s: delta2 },
    },
  };
}
