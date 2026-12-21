import React,{useEffect,useId,useMemo,useRef,useState} from 'react';
import {ArrowUpRight, ChevronLeft, ChevronRight, Pause, Play, RotateCcw} from 'lucide-react';
import {racePath, tyreRuns, useWorkstation} from './WorkstationData.js';
import {simulateAssumptions} from './scenario.js';
import ArchiveEvidenceGraph from './ArchiveEvidenceGraph.jsx';
import {GuideButton,useIntelligence} from './IntelligenceGuide.jsx';
import {archiveTyreContext,eventLabel,raceNarrative} from './raceNarrative.js';

const scenarioFields = [
  ['laps_remaining','Remaining laps',15,1,'1'], ['old_age','Current tyre age',12,0,'1'],
  ['old_slope','Current degradation (s/lap)',0.08,0,'0.01'], ['new_slope','Replacement degradation (s/lap)',0.06,0,'0.01'],
  ['new_delta','Replacement base pace offset (s)',0,null,'0.01'], ['pit_cost','Pit time loss (s)',22,0,'0.1'],
];
const tyreColours = {SOFT:'#ee897d',MEDIUM:'#f0c571',HARD:'#d5dbe5',INTERMEDIATE:'#77d7a0',WET:'#78b8fc',UNKNOWN:'#586678'};
const number = (value, digits = 0) => Number.isFinite(value) ? value.toFixed(digits) : '—';
const clock = seconds => {
  if (!Number.isFinite(seconds)) return '—';
  const t = Math.max(0,Math.floor(seconds));
  return `${Math.floor(t/60)}:${String(t%60).padStart(2,'0')}`;
};

export function ViewTitle({title, children, tag}) {
  return <div className="rl-title desk-title"><div><h1>{title}</h1>{children && <p>{children}</p>}</div>
    {tag && <span className="rl-source"><i/>{tag}</span>}</div>;
}

export function Empty({children, error, retry}) {
  return <div className="desk-empty" role="status">{error || children}{retry && <button onClick={retry}>Retry</button>}</div>;
}

export function DriverTable({results = [], onDriver}) {
  return <div className="desk-table-scroll"><table className="desk-table">
    <thead><tr><th>Finish</th><th>Driver</th><th>Constructor</th><th>Grid</th><th>Laps</th><th>Status</th></tr></thead>
    <tbody>{results.map(result => <tr key={result.driver_code}><td>{result.position ?? '—'}</td>
      <td><button className="desk-link" onClick={() => onDriver(result.driver_code)}>
        <strong>{result.driver_code}</strong><span>{result.driver_name}</span><ArrowUpRight size={12}/>
      </button></td><td>{result.constructor_name ?? '—'}</td><td>{result.grid_position ?? '—'}</td>
      <td>{result.laps_completed ?? '—'}</td><td>{result.status || '—'}</td></tr>)}</tbody>
  </table></div>;
}

export function Overview({race,data,onDriver,onView,onPass}) {
  const {mode} = useIntelligence();
  const path = racePath(race);
  const event = useWorkstation(path+'/events/control');
  const passes = useWorkstation(path+'/events/passes');
  const highlights = raceNarrative(data.results,passes.data?.rows ?? []);
  const winner = data.results.find(row => row.position === 1);
  const finishers = data.results.filter(row => row.status === 'Finished' || /^\+\d+ laps?$/i.test(row.status || ''));
  return <>
    <ViewTitle title="Race briefing" tag="Final classification">{race.name} · {race.season} · Round {race.round_number}</ViewTitle>
    {winner && <section className="desk-race-feature" aria-label="Race result at a glance">
      <div className="desk-race-feature-copy">
        <p>Race winner</p><strong>{winner.driver_name || winner.driver_code}</strong>
        <span>{winner.constructor_name || 'Constructor unavailable'}</span>
        <dl>
          <div><dt>Winning time</dt><dd>{winner.time_text || '—'}</dd></div>
          <div><dt>Laps completed</dt><dd>{winner.laps_completed ?? '—'}</dd></div>
          <div><dt>Recorded finishers</dt><dd>{finishers.length} / {data.results.length}</dd></div>
        </dl>
        <div className="desk-feature-actions">
          <button className="desk-action" onClick={() => onDriver(winner.driver_code)}>Compare winner’s laps <ArrowUpRight size={15}/></button>
          <button className="desk-finish-link" onClick={() => onView('replay')}>Open replay <ArrowUpRight size={15}/></button>
        </div>
      </div>
      {data.registration && <div className="desk-race-feature-map">
        <Projection registration={{...data.registration,corners:[]}}/>
        <span>Registered route · {data.registration.layout}</span>
      </div>}
    </section>}
    <section className="desk-race-story" aria-labelledby="race-story-heading">
      <div><h2 id="race-story-heading">{mode==='explorer'?'What to explore':'Race evidence'}</h2>
        {mode==='researcher' && <p>Classification and the first event page in the permitted race archive.</p>}</div>
      {highlights.progress && <article>
        <small>From grid to finish</small><strong>{highlights.progress.name} · P{highlights.progress.start} → P{highlights.progress.finish}</strong>
        <p>{highlights.progress.gain} places gained in classification{mode==='researcher'? ` · ${highlights.classified} comparable drivers` : ''}.</p>
        <button className="desk-link" onClick={()=>onDriver(highlights.progress.driver)}>Inspect driver laps <ArrowUpRight size={14}/></button>
      </article>}
      {highlights.pass && <article>
        <small>Pass marked by the detector</small><strong>{highlights.pass.attacker} past {highlights.pass.defender}</strong>
        <p>Lap {highlights.pass.lap_number} · {clock(highlights.pass.event_time_s)} session time</p>
        <button className="desk-link" onClick={()=>onPass(highlights.pass)}>Inspect the pass evidence <ArrowUpRight size={14}/></button>
      </article>}
      {!highlights.progress && !highlights.pass && <Empty error={passes.error}>
        {passes.loading?'Loading race highlights…':'No comparable grid gain or detected on-track pass on this evidence page.'}
      </Empty>}
    </section>
    <div className="desk-overview">
      <section className="desk-panel"><div className="desk-panel-title"><h2>Classification</h2><span>Final result</span></div>
        {data.results.length ? <DriverTable results={data.results} onDriver={onDriver}/> : <Empty>Classification unavailable.</Empty>}
      </section>
      <section className="desk-panel"><div className="desk-panel-title"><h2>Race control</h2>
        <button className="desk-link" onClick={() => onView('racecraft')}>View archive <ArrowUpRight size={14}/></button></div>
        {event.data?.rows?.length ? <ul className="desk-timeline">{event.data.rows.slice(0,12).map((row,i) => <li key={i}>
          <time>{clock(row.event_time_s)}</time><div><strong>{row.flag || row.category || 'Message'}</strong>
            <p>{row.message || 'No message text'}</p></div></li>)}</ul>
          : <Empty error={event.error}>{event.loading ? 'Loading race control…' : 'No messages in the archive.'}</Empty>}
      </section>
    </div>
  </>;
}

