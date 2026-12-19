import React,{createContext,useContext,useEffect,useId,useRef,useState} from 'react';
import {ArrowRight,BookOpen,Search,X} from 'lucide-react';
import {GUIDE_VERSION,MODES,ROUTE_TOPICS,TOPICS,searchTopics} from './intelligenceGuideRegistry.js';
import './intelligence-guide.css';

const GuideContext = createContext({mode:'explorer',openGuide:null});

export function useIntelligence() {
  return useContext(GuideContext);
}

export function GuideButton({topic,children,compact=false}) {
  const {openGuide} = useIntelligence();
  const label = children || TOPICS[topic]?.title || 'Open Intelligence Guide';
  return <button type="button" className={compact?'guide-trigger guide-trigger--quiet':'guide-trigger'}
    onClick={event=>openGuide?.(topic,event.currentTarget)}>
    <BookOpen aria-hidden="true" size={15}/><span>{label}</span>
  </button>;
}

export function WorkspaceGuide({domain,section}) {
  const {mode,openGuide} = useIntelligence();
  const [topic] = ROUTE_TOPICS[`${domain}/${section}`] ?? ['coverage'];
  const content = TOPICS[topic];
  return <aside className="guide-context" aria-label="How to read this workspace">
    <BookOpen size={18} aria-hidden="true"/>
    <p><strong>{content.title}</strong> <span>{
      mode==='researcher' ? content.source : mode==='analyst' ? content.read : content.summary
    }</span></p>
    <button type="button" onClick={event=>openGuide(topic,event.currentTarget)}>Explain <ArrowRight size={14} aria-hidden="true"/></button>
  </aside>;
}

const investigations = {
  'command/briefing':[['racecraft','overtakes','Inspect archived passes'],['track','replay','Follow the race clock'],['tyres','stints','Explore tyre changes']],
  'track/racing-line':[['field','drivers','Compare matched race laps'],['track','circuit','Open the selected corner']],
  'field/drivers':[['track','racing-line','Inspect distance and braking'],['research','attribution','Read the driver–car study']],
  'racecraft/overtakes':[['racecraft','encounters','Explore recorded battles in this race'],['track','replay','Open the historical replay'],['tyres','encounters','Compare tyre cohorts']],
  'racecraft/encounters':[['tyres','encounters','Inspect tyre context'],['predictive','horizons','Check the forecast horizons']],
  'tyres/degradation':[['tyres','compounds','Compare observed compound pace'],['strategy','comparison','Explore a simulated decision'],['predictive','tyre-cliff','Review the tyre forecast benchmark']],
  'predictive/validation':[['predictive','overview','Check operational readiness'],['predictive','horizons','Compare forecast questions']],
  'track/circuit':[['track','racing-line','Inspect the selected corner in telemetry'],['racecraft','overtakes','Inspect the race’s archived passes']],
};

export function IntelligenceGuide({domain,section,mode,onNavigate,children}) {
  const dialog = useRef(null);
  const trigger = useRef(null);
  const heading = useId();
  const contextKey = `${domain}/${section}`;
  const routeTopics = ROUTE_TOPICS[contextKey] ?? ['coverage'];
  const [view,setView] = useState(null);
  const [query,setQuery] = useState('');
  const [matches,setMatches] = useState(null);
  const topic = TOPICS[view] ?? TOPICS[routeTopics[0]];
  const links = investigations[contextKey] ?? [];
  function openGuide(id,from) {
    trigger.current=from ?? document.activeElement;
    setView(TOPICS[id] ? id : routeTopics[0]);
    setQuery('');
    setMatches(null);
    if (dialog.current && !dialog.current.open) dialog.current.showModal();
  }
  function selectTopic(id) {
    setView(id);
    setMatches(null);
  }
  function submit(event) {
    event.preventDefault();
    const found = searchTopics(query,routeTopics);
    setMatches(found);
    if (found.length) setView(found[0]);
  }
  useEffect(()=>{
    if (!dialog.current?.open) return;
    setView(routeTopics[0]);
    setMatches(null);
    setQuery('');
  },[contextKey]);
  return <GuideContext.Provider value={{mode,openGuide}}>
    {children}
    <dialog ref={dialog} className="guide-dialog" aria-labelledby={heading} onClose={()=>{
      if (trigger.current?.isConnected) trigger.current.focus({preventScroll:true});
    }} onClick={event=>{if (event.target===dialog.current) dialog.current.close();}}>
      <div className="guide-sheet">
        <header className="guide-header">
          <div><BookOpen size={19} aria-hidden="true"/><h2 id={heading}>APEX Intelligence Guide</h2></div>
          <button type="button" aria-label="Close Intelligence Guide" onClick={()=>dialog.current.close()}><X size={21}/></button>
        </header>
        <form className="guide-search" onSubmit={submit}>
          <label htmlFor={`${heading}-search`}>Find a metric or ask what it means</label>
          <div><Search size={17} aria-hidden="true"/><input id={`${heading}-search`} value={query} maxLength={160}
            placeholder="Try Brier score or tyre age" onChange={event=>setQuery(event.target.value)}/>
          <button type="submit">Search</button></div>
        </form>
        <div className="guide-sheet-content">
          {matches!==null && matches.length!==1 && <div className="guide-answer" role="status">{matches.length
            ? <><strong>Related evidence in the Guide</strong><div className="guide-topics">
              {matches.map(id=><button type="button" key={id} onClick={()=>selectTopic(id)}>{TOPICS[id].title}</button>)}</div></>
            : <p>The available evidence cannot answer that question. Search for a measurement, such as lap time, Brier score or tyre age.</p>}</div>}
          {matches?.length!==0 && <article className="guide-article" aria-label="Metric explanation" aria-live="polite">
            <h3>{topic.title}</h3><p className="guide-lede">{topic.summary}</p>
            <h4>How to read it</h4><p>{topic.read}</p>
            {mode==='explorer' ? <details><summary>Calculation and source</summary><p>{topic.method}</p><small>{topic.source}</small></details>
              : <><h4>Calculation</h4><p>{topic.method}</p></>}
            <h4>What the evidence can support</h4><p>{topic.limit}</p>
            {mode!=='explorer' && <footer>{topic.source}{mode==='researcher' && <> · Guide v{GUIDE_VERSION}</>}</footer>}
          </article>}
          <h3 className="guide-subhead">For this workspace</h3>
          <div className="guide-topics">{routeTopics.map(id=>
            <button type="button" key={id} aria-pressed={TOPICS[id]===topic} onClick={()=>selectTopic(id)}>{TOPICS[id].title}</button>)}</div>
          {links.length>0 && <section className="guide-journey">
            <h3 className="guide-subhead">Continue investigating</h3>
            {links.map(([next,target,label])=><button type="button" key={`${next}/${target}`} onClick={()=>{
              dialog.current.close(); onNavigate(next,target);
            }}>{label}<ArrowRight size={16} aria-hidden="true"/></button>)}
          </section>}
        </div>
      </div>
    </dialog>
  </GuideContext.Provider>;
}
