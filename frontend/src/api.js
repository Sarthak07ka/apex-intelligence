/** Read-only API boundary. Never replaces a failed historical request with fixtures. */
export class ApiError extends Error {
  constructor(kind, message, status = null) {
    super(message);
    this.name = 'ApiError';
    this.kind = kind;
    this.status = status;
  }
}

export const capabilities = Object.freeze({
  coverage: { version: 1, route: 'coverage' },
  layout: { version: 1, route: 'layout' },
  events: { version: 1, route: 'events' },
  replay: { version: 1, route: 'replay' },
  telemetry: { version: 1, route: 'telemetry' },
  state: { version: 1, route: 'state' },
  timeline: { version: 1, route: 'timeline' },
  strategy: { version: 1, route: 'strategy' },
  simulate: { version: 1, route: 'simulate' },
  quality: { version: 1, route: 'quality' },
  encounters: { version: 1, route: 'encounters' },
  pace: { version: 1, route: 'pace' },
  cornerAnalysis: { version: null, route: null, reason: 'Awaiting verified backend contract' },
});

export const numeric = (value) =>
  value === null || value === undefined || value === '' || !Number.isFinite(Number(value)) ? null : Number(value);

export function raceRoute(season, round, capability, params = {}) {
  if (!Number.isInteger(Number(season)) || Number(season) < 2022 || Number(season) > 2100 || !Number.isInteger(Number(round)) || Number(round) < 1) {
    throw new ApiError('invalid', 'Invalid race identity');
  }
  const entry = capabilities[capability];
  if (!entry?.route) throw new ApiError('unsupported', entry?.reason || 'Unsupported capability');
  const query = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== null && v !== undefined));
  return `/api/v1/races/${Number(season)}-${Number(round)}/${entry.route}${query.size ? '?' + query : ''}`;
}

export async function request(path, { signal, fetcher = globalThis.fetch } = {}) {
  if (!path.startsWith('/api/')) throw new ApiError('invalid', 'Only local API paths are supported');
  let response;
  try {
    response = await fetcher(path, { signal, headers: { Accept: 'application/json' } });
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    throw new ApiError('network', 'APEX backend service could not be reached');
  }
  if (!response.ok) {
    throw new ApiError(
      response.status === 404 ? 'unavailable' : response.status === 400 ? 'invalid' : 'service',
      response.status === 404
        ? 'This artifact is unavailable in the connected archive'
        : `APEX service returned HTTP ${response.status}`,
      response.status,
    );
  }
  try {
    const body = await response.json();
    if (body === null || typeof body !== 'object') throw new Error('Invalid JSON body');
    return body;
  } catch {
    throw new ApiError('schema', 'APEX service returned an invalid JSON response');
  }
}

export function createRaceRequest(season, round, capability, params, options = {}) {
  const controller = new AbortController();
  return {
    cancel: () => controller.abort(),
    promise: request(raceRoute(season, round, capability, params), { ...options, signal: controller.signal }),
  };
}

// ---------------------------------------------------------------------------
// Consolidated APEX v1 Historical Backend Adapters (fail-closed, abort-aware)
// ---------------------------------------------------------------------------

function _qs(params) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== null && v !== undefined && v !== '') q.append(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : '';
}

function _assertObj(v, label) {
  if (!v || typeof v !== 'object' || Array.isArray(v)) throw new ApiError('schema', `Expected object for ${label}`);
  return v;
}

function _assertArr(v, label) {
  if (!Array.isArray(v)) throw new ApiError('schema', `Expected array for ${label}`);
  return v;
}

export async function fetchCircuits({ withGeometryOnly = false, signal, fetcher } = {}) {
  const body = _assertObj(
    await request(`/api/v1/circuits${_qs({ with_geometry_only: withGeometryOnly ? 'true' : undefined })}`, { signal, fetcher }),
    'circuits list',
  );
  const rows = _assertArr(body.circuits, 'circuits');
  return rows;
}