function Projection({registration, bounds, points = [], selectedCorner = '', counts = null, onCorner, onDriver, focus = false}) {
  const grid = useId();
  const geometry = registration?.geometry ?? [];
  let xBounds, yBounds;
  if (geometry.length) {
    const x = geometry.map(point => point.x), y = geometry.map(point => point.y);
    xBounds = [Math.min(...x),Math.max(...x)]; yBounds = [Math.min(...y),Math.max(...y)];
  } else if (bounds && [bounds.x_min,bounds.x_max,bounds.y_min,bounds.y_max].every(Number.isFinite)) {
    xBounds = [bounds.x_min,bounds.x_max]; yBounds = [bounds.y_min,bounds.y_max];
  } else return <Empty>Circuit geometry and session position bounds are unavailable.</Empty>;
  const scale = Math.min(610 / Math.max(1,yBounds[1]-yBounds[0]),320 / Math.max(1,xBounds[1]-xBounds[0]));
  const xy = point => [
    360 + (point.y-(yBounds[0]+yBounds[1])/2)*scale,
    195 + (point.x-(xBounds[0]+xBounds[1])/2)*scale,
  ];
  const selected = focus && registration?.corners.find(corner=>`${corner.number}${corner.letter || ''}`===selectedCorner);
  const p = selected ? xy(selected) : null;
  return <svg viewBox="0 0 720 390" className="desk-circuit" aria-label={geometry.length ? 'Registered circuit map' : 'Observed session locations'}>
    <defs><pattern id={grid} width="25" height="25" patternUnits="userSpaceOnUse">
      <path d="M25 0H0V25" fill="none" stroke="#6e89a6" opacity=".18"/></pattern></defs>
    <rect width="720" height="390" fill={`url(#${grid})`}/>
    <g className="desk-projection-plane" style={{transform:p?`translate(${360-1.6*p[0]}px,${195-1.6*p[1]}px) scale(1.6)`:'none'}}>
    {geometry.length > 0 && <polyline className="rl-route" pathLength="1" points={geometry.map(point => xy(point).join(',')).join(' ')}/>}
    {registration?.corners.map(corner => {
      const name = `${corner.number}${corner.letter || ''}`;
      const [x,y] = xy(corner);
      return <g key={name} className="rl-corner" transform={`translate(${x} ${y})`} role="button" tabIndex={0}
        aria-pressed={selectedCorner === name} aria-label={`Select turn ${name}`}
        onClick={() => onCorner?.(name)}
        onKeyDown={event => {if (event.key === 'Enter' || event.key === ' ') {event.preventDefault();onCorner?.(name);}}}>
        {counts?.get(corner.number) > 0 && <circle r={Math.min(24,11 + Math.sqrt(counts.get(corner.number))*3)}
          fill="#f4bc7940" stroke="#f4bc79" strokeWidth=".65"/>}
        <circle className="rl-corner-pin" r="10"/><text y="3.5" textAnchor="middle">{name}</text>
        {counts?.has(corner.number) && <title>{counts.get(corner.number)} archived records assigned to turn {name}</title>}
      </g>;
    })}
    {points.map(point => {
      const [x,y] = xy(point);
      return <g key={point.driver} transform={`translate(${x} ${y})`} className="desk-location"
        onClick={() => onDriver?.(point.driver)}>
        <title>{point.driver} · {clock(point.t)} · {point.source || 'Source unavailable'}</title>
        <circle r={point.selected ? 7 : 4.5} fill={point.selected ? '#f4bc79' : '#77e2cb'}
          stroke={point.source === 'interpolation' ? '#fff' : '#111924'} strokeWidth="1.4"/>
        {point.selected && <><circle r="10" className="desk-location-ring" aria-hidden="true"/><text x="10" y="-6">{point.driver}</text></>}
      </g>;
    })}
    </g>
  </svg>;
}

const cornerLayers = {route:'Layout',pass_origin:'Pass origins',pass_completion:'Pass completions',encounter_origin:'Encounter origins',incident:'Incidents'};

