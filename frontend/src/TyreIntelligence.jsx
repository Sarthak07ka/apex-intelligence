import React, {useId, useMemo, useState} from 'react';
import {ArrowUpRight, CircleDot, Info} from 'lucide-react';
import {Empty, ViewTitle} from './WorkstationViews.jsx';
import {tyreRuns} from './WorkstationData.js';
import './tyre-intelligence.css';

const compounds = ['SOFT', 'MEDIUM', 'HARD', 'INTERMEDIATE', 'WET'];
const compoundColors = {SOFT:'#b73e35', MEDIUM:'#b17013', HARD:'#69737f', INTERMEDIATE:'#247350', WET:'#4164b5', UNKNOWN:'#796f64'};
const seriesColors = ['#a42e20', '#3d51a8'];
const labTitles = {stints:'Stint explorer', compounds:'Compound comparison', degradation:'Tyre degradation'};
const verifiedFields = ['stint','compound','tyre_life','lap_time_ms','track_status','is_pit_in_lap','is_pit_out_lap'];
const seconds = (value,digits=3) => Number.isFinite(value) ? (value/1000).toFixed(digits) : '—';
const signedSeconds = value => Number.isFinite(value) ? (value >= 0 ? '+' : '−') + seconds(Math.abs(value),3) : '—';
const compareByLap = (a,b) => a.lap_number-b.lap_number;
const knownCompound = value => Object.hasOwn(compoundColors,value) ? value : 'UNKNOWN';

function normalizeLaps(rows) {
  const unique = new Map();
  for (const row of rows) {
    if (typeof row.driver_code !== 'string' || !Number.isInteger(row.lap_number) || row.lap_number < 1) continue;
    const key = `${row.driver_code}:${row.lap_number}`;
    const prior = unique.get(key);
    if (!prior) {
      unique.set(key,{...row});
    } else {
      for (const field of verifiedFields) {
        if (prior[field] !== row[field]) prior[field] = null;
      }
    }
  }
  return [...unique.values()].sort(compareByLap);
}

function isGreenPace(lap) {
  return lap.lap_number > 1 && lap.track_status === '1' && lap.is_pit_in_lap === false &&
    lap.is_pit_out_lap === false && Number.isFinite(lap.lap_time_ms) && lap.lap_time_ms > 0;
}
const hasAge = lap => Number.isFinite(lap.tyre_life) && lap.tyre_life >= 0;

function quantile(sorted, p) {
  if (!sorted.length) return null;
  const index = (sorted.length-1)*p;
  const left = Math.floor(index);
  return sorted[left]+(sorted[Math.ceil(index)]-sorted[left])*(index-left);
}

function summary(values) {
  const ordered = values.filter(Number.isFinite).sort((a,b)=>a-b);
  return {n:ordered.length, min:ordered[0], max:ordered.at(-1),
    median:quantile(ordered,.5), lower:quantile(ordered,.25), upper:quantile(ordered,.75)};
}

function Compound({value}) {
  const normalized = knownCompound(value);
  return <span className="tyre-key" style={{'--tyre':compoundColors[normalized]}}>
    <i aria-hidden="true"/>{normalized === 'UNKNOWN' ? 'Unknown' : normalized}
  </span>;
}

function Reason({children}) {
  return <p className="tyre-note"><Info size={15} aria-hidden="true"/><span>{children}</span></p>;
}

function DriverSelect({label, value, drivers, onChange, emptyLabel}) {
  const id = useId();
  return <div className="tyre-field"><label htmlFor={id}>{label}</label><select id={id} value={value} onChange={event=>onChange(event.currentTarget.value)}>
    {emptyLabel && <option value="">{emptyLabel}</option>}
    {drivers.map(driver=><option value={driver} key={driver}>{driver}</option>)}
  </select></div>;
}

