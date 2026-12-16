/**
 * Frontend adapters aligned with Gemini's Phase 1 Research Output Specifications
 * (`research_specs/apex_research_output_specs_v1.json`: APEX-SPEC-OVT-MAP-01..GOV-08).
 *
 * Strictly enforces honest provenance, abstention rules (zero observed vs missing channel),
 * Wilson 95% confidence bounds, and constructor/compound race colors.
 */

export const CONSTRUCTOR_COLORS = Object.freeze({
  red_bull: '#3671C6',
  red_bull_racing: '#3671C6',
  ferrari: '#E8002D',
  mercedes: '#27F4D2',
  mclaren: '#FF8000',
  aston_martin: '#229971',
  alpine: '#0093CC',
  williams: '#64C4FF',
  rb: '#6692FF',
  alphatauri: '#5E8FAA',
  kick_sauber: '#52E252',
  sauber: '#52E252',
  alfa: '#C92D4B',
  haas: '#B6BABD',
  unknown: '#8292A5',
});

export function teamColor(constructorId) {
  if (!constructorId) return CONSTRUCTOR_COLORS.unknown;
  const k = String(constructorId).toLowerCase();
  return CONSTRUCTOR_COLORS[k] || CONSTRUCTOR_COLORS.unknown;
}

export const COMPOUND_META = Object.freeze({
  SOFT: { short: 'S', color: '#F22D40', label: 'Soft' },
  MEDIUM: { short: 'M', color: '#F59E0B', label: 'Medium' },
  HARD: { short: 'H', color: '#F1F4F7', label: 'Hard' },
  INTERMEDIATE: { short: 'I', color: '#10B981', label: 'Intermediate' },
  WET: { short: 'W', color: '#3B82F6', label: 'Wet' },
  UNKNOWN: { short: '?', color: '#8292A5', label: 'Unknown' },
});

export function compoundBadge(compound) {
  const key = String(compound || 'UNKNOWN').toUpperCase();
  return COMPOUND_META[key] || COMPOUND_META.UNKNOWN;
}

/** Exact 95% Wilson score interval for binomial corner/conversion proportions. */
export function wilson95(k, n) {
  if (!Number.isFinite(k) || !Number.isFinite(n) || n <= 0) return null;
  const z = 1.96;
  const p = Math.min(1, Math.max(0, k / n));
  const denom = 1 + (z * z) / n;
  const center = (p + (z * z) / (2 * n)) / denom;
  const half = (z * Math.sqrt((p * (1 - p) + (z * z) / (4 * n)) / n)) / denom;
  return {
    rate: p,
    low: Math.max(0, center - half),
    high: Math.min(1, center + half),
  };
}

/** Gemini APEX-SPEC-CORNER-03 support classification (zero events vs missing passages). */
export function classifyCornerSupport(passages, encounters) {
  const p = Number(passages ?? 0);
  const e = Number(encounters ?? 0);
  if (!Number.isFinite(p) || p <= 0) {
    return { status: 'ABSTAINED_INSUFFICIENT_DATA', reason: 'Zero observed corner passages in indexed telemetry' };
  }
  if (p < 100) {
    return { status: 'ABSTAINED_INSUFFICIENT_DATA', reason: `Passages (${p}) below 100 minimum floor` };
  }
  if (p < 500 || e < 25) {
    return { status: 'PROVISIONAL_LOW_N', reason: `Low sample size (passages=${p}, encounters=${e}; gate p>=500, e>=25)` };
  }
  return { status: 'SUPPORTED', reason: null };
}

/**
 * Canonical 11 scientific visualization layers requested for Circuit Atlas.
 * Each layer explicitly declares its backend contract backing vs awaiting Gemini export.
 */