export function Circuit({race,data,session,onAnalysis,initialCorner,onCorner}) {
  const [corner,setCorner] = useState(initialCorner || '');
  const [layer,setLayer] = useState('route');
  const registration = data.registration;
  const evidence = useWorkstation(registration ? racePath(race)+'/corner-evidence' : null);
  const history = useWorkstation(registration && corner
    ? `${racePath(race)}/corner-history?corner=${parseInt(corner,10)}` : null);
  const historical = history.data?.races ?? [];
  const mappedRaces = historical.filter(row=>row.mapped>0);
  const recordedPasses = mappedRaces.reduce((sum,row)=>sum+row.at_turn,0);
  const unmappedPasses = historical.reduce((sum,row)=>sum+row.detected-row.mapped,0);
  const records = (evidence.data?.rows ?? []).filter(item => item.layer === layer);
  function uniqueAnchor(number) {
    return number != null && registration?.corners.filter(item=>item.number===number).length===1;
  }
  const counts = layer === 'route' || !evidence.data ? null
    : new Map(records.filter(row=>uniqueAnchor(row.corner)).map(row=>[row.corner,row.records]));
  const total = records.reduce((sum,row) => sum+row.records,0);
  const unmapped = counts ? records.filter(row=>!uniqueAnchor(row.corner)).reduce((sum,row)=>sum+row.records,0) : 0;
  const selectedEncounter = layer==='encounter_origin' && uniqueAnchor(parseInt(corner,10))
    ? records.find(row=>row.corner===parseInt(corner,10)) : null;
  function selectCorner(corner) {
    setCorner(corner);
    onCorner?.(corner);
  }
  return <><ViewTitle title="Circuit Intelligence" tag={registration ? `Layout ${registration.layout}` : 'Registration unavailable'}>
    {race.name} · {race.season}</ViewTitle>
    <div className="desk-overview">
      <section className="desk-panel"><div className="desk-panel-title"><h2>Registered circuit</h2>
        <span>{registration?.geometrySource || 'No matching layout'}</span></div>
        {registration && <div className="rl-map-layers" role="group" aria-label="Circuit evidence layer">
          {Object.entries(cornerLayers).map(([key,label])=><button key={key} onClick={()=>setLayer(key)}
            aria-pressed={layer===key}>{label}</button>)}
        </div>}
        <Projection registration={registration} selectedCorner={corner} counts={counts} onCorner={selectCorner} focus/>
        {layer !== 'route' && <p className="desk-footnote" role="status">
          {evidence.error || (evidence.loading ? 'Loading archived evidence…' : total
            ? `${total} archived records · ${unmapped} without an unambiguous registered anchor. Marker size reflects assigned record count.`
            : 'No archived records in this layer. Observation coverage is unavailable.')}
        </p>}
      </section>
      <section className="desk-panel desk-copy">
        <div className="desk-panel-title"><h2>{corner ? `Turn ${corner}` : 'Corner anchors'}</h2></div>
        <p>{registration ? 'Select a registered anchor to open the matching vicinity in lap comparison. Event overlays use inferred assignments and archive classifications.'
          : 'This race season has no eligible registration. Lap comparison can still show archived driver locations in provider coordinates.'}</p>
        {corner && <section className="desk-corner-fact" aria-label="Historical corner fact" key={corner}>
          <h3>Turn {corner} in the archive</h3>
          {mappedRaces.length ? <><p><strong>{recordedPasses === 0 ? 'No mapped passes finish here' :
            `${recordedPasses} detected ${recordedPasses===1?'pass finishes':'passes finish'} here`}</strong></p>
            <p>{mappedRaces.length} of {historical.length} matching-layout races have mapped pass records
              ({[...new Set(mappedRaces.map(row=>row.season))].join(', ')}).
              {unmappedPasses>0 && ` ${unmappedPasses} detected passes lack a mapped finish.`}
              {' '}Locations are inferred.</p></>
            : <p>{history.error || (history.loading?'Checking matching layouts…':'Mapped pass coverage is unavailable for this turn.')}</p>}
        </section>}
        {counts && corner && <dl className="desk-facts"><div><dt>{cornerLayers[layer]}</dt><dd>{
          !uniqueAnchor(parseInt(corner,10)) ? 'Assignment ambiguous'
            : counts.has(parseInt(corner,10)) ? `${counts.get(parseInt(corner,10))} archived records`
              : 'No records assigned in archive'
        }</dd></div></dl>}
        {selectedEncounter && <p className="desk-footnote">{selectedEncounter.resolved
          ? `${selectedEncounter.converted} passes / ${selectedEncounter.resolved} resolved detector encounters. `
          : 'No resolved encounters in this assigned set. '}
          This describes recorded encounters, without measuring all overtaking exposure.</p>}
        {registration?.corners?.length > 0 && <div className="desk-pills" role="group" aria-label="Corners">
          {registration.corners.map(item => {
            const id = `${item.number}${item.letter || ''}`;
            return <button key={id} aria-pressed={corner === id} onClick={() => selectCorner(id)}>T{id}</button>;
          })}
        </div>}
        <button className="desk-action" onClick={() => onAnalysis({corner,session})}>Compare laps <ArrowUpRight size={14}/></button>
        {corner && <button className="desk-link desk-fit-circuit" onClick={()=>selectCorner('')}>Fit full circuit</button>}
      </section>
    </div>
  </>;
}