export async function fetchCircuitDetail(circuitId, { signal, fetcher } = {}) {
  if (!circuitId) throw new ApiError('invalid', 'Missing circuit_id');
  const body = _assertObj(
    await request(`/api/v1/circuits/${encodeURIComponent(circuitId)}`, { signal, fetcher }),
    'circuit intelligence',
  );
  _assertObj(body.circuit, 'circuit metadata');
  _assertArr(body.circuit.geometry ?? [], 'circuit geometry');
  _assertArr(body.circuit.corners ?? [], 'circuit corners');
  return body;
}

export async function fetchCornerDetail(circuitId, cornerNumber, { signal, fetcher } = {}) {
  if (!circuitId || !Number.isFinite(Number(cornerNumber))) throw new ApiError('invalid', 'Invalid corner identifier');
  return _assertObj(
    await request(`/api/v1/circuits/${encodeURIComponent(circuitId)}/corners/${Number(cornerNumber)}`, { signal, fetcher }),
    'corner detail',
  );
}

export async function fetchRaces({ season = null, telemetryOnly = false, signal, fetcher } = {}) {
  const body = _assertObj(
    await request(`/api/v1/races${_qs({ season, telemetry_only: telemetryOnly ? 'true' : undefined })}`, { signal, fetcher }),
    'races list',
  );
  return _assertArr(body.races, 'races');
}

export async function fetchRaceDetail(season, roundNumber, { signal, fetcher } = {}) {
  if (!Number.isInteger(Number(season)) || !Number.isInteger(Number(roundNumber))) throw new ApiError('invalid', 'Invalid race season/round');
  const body = _assertObj(
    await request(`/api/v1/races/${Number(season)}/${Number(roundNumber)}`, { signal, fetcher }),
    'race detail',
  );
  _assertObj(body.race, 'race');
  return body;
}

export async function fetchRaceLaps(season, roundNumber, { driver = null, signal, fetcher } = {}) {
  const body = _assertObj(
    await request(`/api/v1/races/${Number(season)}/${Number(roundNumber)}/laps${_qs({ driver })}`, { signal, fetcher }),
    'race laps',
  );
  return _assertArr(body.laps, 'laps');
}

export async function fetchReplayChunk(season, roundNumber, { startS, endS, stepS = 1.0, signal, fetcher } = {}) {
  const s = Number(season), r = Number(roundNumber);
  if (!Number.isInteger(s) || !Number.isInteger(r)) throw new ApiError('invalid', 'Invalid race identity');
  const body = _assertObj(
    await request(`/api/v1/races/${s}/${r}/replay${_qs({ start_s: Math.max(0, startS), end_s: Math.max(1, endS), step_s: stepS })}`, { signal, fetcher }),
    'replay chunk',
  );
  _assertArr(body.frames, 'replay frames');
  return body;
}

export async function fetchTelemetryCompare(season, roundNumber, { drivers = [], lapNumber = null, signal, fetcher } = {}) {
  if (!drivers.length) throw new ApiError('invalid', 'Select at least one driver for telemetry');
  const q = new URLSearchParams();
  for (const d of drivers.slice(0, 4)) q.append('drivers', String(d).toUpperCase());
  if (lapNumber !== null && lapNumber !== undefined) q.set('lap_number', String(lapNumber));
  return _assertObj(
    await request(`/api/v1/races/${Number(season)}/${Number(roundNumber)}/telemetry/compare?${q.toString()}`, { signal, fetcher }),
    'telemetry comparison',
  );
}

export async function fetchOvertakeAutopsy(overtakeId, { signal, fetcher } = {}) {
  if (!overtakeId) throw new ApiError('invalid', 'Missing overtake_id');
  return _assertObj(
    await request(`/api/v1/overtakes/${encodeURIComponent(overtakeId)}/autopsy`, { signal, fetcher }),
    'overtake autopsy',
  );
}
