import React,{useMemo,useState} from 'react';
import {ArrowUpRight} from 'lucide-react';
import {Empty,ViewTitle} from './WorkstationViews.jsx';
import {cleanRaceLaps,median,pairedRacePace} from './fieldAnalysis.js';
import './field-intelligence.css';

const duration = value => Number.isFinite(value) ? `${(value/1000).toFixed(3)} s` : '—';
const signed = value => Number.isFinite(value) ? `${value>0?'+':''}${value.toFixed(3)} s` : '—';

function groupRows(rows,key) {
  const groups = new Map();
  for (const row of rows) {
    const name = key(row);
    if (!groups.has(name)) groups.set(name,[]);
    groups.get(name).push(row);
  }
  return groups;
}

function DriverComparison({race,results,laps,initialDriver,onDriver,onAnalysis}) {
  const first = results.find(row=>row.driver_code===initialDriver) ?? results[0];
  const others = results.filter(row=>row.driver_code!==first?.driver_code);
  const [comparison,setComparison] = useState('');
  const [tolerance,setTolerance] = useState(3);
  const second = others.find(row=>row.driver_code===comparison)
    ?? others.find(row=>row.constructor_name===first?.constructor_name) ?? others[0];
  const pairs = pairedRacePace(laps,first?.driver_code,second?.driver_code,tolerance);
  const [marked,setMarked] = useState(null);
  const highlighted = pairs.find(row=>row.lap===marked) ?? pairs[0];
  const gap = median(pairs.map(row=>row.delta));
  const extent = Math.max(.15,...pairs.map(row=>Math.abs(row.delta)));
  const lastLap = Math.max(1,...laps.map(row=>row.lap_number));
  const x = lap=>42+(lap-1)*614/Math.max(1,lastLap-1);
  const y = delta=>91-70*delta/extent;
  return <><ViewTitle title="Driver comparison" tag="Matched race laps">{race.season} · {race.name}</ViewTitle>
    <section className="desk-panel field-comparison">
      <div className="field-controls">
        <label>Reference driver<select value={first?.driver_code ?? ''} onChange={event=>{onDriver(event.target.value);setMarked(null);}}>
          {results.map(row=><option key={row.driver_code} value={row.driver_code}>{row.driver_code} · {row.driver_name}</option>)}
        </select></label>
        <label>Comparison driver<select value={second?.driver_code ?? ''} onChange={event=>{setComparison(event.target.value);setMarked(null);}}>
          {others.map(row=><option key={row.driver_code} value={row.driver_code}>{row.driver_code} · {row.driver_name}</option>)}
        </select></label>
        <label>Maximum tyre age difference<select value={tolerance} onChange={event=>{setTolerance(Number(event.target.value));setMarked(null);}}>
          <option value="0">Same tyre age</option><option value="3">3 laps</option><option value="8">8 laps</option>
        </select></label>
      </div>
      <div className="field-result">
        <div><span>Median matched gap · {second?.driver_code} minus {first?.driver_code}</span><strong>{signed(gap)}</strong></div>
        <div><span>Matched race laps</span><strong>{pairs.length}</strong></div>
      </div>
      {pairs.length ? <>
        <svg className="field-pace" role="img" viewBox="0 0 680 196" aria-label="Observed lap-time differences over the race. Positive values mean the comparison driver was slower.">
          {[-extent,0,extent].map(tick=><g key={tick} className="field-axis">
            <line x1="42" x2="656" y1={y(tick)} y2={y(tick)}/><text x="37" y={y(tick)+4} textAnchor="end">{tick.toFixed(1)}s</text>
          </g>)}
          {pairs.map(row=><circle key={row.lap} cx={x(row.lap)} cy={y(row.delta)} r={highlighted.lap===row.lap?6:3.7}
            className={highlighted.lap===row.lap?'field-active':''} onClick={()=>setMarked(row.lap)}>
            <title>Lap {row.lap} · {signed(row.delta)}</title></circle>)}
          {[1,lastLap].map((lap,index)=><text key={index} className="field-lap-tick" x={x(lap)} y="182"
            textAnchor={index?'end':'start'}>Lap {lap}</text>)}
        </svg>
        <div className="field-controls field-selected">
          <label>Inspect a matched lap<select value={highlighted.lap} onChange={event=>setMarked(Number(event.target.value))}>
            {pairs.map(row=><option key={row.lap} value={row.lap}>Lap {row.lap} · {signed(row.delta)}</option>)}
          </select></label>
          <p>{highlighted.compound} · Tyre age {highlighted.referenceAge} vs {highlighted.comparisonAge} laps</p>
          <button className="desk-action" onClick={()=>onAnalysis({driver:first.driver_code,lap:`${first.driver_code}-${highlighted.lap}`,
            lapB:`${second.driver_code}-${highlighted.lap}`})}>Compare telemetry <ArrowUpRight size={13}/></button>
        </div>
      </> : <Empty>No same-compound clean race laps match this pair and tyre-age limit.</Empty>}
      <p className="desk-footnote">Same race lap and recorded tyre compound. Excludes lap one, duplicates, pit laps and rows without confirmed green-flag status. Fuel, traffic, car setup and race intent remain unresolved confounders.</p>
    </section>
  </>;
}

