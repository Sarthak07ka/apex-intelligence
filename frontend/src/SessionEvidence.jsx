import React,{useId,useMemo,useState} from 'react';
import {ArrowUpRight} from 'lucide-react';
import {Empty,ViewTitle} from './WorkstationViews.jsx';
import {GuideButton,useIntelligence} from './IntelligenceGuide.jsx';
import {racePath,useWorkstation} from './WorkstationData.js';
import './session-evidence.css';

const segments = ['q1_ms','q2_ms','q3_ms'];
const timed = value=>Number.isFinite(value)&&value>0;
const seconds = value=>timed(value) ? (value/1000).toFixed(3)+' s' : '—';
const sessionTime = value=>{
  const rounded=Math.trunc(Math.abs(value));
  return `${value<0?'−':''}${Math.floor(rounded/60)}:${String(rounded%60).padStart(2,'0')}`;
};

function Qualifying({race}) {
  const [segment,setSegment] = useState('q3_ms');
  const root = racePath(race);
  const {data,error} = useWorkstation(root&&root+'/qualifying');
  const eligible = data?.rows.filter(row=>timed(row[segment])) ?? [];
  const best = eligible.length ? Math.min(...eligible.map(row=>row[segment])) : null;
  const maxGap = eligible.length ? Math.max(1,...eligible.map(row=>row[segment]-best)) : 1;
  return <>
    <ViewTitle title="Qualifying" tag="Archived classification">{race.name} · {race.season}</ViewTitle>
    <section className="desk-panel session-evidence">
      <div className="desk-panel-title"><h2>Qualifying times by segment</h2><GuideButton compact topic="qualifying">Read the gaps</GuideButton></div>
      {data?.rows.length ? <>
        <div className="session-evidence-controls">
          <label>Qualifying segment<select value={segment} onChange={event=>setSegment(event.target.value)}>
            {segments.map((key,index)=><option key={key} value={key}>Q{index+1}</option>)}
          </select></label>
          <span>{eligible.length} timed of {data.rows.length} result records</span>
        </div>
        <div className="desk-table-scroll"><table className="desk-table">
          <thead><tr><th>Position</th><th>Driver</th><th>Constructor</th>
            {segments.map((key,index)=><th scope="col" key={key}>Q{index+1}</th>)}<th>Gap in selected segment</th></tr></thead>
          <tbody>{data.rows.map((row,index)=>{
            const gap = best!==null && timed(row[segment]) ? row[segment]-best : null;
            return <tr key={row.driver_code ?? index}><td>{row.position ?? '—'}</td>
              <th scope="row">{row.driver_name || row.driver_code || 'Unavailable'}</th><td>{row.constructor_name || '—'}</td>
              {segments.map(key=><td key={key}>{seconds(row[key])}</td>)}
              <td>{gap===null ? '—' : <div className="session-gap" aria-label={gap===0?'Fastest recorded':`+${(gap/1000).toFixed(3)} seconds`}>
                <i aria-hidden="true" style={{width:`${100*gap/maxGap}%`}}/><span>{gap===0?'Fastest':`+${(gap/1000).toFixed(3)} s`}</span></div>}</td></tr>;
          })}</tbody>
        </table></div>
        <p className="desk-footnote">Sources in this classification {Array.from(new Set(data.rows.map(row=>row.source).filter(Boolean))).join(', ') || 'unavailable'}. {
          data.telemetry_available ? 'A qualifying telemetry partition is available.' : 'Qualifying telemetry is unavailable in this snapshot.'}</p>
      </> : <Empty error={error}>{data?'No qualifying classifications are available.':'Loading qualifying results…'}</Empty>}
    </section>
  </>;
}

const channels = {track_temp_c:['Track temperature','°C'],air_temp_c:['Air temperature','°C'],humidity_pct:['Humidity','%']};

