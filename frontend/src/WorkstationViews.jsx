import React,{useEffect,useId,useMemo,useState} from 'react';
import {Activity, ArrowUpRight, ChevronLeft, ChevronRight, Crosshair, Flag, Pause, Play, RotateCcw} from 'lucide-react';
import {racePath, tyreRuns, useWorkstation} from './WorkstationData.js';
import {simulateAssumptions} from './scenario.js';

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

export function Overview({race,data,onDriver,onView}) {
  const event = useWorkstation(racePath(race)+ '/events/control');
  const winner = data.results.find(row => row.position === 1);
  const finishers = data.results.filter(row => row.status === 'Finished' || /^\+\d+ laps?$/i.test(row.status || ''));
  return <>
    <ViewTitle title="Race briefing" tag="Final classification">{race.name} · {race.season} · Round {race.round_number}</ViewTitle>
    {winner && <section className="desk-finish-band" aria-label="Race result at a glance">
      <div><span>Race winner</span><strong>{winner.driver_name || winner.driver_code}</strong>
        <small>{winner.constructor_name || 'Constructor unavailable'}</small></div>
      <dl>
        <div><dt>Winning time</dt><dd>{winner.time_text || '—'}</dd></div>
        <div><dt>Laps completed</dt><dd>{winner.laps_completed ?? '—'}</dd></div>
        <div><dt>Recorded finishers</dt><dd>{finishers.length}<small> / {data.results.length} entries</small></dd></div>
      </dl>
      <button className="desk-finish-link" onClick={() => onDriver(winner.driver_code)}>Compare winner’s laps <ArrowUpRight size={15}/></button>
    </section>}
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

function Projection({registration, bounds, points = [], selectedCorner = '', counts = null, onCorner, onDriver}) {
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
  return <svg viewBox="0 0 720 390" className="desk-circuit" aria-label={geometry.length ? 'Registered circuit map' : 'Observed session locations'}>
    <defs><pattern id={grid} width="25" height="25" patternUnits="userSpaceOnUse">
      <path d="M25 0H0V25" fill="none" stroke="#6e89a6" opacity=".18"/></pattern></defs>
    <rect width="720" height="390" fill={`url(#${grid})`}/>
    {geometry.length > 0 && <polyline className="rl-route" points={geometry.map(point => xy(point).join(',')).join(' ')}/>}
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
        {counts && <title>{counts.get(corner.number) ?? 0} archived records assigned to turn {name}</title>}
      </g>;
    })}
    {points.map(point => {
      const [x,y] = xy(point);
      return <g key={point.driver} transform={`translate(${x} ${y})`} className="desk-location"
        onClick={() => onDriver?.(point.driver)}>
        <title>{point.driver} · {clock(point.t)} · {point.source || 'Source unavailable'}</title>
        <circle r={point.selected ? 7 : 4.5} fill={point.selected ? '#f4bc79' : '#77e2cb'}
          stroke={point.source === 'interpolation' ? '#fff' : '#111924'} strokeWidth="1.4"/>
        {point.selected && <text x="10" y="-6">{point.driver}</text>}
      </g>;
    })}
  </svg>;
}

const cornerLayers = {route:'Layout',pass_origin:'Pass origins',pass_completion:'Pass completions',incident:'Incidents'};