function LapTable({laps,onAnalysis}) {
  if (!laps.length) return <Empty>No recorded laps in this selection.</Empty>;
  return <div className="desk-table-scroll tyre-lap-table"><table className="desk-table">
    <caption className="tyre-sr-only">Recorded laps in the selected run</caption>
    <thead><tr><th scope="col">Lap</th><th scope="col">Lap time</th><th scope="col">Tyre age</th><th scope="col">Conditions</th></tr></thead>
    <tbody>{laps.map(lap=><tr key={lap.lap_number}>
      <td><button className="desk-link" type="button" onClick={()=>onAnalysis?.({lap:`${lap.driver_code}-${lap.lap_number}`,driver:lap.driver_code})}
        disabled={!onAnalysis}>Lap {lap.lap_number}<ArrowUpRight size={13} aria-hidden="true"/></button></td>
      <td>{seconds(lap.lap_time_ms)}{Number.isFinite(lap.lap_time_ms) ? ' s' : ''}</td>
      <td>{hasAge(lap) ? `${lap.tyre_life} laps` : '—'}</td>
      <td>{lap.is_pit_in_lap ? 'Pit in' : lap.is_pit_out_lap ? 'Pit out' :
        lap.lap_number === 1 ? 'Opening lap' : lap.track_status === '1' ? 'Green flag' :
        lap.track_status == null ? 'Unknown' : `Flag code ${lap.track_status}`}</td>
    </tr>)}</tbody>
  </table></div>;
}

function StintExplorer({laps, drivers, preferredDriver, runs, onAnalysis}) {
  const [choice,setChoice] = useState(null);
  const code = runs.has(choice?.driver) ? choice.driver : preferredDriver;
  const available = runs.get(code) ?? [];
  const open = available.find(item=>item.start===choice?.lap) ?? available[0];
  const totalLaps = Math.max(1,...laps.map(lap=>lap.lap_number));
  const selectedLaps = open ? laps.filter(lap=>lap.driver_code===code && lap.lap_number>=open.start && lap.lap_number<=open.end) : [];
  const green = selectedLaps.filter(isGreenPace);
  const pace = summary(green.map(lap=>lap.lap_time_ms));
  const ticks = [...new Set(Array.from({length:5},(_,index)=>Math.round(index*totalLaps/4)))];
  return <div className="tyre-stint-layout">
    <section className="desk-panel tyre-timeline">
      <div className="desk-panel-title"><h2>Field stint timeline</h2><span>{drivers.length} drivers · {totalLaps} recorded laps</span></div>
      <div className="tyre-timeline-legend">{[...compounds,'UNKNOWN'].filter(value=>[...runs.values()].some(driver=>driver.some(run=>knownCompound(run.compound)===value))).map(value=><Compound key={value} value={value}/>)}</div>
      <div className="tyre-timeline-field" aria-label="Choose a recorded stint">
        <div className="tyre-driver-run tyre-ticks" aria-hidden="true"><span>Lap</span><div>
          {ticks.map(mark=><span key={mark} style={{left:`${mark/totalLaps*100}%`}}>{mark}</span>)}
        </div></div>
        {drivers.map(driver=><div className="tyre-driver-run" data-active={driver===code} key={driver}>
          <button type="button" className="tyre-driver-code" aria-pressed={driver===code} onClick={()=>setChoice({driver})}>{driver}</button>
          <div className="tyre-track" role="group" aria-label={`${driver} observed runs`}>
            {(runs.get(driver) ?? []).map(run=>{
              const width = (run.end-run.start+1)/totalLaps*100;
              const label = `${driver} · ${run.compound} · laps ${run.start}–${run.end}`;
              return <button key={run.start} type="button" className="tyre-run" title={label} aria-label={label}
                aria-pressed={driver===code && open?.start===run.start} onClick={()=>setChoice({driver,lap:run.start})}
                style={{left:`${(run.start-1)/totalLaps*100}%`,width:`${width}%`,'--tyre':compoundColors[knownCompound(run.compound)]}}>
                {width>=7 && run.end-run.start+1}
              </button>;
            })}
          </div>
        </div>)}
      </div>
      <Reason>Each band follows consecutive archived lap records. Empty spaces indicate missing laps. The archive can split one stint into several bands when records are missing.</Reason>
    </section>
    <section className="desk-panel tyre-lap-evidence">
      <div className="desk-panel-title"><h2>{open ? `${code} · Laps ${open.start}–${open.end}` : 'Stint evidence'}</h2>{open && <Compound value={open.compound}/>}</div>
      <div className="tyre-fieldbar"><DriverSelect label="Driver" value={code} drivers={drivers} onChange={driver=>setChoice({driver})}/>
        <label className="tyre-field">Stint band<select value={open?.start??''} onChange={event=>setChoice({driver:code,lap:Number(event.currentTarget.value)})}>
          {available.map(run=><option key={run.start} value={run.start}>Laps {run.start}–{run.end} · {run.compound}</option>)}
        </select></label></div>
      <dl className="tyre-metrics">
        <div><dt>Recorded laps</dt><dd>{selectedLaps.length}</dd></div>
        <div><dt>Eligible pace laps</dt><dd>{green.length}</dd></div>
        <div><dt>Median green pace</dt><dd>{seconds(pace.median)}{pace.n ? ' s' : ''}</dd></div>
      </dl>
      <LapTable laps={selectedLaps} onAnalysis={onAnalysis}/>
    </section>
  </div>;
}