export function Replay({race,data,session,initialTime,initialDriver,onContext,onAnalysis,onTyres}) {
  const {mode} = useIntelligence();
  const path = racePath(race);
  const laps = useWorkstation(`${path}/laps?session=${session}`);
  const controls = useWorkstation(session==='R' ? path+'/events/control' : null);
  const bounds = laps.data?.bounds;
  const origin = Math.max(0,Math.floor(bounds?.start_s ?? 0));
  const end = Number.isFinite(bounds?.end_s) ? Math.floor(bounds.end_s) : origin;
  const [requested,setTime] = useState(initialTime ?? null);
  const [playing,setPlaying] = useState(false);
  const [speed,setSpeed] = useState(1);
  const [driver,setDriver] = useState(initialDriver || '');
  const [lapJump,setLapJump] = useState('');
  const time = Math.min(end,Math.max(origin,requested ?? origin));
  const start = origin + Math.floor((time-origin)/45)*45;
  const replay = useWorkstation(end > origin ? `${path}/replay?session=${session}&start_s=${start}&duration_s=45` : null);
  useEffect(() => {
    if (!playing || !replay.data || time >= end) return;
    const id = window.setTimeout(() => setTime(Math.min(end,time+1)),1000/speed);
    return () => clearTimeout(id);
  },[playing,replay.data,time,end,speed]);
  useEffect(() => {if ((end > origin && time >= end) || replay.error) setPlaying(false);},[time,end,origin,replay.error]);
  const frame = replay.data?.frames[Math.floor(time-start)];
  const points = frame?.map(point => ({...point,selected:point.driver === driver})) ?? [];
  const selected = points.find(point => point.driver === driver);
  const tyreLots = useMemo(()=>session==='R' ? archiveTyreContext(data.laps,driver) : new Map(),[data.laps,driver,session]);
  const tyre = selected ? tyreLots.get(selected.lap) : null;
  const markers = (controls.data?.rows ?? []).filter(event =>
    Number.isFinite(event.event_time_s) && event.event_time_s >= origin && event.event_time_s <= end &&
    (event.flag || /safety car|red flag/i.test(event.message ?? ''))).slice(0,12);
  const latest = markers.filter(event => event.event_time_s <= time).at(-1);
  const mappedLaps = (laps.data?.laps ?? []).filter(lap => Number.isFinite(lap.first_position_time_s));
  const drivers = [...new Set(mappedLaps.map(lap=>lap.driver))];
  const navigationDriver = drivers.includes(driver) ? driver : '';
  function seek(next) {
    setPlaying(false);
    setLapJump('');
    setTime(next);
    onContext?.({time:next});
  }
  function selectDriver(next) {
    setDriver(next);
    setLapJump('');
    onContext?.({time,driver:next});
  }
  return <><ViewTitle title="Race Replay" tag="Archived positions">{race.name} · {race.season} · {session}</ViewTitle>
    <div className="desk-overview">
      <section className="desk-panel">
        <div className="desk-panel-title"><h2>Session position map</h2><span>{clock(time)} · session elapsed</span></div>
        <Projection registration={data.registration} bounds={bounds} points={points} onDriver={selectDriver}/>
        <div className="desk-transport">
          <button className="desk-action" disabled={end <= origin} onClick={() => {
            if (playing) onContext?.({time});
            if (time >= end) setTime(origin);
            setPlaying(value => !value);
          }}>{playing ? <Pause size={16}/> : <Play size={16}/>} {playing ? 'Pause' : 'Play'}</button>
          <button title="Reset replay" aria-label="Reset replay" onClick={() => seek(origin)}><RotateCcw size={15}/></button>
          <input min={origin} max={end} value={time} step={1} type="range" aria-label="Replay session time"
            disabled={end <= origin} onChange={event => seek(Number(event.target.value))}/>
          <select aria-label="Playback speed" value={speed} onChange={event => setSpeed(Number(event.target.value))}>
            {[1,2,4,8].map(rate => <option key={rate} value={rate}>{rate}×</option>)}
          </select>
        </div>
        {mappedLaps.length>0 && <div className="desk-scenario-fields desk-replay-jump">
          <label>Driver focus<select value={navigationDriver} onChange={event=>selectDriver(event.target.value)}>
            <option value="">No driver selected</option>
            {drivers.map(code=><option key={code}>{code}</option>)}
          </select></label>
          <label>Jump to archived lap<select value={lapJump} disabled={!navigationDriver} onChange={event=>{
            const lap = mappedLaps.find(row=>row.id===event.target.value);
            if (!lap) return;
            const next = Math.floor(lap.first_position_time_s);
            setPlaying(false);setTime(next);setLapJump(lap.id);setDriver(lap.driver);
            onContext?.({time:next,driver:lap.driver});
          }}>
            <option value="">Choose lap</option>
            {mappedLaps.filter(row=>row.driver===navigationDriver).map(row=><option key={row.id} value={row.id}>Lap {row.lap}</option>)}
          </select></label>
        </div>}
        {markers.length>0 && <div className="desk-replay-events">
          <strong>Race control</strong>
          {latest && <span>{latest.flag || latest.category} · {clock(latest.event_time_s)}</span>}
          <div className="desk-pills">{markers.map((event,index) => <button key={index}
            title={event.message || event.flag} aria-label={`Jump to ${event.flag || event.category} at ${clock(event.event_time_s)}`}
            aria-pressed={Math.floor(event.event_time_s) === time}
            onClick={() => seek(Math.floor(event.event_time_s))}>
            {clock(event.event_time_s)} · {event.flag || event.category}
          </button>)}</div>
        </div>}
        <p className="desk-footnote">One stored location per driver per second. Lap jumps use the earliest mapped catalogue sample, and the table shows the actual sample time and provenance.</p>
      </section>
      <section className="desk-panel">
        <div className="desk-panel-title"><h2>Samples in frame</h2><span>{points.length} drivers reporting</span></div>
        {driver && <div className="desk-replay-driver">
          <strong>{driver} · {selected ? `lap ${selected.lap || 'unavailable'}` : 'no position sample in frame'}</strong>
          {tyre?.compound && <span>{tyre.compound} · recorded age {tyre.tyre_life ?? 'unavailable'}</span>}
          {mode!=='explorer' && selected && <small>Recorded at {selected.t.toFixed(3)} s · {selected.source}</small>}
          {session==='R' && selected?.lap>0 && <button className="desk-link" onClick={()=>onTyres(driver)}>
            Review tyre stints <ArrowUpRight size={14}/></button>}
        </div>}
        {replay.error || laps.error ? <Empty error={replay.error || laps.error}/>
          : replay.loading || laps.loading ? <Empty>Loading position window…</Empty>
          : !points.length ? <Empty>No location samples around this time.</Empty>
          : <div className="desk-position-list">
            {points.map(point => <button key={point.driver} aria-pressed={point.driver === driver} onClick={() => selectDriver(point.driver)}>
              <strong>{point.driver}</strong><span>Lap {point.lap || '—'}</span><span>{number(point.speed)} km/h</span>
              <small>{clock(point.t)} · {point.source === 'interpolation' ? 'Interpolated by archive' : 'Archive sample'}</small>
            </button>)}
          </div>}
        {selected?.lap > 0 && <button className="desk-action desk-panel-action" onClick={() => onAnalysis({lap:`${driver}-${selected.lap}`,driver,time,session})}>
          Inspect {driver} lap {selected.lap}<ArrowUpRight size={14}/></button>}
      </section>
    </div>
  </>;
}