export function Circuit({race,data,session,onAnalysis,initialCorner}) {
  const [corner,setCorner] = useState(initialCorner || '');
  const [layer,setLayer] = useState('route');
  const registration = data.registration;
  const evidence = useWorkstation(registration ? racePath(race)+'/corner-evidence' : null);
  const records = (evidence.data?.rows ?? []).filter(item => item.layer === layer);
  const counts = layer === 'route' || !evidence.data ? null : new Map(records.map(row => [row.corner,row.records]));
  const total = records.reduce((sum,row) => sum+row.records,0);
  const unmapped = counts ? records.filter(row => row.corner == null ||
    !registration?.corners.some(item=>item.number===row.corner)).reduce((sum,row) => sum+row.records,0) : 0;
  return <><ViewTitle title="Circuit Intelligence" tag={registration ? `Layout ${registration.layout}` : 'Registration unavailable'}>
    {race.name} · {race.season}</ViewTitle>
    <div className="desk-overview">
      <section className="desk-panel"><div className="desk-panel-title"><h2>Registered circuit</h2>
        <span>{registration?.geometrySource || 'No matching layout'}</span></div>
        {registration && <div className="rl-map-layers" role="group" aria-label="Circuit evidence layer">
          {Object.entries(cornerLayers).map(([key,label])=><button key={key} onClick={()=>setLayer(key)}
            aria-pressed={layer===key}>{label}</button>)}
        </div>}
        <Projection registration={registration} selectedCorner={corner} counts={counts} onCorner={setCorner}/>
        {layer !== 'route' && <p className="desk-footnote" role="status">
          {evidence.error || (evidence.loading ? 'Loading archived evidence…' : `${total} archived records · ${unmapped} without a matching anchor. Marker size reflects assigned record count.`)}
        </p>}
      </section>
      <section className="desk-panel desk-copy">
        <div className="desk-panel-title"><h2>{corner ? `Turn ${corner}` : 'Corner anchors'}</h2></div>
        <p>{registration ? 'Select a registered anchor to open the matching vicinity in lap comparison. Event overlays use inferred assignments and archive classifications.'
          : 'This race season has no eligible registration. Lap comparison can still show archived driver locations in provider coordinates.'}</p>
        {counts && corner && <dl className="desk-facts"><div><dt>{cornerLayers[layer]}</dt><dd>{counts.get(parseInt(corner,10)) ?? 0} archive records</dd></div></dl>}
        {registration?.corners?.length > 0 && <div className="desk-pills" role="group" aria-label="Corners">
          {registration.corners.map(item => {
            const id = `${item.number}${item.letter || ''}`;
            return <button key={id} aria-pressed={corner === id} onClick={() => setCorner(id)}>T{id}</button>;
          })}
        </div>}
        <button className="desk-action" onClick={() => onAnalysis({corner,session})}>Compare laps <ArrowUpRight size={14}/></button>
      </section>
    </div>
  </>;
}

export function Replay({race,data,session,initialTime,initialDriver,onAnalysis}) {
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
  const markers = (controls.data?.rows ?? []).filter(event =>
    Number.isFinite(event.event_time_s) && event.event_time_s >= origin && event.event_time_s <= end &&
    (event.flag || /safety car|red flag/i.test(event.message ?? ''))).slice(0,12);
  const latest = markers.filter(event => event.event_time_s <= time).at(-1);
  return <><ViewTitle title="Race Replay" tag="Archived positions">{race.name} · {race.season} · {session}</ViewTitle>
    <div className="desk-overview">
      <section className="desk-panel">
        <div className="desk-panel-title"><h2>Session position map</h2><span>{clock(time)} · session elapsed</span></div>
        <Projection registration={data.registration} bounds={bounds} points={points} onDriver={setDriver}/>
        <div className="desk-transport">
          <button className="desk-action" disabled={end <= origin} onClick={() => {
            if (time >= end) setTime(origin);
            setPlaying(value => !value);
          }}>{playing ? <Pause size={16}/> : <Play size={16}/>} {playing ? 'Pause' : 'Play'}</button>
          <button title="Reset replay" aria-label="Reset replay" onClick={() => {setTime(origin);setPlaying(false);}}><RotateCcw size={15}/></button>
          <input min={origin} max={end} value={time} step={1} type="range" aria-label="Replay session time"
            disabled={end <= origin} onChange={event => {setPlaying(false);setTime(Number(event.target.value));}}/>
          <select aria-label="Playback speed" value={speed} onChange={event => setSpeed(Number(event.target.value))}>
            {[1,2,4,8].map(rate => <option key={rate} value={rate}>{rate}×</option>)}
          </select>
        </div>
        {markers.length>0 && <div className="desk-replay-events">
          <strong>Race control</strong>
          {latest && <span>{latest.flag || latest.category} · {clock(latest.event_time_s)}</span>}
          <div className="desk-pills">{markers.map((event,index) => <button key={index}
            title={event.message || event.flag} aria-label={`Jump to ${event.flag || event.category} at ${clock(event.event_time_s)}`}
            aria-pressed={Math.floor(event.event_time_s) === time}
            onClick={() => {setPlaying(false);setTime(Math.floor(event.event_time_s));}}>
            {clock(event.event_time_s)} · {event.flag || event.category}
          </button>)}</div>
        </div>}
        <p className="desk-footnote">One stored location per driver per second. The table shows the actual sample time and provenance.</p>
      </section>
      <section className="desk-panel">
        <div className="desk-panel-title"><h2>Samples in frame</h2><span>{points.length} drivers reporting</span></div>
        {replay.error || laps.error ? <Empty error={replay.error || laps.error}/>
          : replay.loading || laps.loading ? <Empty>Loading position window…</Empty>
          : !points.length ? <Empty>No location samples around this time.</Empty>
          : <div className="desk-position-list">
            {points.map(point => <button key={point.driver} aria-pressed={point.driver === driver} onClick={() => setDriver(point.driver)}>
              <strong>{point.driver}</strong><span>Lap {point.lap || '—'}</span><span>{number(point.speed)} km/h</span>
              <small>{clock(point.t)} · {point.source === 'interpolation' ? 'Interpolated by archive' : 'Archive sample'}</small>
            </button>)}
          </div>}
        {selected?.lap > 0 && <button className="desk-action desk-panel-action" onClick={() => onAnalysis({lap:`${driver}-${selected.lap}`,session})}>
          Inspect {driver} lap {selected.lap}<ArrowUpRight size={14}/></button>}
      </section>
    </div>
  </>;
}