function Distribution({rows, selected, onSelect}) {
  const measured = rows.filter(row=>row.n>0);
  if (!measured.length) return <Empty>No eligible green laps for this set of filters.</Empty>;
  const minimum = Math.min(...measured.map(row=>row.min));
  const maximum = Math.max(...measured.map(row=>row.max));
  const unit = 1000;
  const first = Math.floor(minimum/unit)*unit;
  const last = Math.max(first+unit,Math.ceil(maximum/unit)*unit);
  const placement = val => (val-first)/(last-first)*100;
  return <div className="tyre-distribution" role="group" aria-label="Recorded lap time distributions by compound">
    <div className="tyre-dist-axis" aria-hidden="true"><span>Lap time</span><div>
      {Array.from({length:5},(_,i)=><span key={i} style={{left:`${i*25}%`}}>{seconds(first+(last-first)*i/4,1)} s</span>)}
    </div><span>Laps</span></div>
    {measured.map(row=><button key={row.compound} onClick={()=>onSelect(row.compound)} aria-pressed={selected===row.compound}
      aria-label={`${row.compound}, ${row.n} laps, median ${seconds(row.median)} seconds`}
      type="button" className="tyre-dist-row" style={{'--tyre':compoundColors[row.compound]}}>
      <Compound value={row.compound}/>
      <span className="tyre-dist-plot" aria-hidden="true">
        <i className="tyre-dist-range" style={{left:`${placement(row.min)}%`,width:`${placement(row.max)-placement(row.min)}%`}}/>
        <i className="tyre-dist-box" style={{left:`${placement(row.lower)}%`,width:`${placement(row.upper)-placement(row.lower)}%`}}/>
        <i className="tyre-dist-median" style={{left:`${placement(row.median)}%`}}/>
      </span>
      <strong>{row.n}</strong>
    </button>)}
  </div>;
}

