import React,{useState} from 'react';
import {ArrowUpRight} from 'lucide-react';
import {Empty,ViewTitle} from './WorkstationViews.jsx';
import {useWorkstation} from './WorkstationData.js';
import './scientific-evidence.css';

function Errors({rows,unit}) {
  const maximum = Math.max(...rows.map(row=>row[1]));
  return <div className="scientific-errors" aria-label={`Benchmark error in ${unit}. Lower values indicate smaller error.`}>
    {rows.map(([label,value],index)=><div key={label}>
      <span>{label}</span><span className="scientific-bar" aria-hidden="true">
        <i className={index===0?'scientific-model':''} style={{width:`${maximum>0?value/maximum*100:0}%`}}/>
      </span><strong>{value.toFixed(3)} {unit}</strong>
    </div>)}
  </div>;
}

function TyreStudy({data,onNavigate}) {
  const report = data.tyre_cliff;
  const result = report.benchmark;
  return <>
    <div className="scientific-readouts">
      <div><span>Observed interval coverage</span><strong>{(result.kalman_pi90_empirical_coverage*100).toFixed(1)}%</strong>
        <small>{(report.target_coverage*100).toFixed(0)}% target</small></div>
      <div><span>Evaluation lap records</span><strong>{result.eval_laps.toLocaleString()}</strong>
        <small>{report.calibration_laps.toLocaleString()} separate calibration scores</small></div>
      <div><span>Promotion decision</span><strong className="scientific-status">{report.decision==='REMAINS_RESEARCH_ONLY'?'Research only':report.decision}</strong>
        <small>Archived 2025 development race stints</small></div>
    </div>
    <section className="desk-panel desk-copy scientific-chart">
      <h2>Lap-time error</h2>
      <Errors rows={[
        ['Conformal state-space model',result.kalman_state_space_mae_s],
        ['Last-lap persistence',result.persistence_baseline_mae_s],
        ['Expanding linear regression',result.expanding_ols_linear_mae_s],
      ]} unit="s"/>
      <p className="desk-footnote">The archived interval coverage was near target. The state-space point estimate still had higher mean absolute error than persistence. This study does not establish the accuracy of individual cliff alerts.</p>
      <button className="desk-link" onClick={()=>onNavigate('tyres','degradation')}>Inspect observed tyre-age traces <ArrowUpRight size={14}/></button>
    </section>
  </>;
}

function PhysicsStudy({data,onExample}) {
  const report = data.vehicle_physics;
  const [metric,setMetric] = useState('specific_power_W_per_kg');
  const result = report.metrics[metric];
  const precise = metric === 'specific_power_W_per_kg' ? 1 : 6;
  const source = /^(\d{4})_R(\d+)_([A-Z0-9]+)_L(\d+)$/.exec(report.sample_lap);
  return <>
    <section className="scientific-readouts">
      <div><span>Single-lap example</span><strong className="scientific-status">{source ? `${source[3]} · Lap ${source[4]}` : report.sample_lap}</strong>
        <small>{source ? `${source[1]} round ${Number(source[2])}` : 'Recorded analysis sample'}</small></div>
      <div><span>Observations in calculation</span><strong>{report.fit_count}</strong><small>from {report.sample_count} lap samples</small></div>
      <div><span>Acceleration error</span><strong>{report.rmse.toFixed(2)}</strong>
        <small>m/s² RMSE · constant-acceleration baseline {report.baseline_rmse.toFixed(2)}</small></div>
    </section>
    <section className="desk-panel desk-copy scientific-chart">
      <label className="scientific-select">Estimated quantity<select value={metric} onChange={event=>setMetric(event.target.value)}>
        <option value="specific_power_W_per_kg">Effective power per mass</option>
        <option value="drag_proxy_inv_m">Drag proxy</option>
      </select></label>
      <div className="scientific-metric"><strong>{result.value.toFixed(precise)} {result.units}</strong>
        <span>Archived 95% interval {result.ci95.map(value=>value.toFixed(precise)).join(' to ')} {result.units}</span></div>
      <p>{result.confounding_note}</p>
      <p className="desk-footnote">The interval describes uncertainty under the fitted assumptions. Grade, wind and deployment were not independently measured, and one selected lap cannot establish fleet-wide vehicle parameters.</p>
      {source && <button className="desk-link" onClick={()=>onExample(Number(source[1]),Number(source[2]),`${source[3]}-${source[4]}`)}>
        Review the archived sample lap <ArrowUpRight size={14}/></button>}
    </section>
  </>;
}

function AttributionStudy({data,onNavigate}) {
  const report = data.driver_constructor;
  const result = report.benchmark;
  return <>
    <section className="scientific-readouts">
      <div><span>Observed driver–race records</span><strong>{report.panel_size.toLocaleString()}</strong><small>{report.train_size} training · {result.test_n} evaluation</small></div>
      <div><span>Disconnected driver–car groups</span><strong>{report.connected_components}</strong><small>Cross-group effects depend on additional assumptions</small></div>
      <div><span>Independent recommendation</span><strong className="scientific-status">{report.independent_decision.replaceAll('_',' ').toLowerCase()}</strong>
        <small>Archived validation framework</small></div>
    </section>
    <section className="desk-panel desk-copy scientific-chart">
      <h2>Race-pace error</h2>
      <Errors rows={[
        ['Hierarchical separation',result.hierarchical_separation_rmse_s],
        ['Raw driver mean',result.raw_driver_mean_baseline_rmse_s],
        ['Car-season only',result.car_season_only_baseline_rmse_s],
      ]} unit="s"/>
      <p>The largest reported driver-effect shift in the prior sensitivity check was {report.prior_sensitivity_s.toFixed(2)} s.</p>
      <p className="desk-footnote">Results are archived development comparisons. No causal driver or constructor ranking can be established across disconnected groups.</p>
      <button className="desk-link" onClick={()=>onNavigate('field','drivers')}>Compare matched laps in the selected race <ArrowUpRight size={14}/></button>
    </section>
  </>;
}

const studies = {
  'tyre-study':['Tyre forecast study',TyreStudy],
  'physics-study':['Vehicle physics evidence',PhysicsStudy],
  'attribution-study':['Driver–constructor separation',AttributionStudy],
};

export default function ScientificEvidence({study,onNavigate,onExample}) {
  const evidence = useWorkstation('/scientific-evidence');
  const [title,Study] = studies[study];
  return <><ViewTitle title={title} tag="Archived research">{evidence.data?.scope}</ViewTitle>
    {evidence.data ? <Study data={evidence.data} onNavigate={onNavigate} onExample={onExample}/>
      : <Empty error={evidence.error}>Loading the development research archive…</Empty>}
  </>;
}
