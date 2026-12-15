/** Read-only API boundary. Never replaces a failed historical request with fixtures. */
export class ApiError extends Error {
  constructor(kind, message, status = null) { super(message); this.name = 'ApiError'; this.kind = kind; this.status = status; }
}
export const capabilities = Object.freeze({
  coverage: {version: 1, route: 'coverage'}, layout: {version: 1, route: 'layout'},
  events: {version: 1, route: 'events'}, replay: {version: 1, route: 'replay'},
  telemetry: {version: 1, route: 'telemetry'}, state: {version: 1, route: 'state'},
  timeline: {version: 1, route: 'timeline'},
  strategy: {version: 1, route: 'strategy'}, simulate:{version:1,route:'simulate'},quality:{version:1,route:'quality'},encounters:{version:1,route:'encounters'},pace:{version:1,route:'pace'},
  cornerAnalysis: {version: null, route: null, reason: 'Awaiting verified backend contract'}
});
export const numeric = value => value === null || value === undefined || value === '' || !Number.isFinite(Number(value)) ? null : Number(value);
export function raceRoute(season, round, capability, params = {}) {
  if (!Number.isInteger(Number(season)) || Number(season)<2022 || Number(season)>2100 || !Number.isInteger(Number(round)) || Number(round)<1) throw new ApiError('invalid','Invalid race identity');
  const entry = capabilities[capability];
  if (!entry?.route) throw new ApiError('unsupported',entry?.reason || 'Unsupported capability');
  const query = new URLSearchParams(Object.entries(params).filter(([,v])=>v!==null&&v!==undefined));
  return `/api/v1/races/${Number(season)}-${Number(round)}/${entry.route}${query.size?'?'+query:''}`;
}
export async function request(path, {signal, fetcher = globalThis.fetch} = {}) {
  if (!path.startsWith('/api/')) throw new ApiError('invalid','Only local API paths are supported');
  let response;
  try { response = await fetcher(path, {signal, headers: {Accept:'application/json'}}); }
  catch (error) { if (error.name==='AbortError') throw error; throw new ApiError('network','Research service could not be reached'); }
  if (!response.ok) throw new ApiError(response.status===404?'unavailable':response.status===400?'invalid':'service',response.status===404?'This artifact is unavailable in the connected archive':`Research service returned ${response.status}`,response.status);
  try { const body=await response.json(); if(body===null||typeof body!=='object') throw Error(); return body; }
  catch { throw new ApiError('schema','Research service returned an invalid JSON response'); }
}
export function createRaceRequest(season,round,capability,params,options={}) {
 const controller = new AbortController();
 return { cancel:()=>controller.abort(), promise:request(raceRoute(season,round,capability,params),{...options,signal:controller.signal}) };
}