function CompoundComparison({laps,drivers}) {
  const [driver,setDriver] = useState('');
  const [choice,setChoice] = useState('');
  const [band,setBand] = useState('all');
  const eligible = useMemo(()=>laps.filter(lap=>isGreenPace(lap) && hasAge(lap) && compounds.includes(lap.compound)),[laps]);
  const windows = {all:[0,Infinity], young:[0,9], middle:[10,19], old:[20,Infinity]};
  const [low,high] = windows[band];
  const cohort = eligible.filter(lap=>(!driver || lap.driver_code===driver) && lap.tyre_life>=low && lap.tyre_life<=high);
  const rows = compounds.map(compound=>({compound,...summary(cohort.filter(lap=>lap.compound===compound).map(lap=>lap.lap_time_ms))}));
  const selected = rows.some(row=>row.n>0 && row.compound===choice) ? choice : rows.find(row=>row.n>0)?.compound;
  const selectedLaps = cohort.filter(lap=>lap.compound===selected);
  const driverBreakdown = drivers.map(code=>({code,...summary(selectedLaps.filter(lap=>lap.driver_code===code).map(lap=>lap.lap_time_ms))})).filter(row=>row.n>0);
  return <>
    <section className="tyre-toolbar" aria-label="Comparison filters">
      <DriverSelect label="Driver cohort" value={driver} drivers={drivers} onChange={setDriver} emptyLabel="All drivers"/>
      <label className="tyre-field">Recorded tyre age<select value={band} onChange={event=>setBand(event.currentTarget.value)}>
        <option value="all">Any recorded age</option><option value="young">0–9 laps</option>
        <option value="middle">10–19 laps</option><option value="old">20+ laps</option>
      </select></label>
      <p><strong>{cohort.length}</strong> eligible lap records</p>
    </section>
    <div className="tyre-stint-layout tyre-compound-layout">
      <section className="desk-panel">
        <div className="desk-panel-title"><h2>Recorded lap time distribution</h2><span>Green laps</span></div>
        <Distribution rows={rows} selected={selected} onSelect={setChoice}/>
        {cohort.length > 0 && <Reason>The filled interval spans the 25th–75th percentiles. The dark mark is the median and the thin line spans the observed range.</Reason>}
      </section>
      <section className="desk-panel">
        <div className="desk-panel-title"><h2>Driver contributions</h2>{selected && <Compound value={selected}/>}</div>
        {driverBreakdown.length ? <div className="desk-table-scroll tyre-lap-table"><table className="desk-table">
          <caption className="tyre-sr-only">Green lap sample size and median time by driver</caption>
          <thead><tr><th scope="col">Driver</th><th scope="col">Laps</th><th scope="col">Median time</th></tr></thead>
          <tbody>{driverBreakdown.map(row=><tr key={row.code}><td>{row.code}</td><td>{row.n}</td><td>{seconds(row.median)} s</td></tr>)}</tbody>
        </table></div> : <Empty>Change the filters to inspect driver contributions.</Empty>}
      </section>
    </div>
    <Reason>Includes green laps after lap one with explicit non-pit status, recorded tyre age and a known compound. Driver mix, fuel, traffic and track evolution can shift lap times. These are descriptive distributions.</Reason>
  </>;
}

function RunSelect({label, code, run, drivers, runs, setCode, setRun, optional}) {
  const options = (runs.get(code) ?? []).filter(item=>compounds.includes(item.compound) && Number.isInteger(item.stint));
  return <div className="tyre-series">
    <DriverSelect label={label} value={code} drivers={drivers} onChange={setCode} emptyLabel={optional ? 'No comparison' : undefined}/>
    {code && <label className="tyre-field">{label} run<select value={run?.start ?? ''} onChange={event=>setRun(Number(event.currentTarget.value))}>
      {!options.length && <option value="">No identified run</option>}
      {options.map(item=><option key={item.start} value={item.start}>{item.compound} · Laps {item.start}–{item.end}</option>)}
    </select></label>}
  </div>;
}

function runSeries(laps, code, run, color) {
  if (!run) return null;
  const all = laps.filter(lap=>lap.driver_code===code && lap.lap_number>=run.start && lap.lap_number<=run.end);
  const clean = all.filter(lap=>isGreenPace(lap) && hasAge(lap));
  const baseline = clean.length>=3 ? summary(clean.slice(0,3).map(lap=>lap.lap_time_ms)).median : null;
  const points = baseline === null ? [] : clean.map(lap=>({age:lap.tyre_life,lap:lap.lap_number,delta:lap.lap_time_ms-baseline}));
  const steps = points.slice(1).flatMap((point,index)=>{
    const previous = points[index];
    return point.lap===previous.lap+1 && point.age===previous.age+1 ? [point.delta-previous.delta] : [];
  });
  return {code,run,color,points,baseline,clean:clean.length,recorded:all.length,medianStep:summary(steps).median,steps:steps.length};
}

