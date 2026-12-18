import React,{useEffect,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {
  Activity, BookOpen, CircleGauge, Database, Flag, FlaskConical, Globe2, Layers3, Menu, Timer, Workflow,
} from 'lucide-react';
import RacingLine from './RacingLine.jsx';
import {
  Circuit, Coverage, Empty, Overview, Racecraft, Readiness, Replay, Research, Strategy,
} from './WorkstationViews.jsx';
import {racePath,useWorkstation} from './WorkstationData.js';
import './style.css';
import './premium.css';
import './workstation.css';

const navigation = [
  ['briefing','Race Briefing',Flag],
  ['circuit','Circuit Intelligence',Globe2],
  ['replay','Race Replay',Timer],
  ['performance','Performance Laboratory',Activity],
  ['racecraft','Racecraft Intelligence',Layers3],
  ['strategy','Strategy Laboratory',Workflow],
  ['predictive','Predictive Intelligence',CircleGauge],
  ['research','Research Intelligence',FlaskConical],
  ['coverage','Data & methodology',Database],
];
const raceKey = race => `${race.season}-${race.round_number}`;
const EXTRACT = 'extract';
const sessionNames = {R:'Race',Q:'Qualifying',S:'Sprint',SQ:'Sprint qualifying',FP1:'Practice 1',FP2:'Practice 2',FP3:'Practice 3'};

function initialChoice() {
  const params = new URLSearchParams(location.search);
  const view = params.get('workspace');
  return {
    view:navigation.some(([key])=>key===view) ? view : 'performance',
    race:params.get('source') === EXTRACT ? EXTRACT : Number(params.get('season')) && Number(params.get('round'))
      ? `${params.get('season')}-${params.get('round')}` : null,
    session:params.get('session') || 'R',
  };
}

function Workstation() {
  const [starting] = useState(initialChoice);
  const [view,setView] = useState(starting.view);
  const [choice,setChoice] = useState(starting.race);
  const [session,setSession] = useState(starting.session);
  const [drawer,setDrawer] = useState(false);
  const [retry,setRetry] = useState(0);
  const [context,setContext] = useState({});
  const catalogue = useWorkstation('/races',retry);
  const races = catalogue.data?.races ?? [];
  const defaultRace = races.find(race => race.season === 2025 && race.circuit_id === 'bahrain' && race.has_geometry) ?? races.find(race => race.has_geometry) ?? races[0];
  const unavailableChoice = Boolean(choice && choice !== EXTRACT && catalogue.data && !races.some(race=>raceKey(race)===choice));
  const race = choice === EXTRACT || unavailableChoice ? null : races.find(race=>raceKey(race)===choice) ?? defaultRace ?? null;
  const effectiveChoice = race ? raceKey(race) : unavailableChoice ? 'unavailable' : EXTRACT;
  const sessionChoices = race?.telemetry_sessions ?? ['R'];
  const effectiveSession = sessionChoices.includes(session) ? session : sessionChoices[0] ?? 'R';
  const overview = useWorkstation(racePath(race),retry);

  useEffect(() => {
    const url = new URL(location.href);
    url.searchParams.set('workspace',view);
    if (race) {
      url.searchParams.set('season',race.season);
      url.searchParams.set('round',race.round_number);
      url.searchParams.set('session',effectiveSession);
      url.searchParams.delete('source');
    } else if (choice === EXTRACT) {
      url.searchParams.set('source',EXTRACT);
      for (const param of ['season','round','session']) url.searchParams.delete(param);
    }
    history.replaceState(null,'',url);
  },[view,race,effectiveSession,choice]);

  const title = navigation.find(([key])=>key===view)[1];

  function navigate(next, options = {}) {
    if (options.session) setSession(options.session);
    if (Object.keys(options).length) setContext(current => ({...current,...options}));
    setDrawer(false);
    setView(next);
  }
  function chooseRace(next) {
    setChoice(next);setSession('R');setContext({});
    if (next === EXTRACT) navigate('performance');
  }
  const analysis = options => navigate('performance',{lap:'',corner:'',...options,session:options.session || 'R'});
  const replay = options => navigate('replay',{...options,session:'R'});
  const key = `${effectiveChoice}:${effectiveSession}`;

  let page;
  if (unavailableChoice && !['predictive','research','coverage'].includes(view)) {
    page = <Empty>This race is unavailable in the development archive. Choose an available Grand Prix.</Empty>;
  } else if (view === 'performance') {
    page = catalogue.loading && choice !== EXTRACT ? <Empty>Connecting to the development archive…</Empty>
      : <RacingLine key={`${key}:${context.lap ?? ''}:${context.corner ?? ''}`} race={race} session={effectiveSession}
        initialLap={context.lap} initialCorner={context.corner}/>;
  } else if (view === 'predictive') page = <Readiness/>;
  else if (view === 'research') page = <Research onView={navigate} onRace={row => {chooseRace(raceKey(row));navigate('racecraft');}}/>;
  else if (view === 'coverage') page = <Coverage catalogue={catalogue.data}/>;
  else if (!race) page = <Empty error={catalogue.error} retry={() => setRetry(value => value+1)}>
    Select a race from the development archive to open this workspace.
  </Empty>;
  else if (!overview.data) page = <Empty error={overview.error}>Loading race evidence…</Empty>;
  else if (view === 'briefing') page = <Overview key={key} race={race} data={overview.data} onView={navigate}
    onDriver={driver => analysis({lap:`${driver}-10`})}/>;
  else if (view === 'circuit') page = <Circuit key={key} race={race} data={overview.data} session={effectiveSession}
    initialCorner={context.corner} onAnalysis={analysis}/>;
  else if (view === 'replay') page = <Replay key={`${key}:${context.time ?? ''}:${context.driver ?? ''}`} race={race} data={overview.data}
    session={effectiveSession} initialTime={context.time} initialDriver={context.driver} onAnalysis={analysis}/>;
  else if (view === 'racecraft') page = <Racecraft key={key} race={race} onReplay={replay} onAnalysis={analysis}/>;
  else if (view === 'strategy') page = <Strategy key={key} race={race} data={overview.data} onAnalysis={analysis}/>;

  return <div className="app desk-app">
    <aside className={drawer ? 'drawer-open' : ''}>
      <a className="brand" href="?workspace=briefing" onClick={event => {event.preventDefault();navigate('briefing');}}>
        <span className="brandmark">A</span><span>APEX<small>INTELLIGENCE</small></span>
      </a>
      <div className="workspace">Workspaces</div>
      <nav aria-label="Workspaces">{navigation.map(([key,label,Icon]) => <button key={key} className={view===key ? 'active' : ''}
        aria-current={view===key ? 'page' : undefined} onClick={() => navigate(key)}>
        <Icon size={16} aria-hidden="true"/>{label}{view===key && <i/>}
      </button>)}</nav>
      <div className="desk-sidebar-bottom"><span className={races.length ? 'desk-connected' : ''}/>
        {races.length ? 'Development archive connected' : 'Local evidence mode'}</div>
    </aside>
    <main>
      <header className="desk-topbar"><div className="desk-breadcrumb"><button className="mobile-menu outline" aria-label="Toggle navigation" aria-expanded={drawer}
        onClick={()=>setDrawer(value=>!value)}><Menu size={18}/></button>
        <div>{title}</div></div>
        <div className="desk-context">
          <label><span>Grand Prix</span><select aria-label="Grand Prix" value={effectiveChoice} onChange={event=>chooseRace(event.target.value)}>
            <option value={EXTRACT}>Bahrain 2024 · bundled extract</option>
            {unavailableChoice && <option value="unavailable" disabled>Requested race unavailable</option>}
            {[...new Set(races.map(race=>race.season))].map(season => <optgroup key={season} label={season}>
              {races.filter(race=>race.season===season).map(race=> <option key={raceKey(race)} value={raceKey(race)}>
                {race.season} · {race.name}
              </option>)}
            </optgroup>)}
          </select></label>
          <label><span>Session</span><select aria-label="Session" value={effectiveSession}
            disabled={sessionChoices.length<2 || !['performance','replay'].includes(view)}
            onChange={event=>{setSession(event.target.value);setContext({});}}>
            {(sessionChoices.length ? sessionChoices : ['R']).map(code => <option key={code} value={code}>{sessionNames[code] || code}</option>)}
          </select></label>
          {catalogue.error && <button className="desk-link" type="button" onClick={() => setRetry(value=>value+1)}>Reconnect archive</button>}
        </div>
      </header>
      <section className="content content-performance desk-content">
        {page}
        <footer className="desk-footer"><BookOpen size={13}/> APEX Intelligence <span>Local development workspace</span></footer>
      </section>
    </main>
  </div>;
}

createRoot(document.getElementById('root')).render(<Workstation/>);
