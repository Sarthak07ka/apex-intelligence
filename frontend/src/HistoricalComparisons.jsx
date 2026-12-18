import React,{useMemo,useState} from 'react';
import {ArrowUpRight} from 'lucide-react';
import {Empty,ViewTitle} from './WorkstationViews.jsx';
import {racePath,useWorkstation} from './WorkstationData.js';
import './historical-comparisons.css';

function getPointGroups(rows,mode) {
  const groups = new Map();
  for (const row of rows) {
    const name = (mode==='driver' ? row.driver_name || row.driver_code : row.constructor_name) || 'Unavailable';
    const key = mode==='driver' ? row.driver_code : name;
    if (!groups.has(key)) groups.set(key,{name,R:0,S:0,seen:{R:0,S:0},missing:0});
    const result = groups.get(key);
    if (Number.isFinite(row.points)) {
      result[row.session_code] += row.points;
      result.seen[row.session_code]++;
    } else result.missing++;
  }
  return [...groups.entries()].sort(([,a],[,b])=>(b.R+b.S)-(a.R+a.S) || a.name.localeCompare(b.name));
}

function ArchivedPoints({race}) {
  const [season,setSeason] = useState(race?.season ?? 2025);
  const [mode,setMode] = useState('driver');
  const {data,error} = useWorkstation(`/research/archived-points/${season}`);
  const rows = data?.rows;
  const groups = useMemo(()=>getPointGroups(rows ?? [],mode),[rows,mode]);
  const sessions = code=>new Set((rows ?? []).filter(row=>row.session_code===code && Number.isFinite(row.points)).map(row=>row.round_number)).size;
  const maximum = Math.max(1,...groups.map(([,row])=>row.R+row.S));
  return <><ViewTitle title="Championship record" tag="Recorded points subtotal">Available race and sprint classifications</ViewTitle>
    <section className="desk-panel">
      <div className="historical-controls">
        <label>Season<select value={season} onChange={event=>setSeason(Number(event.target.value))}>
          {[2022,2023,2024,2025].map(year=><option key={year}>{year}</option>)}
        </select></label>
        <label>Standings view<select value={mode} onChange={event=>setMode(event.target.value)}>
          <option value="driver">Drivers</option><option value="constructor">Constructors</option>
        </select></label>
      </div>
      {rows ? <>
        <div className="historical-summary">{data.catalogued_rounds} calendar rounds · {sessions('R')} with race points · {sessions('S')} with sprint points</div>
        <div className="desk-table-scroll"><table className="desk-table">
          <thead><tr><th>{mode==='driver'?'Driver':'Constructor'}</th><th>Race points</th><th>Sprint points</th>
            <th>Recorded subtotal</th><th>Scored result rows</th><th>Missing points</th></tr></thead>
          <tbody>{groups.map(([key,row])=><tr key={key}>
            <th scope="row">{row.name}</th><td>{row.seen.R?row.R:'—'}</td><td>{row.seen.S?row.S:'—'}</td>
            <td><div className="historical-points"><span>{row.seen.R+row.seen.S?row.R+row.S:'—'}</span>
              {row.R+row.S>0 && <i aria-hidden="true" style={{width:`${(row.R+row.S)/maximum*100}%`}}/>}</div></td>
            <td>{row.seen.R+row.seen.S}</td><td>{row.missing}</td></tr>)}</tbody>
        </table></div>
        {!rows.length && <Empty>No scored result records are available for this season.</Empty>}
        <p className="desk-footnote">These subtotals use the local development archive. Unavailable rounds or sessions, later penalties and championship tie-breaks can change official standings.</p>
      </> : <Empty error={error}>Loading the archived points…</Empty>}
    </section>
  </>;
}