function Conditions({race,onReplay}) {
  const {mode} = useIntelligence();
  const [channel,setChannel] = useState('track_temp_c');
  const [picked,setPicked] = useState(null);
  const id = useId();
  const root = racePath(race);
  const {data,error} = useWorkstation(root&&root+'/conditions');
  const points = useMemo(()=>data?.rows.map((row,index)=>({...row,index})).filter(row=>Number.isFinite(row[channel])) ?? [],
    [data,channel]);
  const selected = points.find(row=>row.index===picked) ?? points[0];
  const values = points.map(row=>row[channel]);
  const visibleLow = points.length ? Math.floor(Math.min(...values)) : 0;
  const visibleHigh = points.length ? Math.max(visibleLow+1,Math.ceil(Math.max(...values))) : 1;
  const t0 = points[0]?.event_time_s ?? 0;
  const t1 = Math.max(t0+1,points.at(-1)?.event_time_s ?? 1);
  const x = time=>49+(time-t0)*647/(t1-t0);
  const y = value=>166-(value-visibleLow)*143/(visibleHigh-visibleLow);
  const [label,unit] = channels[channel];
  const rainCount = data?.rows.filter(row=>row.rainfall===true).length;
  const rainKnown = data?.rows.filter(row=>typeof row.rainfall==='boolean').length;
  return <>
    <ViewTitle title="Race conditions" tag="Recorded weather">{race.name} · {race.season}</ViewTitle>
    <section className="desk-panel session-evidence">
      <div className="desk-panel-title"><h2>Weather by session time</h2><GuideButton compact topic="weather">Read the observations</GuideButton></div>
      <div className="session-evidence-controls">
        <label>Weather measurement<select value={channel} onChange={event=>{setChannel(event.target.value);setPicked(null);}}>
          {Object.entries(channels).map(([name,[label]])=><option key={name} value={name}>{label}</option>)}
        </select></label>
        {data && <span>{points.length} measurements · {rainKnown ? `${rainCount} of ${rainKnown} known rain flags true` : 'Rain flag unavailable'}</span>}
      </div>
      {points.length ? <>
        <svg viewBox="0 0 735 218" role="img" className="weather-plot" aria-labelledby={id}>
          <title id={id}>{label} in {unit} over the session. Each dot is an archived observation.</title>
          {[visibleLow,(visibleLow+visibleHigh)/2,visibleHigh].map(tick=><g key={tick}>
            <line x1="49" x2="696" y1={y(tick)} y2={y(tick)}/><text x="44" y={y(tick)+4} textAnchor="end">{tick} {unit}</text></g>)}
          {[0,.25,.5,.75,1].map((part,index)=>{
            const tick=t0+(t1-t0)*part;
            return <text key={part} x={x(tick)} y="189" textAnchor={index===0?'start':index===4?'end':'middle'}>{sessionTime(tick)}</text>;
          })}
          <text x="372" y="207" textAnchor="middle">Session elapsed (min:sec)</text>
          {points.map(row=><circle cx={x(row.event_time_s)} cy={y(row[channel])} r={row.index===selected.index?5.5:3.2}
            key={row.index} className={row.index===selected.index?'is-selected':''} onClick={()=>setPicked(row.index)}>
            <title>{row[channel]} {unit} · {sessionTime(row.event_time_s)}</title>
          </circle>)}
        </svg>
        <div className="session-evidence-controls">
          <label>Inspect weather sample<select value={selected.index} onChange={event=>setPicked(Number(event.target.value))}>
            {points.map(row=><option key={row.index} value={row.index}>{sessionTime(row.event_time_s)} · {row[channel]} {unit}</option>)}
          </select></label>
          <div className="session-measurement"><strong>{selected[channel]} {unit}</strong>
            <span>{selected.rainfall===true?'Rain recorded':selected.rainfall===false?'No rain recorded':'Rain observation unavailable'}</span>
            {mode!=='explorer' && <small>{selected.source || 'Source unavailable'} · {selected.event_time_s.toFixed(2)} s</small>}</div>
          <button className="desk-action" disabled={selected.event_time_s<0} onClick={()=>onReplay({time:selected.event_time_s})}>
            Open replay at this time <ArrowUpRight size={14}/></button>
        </div>
        <p className="desk-footnote">{!data.complete?'Only the first 1,500 source rows are shown. ':''}
          Points show the recorded weather samples. Empty intervals remain unfilled.</p>
      </> : <Empty error={error}>{data?'No archived measurements for this channel.':'Loading weather observations…'}</Empty>}
    </section>
  </>;
}

export default function SessionEvidence({race,kind,onReplay}) {
  if (!race) return <Empty>Select a development race to open this evidence.</Empty>;
  return kind==='qualifying' ? <Qualifying race={race}/> : <Conditions race={race} onReplay={onReplay}/>;
}