const eventKinds = {control:'Race control',passes:'Overtake records',encounters:'Encounters',incidents:'Incidents'};
export function Racecraft({race,onReplay,onAnalysis}) {
  const [kind,setKind] = useState('control');
  const [offset,setOffset] = useState(0);
  const [selection,setSelection] = useState(null);
  const query = useWorkstation(`${racePath(race)}/events/${kind}?offset=${offset}`);
  const eventRows = query.data?.rows ?? [];
  const picked = selection ?? eventRows[0];
  const describe = row => row.message || (row.attacker ? `${row.attacker} / ${row.defender}` : row.driver_code) || row.incident_type || 'Archived event';
  return <><ViewTitle title="Racecraft Intelligence" tag="Race evidence">{race.name} · {race.season}</ViewTitle>
    <div className="desk-pills" role="group" aria-label="Event type">{Object.entries(eventKinds).map(([key,label]) =>
      <button key={key} aria-pressed={kind===key} onClick={() => {setKind(key);setOffset(0);setSelection(null);}}>{label}</button>)}</div>
    <div className="desk-overview"><section className="desk-panel">
      <div className="desk-panel-title"><h2>{eventKinds[kind]}</h2><span>{eventRows.length ? `Rows ${offset+1}–${offset+eventRows.length}` : 'Archive'}</span></div>
      {eventRows.length ? <div className="desk-event-list">{eventRows.map((row,i) =>
        <button key={i} onClick={() => setSelection(row)} aria-pressed={picked === row}>
          <time>{clock(row.event_time_s)}</time><span>{describe(row)}</span><small>{row.lap_number || row.lap_start ? `L${row.lap_number || row.lap_start}` : '—'}</small>
        </button>)}</div> : <Empty error={query.error}>{query.loading ? 'Loading events…' : 'No records in this collection.'}</Empty>}
      <div className="desk-pagination">
        <button disabled={offset===0} onClick={() => {setOffset(value=>value-50);setSelection(null);}}><ChevronLeft size={14}/>Previous</button>
        <button disabled={query.data?.next_offset == null} onClick={() => {setOffset(query.data.next_offset);setSelection(null);}}>Next<ChevronRight size={14}/></button>
      </div>
    </section><section className="desk-panel desk-copy">
      <div className="desk-panel-title"><h2>Event evidence</h2></div>
      {picked ? <>
        <h3>{describe(picked)}</h3>
        <p>{picked.event_class || picked.category || picked.incident_type || 'Race-control record'}</p>
        <dl className="desk-facts">
          <div><dt>Lap</dt><dd>{picked.lap_number ?? picked.lap_start ?? 'Unavailable'}</dd></div>
          <div><dt>Session time</dt><dd>{clock(picked.event_time_s)}</dd></div>
          <div><dt>Provenance</dt><dd>{picked.source || 'Archive classification'}</dd></div>
          {(picked.origin_corner || picked.completion_corner || picked.corner_number) && <div>
            <dt>Inferred corner assignment</dt><dd>{picked.origin_corner ?? '—'} → {picked.completion_corner ?? picked.corner_number ?? '—'}</dd></div>}
          {picked.min_gap_s != null && <div><dt>Min. gap</dt><dd>{number(picked.min_gap_s,2)} s</dd></div>}
        </dl>
        {picked.evidence_text && <p>{picked.evidence_text}</p>}
        {picked.evidence_json && <details><summary>Stored encounter evidence</summary><pre>{picked.evidence_json}</pre></details>}
        {picked.autopsy_json && <details><summary>Stored overtake evidence</summary><pre>{picked.autopsy_json}</pre></details>}
        <div className="desk-pills">
          {Number.isFinite(picked.event_time_s) && <button onClick={() => onReplay({time:picked.event_time_s,driver:picked.attacker || picked.driver_code})}>Open replay <ArrowUpRight size={14}/></button>}
          {picked.attacker && (picked.lap_number || picked.lap_start) && <button onClick={() => onAnalysis({lap:`${picked.attacker}-${picked.lap_number || picked.lap_start}`})}>
            Compare event lap <ArrowUpRight size={14}/></button>}
        </div>
      </> : <p>Select an event to review its provenance.</p>}
    </section></div>
  </>;
}