const ageGroups = [
  {id:'all',title:'All tyre ages'},
  {id:'younger',title:'Attacker tyres younger'},
  {id:'same',title:'Same recorded tyre age'},
  {id:'older',title:'Attacker tyres older'},
  {id:'unknown',title:'Tyre age unavailable'},
];
const outcomes = {
  CONVERTED_PASS:'Pass recorded',
  SUCCESSFUL_DEFENCE:'Position retained',
  INTERRUPTED_PIT:'Pit interruption',
  RACE_END_OR_DNF:'Race end or retirement',
};
function ageGroup(row) {
  return !Number.isFinite(row.attacker_tyre_age) || !Number.isFinite(row.defender_tyre_age) ? 'unknown'
    : row.attacker_tyre_age===row.defender_tyre_age ? 'same'
      : row.attacker_tyre_age<row.defender_tyre_age ? 'younger' : 'older';
}

function EncounterTyres({race,onEvent}) {
  const [age,setAge] = useState('all');
  const [compound,setCompound] = useState('all');
  const endpoint = racePath(race);
  const {data,error} = useWorkstation(endpoint && `${endpoint}/tyre-encounters`);
  const rows = data?.rows ?? [];
  const compounds = [...new Set(rows.map(row=>row.attacker_compound).filter(Boolean))].sort();
  const visible = rows.filter(row=>(age==='all' || age===ageGroup(row))
    && (compound==='all' || compound===row.attacker_compound));
  const totals = Object.keys(outcomes).map(key=>[key,visible.filter(row=>row.event_class===key).length]);
  const resolved = totals[0][1]+totals[1][1];
  const known = totals.reduce((sum,[,count])=>sum+count,0);
  if (!race) return <Empty>Select an archived race to examine its recorded encounters.</Empty>;
  return <><ViewTitle title="Tyres & racecraft" tag="Descriptive encounter evidence">{race.name} · {race.season}</ViewTitle>
    <section className="desk-panel">
      <div className="historical-controls">
        <label>Relative tyre age<select value={age} onChange={event=>setAge(event.target.value)}>
          {ageGroups.map(group=><option value={group.id} key={group.id}>{group.title}</option>)}
        </select></label>
        <label>Attacker compound<select value={compound} onChange={event=>setCompound(event.target.value)}>
          <option value="all">All recorded compounds and unknown</option>
          {compounds.map(value=><option key={value}>{value}</option>)}
        </select></label>
      </div>
      {data ? <>
        <div className="historical-summary">{visible.length} of {rows.length} archived encounters · {totals[0][1]} passes among {resolved} resolved
          {resolved>0 && ` (${(100*totals[0][1]/resolved).toFixed(1)}%)`}</div>
        {visible.length>0 ? <>
          <div className="historical-outcomes" aria-label="Encounter outcomes">
            {[...totals,['unknown',visible.length-known]].map(([key,count])=><div key={key}><strong>{count}</strong><span>{outcomes[key] || 'Unclassified'}</span></div>)}
          </div>
          <div className="desk-table-scroll historical-event-table"><table className="desk-table">
            <thead><tr><th>Drivers</th><th>Start lap</th><th>Attacker tyre</th><th>Defender tyre</th><th>Archive outcome</th></tr></thead>
            <tbody>{visible.map(row=><tr key={row.encounter_id}>
              <td><button className="desk-link" onClick={()=>onEvent(row)}>{row.attacker} / {row.defender}<ArrowUpRight size={12}/></button></td>
              <td>{row.lap_start ?? '—'}</td><td>{row.attacker_compound || 'Unknown'} · {row.attacker_tyre_age ?? '—'}</td>
              <td>{row.defender_compound || 'Unknown'} · {row.defender_tyre_age ?? '—'}</td>
              <td>{outcomes[row.event_class] || 'Unclassified'}</td></tr>)}</tbody>
          </table></div>
        </> : <Empty>No archived encounters match these filters.</Empty>}
        <p className="desk-footnote">Conversion is conditional on detector records classified as a pass or defence. The tyre fields are archived start-lap context and no causal tyre advantage is estimated.</p>
      </> : <Empty error={error}>Loading archived tyre context…</Empty>}
    </section>
  </>;
}

export default function HistoricalComparisons({kind,race,onEvent}) {
  return kind==='points' ? <ArchivedPoints race={race}/> : <EncounterTyres race={race} onEvent={onEvent}/>;
}
