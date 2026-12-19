import {MODES} from './intelligenceGuideRegistry.js';

export const domains = [
  {id:'command', label:'Command centre', sections:[
    {id:'briefing', label:'Race briefing', view:'briefing'},
    {id:'atlas', label:'Historical atlas', view:'atlas'},
    {id:'points', label:'Championship record', view:'season-points'},
    {id:'conditions', label:'Race conditions', view:'conditions'},
  ]},
  {id:'track', label:'Track & telemetry', sections:[
    {id:'circuit', label:'Circuit atlas', view:'circuit'},
    {id:'replay', label:'Race replay', view:'replay'},
    {id:'racing-line', label:'Racing line', view:'performance'},
  ]},
  {id:'field', label:'Driver & constructor', sections:[
    {id:'drivers',label:'Driver comparison',view:'field'},
    {id:'constructors',label:'Constructor pace',view:'field'},
    {id:'race-status',label:'Reliability record',view:'field'},
    {id:'qualifying',label:'Qualifying',view:'qualifying'},
  ]},
  {id:'racecraft', label:'Racecraft', sections:[
    {id:'overview',label:'Race control',view:'racecraft',kind:'control'},
    {id:'overtakes',label:'Overtake autopsy',view:'racecraft',kind:'passes'},
    {id:'encounters',label:'Competitive encounters',view:'racecraft',kind:'encounters'},
    {id:'incidents',label:'Incident archive',view:'racecraft',kind:'incidents'},
  ]},
  {id:'tyres', label:'Tyre intelligence', sections:[
    {id:'stints',label:'Stint explorer',view:'tyres'},
    {id:'compounds',label:'Compound comparison',view:'tyres'},
    {id:'degradation',label:'Degradation',view:'tyres'},
    {id:'encounters',label:'Tyres & racecraft',view:'tyre-encounters'},
  ]},
  {id:'strategy', label:'Strategy', sections:[
    {id:'scenarios',label:'Decision lab',view:'strategy'},
    {id:'observed',label:'Recorded strategy',view:'strategy'},
    {id:'comparison',label:'Strategy comparison',view:'strategy-comparison'},
  ]},
  {id:'predictive', label:'Predictive intelligence', sections:[
    {id:'overview',label:'Overview',view:'predictive'},
    {id:'horizons',label:'Overtaking horizons',view:'predictive'},
    {id:'validation',label:'Validation archive',view:'predictive'},
    {id:'tyre-cliff',label:'Tyre forecast study',view:'tyre-study'},
    {id:'prospective',label:'Prospective readiness',view:'prospective-readiness'},
  ]},
  {id:'research', label:'Scientific research', sections:[
    {id:'encounters',label:'Encounter study',view:'research'},
    {id:'origins',label:'Origin coverage',view:'origin-coverage'},
    {id:'physics',label:'Vehicle physics',view:'physics-study'},
    {id:'attribution',label:'Driver–car separation',view:'attribution-study'},
    {id:'coverage',label:'Data coverage',view:'coverage'},
  ]},
];

const sections = domains.flatMap(domain => domain.sections.map(section => ({...section,domain:domain.id})));
const legacyNames = new Set(sections.map(section=>section.view));
const home = sections.find(section=>section.view==='briefing');
const sessions = new Set(['R','Q','S','SQ','FP1','FP2','FP3']);
const lapId = /^[A-Z0-9]{2,5}-[1-9][0-9]{0,2}$/;
const stringFields = {driver:/^[A-Z0-9]{2,5}$/, lap:lapId, lapB:lapId, lapC:lapId,
  corner:/^[1-9][0-9]?[A-Za-z]?$/, event:/^[A-Za-z0-9_.:-]{1,200}$/, model:/^[a-z0-9_]{1,80}$/};

export function findRoute(domain, section) {
  return sections.find(item=>item.domain===domain&&item.id===section)
    ?? sections.find(item=>item.domain===domain) ?? home;
}
export function viewRoute(view) {
  return sections.find(item=>item.view===view) ?? home;
}

export function routeFromSearch(search) {
  const params = new URLSearchParams(search);
  const route = params.has('domain') ? findRoute(params.get('domain'),params.get('section'))
    : legacyNames.has(params.get('workspace')) ? viewRoute(params.get('workspace')) : home;
  const season = params.get('season');
  const round = params.get('round');
  const race = params.get('source') === 'extract' ? 'extract'
    : /^20\d{2}$/.test(season ?? '') && /^[1-9]\d?$/.test(round ?? '') ? `${season}-${round}` : null;
  const session = sessions.has(params.get('session')) ? params.get('session') : 'R';
  const context = {};
  for (const [key,pattern] of Object.entries(stringFields)) {
    const value = params.get(key);
    if (value && pattern.test(value)) context[key] = value;
  }
  const time = params.get('time');
  if (time !== null && /^\d+(\.\d+)?$/.test(time) && Number(time) <= 43200) context.time = Number(time);
  const eventPage = params.get('eventPage');
  if (eventPage !== null && /^\d{1,5}$/.test(eventPage) && Number(eventPage)<=10000) context.eventPage = Number(eventPage);
  const requestedMode = params.get('mode');
  return {...route,race,session,context,mode:Object.hasOwn(MODES,requestedMode) ? requestedMode : 'explorer'};
}

export function routeSearch(state) {
  const params = new URLSearchParams({domain:state.domain,section:state.id});
  if (state.race === 'extract') params.set('source','extract');
  else if (state.race) {
    const [season,round] = state.race.split('-');
    params.set('season',season);
    params.set('round',round);
    params.set('session',state.session);
  }
  for (const [key,pattern] of Object.entries(stringFields)) {
    const value = state.context[key];
    if (value && pattern.test(value)) params.set(key,value);
  }
  const time = state.context.time;
  if (Number.isFinite(time) && time >= 0 && time <= 43200) params.set('time',String(time));
  if (Number.isInteger(state.context.eventPage) && state.context.eventPage>=0 && state.context.eventPage<=10000) params.set('eventPage',String(state.context.eventPage));
  if (Object.hasOwn(MODES,state.mode)) params.set('mode',state.mode);
  return `?${params}`;
}