function ConstructorPace({race,results,laps,onDriver}) {
  const grouped = groupRows(results,row=>row.constructor_name || 'Unavailable');
  const byDriver = groupRows(laps,row=>row.driver_code);
  return <><ViewTitle title="Constructor race pace" tag="Observed driver samples">{race.season} · {race.name}</ViewTitle>
    <section className="desk-panel">
      <div className="desk-panel-title"><h2>Driver pace by constructor</h2><span>{laps.length} eligible lap records</span></div>
      <div className="desk-table-scroll"><table className="desk-table">
        <thead><tr><th>Constructor</th><th>Driver</th><th>Median lap</th><th>Eligible laps</th><th>Finish</th></tr></thead>
        {[...grouped].map(([team,rows])=><tbody key={team}>{rows.map((row,index)=>{
          const samples = byDriver.get(row.driver_code) ?? [];
          const pace = median(samples.map(item=>item.lap_time_ms));
          return <tr key={row.driver_code}>{index===0 && <th scope="rowgroup" rowSpan={rows.length}>{team}</th>}
            <td><button className="desk-link" onClick={()=>onDriver(row.driver_code)}>{row.driver_code}<ArrowUpRight size={12}/></button></td>
            <td>{duration(pace)}</td><td>{samples.length}</td><td>{row.position ?? '—'}</td></tr>;
        })}</tbody>)}
      </table></div>
      <p className="desk-footnote">Driver medians describe different mixtures of laps, traffic and tyre usage. These figures do not isolate constructor effects.</p>
    </section>
  </>;
}

function RaceStatus({race,results}) {
  const [status,setStatus] = useState('');
  const grouped = groupRows(results,row=>row.status || 'Unavailable');
  const rows = status ? grouped.get(status) ?? [] : results;
  return <><ViewTitle title="Classification & reliability" tag="Historical results">{race.season} · {race.name}</ViewTitle>
    <section className="desk-panel">
      <div className="desk-panel-title"><h2>Recorded finish statuses</h2><span>{results.length} result records</span></div>
      <div className="field-status" role="group" aria-label="Filter by finishing status">
        <button aria-pressed={!status} onClick={()=>setStatus('')}><span>All statuses</span><strong>{results.length}</strong></button>
        {[...grouped].map(([label,drivers])=><button key={label} aria-pressed={label===status} onClick={()=>setStatus(label)}>
          <span>{label}</span><strong>{drivers.length}</strong>
        </button>)}
      </div>
      <div className="desk-table-scroll"><table className="desk-table">
        <thead><tr><th>Driver</th><th>Constructor</th><th>Laps completed</th><th>Recorded status</th></tr></thead>
        <tbody>{rows.map(row=><tr key={row.driver_code}><td>{row.driver_name}</td><td>{row.constructor_name ?? '—'}</td>
          <td>{row.laps_completed ?? '—'}</td><td>{row.status ?? 'Unavailable'}</td></tr>)}</tbody>
      </table></div>
      <p className="desk-footnote">A status of Retired gives no failure cause. Disqualifications and lapped finishers retain their reported classifications.</p>
    </section>
  </>;
}

export default function FieldIntelligence({race,data,section,driver,onDriver,onComparison,onAnalysis}) {
  const laps = useMemo(()=>cleanRaceLaps(data.laps),[data.laps]);
  if (!data.results.length) return <Empty>Classification is unavailable for this race.</Empty>;
  if (section==='constructors') return <ConstructorPace race={race} results={data.results} laps={laps} onDriver={onComparison}/>;
  if (section==='race-status') return <RaceStatus race={race} results={data.results}/>;
  return <DriverComparison race={race} results={data.results} laps={laps} initialDriver={driver} onDriver={onDriver} onAnalysis={onAnalysis}/>;
}
