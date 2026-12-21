import React,{useState} from 'react';
import {ArrowUpRight} from 'lucide-react';
import {Empty,ViewTitle} from './WorkstationViews.jsx';
import {GuideButton,useIntelligence} from './IntelligenceGuide.jsx';
import {useWorkstation} from './WorkstationData.js';
import './session-evidence.css';

export default function OriginCoverage({race,onRace}) {
  const {mode} = useIntelligence();
  const [season,setSeason] = useState(race?.season>=2022 && race?.season<=2024?race.season:2024);
  const {data,error} = useWorkstation(`/research/origin-coverage?season=${season}`);
  const counts = data?.races.reduce((totals,row)=>({
    catalogued:totals.catalogued+Boolean(row.counts),
    passes:totals.passes+(row.counts?.converted ?? 0),
    defences:totals.defences+((row.counts?.resolved ?? 0)-(row.counts?.converted ?? 0)),
    mappedPasses:totals.mappedPasses+(row.counts?.converted_with_origin ?? 0),
    mappedDefences:totals.mappedDefences+(row.counts?.defended_with_origin ?? 0),
    assigned:totals.assigned+(row.counts?.with_origin ?? 0),
    encountered:totals.encountered+(row.counts?.encountered ?? 0),
  }),{catalogued:0,assigned:0,encountered:0,passes:0,defences:0,mappedPasses:0,mappedDefences:0});
  const percent = (numerator,denominator) => denominator ? `${(100*numerator/denominator).toFixed(1)}%` : 'Unavailable';
  return <>
    <ViewTitle title="Encounter origin coverage" tag="Descriptive research">How often the detector stored a corner of origin</ViewTitle>
    <section className="desk-panel session-evidence">
      <div className="desk-panel-title"><h2>Recorded origin assignments</h2><GuideButton compact topic="corner">Read the assignments</GuideButton></div>
      <div className="session-evidence-controls">
        <label>Study season<select value={season} onChange={event=>setSeason(Number(event.target.value))}>
          {[2022,2023,2024].map(year=><option key={year}>{year}</option>)}
        </select></label>
        {counts && <span>{counts.assigned.toLocaleString()} of {counts.encountered.toLocaleString()} stored encounters have an origin marker
          {' '}· {counts.catalogued} of {data.races.length} races have detector records</span>}
      </div>
      {mode!=='explorer' && counts && <p className="desk-footnote">Origin recorded for {counts.mappedPasses} of {counts.passes} detector passes and {counts.mappedDefences} of {counts.defences} retained positions. Different coverage can bias comparisons restricted to mapped records.</p>}
      {mode!=='explorer' && counts && <dl className="desk-facts">
        <div><dt>All resolved detector records</dt><dd>{percent(counts.passes,counts.passes+counts.defences)}</dd></div>
        <div><dt>Resolved records with an origin</dt><dd>{percent(counts.mappedPasses,counts.mappedPasses+counts.mappedDefences)}</dd></div>
      </dl>}
      {data?.races.length ? <div className="desk-table-scroll"><table className="desk-table">
        <thead><tr><th>Race</th><th>Encounters with an origin</th><th>Layout availability</th>
          {mode!=='explorer' && <th>Passes / resolved detector records</th>}</tr></thead>
        <tbody>{data.races.map(row=><tr key={row.round_number}>
          <td><button type="button" className="desk-link" onClick={()=>onRace(season,row.round_number)}>{row.name}<ArrowUpRight size={12}/></button></td>
          <td>{row.counts ? <div className="session-gap">
            <i aria-hidden="true" style={{width:`${100*row.counts.with_origin/row.counts.encountered}%`}}/>
            <span>{row.counts.with_origin} / {row.counts.encountered}</span></div> : 'Detector records unavailable'}</td>
          <td>{row.has_layout?'Registered':'Unavailable'}</td>
          {mode!=='explorer' && <td>{row.counts?.resolved ? `${row.counts.converted} / ${row.counts.resolved}` : 'Unavailable'}</td>}
        </tr>)}</tbody>
      </table></div> : <Empty error={error}>{data?'No races in this study season.':'Reading the development archive…'}</Empty>}
      <p className="desk-footnote">Origin assignment coverage is separate from the existence of a layout or verification of the assigned corner. Missing assignment does not imply no overtaking opportunity. The study uses 2022–2024 detector records.</p>
    </section>
  </>;
}