const eventKinds = {control:'Race control',passes:'Overtake records',encounters:'Encounters',incidents:'Incidents'};
export function Racecraft({race,kind='control',eventId,eventPage,onEvent,onReplay,onAnalysis}) {
  const {mode} = useIntelligence();
  const [offset,setOffset] = useState(eventPage ?? 0);
  const [selection,setSelection] = useState(null);
  const inspector = useRef(null);
  const query = useWorkstation(`${racePath(race)}/events/${kind}?offset=${offset}`);
  const eventRows = query.data?.rows ?? [];
  const rowId = (row,index) => row.overtake_id || row.encounter_id || row.incident_id || `${kind}:${offset+index}`;
  const picked = selection ?? eventRows.find((row,index)=>rowId(row,index)===eventId)
    ?? (kind==='passes' ? eventRows.find(row=>row.is_genuine_on_track===true || row.is_genuine_on_track===1) : null)
    ?? eventRows[0];
  const pickedId = picked ? rowId(picked,eventRows.indexOf(picked)) : '';
  const describe = row => row.message || [row.attacker,row.defender==='FIELD_L1'?'opening-lap field':row.defender].filter(Boolean).join(' / ')
    || row.driver_code || row.incident_type || 'Archived event';
  function paginate(next) {
    setOffset(next);
    setSelection(null);
    onEvent?.('',next);
  }
  function selectEvent(event,row,id) {
    setSelection(row);
    onEvent?.(id,offset);
    if (matchMedia('(max-width:850px)').matches || event.detail === 0) {
      requestAnimationFrame(()=>inspector.current?.focus());
    }
  }
  const title = {control:'Race control',passes:'Overtake autopsy',encounters:'Competitive encounters',incidents:'Incident archive'}[kind];
  return <><ViewTitle title={title} tag="Race evidence">{race.name} · {race.season}</ViewTitle>

    <div className="desk-overview"><section className="desk-panel">
      <div className="desk-panel-title"><h2>{eventKinds[kind]}</h2><span>{eventRows.length ? `Rows ${offset+1}–${offset+eventRows.length}` : 'Archive'}</span></div>
      {kind==='passes' && <p className="desk-footnote">The detector archive includes on-track passes, grid changes, and other position changes.</p>}
      {eventRows.length ? <div className="desk-event-list">{eventRows.map((row,i) =>
        <button key={rowId(row,i)} onClick={event=>selectEvent(event,row,rowId(row,i))} aria-pressed={picked === row}>
          <time>{clock(row.event_time_s)}</time><span>{describe(row)}</span><small>{row.lap_number || row.lap_start ? `L${row.lap_number || row.lap_start}` : '—'}</small>
        </button>)}</div> : <Empty error={query.error}>{query.loading ? 'Loading events…' : 'No records in this collection.'}</Empty>}
      <div className="desk-pagination">
        <button disabled={offset===0} onClick={() => paginate(Math.max(0,offset-50))}><ChevronLeft size={14}/>Previous</button>
        <button disabled={query.data?.next_offset == null} onClick={() => paginate(query.data.next_offset)}>Next<ChevronRight size={14}/></button>
      </div>
    </section><section ref={inspector} tabIndex={-1} aria-label="Event evidence" className="desk-panel desk-copy desk-event-inspector">
      <div className="desk-panel-title"><h2>Event evidence</h2></div>
      {picked ? <>
        <h3>{describe(picked)}</h3>
        <p>{eventLabel(picked.event_class || picked.category || picked.incident_type) || 'Race-control record'}</p>
        <dl className="desk-facts">
          <div><dt>Lap</dt><dd>{picked.lap_number ?? picked.lap_start ?? 'Unavailable'}</dd></div>
          <div><dt>Session time</dt><dd>{clock(picked.event_time_s)}</dd></div>
          <div><dt>Provenance</dt><dd>{picked.source || 'Archive classification'}</dd></div>
          {(picked.origin_corner || picked.completion_corner || picked.corner_number) && <div>
            <dt>Inferred corner assignment</dt><dd>{picked.origin_corner ?? '—'} → {picked.completion_corner ?? picked.corner_number ?? '—'}</dd></div>}
          {picked.min_gap_s != null && <div><dt>Min. gap</dt><dd>{number(picked.min_gap_s,2)} s</dd></div>}
        </dl>
        {picked.evidence_text && <p>{picked.evidence_text}</p>}
        {mode==='explorer' && <GuideButton topic={kind==='passes'?'pass':kind==='encounters'?'encounter':kind==='control'?'raceControl':'incident'}>
          How to read this event
        </GuideButton>}
        <div key={pickedId} className="desk-event-reveal"><ArchiveEvidenceGraph record={picked}/></div>
        <div className="desk-pills">
          {Number.isFinite(picked.event_time_s) && picked.event_time_s >= 0 && <button onClick={() => onReplay({time:picked.event_time_s,driver:picked.attacker || picked.driver_code,event:pickedId,eventPage:offset})}>Open replay <ArrowUpRight size={14}/></button>}
          {picked.attacker && (picked.lap_number || picked.lap_start) && <button onClick={() => onAnalysis({
            lap:`${picked.attacker}-${picked.lap_number || picked.lap_start}`,
            lapB:/^[A-Z0-9]{2,5}$/.test(picked.defender ?? '') && picked.defender !== picked.attacker ? `${picked.defender}-${picked.lap_number || picked.lap_start}` : '',
            driver:picked.attacker,event:pickedId,eventPage:offset,
          })}>
            Compare event lap <ArrowUpRight size={14}/></button>}
        </div>
      </> : <p>Select an event to review its provenance.</p>}
    </section></div>
  </>;
}