export const SCIENTIFIC_LAYERS = Object.freeze([
  { id: 'surface', label: 'Track Survey & Boundaries', spec: 'BACKEND_GEOMETRY', group: 'Core' },
  { id: 'speed_profile', label: 'Speed Profile', spec: 'APEX-SPEC-TELEM-SPEED', group: 'Telemetry' },
  { id: 'overtake_origins', label: 'Overtaking Origins', spec: 'APEX-SPEC-OVT-MAP-01', group: 'Racecraft' },
  { id: 'overtake_completions', label: 'Overtaking Completions', spec: 'APEX-SPEC-OVT-MAP-01', group: 'Racecraft' },
  { id: 'attack_conversion', label: 'Attack Conversion Rates', spec: 'APEX-SPEC-CORNER-03', group: 'Racecraft' },
  { id: 'defensive_effectiveness', label: 'Defensive Effectiveness', spec: 'APEX-SPEC-RACECRAFT-02', group: 'Racecraft' },
  { id: 'incident_concentration', label: 'Historical Incidents', spec: 'BACKEND_INCIDENTS', group: 'Risk' },
  { id: 'braking_zones', label: 'Braking Zones (Peak G)', spec: 'BACKEND_CORNER_METRICS', group: 'Telemetry' },
  { id: 'entry_exit', label: 'Entry vs Exit Delta', spec: 'BACKEND_CORNER_METRICS', group: 'Telemetry' },
  { id: 'tyre_sensitivity', label: 'Tyre Stress Sensitivity', spec: 'APEX-SPEC-TYRE-05', group: 'Strategy' },
  { id: 'traffic_strategy', label: 'Traffic & Strategy Profile', spec: 'APEX-SPEC-TRAFFIC-06', group: 'Strategy' },
]);

export function evaluateLayerState(layerId, circuitDetail, { demo = false } = {}) {
  const geom = circuitDetail?.circuit?.geometry || [];
  const cStats = circuitDetail?.corner_stats || [];
  const fpDims = circuitDetail?.fingerprint?.dimensions || {};
  const hasStats = cStats.length > 0;
  const hasSpeed = geom.some((pt) => Number(pt.speed) > 0);

  if (demo) {
    return {
      status: 'DEMO_FIXTURE',
      available: true,
      note: 'Explicit demonstration fixture values only; never historical evidence.',
    };
  }

  switch (layerId) {
    case 'surface':
      return {
        status: geom.length ? 'HISTORICAL' : 'UNAVAILABLE',
        available: geom.length > 0,
        note:
          circuitDetail?.circuit?.source === 'telemetry_sampled_racing_line'
            ? 'Sampled racing-line trajectory; not an official FIA/laser circuit survey.'
            : `${circuitDetail?.circuit?.source || 'Backend geometry'} (${geom.length} points). Flat 2D plane (no verified elevation z).`,
      };
    case 'speed_profile':
      return {
        status: hasSpeed ? 'HISTORICAL' : 'UNAVAILABLE',
        available: hasSpeed,
        note: hasSpeed
          ? 'Median observed speed along track geometry coordinates.'
          : 'Speed profile unavailable on this layout version (all 0 km/h in survey); switch to 2022.v1 to inspect FastF1 speed channel.',
      };
    case 'overtake_origins':
    case 'overtake_completions':
    case 'attack_conversion':
    case 'defensive_effectiveness':
    case 'incident_concentration':
    case 'braking_zones':
    case 'entry_exit':
      return {
        status: hasStats ? 'HISTORICAL' : 'UNAVAILABLE',
        available: hasStats,
        note: hasStats
          ? `Computed from ${cStats.reduce((s, r) => s + Number(r.passages || 0), 0).toLocaleString()} indexed corner passages across registered races.`
          : 'No aggregated corner_metrics indexed for this circuit yet.',
      };
    case 'tyre_sensitivity':
    case 'traffic_strategy':
      return {
        status: circuitDetail?.fingerprint?.supported ? 'HISTORICAL_FINGERPRINT' : 'AWAITING_GEMINI_ARTIFACT',
        available: Boolean(circuitDetail?.fingerprint?.supported),
        note: circuitDetail?.fingerprint?.supported
          ? `Derived circuit fingerprint indices (tyre/passing/braking scores). Corner-by-corner causal Gemini curve integration follows APEX-SPEC-TYRE-05 / TRAFFIC-06 (high-speed=${fpDims.high_speed_corner_pct ?? '—'}).`
          : 'Awaiting Gemini corner-specific tyre & traffic artifact publication.',
      };
    default:
      return { status: 'UNAVAILABLE', available: false, note: 'Unknown overlay layer' };
  }
}