function DegradationChart({series, onPick, pickedAge}) {
  const titleId = useId();
  const available = series.filter(item=>item.points.length);
  if (!available.length) return <Empty>Three eligible green laps with recorded tyre age are needed to plot a run.</Empty>;
  const points = available.flatMap(item=>item.points);
  const firstAge = Math.min(...points.map(point=>point.age));
  const lastAge = Math.max(firstAge+1,...points.map(point=>point.age));
  const maxDelta = Math.max(100, ...points.map(point=>Math.abs(point.delta)));
  const ceiling = Math.ceil(maxDelta/250)*250;
  const left = 79, top = 26, width = 666, height = 243;
  const x = age => left+(age-firstAge)/(lastAge-firstAge)*width;
  const y = delta => top+(ceiling-delta)/(2*ceiling)*height;
  const ticks = [...new Set(Array.from({length:7},(_,index)=>Math.round(firstAge+(lastAge-firstAge)*index/6)))];
  return <div className="tyre-trend">
    <svg viewBox="0 0 774 319" role="img" aria-labelledby={titleId}>
      <title id={titleId}>Observed lap time change by recorded tyre age against each run’s own green lap baseline</title>
      {[-ceiling,-ceiling/2,0,ceiling/2,ceiling].map(delta=><g key={delta}>
        <line x1={left} x2={left+width} y1={y(delta)} y2={y(delta)} className={delta ? 'tyre-chart-rule' : 'tyre-chart-zero'}/>
        <text x={left-9} y={y(delta)+4} textAnchor="end">{(delta/1000).toFixed(2)} s</text>
      </g>)}
      {ticks.map(age=><g key={age}>
        <line x1={x(age)} x2={x(age)} y1={top} y2={top+height} className="tyre-chart-rule"/>
        <text x={x(age)} y={top+height+19} textAnchor="middle">{age}</text>
      </g>)}
      <text x={left+width/2} y={310} textAnchor="middle">Recorded tyre age (laps)</text>
      {Number.isFinite(pickedAge) && pickedAge>=firstAge && pickedAge<=lastAge &&
        <line x1={x(pickedAge)} x2={x(pickedAge)} y1={top} y2={top+height} className="tyre-chart-focus"/>}
      {available.map((item,index)=>{
        const path = item.points.map((point,i)=>{
          const previous = item.points[i-1];
          return `${previous && point.lap===previous.lap+1 && point.age===previous.age+1 ? 'L' : 'M'}${x(point.age)},${y(point.delta)}`;
        }).join(' ');
        return <g key={index} style={{color:item.color}}>
          <path d={path} stroke="currentColor" fill="none" strokeWidth="2" strokeDasharray={index ? '5 3' : undefined} vectorEffect="non-scaling-stroke"/>
          {item.points.map(point=><circle key={point.lap} cx={x(point.age)} cy={y(point.delta)}
            r={point.age===pickedAge ? 5 : 3} fill="currentColor" onClick={()=>onPick(point.age)}>
            <title>{item.code} lap {point.lap} · tyre age {point.age} · {signedSeconds(point.delta)} s</title>
          </circle>)}
        </g>;
      })}
    </svg>
  </div>;
}