function ScenarioLab({onObserved}) {
  const [result,setResult] = useState(()=>{
    const assumptions = Object.fromEntries(scenarioFields.map(([key,,value])=>[key,value]));
    return simulateAssumptions(assumptions);
  });
  const [error,setError] = useState('');
  const [pitLap,setPitLap] = useState(null);
  const [sensitivity,setSensitivity] = useState(4);
  function calculate(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const assumptions = Object.fromEntries(scenarioFields.map(([key]) => {
      const value = form.get(key);
      return [key, typeof value === 'string' && value.trim() ? Number(value) : NaN];
    }));
    try {
      setResult(simulateAssumptions(assumptions));setError('');setPitLap(null);
    } catch (error) {setError(error.message);setResult(null);}
  }
  const options = result?.options ?? [];
  const best = options.reduce((a,b)=>!a || b.delta_vs_stay_out_s<a.delta_vs_stay_out_s ? b : a,null);
  const selected = options[pitLap] ?? best;
  const bound = sensitivity;
  const lower = Math.min(bound,result?.assumptions.pit_cost ?? 0);
  const min = Math.min(0,...options.map(row=>row.delta_vs_stay_out_s-lower));
  const max = Math.max(.01,...options.map(row=>row.delta_vs_stay_out_s+bound));
  const x = lap=>45+565*lap/Math.max(1,options.length-1);
  const y = value=>148-128*(value-min)/(max-min);
  const points = (rows,offset) => rows.map(row=>`${x(row.pit_after_completed_laps)},${y(row.delta_vs_stay_out_s+offset)}`).join(' ');
  return <section className="desk-panel desk-scenario">
    <div className="desk-panel-title"><h2>One-stop timing</h2><button className="desk-link" onClick={onObserved}>View recorded strategy <ArrowUpRight size={14}/></button></div>
    <p>Compare one pit stop with staying out using your assumptions. Illustrative parameters are prefilled. The calculation excludes traffic, neutralisation and tyre warm-up.</p>
    <form onSubmit={calculate} onChange={() => {setResult(null);setError('');}}>
      <div className="desk-scenario-fields">{scenarioFields.map(([key,label,value,min,step]) => <label key={key}>
        {label}<input name={key} type="number" required min={min ?? undefined} max={key === 'laps_remaining' ? 100 : undefined}
          step={step} defaultValue={value}/>
      </label>)}</div>
      <button type="submit" className="desk-action">Calculate scenario</button>
    </form>
    {error && <Empty error={error}/>}
    {selected && <>
      <div className="desk-strategy-result">
        <div><span>Lowest modeled time</span><strong>{best.delta_vs_stay_out_s>=0 ? 'Stay out'
          : best.pit_after_completed_laps ? `Pit after ${best.pit_after_completed_laps} laps` : 'Pit now'}</strong>
          <small>Under the entered assumptions</small></div>
        <div><span>Selected option vs. staying out</span><strong>{selected.delta_vs_stay_out_s>=0?'+':''}{number(selected.delta_vs_stay_out_s,2)} s</strong>
          <small>Pit after {selected.pit_after_completed_laps} laps</small></div>
      </div>
      <svg className="desk-strategy-plot" viewBox="0 0 644 183" role="img"
        aria-label="Simulated time difference versus staying out by pit lap. The shaded area shows the selected pit-loss sensitivity.">
        {[min,0,max].map((tick,index)=><g key={index}>
          <line x1="45" x2="610" y1={y(tick)} y2={y(tick)} className={index===1?'is-baseline':''}/>
          <text x="39" y={y(tick)+4} textAnchor="end">{number(tick,1)}s</text>
        </g>)}
        <polygon points={`${points(options,bound)} ${points([...options].reverse(),-lower)}`}/>
        <polyline points={points(options,0)}/>
        <line x1={x(selected.pit_after_completed_laps)} x2={x(selected.pit_after_completed_laps)} y1="20" y2="148"/>
        <circle cx={x(selected.pit_after_completed_laps)} cy={y(selected.delta_vs_stay_out_s)} r="5"/>
        <text x="45" y="169">Pit now</text><text x="610" y="169" textAnchor="end">After {options.length-1} laps</text>
      </svg>
      <div className="desk-scenario-fields desk-strategy-controls">
        <label>Inspect pit lap<select value={selected.pit_after_completed_laps} onChange={event=>setPitLap(Number(event.target.value))}>
          {options.map(row=><option key={row.pit_after_completed_laps} value={row.pit_after_completed_laps}>
            {row.pit_after_completed_laps?`After ${row.pit_after_completed_laps} laps`:'Pit now'}
          </option>)}
        </select></label>
        <label>Pit time loss sensitivity<select value={sensitivity} onChange={event=>setSensitivity(Number(event.target.value))}>
          {[0,2,4,8].map(value=><option key={value} value={value}>±{value} s</option>)}
        </select></label>
      </div>
      <p className="desk-footnote">The shaded range varies pit loss within the selected sensitivity, with a floor of zero. It carries no probability interpretation.</p>
    </>}
  </section>;
}

