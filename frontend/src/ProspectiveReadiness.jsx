import React from 'react';
import {LockKeyhole} from 'lucide-react';
import {Empty,ViewTitle} from './WorkstationViews.jsx';
import {GuideButton,useIntelligence} from './IntelligenceGuide.jsx';
import {useWorkstation} from './WorkstationData.js';

const names = {'feature-cutoff':'Feature cutoff','forecast-witness':'Forecast witness',
  'outcome-linkage':'Outcome linkage','live-issuer':'Live forecast issuance','acceptance':'Independent acceptance'};
const text = value=>typeof value==='string'?value.toLowerCase().replaceAll('_',' '):'Unavailable';

export default function ProspectiveReadiness() {
  const {mode} = useIntelligence();
  const {data,error} = useWorkstation('/prospective-readiness');
  return <>
    <ViewTitle title="Prospective readiness" tag="Evaluation evidence">A forecast must be frozen before its outcome is known.</ViewTitle>
    {!data ? <Empty error={error}>Loading prospective readiness evidence…</Empty> : <>
      <div className="desk-readiness-feature">
        <LockKeyhole size={26} aria-hidden="true"/>
        <div><h2>{data.effective_status==='FUTURE_EVIDENCE_REQUIRED'?'Awaiting witnessed forecasts':text(data.effective_status)}</h2>
          <p>Historical replay is retrospective. Prospective observation count {data.prospective_sample_count ?? 'unavailable'}.</p></div>
        <GuideButton topic="prospective">How it is verified</GuideButton>
      </div>
      <section className="desk-panel">
        <div className="desk-panel-title"><h2>Evidence checklist</h2><span>Read-only checkpoint</span></div>
        <div className="desk-table-scroll"><table className="desk-table">
          <thead><tr><th>Requirement</th><th>Current state</th><th>Evidence</th></tr></thead>
          <tbody>{data.components.map(row=><tr key={row.id}><th scope="row">{names[row.id] ?? row.id}</th>
            <td>{text(row.state)}</td><td>{row.evidence}</td></tr>)}</tbody>
        </table></div>
        {mode!=='explorer' && <div className="desk-footnote">
          Next-lap development exposure is {text(data.evaluation_access.next_lap_development_set.state)}.
          The V5 development ledger is {text(data.evaluation_access.v5_development_ledger)}.
          Historical independent blindness is {text(data.evaluation_access.historical_independent_blindness)}.
        </div>}
      </section>
    </>}
  </>;
}
