import React,{useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {
  Activity, ArrowUpRight, CircleGauge, Database, Flag, FlaskConical, Globe2, Layers3, Menu, Timer, Workflow, X,
} from 'lucide-react';
import RacingLine from './RacingLine.jsx';
import {
  Circuit, Coverage, Empty, Overview, Racecraft, Readiness, Replay, Research, Strategy,
} from './WorkstationViews.jsx';
import {racePath,useWorkstation} from './WorkstationData.js';
import './workstation.css';

const navigation = [
  {label:'Analyse', items:[
    ['performance','Performance Laboratory','Racing line',Activity],
    ['circuit','Circuit Intelligence','Circuit atlas',Globe2],
    ['replay','Race Replay','Race replay',Timer],
    ['racecraft','Racecraft Intelligence','Racecraft',Layers3],
    ['strategy','Strategy Laboratory','Tyre strategy',Workflow],
  ]},
  {label:'Evidence', items:[
    ['briefing','Race Briefing','Race briefing',Flag],
    ['research','Research Intelligence','Research',FlaskConical],
    ['predictive','Predictive Intelligence','Model readiness',CircleGauge],
    ['coverage','Data & methodology','Data coverage',Database],
  ]},
];
const workspaces = navigation.flatMap(group => group.items);
const raceKey = race => `${race.season}-${race.round_number}`;
const EXTRACT = 'extract';
const sessionNames = {R:'Race',Q:'Qualifying',S:'Sprint',SQ:'Sprint qualifying',FP1:'Practice 1',FP2:'Practice 2',FP3:'Practice 3'};

function initialChoice() {
  const params = new URLSearchParams(location.search);
  const view = params.get('workspace');
  return {
    view:workspaces.some(([key])=>key===view) ? view : 'performance',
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
  const menuToggle = useRef(null);
  const drawerClose = useRef(null);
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


  function closeDrawer() {
    setDrawer(false);
    requestAnimationFrame(() => menuToggle.current?.focus());
  }

  useEffect(() => {
    if (!drawer) return;
    drawerClose.current?.focus();
    const desktop = matchMedia('(min-width:851px)');
    const handleResize = () => {if (desktop.matches) setDrawer(false);};
    desktop.addEventListener('change',handleResize);
    return () => desktop.removeEventListener('change',handleResize);
  },[drawer]);

  function navigate(next, options = {}) {
    if (options.session) setSession(options.session);
    if (Object.keys(options).length) setContext(current => ({...current,...options}));
    if (drawer) closeDrawer();
    setView(next);
    if (next !== view) window.scrollTo({top:0,behavior:'instant'});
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

  return <div className="desk-app" onKeyDown={event => {if (drawer && event.key === 'Escape') closeDrawer();}}>
    <a className="desk-skip" href="#workbench">Skip to workspace</a>
    {drawer && <button type="button" className="desk-drawer-backdrop" aria-label="Close navigation" onClick={closeDrawer}/>}
    <aside className={drawer ? 'desk-sidebar is-open' : 'desk-sidebar'} id="desk-navigation">
      <div className="desk-brand-row">
        <a className="desk-logo" href="?workspace=performance" onClick={event => {event.preventDefault();navigate('performance');}}
          aria-label="APEX Intelligence home">
          <span className="desk-logo-mark" aria-hidden="true"><i/><i/><i/></span>
          <span>APEX<span className="desk-logo-subtitle">Intelligence</span></span>
        </a>
        <button ref={drawerClose} className="desk-drawer-close desk-icon" aria-label="Close navigation" onClick={closeDrawer}><X size={18}/></button>
      </div>
      <nav aria-label="Workspaces">{navigation.map(group => <div className="desk-nav-group" key={group.label}>
        <p>{group.label}</p>
        {group.items.map(([key,name,label,Icon]) => <button key={key} aria-label={name}
          aria-current={view===key ? 'page' : undefined} onClick={() => navigate(key)}>
          <Icon size={17} strokeWidth={1.7} aria-hidden="true"/><span>{label}</span>
          {view===key && <ArrowUpRight className="desk-nav-arrow" size={13} aria-hidden="true"/>}
        </button>)}
      </div>)}</nav>
      <div className="desk-sidebar-bottom">
        <span className={races.length ? 'desk-connected' : ''}/>
        <div><strong>{races.length ? 'Development archive' : 'Local evidence mode'}</strong>
          <small>{races.length ? `${races.length} connected races` : 'Historical extract available'}</small></div>
      </div>
    </aside>
    <main className="desk-main" inert={drawer}>
      <header className="desk-topbar">
        <div className="desk-breadcrumb">
          <button ref={menuToggle} className="desk-menu-toggle desk-icon" type="button" aria-label="Toggle navigation" aria-controls="desk-navigation"
            aria-expanded={drawer} onClick={()=>setDrawer(value=>!value)}><Menu size={18}/></button>
          <span className="desk-mobile-brand">APEX</span>
          <span className="desk-context-mark" aria-hidden="true"/>
          <span>Historical workstation</span>
        </div>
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
      <section className="desk-content" id="workbench" tabIndex={-1}>
        {page}

      </section>
    </main>
  </div>;
}

createRoot(document.getElementById('root')).render(<Workstation/>);