export function Strategy({race,data,section,onObserved,onAnalysis}) {
  const [chosen,setFocus] = useState('');
  const runs = useMemo(() => tyreRuns(data.laps),[data.laps]);
  const total = Math.max(1,...data.laps.map(lap => lap.lap_number || 0));
  const ordered = [...new Set([...data.results.map(row=>row.driver_code),...runs.keys()])].filter(code=>runs.has(code));
  const focus = chosen || ordered[0] || '';
  const lapTicks = Array.from({length:5}, (_, index) => Math.round(total * index/4));
  const laps = data.laps.filter(row=>row.driver_code === focus).sort((a,b)=>a.lap_number-b.lap_number);
  if (section==='scenarios') return <><ViewTitle title="Strategy decision lab" tag="Illustrative simulation">
    Compare pit timing against a stay-out baseline</ViewTitle><ScenarioLab onObserved={onObserved}/></>;
  return <><ViewTitle title="Recorded strategy" tag="Observed stints">{race.name} · {race.season}</ViewTitle>
    <div className="desk-overview"><section className="desk-panel"><div className="desk-panel-title"><h2>Tyre strategy</h2><span>Race lap</span></div>
      <div className="desk-stint-legend">{Object.entries(tyreColours).map(([compound,color])=><span key={compound}><i style={{background:color}}/>{compound}</span>)}</div>
      <div className="desk-stints" role="group" aria-label="Driver stint timelines">
        <div className="desk-stint-axis" aria-hidden="true"><span>Lap</span><div>
          {lapTicks.map((tick,index) => <span key={index} style={{left:`${tick/total*100}%`}}>{tick}</span>)}
        </div></div>
        {ordered.map(code=><button key={code} aria-pressed={focus===code} onClick={()=>setFocus(code)}>
          <strong>{code}</strong><span className="desk-stint-track">{runs.get(code).map(run=><span key={run.start}
            title={`${run.compound} · laps ${run.start}–${run.end}`}
            style={{left:`${(run.start-1)/total*100}%`,width:`${(run.end-run.start+1)/total*100}%`,background:tyreColours[run.compound] || tyreColours.UNKNOWN}}>
            {(run.end-run.start+1)/total > .08 && run.end-run.start+1}</span>)}</span>
        </button>)}
        {!ordered.length && <Empty>No captured tyre laps.</Empty>}
      </div>
      <p className="desk-footnote">Empty stretches indicate missing laps. Unknown compounds stay grey.</p>
    </section><section className="desk-panel"><div className="desk-panel-title"><h2>{focus ? `${focus} lap detail` : 'Stint detail'}</h2></div>
      {laps.length ? <div className="desk-table-scroll desk-lap-detail"><table className="desk-table">
        <thead><tr><th>Lap</th><th>Tyre</th><th>Time</th><th>State</th></tr></thead><tbody>{laps.map((row,index)=><tr key={`${row.lap_number}-${index}`}>
          <td><button className="desk-link" onClick={()=>onAnalysis({lap:`${focus}-${row.lap_number}`})}>{row.lap_number}<ArrowUpRight size={12}/></button></td>
          <td>{row.compound || '—'}</td><td>{number(row.lap_time_ms == null ? null : row.lap_time_ms/1000,3)} s</td>
          <td>{row.is_pit_in_lap ? 'Pit in' : row.is_pit_out_lap ? 'Pit out' : '—'}</td>
        </tr>)}</tbody>
      </table></div> : <Empty>Select a driver to inspect lap times and pit laps.</Empty>}
    </section></div>
  </>;
}

export function Research({onView,onRace}) {
  const [season,setSeason] = useState('');
  const [draft,setDraft] = useState('');
  const [driver,setDriver] = useState('');
  const query = new URLSearchParams();
  if (season) query.set('season',season);
  if (driver) query.set('driver',driver);
  const report = useWorkstation(`/research/encounters?${query}`);
  const totals = report.data?.totals;
  const resolved = totals ? totals.converted + totals.defended : 0;
  const rate = (row) => row.converted + row.defended ? `${number(row.converted/(row.converted+row.defended)*100,1)}%` : '—';
  return <><ViewTitle title="Research Intelligence" tag="Descriptive analysis">Encounter outcomes by race and attacking driver</ViewTitle>
    <section className="desk-panel">
      <div className="desk-panel-title"><h2>Encounter conversion</h2><span>{report.data?.races.length ?? '—'} races with matching records</span></div>
      <form className="desk-scenario-fields desk-research-filters" onSubmit={event=>{event.preventDefault();setDriver(draft.trim().toUpperCase());}}>
        <label>Season<select value={season} onChange={event=>setSeason(event.target.value)}>{['',2022,2023,2024,2025].map(value=>
          <option value={value} key={value}>{value || 'All development seasons'}</option>)}</select></label>
        <label>Attacking driver code<input value={draft} onChange={event=>setDraft(event.target.value)}
          pattern="[A-Za-z0-9]{2,5}" maxLength={5} placeholder="e.g. VER"/></label>
        <button type="submit" className="desk-action">Apply filters</button>
      </form>
      {totals ? <>
        <div className="desk-research-totals"><span><strong>{rate(totals)}</strong> Conversion among resolved encounters</span>
          <span>{totals.converted} converted / {resolved} resolved</span><span>{totals.total} total archive records</span></div>
        <div className="desk-table-scroll desk-research-table"><table className="desk-table">
          <thead><tr><th>Race</th><th>Converted</th><th>Defended</th><th>Pit interrupted</th><th>Race end / DNF</th><th>Conversion</th></tr></thead>
          <tbody>{report.data.races.map(row => <tr key={`${row.season}-${row.round_number}`}>
            <td><button className="desk-link" onClick={()=>onRace(row)}>{row.season} · {row.race_name}<ArrowUpRight size={13}/></button></td>
            <td>{row.converted}</td><td>{row.defended}</td><td>{row.interrupted}</td><td>{row.ended}</td><td>{rate(row)}</td>
          </tr>)}</tbody>
        </table></div>
        <p className="desk-footnote">The denominator contains only archived pass conversions and successful defences. Pit interruptions and race ends remain visible separately. These rates depend on the encounter detector and selection criteria.</p>
      </> : <Empty error={report.error}>Loading encounter observations…</Empty>}
    </section>
    <div className="desk-research">
      {[['performance','Lap telemetry','Review source samples and alignment limits.'],
        ['predictive','Validation and approval','Review model readiness and limitations.']].map(([key,title,text]) =>
        <article key={key} className="desk-panel desk-copy"><h2>{title}</h2><p>{text}</p>
          <button className="desk-link" onClick={()=>onView(key)}>Open evidence <ArrowUpRight size={14}/></button>
        </article>)}
    </div>
  </>;
}