function ScenarioLab() {
  const [result,setResult] = useState(null);
  const [error,setError] = useState('');
  function calculate(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const assumptions = Object.fromEntries(scenarioFields.map(([key]) => {
      const value = form.get(key);
      return [key, typeof value === 'string' && value.trim() ? Number(value) : NaN];
    }));
    try {
      setResult(simulateAssumptions(assumptions));setError('');
    } catch (error) {setError(error.message);setResult(null);}
  }
  return <details className="desk-panel desk-scenario">
    <summary>Strategy scenario calculator</summary>
    <p>Compare one pit stop with staying out using your assumptions. Illustrative parameters are prefilled. The calculation excludes traffic, neutralisation and tyre warm-up.</p>
    <form onSubmit={calculate} onChange={() => {setResult(null);setError('');}}>
      <div className="desk-scenario-fields">{scenarioFields.map(([key,label,value,min,step]) => <label key={key}>
        {label}<input name={key} type="number" required min={min ?? undefined} max={key === 'laps_remaining' ? 100 : undefined}
          step={step} defaultValue={value}/>
      </label>)}</div>
      <button type="submit" className="desk-action">Calculate scenario</button>
    </form>
    {error && <Empty error={error}/>}
    {result && <div className="desk-table-scroll"><table className="desk-table">
      <thead><tr><th>Pit after laps from now</th><th>Time difference vs. staying out</th></tr></thead>
      <tbody>{[...result.options].sort((a,b)=>a.delta_vs_stay_out_s-b.delta_vs_stay_out_s).slice(0,5).map(option => <tr key={option.pit_after_completed_laps}>
        <td>{option.pit_after_completed_laps === 0 ? 'Pit now' : option.pit_after_completed_laps}</td>
        <td>{option.delta_vs_stay_out_s >= 0 ? '+' : ''}{number(option.delta_vs_stay_out_s,2)} s</td>
      </tr>)}</tbody>
    </table></div>}
  </details>;
}

export function Strategy({race,data,onAnalysis}) {
  const [chosen,setFocus] = useState('');
  const runs = useMemo(() => tyreRuns(data.laps),[data.laps]);
  const total = Math.max(1,...data.laps.map(lap => lap.lap_number || 0));
  const ordered = [...new Set([...data.results.map(row=>row.driver_code),...runs.keys()])].filter(code=>runs.has(code));
  const focus = chosen || ordered[0] || '';
  const lapTicks = Array.from({length:5}, (_, index) => Math.round(total * index/4));
  const laps = data.laps.filter(row=>row.driver_code === focus).sort((a,b)=>a.lap_number-b.lap_number);
  return <><ViewTitle title="Strategy Laboratory" tag="Observed stints">{race.name} · {race.season}</ViewTitle>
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
    <ScenarioLab/>
  </>;
}

export function Readiness() {
  const registry = useWorkstation('/readiness');
  return <><ViewTitle title="Predictive Intelligence" tag="Readiness registry">Evidence and approval status by model target</ViewTitle>
    {registry.data ? <section className="desk-panel"><div className="desk-panel-title"><h2>Model readiness</h2><span>{registry.data.independent_approval.replaceAll('_',' ')}</span></div>
      <div className="desk-models">{Object.entries(registry.data.models).map(([name,model]) => <div key={name}>
        <Activity size={16}/><div><h3>{name.replaceAll('_',' ')}</h3><p>{model.reason}</p></div>
        <span className={`desk-status ${model.status === 'FAILED_VALIDATION' ? 'desk-failed' : ''}`}>{model.status.replaceAll('_',' ')}</span>
      </div>)}</div>
    </section> : <Empty error={registry.error}>Loading readiness evidence…</Empty>}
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

export function Coverage({catalogue}) {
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
  </>;
}
