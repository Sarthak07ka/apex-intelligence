import React,{Suspense,lazy,useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {Activity,ArrowUpRight,CircleGauge,FlaskConical,Flag,Layers3,Menu,Timer,UsersRound,Workflow,X} from 'lucide-react';
import WorkspaceCommand from './WorkspaceCommand.jsx';
import {GuideButton,IntelligenceGuide,WorkspaceGuide} from './IntelligenceGuide.jsx';
import {MODES} from './intelligenceGuideRegistry.js';
import {Circuit,Coverage,Empty,HistoricalAtlas,Overview,Racecraft,Replay,Research,Strategy} from './WorkstationViews.jsx';
import {racePath,useWorkstation} from './WorkstationData.js';
import {domains,findRoute,routeFromSearch,routeSearch,viewRoute} from './workspaceRoutes.js';
import './workstation.css';
import './racing-line.css';
import './product-navigation.css';

const RacingLine = lazy(()=>import('./RacingLine.jsx'));
const TyreIntelligence = lazy(()=>import('./TyreIntelligence.jsx'));
const PredictiveEvidence = lazy(()=>import('./PredictiveEvidence.jsx'));
const FieldIntelligence = lazy(()=>import('./FieldIntelligence.jsx'));
const ScientificEvidence = lazy(()=>import('./ScientificEvidence.jsx'));
const HistoricalComparisons = lazy(()=>import('./HistoricalComparisons.jsx'));
const StrategyComparison = lazy(()=>import('./StrategyComparison.jsx'));
const SessionEvidence = lazy(()=>import('./SessionEvidence.jsx'));
const ProspectiveReadiness = lazy(()=>import('./ProspectiveReadiness.jsx'));
const OriginCoverage = lazy(()=>import('./OriginCoverage.jsx'));

const domainIcons = {command:Flag,track:Activity,field:UsersRound,racecraft:Layers3,tyres:Timer,strategy:Workflow,predictive:CircleGauge,research:FlaskConical};
const eventMatchesCollection = (event,kind) => Boolean(event && (
  event.startsWith(kind+':') ||
  (kind==='passes' && event.startsWith('OVT-')) ||
  (kind==='encounters' && event.startsWith('ENC-')) ||
  (kind==='incidents' && event.startsWith('INC-'))
));
const raceKey = race => `${race.season}-${race.round_number}`;
const EXTRACT = 'extract';
const sessionNames = {R:'Race',Q:'Qualifying',S:'Sprint',SQ:'Sprint qualifying',FP1:'Practice 1',FP2:'Practice 2',FP3:'Practice 3'};

function Workstation() {
  const [state,setState] = useState(() => {
    const initial = routeFromSearch(location.search);
    if (new URLSearchParams(location.search).has('mode')) return initial;
    try {
      const savedMode = localStorage.getItem('apex-workspace-mode');
      if (Object.hasOwn(MODES,savedMode)) initial.mode = savedMode;
    } catch {}
    return initial;
  });
  const [drawer,setDrawer] = useState(false);
  const menuToggle = useRef(null);
  const drawerClose = useRef(null);
  const sectionNav = useRef(null);
  const workbench = useRef(null);
  const [retry,setRetry] = useState(0);
  const {view,domain,id:section,race:choice,session,context,mode} = state;
  const catalogue = useWorkstation('/races',retry);
  const races = catalogue.data?.races ?? [];
  const defaultRace = races.find(race=>race.season===2025 && race.circuit_id==='bahrain' && race.has_geometry)
    ?? races.find(race=>race.has_geometry) ?? races[0];
  const unavailableChoice = Boolean(choice && choice!==EXTRACT && catalogue.data && !races.some(race=>raceKey(race)===choice));
  const race = choice===EXTRACT || unavailableChoice ? null : races.find(race=>raceKey(race)===choice) ?? defaultRace ?? null;
  const effectiveChoice = race ? raceKey(race) : unavailableChoice ? 'unavailable' : EXTRACT;
  const sessionChoices = race?.telemetry_sessions ?? ['R'];
  const effectiveSession = sessionChoices.includes(session) ? session : sessionChoices[0] ?? 'R';
  const overview = useWorkstation(['briefing','circuit','replay','field','tyres','strategy'].includes(view) ? racePath(race) : null,retry);
  const currentDomain = domains.find(item=>item.id===domain);

  useEffect(() => {
    const pop = () => {setState(routeFromSearch(location.search));setDrawer(false);};
    window.addEventListener('popstate',pop);
    return () => window.removeEventListener('popstate',pop);
  },[]);

  useEffect(() => {
    const canonical = routeSearch({...state,race:race ? raceKey(race) : choice,session:effectiveSession});
    if (location.search !== canonical) history.replaceState(null,'',canonical);
    document.title = `${state.label} · APEX Intelligence`;
  },[state,race,choice,effectiveSession]);

  useEffect(() => {
    const nav = sectionNav.current;
    const active = nav?.querySelector('[aria-current="page"]');
    if (!active) return;
    function reveal() {
      const {left,right} = nav.getBoundingClientRect();
      const tab = active.getBoundingClientRect();
      if (tab.left < left || tab.right > right) nav.scrollLeft += tab.left + tab.width/2 - (left+right)/2;
    }
    reveal();
    const size = new ResizeObserver(reveal);
    size.observe(nav);
    return ()=>size.disconnect();
  },[domain,section]);

  function closeDrawer(restoreFocus = true) {
    setDrawer(false);
    if (restoreFocus) requestAnimationFrame(()=>menuToggle.current?.focus());
  }
  useEffect(() => {
    if (!drawer) return;
    drawerClose.current?.focus();
    const desktop = matchMedia('(min-width:851px)');
    const handleResize = () => {if (desktop.matches) setDrawer(false);};
    desktop.addEventListener('change',handleResize);
    return ()=>desktop.removeEventListener('change',handleResize);
  },[drawer]);

  function change(next,{replace=false,scroll=true}={}) {
    const search = routeSearch(next);
    if (search !== location.search) history[replace?'replaceState':'pushState'](null,'',search);
    setState(next);
    if (drawer) closeDrawer(false);
    if (scroll) window.scrollTo({top:0,behavior:'instant'});
  }
  function updateContext(values) {
    change({...state,race:race ? raceKey(race) : choice,session:effectiveSession,
      context:{...context,...values}},{replace:true,scroll:false});
  }
  function navigate(nextDomain,nextSection,options={}) {
    const destination = findRoute(nextDomain,nextSection);
    const {session:nextSession,...selection} = options;
    const nextContext = {...context,...selection};
    if (destination.domain === 'racecraft' && !Object.hasOwn(selection,'event')
      && !eventMatchesCollection(nextContext.event,destination.kind)) {
      delete nextContext.event; delete nextContext.eventPage;
    }
    change({...state,...destination,race:race ? raceKey(race) : choice,
      session:nextSession || effectiveSession,context:nextContext});
  }
  function openView(next,options={}) {
    const destination = viewRoute(next);
    navigate(destination.domain,destination.id,options);
  }
  function chooseRace(next) {
    change({...state,...(next===EXTRACT ? viewRoute('performance') : {}),race:next,session:'R',context:{}});
  }
  function chooseMode(mode) {
    try { localStorage.setItem('apex-workspace-mode',mode); } catch {}
    change({...state,mode,race:race ? raceKey(race) : choice,session:effectiveSession},{replace:true,scroll:false});
  }
  const analysis = options => openView('performance',{lap:'',lapB:'',lapC:'',driver:'',corner:'',...options,session:options.session || 'R'});
  const replay = options => openView('replay',{...options,session:'R'});
  const key = `${effectiveChoice}:${effectiveSession}`;

  let page;
  if (view==='atlas') page = <HistoricalAtlas catalogue={catalogue.data} error={catalogue.error}
    onRace={row=>change({...state,...viewRoute('briefing'),race:raceKey(row),session:'R',context:{}})}/>;
  else if (view==='season-points') page = <HistoricalComparisons key={race?.season ?? 'archive'} kind="points" race={race}/>;
  else if (view==='tyre-encounters') page = <HistoricalComparisons key={key} kind="encounters" race={race}
    onEvent={row=>navigate('racecraft','encounters',{event:row.encounter_id,eventPage:row.event_page})}/>;
  else if (view==='coverage') page = <Coverage catalogue={catalogue.data}/>;
  else if (view==='strategy-comparison') page = <StrategyComparison race={race} mode={mode}/>;
  else if (view==='qualifying' || view==='conditions') page = <SessionEvidence key={`${key}:${view}`} race={race} kind={view} onReplay={replay}/>;
  else if (view==='predictive') page = <PredictiveEvidence race={race} section={section}
    target={context.model} onTarget={model=>updateContext({model})}
    onNavigate={(next,model)=>navigate('predictive',next,model ? {model} : {})} onReplay={replay} onAnalysis={analysis}/>;
  else if (view==='prospective-readiness') page = <ProspectiveReadiness/>;
  else if (view.endsWith('-study')) page = <ScientificEvidence key={view} study={view} onNavigate={navigate}
    onExample={(season,round,lap)=>change({...state,...viewRoute('performance'),race:`${season}-${round}`,session:'R',context:{lap}})}/>;
  else if (view==='research') page = <Research onView={openView}
    onRace={row=>change({...state,...findRoute('racecraft','encounters'),race:raceKey(row),session:'R',context:{}})}/>;
  else if (view==='origin-coverage') page = <OriginCoverage race={race}
    onRace={(season,round)=>change({...state,...findRoute('track','circuit'),race:`${season}-${round}`,session:'R',context:{}})}/>;
  else if (unavailableChoice) page = <Empty>This race is unavailable in the development archive. Choose an available Grand Prix.</Empty>;
  else if (view==='performance') {
    page = catalogue.loading && choice!==EXTRACT ? <Empty>Connecting to the development archive…</Empty>
      : <RacingLine key={key} race={race} session={effectiveSession} initialDriver={context.driver}
        initialLap={context.lap} initialLapB={context.lapB} initialLapC={context.lapC}
        initialCorner={context.corner} onContext={updateContext}/>;
  } else if (!race) page = <Empty error={catalogue.error} retry={()=>setRetry(value=>value+1)}>
    Select a race from the development archive to open this workspace.
  </Empty>;
  else if (view==='racecraft') page = <Racecraft key={`${key}:${section}`} race={race} kind={state.kind}
    eventId={context.event} eventPage={context.eventPage} onEvent={(event,eventPage)=>updateContext({event,eventPage})}
    onReplay={replay} onAnalysis={analysis}/>;
  else if (!overview.data) page = <Empty error={overview.error}>Loading race evidence…</Empty>;
  else if (view==='briefing') page = <Overview key={key} race={race} data={overview.data} onView={openView}
    onDriver={driver=>analysis({driver})}
    onPass={row=>navigate('racecraft','overtakes',{event:row.overtake_id,eventPage:0,driver:row.attacker})}/>;
  else if (view==='circuit') page = <Circuit key={key} race={race} data={overview.data} session={effectiveSession}
    initialCorner={context.corner} onCorner={corner=>updateContext({corner})} onAnalysis={analysis}/>;
  else if (view==='replay') page = <Replay key={key} race={race} data={overview.data}
    session={effectiveSession} initialTime={context.time} initialDriver={context.driver} onContext={updateContext} onAnalysis={analysis}
    onTyres={driver=>navigate('tyres','stints',{driver,session:'R'})}/>;
  else if (view==='tyres') page = <TyreIntelligence key={`${key}:${section}`} race={race} data={overview.data}
    section={section} driver={context.driver} onAnalysis={analysis}/>;
  else if (view==='field') page = <FieldIntelligence key={`${key}:${section}`} race={race} data={overview.data}
    section={section} driver={context.driver} onDriver={driver=>updateContext({driver})}
    onComparison={driver=>navigate('field','drivers',{driver})} onAnalysis={analysis}/>;
  else if (view==='strategy') page = <Strategy key={`${key}:${section}`} race={race} data={overview.data}
    section={section} onObserved={()=>navigate('strategy','observed')} onAnalysis={analysis}/>;

  function pickWorkspace(domain,section) {
    navigate(domain,section);
    requestAnimationFrame(()=>workbench.current?.focus({preventScroll:true}));
  }
  return <IntelligenceGuide {...{domain,section,mode}} onNavigate={navigate}><div className="desk-app" data-mode={mode} onKeyDown={event=>{
    if (drawer && event.key==='Escape' && !event.target.closest('dialog')) closeDrawer();
  }}>
    <a className="desk-skip" href="#workbench">Skip to workspace</a>
    {drawer && <button type="button" className="desk-drawer-backdrop" aria-label="Close navigation" onClick={()=>closeDrawer()}/>}
    <aside className={drawer?'desk-sidebar is-open':'desk-sidebar'} id="desk-navigation">
      <div className="desk-brand-row">
        <a className="desk-logo" href={routeSearch({...state,...viewRoute('briefing')})}
          onClick={event=>{event.preventDefault();openView('briefing');}} aria-label="APEX Intelligence home">
          <span className="desk-logo-mark" aria-hidden="true"><i/><i/><i/></span>
          <span>APEX<span className="desk-logo-subtitle">Intelligence</span></span>
        </a>
        <button ref={drawerClose} className="desk-drawer-close desk-icon" aria-label="Close navigation" onClick={()=>closeDrawer()}><X size={18}/></button>
      </div>
      <div className="desk-command-shell"><WorkspaceCommand onPick={pickWorkspace}/></div>
      <nav className="desk-domains" aria-label="Intelligence domains">
        {domains.map(item=>{
          const Icon = domainIcons[item.id];
          return <div className="desk-nav-group" key={item.id}><button aria-current={domain===item.id?'true':undefined}
            onClick={()=>navigate(item.id,item.id==='track'?'racing-line':undefined)}>
            <Icon size={17} strokeWidth={1.7} aria-hidden="true"/><span>{item.label}</span>
            {domain===item.id && <ArrowUpRight className="desk-nav-arrow" size={13} aria-hidden="true"/>}
          </button></div>;
        })}
      </nav>
      <div className="desk-sidebar-bottom"><span className={races.length?'desk-connected':''}/>
        <div><strong>{races.length?'Development archive':'Local evidence mode'}</strong>
          <small>{races.length?`${races.length} connected races`:'Historical extract available'}</small></div>
      </div>
    </aside>
    <main className="desk-main" inert={drawer}>
      <div className="desk-top">
        <header className="desk-topbar">
          <div className="desk-breadcrumb">
            <button ref={menuToggle} className="desk-menu-toggle desk-icon" type="button" aria-label="Toggle navigation"
              aria-controls="desk-navigation" aria-expanded={drawer} onClick={()=>setDrawer(value=>!value)}><Menu size={18}/></button>
            <span className="desk-mobile-brand">APEX</span><span className="desk-context-mark" aria-hidden="true"/>
            <span>{currentDomain.label}</span>
          </div>
          <div className="desk-context">
            <label><span>Grand Prix</span><select aria-label="Grand Prix" value={effectiveChoice} onChange={event=>chooseRace(event.target.value)}>
              <option value={EXTRACT}>Bahrain 2024 · bundled extract</option>
              {unavailableChoice && <option value="unavailable" disabled>Requested race unavailable</option>}
              {[...new Set(races.map(race=>race.season))].map(season=><optgroup key={season} label={season}>
                {races.filter(race=>race.season===season).map(race=><option key={raceKey(race)} value={raceKey(race)}>
                  {race.season} · {race.name}
                </option>)}
              </optgroup>)}
            </select></label>
            <label><span>Session</span><select aria-label="Session" value={effectiveSession}
              disabled={sessionChoices.length<2 || !['performance','replay'].includes(view)}
              onChange={event=>change({...state,race:raceKey(race),session:event.target.value,context:{}})}>
              {(sessionChoices.length?sessionChoices:['R']).map(code=><option key={code} value={code}>{sessionNames[code] || code}</option>)}
            </select></label>
            {catalogue.error && <button className="desk-link" type="button" onClick={()=>setRetry(value=>value+1)}>Reconnect archive</button>}
          </div>
        </header>
        <div className="desk-workspace-bar">
          {currentDomain.sections.length>1 && <nav ref={sectionNav} className="desk-section-nav" aria-label={`${currentDomain.label} sections`}>
            {currentDomain.sections.map(item=><button key={item.id} aria-current={section===item.id?'page':undefined}
              onClick={()=>navigate(domain,item.id)}>{item.label}</button>)}
          </nav>}
          <div className="desk-mode-tools">
            <label className="desk-mode-select"><span>Mode</span><select aria-label="Presentation mode" value={mode}
              title={MODES[mode].description} onChange={event=>chooseMode(event.target.value)}>
              {Object.entries(MODES).map(([id,item])=><option key={id} value={id}>{item.label}</option>)}
            </select></label>
            <GuideButton compact>Intelligence Guide</GuideButton>
          </div>
        </div>
      </div>
      <section ref={workbench} className="desk-content" id="workbench" tabIndex={-1}>
        <WorkspaceGuide {...{domain,section}}/>
        <Suspense fallback={<Empty>Opening workspace…</Empty>}>
          <div key={`${domain}/${section}`} className="desk-page">{page}</div>
        </Suspense>
      </section>
    </main>
  </div></IntelligenceGuide>;
}

createRoot(document.getElementById('root')).render(<Workstation/>);