export function HistoricalAtlas({catalogue,error,onRace}) {
  const [season,setSeason] = useState('');
  const [query,setQuery] = useState('');
  const [mappedOnly,setMappedOnly] = useState(false);
  const races = catalogue?.races ?? [];
  const terms = query.trim().toLowerCase();
  const visible = races.filter(race=>(!season || String(race.season)===season)
    && (!mappedOnly || race.has_geometry)
    && (!terms || `${race.name} ${race.circuit_id}`.toLowerCase().includes(terms)));
  return <><ViewTitle title="Historical atlas" tag="Development archive">Find a race and open its original archive evidence.</ViewTitle>
    {error ? <Empty error={error}/> : !catalogue ? <Empty>Loading archived races…</Empty> :
      <section className="desk-panel desk-atlas">
        <div className="desk-panel-title"><h2>Calendar</h2><span>{visible.length} of {races.length} races</span></div>
        <div className="desk-atlas-filters">
          <label>Search<input type="search" placeholder="Grand Prix or circuit" value={query} onChange={event=>setQuery(event.target.value)}/></label>
          <label>Season<select value={season} onChange={event=>setSeason(event.target.value)}>
            <option value="">All development seasons</option>
            {[...new Set(races.map(row=>row.season))].map(value=><option key={value}>{value}</option>)}
          </select></label>
          <label className="desk-atlas-check"><input type="checkbox" checked={mappedOnly} onChange={event=>setMappedOnly(event.target.checked)}/> Registered layout available</label>
        </div>
        {visible.length ? <div className="desk-table-scroll desk-atlas-results"><table className="desk-table">
          <thead><tr><th>Grand Prix</th><th>Round</th><th>Date</th><th>Layout</th><th>Telemetry</th></tr></thead>
          <tbody>{visible.map(row=><tr key={`${row.season}-${row.round_number}`}>
            <td><button className="desk-link" onClick={()=>onRace(row)}>{row.season} · {row.name}<ArrowUpRight size={13}/></button></td>
            <td>{row.round_number}</td><td>{row.date || '—'}</td><td>{row.has_geometry?'Registered':'Unavailable'}</td>
            <td>{row.telemetry_sessions.length?row.telemetry_sessions.join(', '):'Unavailable'}</td></tr>)}</tbody>
        </table></div> : <Empty>No races match these filters.</Empty>}
      </section>}
  </>;
}

export function Coverage({catalogue}) {
  const {mode} = useIntelligence();
  const evidence = useWorkstation(catalogue ? '/coverage/evidence' : null);
  const races = catalogue?.races ?? [];
  const seasons = [...new Set(races.map(race=>race.season))];
  return <><ViewTitle title="Data coverage" tag="Development archive">Availability by season in this local snapshot</ViewTitle>
    {races.length ? <section className="desk-panel"><div className="desk-panel-title"><h2>Race availability</h2><span>{races.length} races</span></div>
      <div className="desk-table-scroll"><table className="desk-table"><thead><tr><th>Season</th><th>Races</th><th>Race telemetry partitions</th><th>Season-matched layouts</th></tr></thead>
        <tbody>{seasons.map(season => {
          const rows = races.filter(race=>race.season===season);
          return <tr key={season}><td>{season}</td><td>{rows.length}</td><td>{rows.filter(race=>race.telemetry_sessions.includes('R')).length}</td><td>{rows.filter(race=>race.has_geometry).length}</td></tr>;
        })}</tbody></table></div>
      <p className="desk-footnote">A partition indicates a local file. Channel coverage and sample continuity vary by session.</p>
    </section> : <Empty>No development archive connected. The Bahrain extract is available in Performance Laboratory.</Empty>}
    {evidence.data && <section className="desk-panel">
      <div className="desk-panel-title"><h2>Audited archive channels</h2><span>Stored observations</span></div>
      <div className="desk-table-scroll"><table className="desk-table">
        <thead><tr><th>Season</th><th>Scanned race telemetry rows</th><th>Scanned driver laps</th>
          <th>Races with qualifying results</th><th>Races with weather rows</th>
          {mode!=='explorer' && <><th>Nonnegative timed position rows</th><th>Negative source timestamps</th></>}</tr></thead>
        <tbody>{Object.entries(evidence.data.seasons).filter(([,row])=>row.observation_status==='WORKSTATION_SCOPE').map(([season,row])=>
          <tr key={season}><th scope="row">{season}</th><td>{row.telemetry_rows.toLocaleString()}</td>
            <td>{row.metadata_driver_laps.toLocaleString()}</td><td>{row.results_session_types.Q ?? '—'}</td>
            <td>{row.races_with_weather_rows}</td>{mode!=='explorer' && <>
              <td>{row.channels_present.timed_position_from_position_stream?.toLocaleString() ?? '—'}</td>
              <td>{row.sampling.negative_session_time_rows.toLocaleString()}</td></>}</tr>)}</tbody>
      </table></div>
      <p className="desk-footnote">Audit totals describe stored rows before read-side timing filters. Finite stored channels can include aligned or interpolated values. Layout registration is separate from corner validation.</p>
      {mode==='researcher' && <p className="desk-footnote">Snapshot manifest SHA-256 <code>{evidence.data.snapshot_manifest_sha256}</code></p>}
    </section>}
    {evidence.error && <Empty error={evidence.error}/>}
  </>;
}