function Degradation({laps,drivers,preferredDriver,runs,onAnalysis}) {
  const [primary,setPrimary] = useState(preferredDriver);
  const [secondary,setSecondary] = useState('');
  const [runA,setRunA] = useState(null);
  const [runB,setRunB] = useState(null);
  const [age,setAge] = useState(null);
  const resolveRun = (code, start, excludedStart) => {
    const options = (runs.get(code) ?? []).filter(item=>compounds.includes(item.compound) && Number.isInteger(item.stint));
    return options.find(item=>item.start===start) ?? options.find(item=>item.start!==excludedStart) ?? options[0];
  };
  const driverA = drivers.includes(primary) ? primary : preferredDriver;
  const driverB = drivers.includes(secondary) ? secondary : '';
  const first = resolveRun(driverA,runA);
  const second = driverB ? resolveRun(driverB,runB,driverA===driverB ? first?.start : undefined) : null;
  const series = [runSeries(laps,driverA,first,seriesColors[0]),runSeries(laps,driverB,second,seriesColors[1])].filter(Boolean);
  const ages = [...new Set(series.flatMap(item=>item.points.map(point=>point.age)))].sort((a,b)=>a-b);
  const activeAge = ages.includes(age) ? age : ages[0];
  return <>
    <div className="tyre-toolbar">
      <RunSelect label="Reference driver" code={driverA} run={first} drivers={drivers} runs={runs}
        setCode={code=>{setPrimary(code);setRunA(null);setAge(null);}} setRun={lap=>{setRunA(lap);setAge(null);}}/>
      <RunSelect label="Comparison driver" code={driverB} run={second} drivers={drivers} runs={runs} optional
        setCode={code=>{setSecondary(code);setRunB(null);setAge(null);}} setRun={lap=>{setRunB(lap);setAge(null);}}/>
    </div>
    <section className="desk-panel">
      <div className="desk-panel-title"><h2>Observed pace change through a stint</h2><span>Seconds relative to each run’s starting pace</span></div>
      <div className="tyre-series-keys">{series.map((item,index)=><span key={index} style={{'--trace':item.color}}>
        <i aria-hidden="true"/>{item.code} · {item.run.compound} · laps {item.run.start}–{item.run.end}
      </span>)}</div>
      <DegradationChart series={series} pickedAge={activeAge} onPick={setAge}/>
      {ages.length>0 && <div className="tyre-age-readout">
        <label className="tyre-field">Inspect recorded tyre age<select value={activeAge} onChange={event=>setAge(Number(event.currentTarget.value))}>
          {ages.map(age=><option key={age} value={age}>{age} laps</option>)}
        </select></label>
        {series.map((item,index)=>{
          const rows = item.points.filter(point=>point.age===activeAge);
          return <div key={index} style={{'--trace':item.color}}>
            <strong>{item.code}</strong>
            {rows.length ? rows.map(row=><button className="desk-link" key={row.lap} disabled={!onAnalysis}
              onClick={()=>onAnalysis?.({lap:`${item.code}-${row.lap}`,driver:item.code})}>
              Lap {row.lap} · {signedSeconds(row.delta)} s<ArrowUpRight size={13}/>
            </button>) : <span>No sample at this age</span>}
          </div>;
        })}
      </div>}
    </section>
    {series.length>0 && <section className="desk-panel">
      <div className="desk-panel-title"><h2>Run evidence</h2></div>
      <div className="desk-table-scroll"><table className="desk-table">
        <caption className="tyre-sr-only">Recorded lap metrics for each selected stint</caption>
        <thead><tr><th scope="col">Run</th><th scope="col">Eligible / recorded</th><th scope="col">Baseline</th>
          <th scope="col">Median change per adjacent age step</th><th scope="col">Adjacent steps</th></tr></thead>
        <tbody>{series.map((item,index)=><tr key={index}><td>{item.code} · {item.run.compound} · L{item.run.start}–{item.run.end}</td>
          <td>{item.clean} / {item.recorded}</td><td>{item.baseline===null ? '—' : `${seconds(item.baseline)} s`}</td>
          <td>{item.medianStep===null ? '—' : `${signedSeconds(item.medianStep)} s/lap`}</td><td>{item.steps}</td></tr>)}</tbody>
      </table></div>
    </section>}
    <Reason>Baseline is the median of each run’s first three eligible green laps. Lines connect only consecutive race laps whose tyre ages also advance by one. The change reflects pace under observed conditions, including fuel and traffic effects. Tyre-cliff forecasts require separate validated evidence.</Reason>
  </>;
}

export default function TyreIntelligence({race,data,section='stints',driver,onAnalysis}) {
  const laps = useMemo(()=>normalizeLaps(data?.laps ?? []),[data?.laps]);
  const runs = useMemo(()=>tyreRuns(laps),[laps]);
  const drivers = [...new Set([...(data?.results ?? []).map(result=>result.driver_code),...runs.keys()])].filter(code=>runs.has(code));
  const preferredDriver = drivers.includes(driver) ? driver : drivers[0];
  const selected = Object.hasOwn(labTitles,section) ? section : 'stints';
  return <div className="tyre-lab">
    <ViewTitle title={labTitles[selected]} tag="Historical tyre observations">{race?.name ?? 'Race'} · {race?.season ?? 'Archive'}</ViewTitle>
    {!drivers.length ? <Empty>There are no archived lap and tyre records in this race.</Empty>
      : selected==='compounds' ? <CompoundComparison laps={laps} drivers={drivers}/>
      : selected==='degradation' ? <Degradation key={`${race?.season}-${race?.round_number}-${preferredDriver}`} laps={laps} drivers={drivers} preferredDriver={preferredDriver} runs={runs} onAnalysis={onAnalysis}/>
      : <StintExplorer laps={laps} drivers={drivers} preferredDriver={preferredDriver} runs={runs} onAnalysis={onAnalysis}/>}
  </div>;
}
