import React, {useState} from 'react';
import {Download, Plus, Play, X} from 'lucide-react';
import {ViewTitle} from './WorkstationViews.jsx';
import {
  assumptionFields, compounds, initialComparison, normalizeComparison, pairedComparison, paretoFrontier,
} from './strategyEnsemble.js';
import './strategy-comparison.css';

const storageKey = 'apex-strategy-comparison-v1';
const colors = {A:'#f2d6b6', B:'#ffa48b', C:'#b4c8ff'};
const names = {SOFT:'Soft', MEDIUM:'Medium', HARD:'Hard'};
const basic = ['horizon','startingAge','greenPitLoss'];
const advanced = ['pitVariation','rejoinChance','rejoinPenalty','warmUpCost','neutralChance','neutralStay',
  'neutralPitFraction','neutralTyreFraction','degVariation','sensitivity'];
const seconds = value => `${value < -.0001 ? '−' : value > .0001 ? '+' : ''}${Math.abs(value).toFixed(2)} s`;
const probability = value => `${(value*100).toFixed(1)}%`;

function readSettings() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    if (saved && ['A','B','C'].includes(saved.reference)) {
      return {settings:normalizeComparison(saved.settings), reference:saved.reference};
    }
  } catch {
    // Unavailable storage affects retention only.
  }
  return {settings:initialComparison(), reference:'A'};
}

function CompoundSelect({label,value,onChange}) {
  return <select aria-label={label} value={value} onChange={event=>onChange(event.target.value)}>
    {compounds.map(compound=><option key={compound} value={compound}>{names[compound]}</option>)}
  </select>;
}

function NumericField({field,value,onChange}) {
  const {label,min,max,step} = assumptionFields[field];
  return <label>{label}<input type="number" min={min} max={max} step={step===1?1:'any'} required value={value}
    onChange={event=>onChange(field,event.target.value)} /></label>;
}

function PlanEditor({plan,horizon,onUpdate}) {
  function updateStop(index,change) {
    onUpdate({...plan,stops:plan.stops.map((stop,i)=>i===index?{...stop,...change}:stop)});
  }
  return <section className="ensemble-plan" style={{'--ensemble-series':colors[plan.id]}} aria-label={`Strategy ${plan.id}`}>
    <div className="ensemble-plan-heading"><span className="ensemble-letter">{plan.id}</span>
      <input aria-label={`Strategy ${plan.id} name`} type="text" maxLength={32} value={plan.label}
        onChange={event=>onUpdate({...plan,label:event.target.value})} />
    </div>
    {plan.stops.length ? <ul>{plan.stops.map((stop,index)=><li key={index}>
      <input type="number" aria-label={`Strategy ${plan.id}, stop ${index+1} lap`} min={1} max={horizon} step={1}
        required value={stop.lap} onChange={event=>updateStop(index,{lap:event.target.value})} />
      <CompoundSelect label={`Strategy ${plan.id}, stop ${index+1} compound`} value={stop.compound}
        onChange={compound=>updateStop(index,{compound})} />
      <button type="button" className="desk-icon ensemble-remove" aria-label={`Remove strategy ${plan.id} stop ${index+1}`}
        onClick={()=>onUpdate({...plan,stops:plan.stops.filter((_,i)=>i!==index)})}><X size={15}/></button>
    </li>)}</ul> : <p className="ensemble-stay">Stay out on the starting set.</p>}
    {plan.stops.length<3 && <button type="button" className="desk-link" onClick={()=>{
      const lap = (Number(plan.stops.at(-1)?.lap) || 0) + 1;
      onUpdate({...plan,stops:[...plan.stops,{lap,compound:'MEDIUM'}]});
    }} disabled={Number(plan.stops.at(-1)?.lap)>=Number(horizon)} aria-label={`Add a pit stop to strategy ${plan.id}`}><Plus size={14}/>Add stop</button>}
  </section>;
}

function cdfPath(values,x,y,lower,upper) {
  const sorted = [...values].sort((a,b)=>a-b);
  let path = `M${x(lower)},${y(0)}`;
  const thin = Math.ceil(sorted.length / 256);
  let pending = 0;
  for (let index=0; index<sorted.length; index++) {
    if (index+1!==sorted.length && sorted[index]===sorted[index+1]) continue;
    pending += 1;
    const tiedMass = index>0 && sorted[index]===sorted[index-1];
    if (pending >= thin || tiedMass || index===sorted.length-1) {
      path += `H${x(sorted[index]).toFixed(2)}V${y((index+1)/sorted.length).toFixed(2)}`;
      pending = 0;
    }
  }
  return `${path}H${x(upper)}`;
}

function Distribution({result}) {
  const width = 658;
  const lower = Math.min(-1,...result.rows.map(row=>row.min));
  const upper = Math.max(1,...result.rows.map(row=>row.max));
  const range = upper-lower;
  const step = Math.pow(10,Math.floor(Math.log10(range/4)));
  const spacing = [1,2,5,10].find(scale=>range/(step*scale)<=6) * step;
  const ticks = [];
  for (let tick = Math.ceil(lower/spacing)*spacing; tick <= upper+1e-9; tick += spacing) ticks.push(tick);
  const x = value=>53+(value-lower)/range*(width-75);
  const y = fraction=>192-fraction*173;
  return <svg className="ensemble-cdf" viewBox={`0 0 ${width} 222`} role="img"
    aria-label="Distribution of paired differences. The horizontal axis is seconds versus the reference. Below zero is faster. The vertical axis is the share of trials at or below the chosen time difference.">
    <rect x="53" y="19" width={x(0)-53} height="173" className="ensemble-faster-area"/>
    {[0,.25,.5,.75,1].map(tick=><g key={tick} className="ensemble-grid">
      <line x1="53" x2={width-22} y1={y(tick)} y2={y(tick)}/><text x="46" y={y(tick)+4} textAnchor="end">{Math.round(tick*100)}%</text>
    </g>)}
    <line x1={x(0)} x2={x(0)} y1="19" y2="192" className="ensemble-zero"/>
    {ticks.map(tick=><g key={tick} className="ensemble-grid">
      <line x1={x(tick)} x2={x(tick)} y1="19" y2="192"/>
      <text x={x(tick)} y="215" textAnchor="middle">{Math.abs(tick)<1e-9?'0':Number(tick.toPrecision(6))} s</text>
    </g>)}
    {result.rows.map(row=><path key={row.id} className="ensemble-series-line" style={{stroke:colors[row.id]}}
      strokeDasharray={row.id===result.reference?'3 4':row.id==='C'?'9 3':undefined} d={cdfPath(row.deltas,x,y,lower,upper)}/>)}
  </svg>;
}

function Results({result, mode, stale}) {
  const ref = result.rows.find(row=>row.id===result.reference);
  const frontier = paretoFrontier(result.rows);
  return <section id="ensemble-results" className="ensemble-results" aria-label="Strategy comparison results">
    <div className="ensemble-results-heading"><div><h2>Simulated time difference</h2>
      <p>Each line shows the share of trials at or below a time difference. Left of zero is faster than {ref.id}.</p></div>
      <span>{result.config.draws.toLocaleString()} paired trials</span></div>
    {stale && <p className="ensemble-stale" role="status">Inputs changed. Run the comparison to update these results.</p>}
    <Distribution result={result}/>
    <div className="ensemble-metrics">{result.rows.map(row=><div className="ensemble-metric" key={row.id} style={{'--ensemble-series':colors[row.id]}}>
      <h3><i aria-hidden="true"/>{row.id} · {row.label}{row.id===result.reference && <small>Reference</small>}</h3>
      <strong>{seconds(row.mean)}</strong>
      <span>Average vs {ref.id}</span>
      {row.id!==result.reference && <span>{probability(row.faster)} faster · {probability(row.tied)} tied</span>}
      <small>Middle 80% · {seconds(row.p10)} to {seconds(row.p90)}</small>
    </div>)}</div>
    {mode!=='explorer' && <div className="ensemble-comparison-detail">
      <div className="desk-table-scroll"><table className="desk-table">
        <caption>Risk and sensitivity across the same trial conditions</caption>
        <thead><tr><th>Strategy</th><th>Slowest 10% mean</th><th>Mean regret</th><th>Pit loss {result.pitCosts[0]} s</th><th>Pit loss {result.pitCosts[2]} s</th>
          {mode==='researcher'&&<th>Mean simulation SE</th>}</tr></thead>
        <tbody>{result.rows.map(row=><tr key={row.id}><td>{row.id} · {row.label}</td><td>{seconds(row.worstTenth)}</td>
          <td>{row.regret.toFixed(2)} s</td><td>{seconds(row.pitMeans[0])}</td>
          <td>{seconds(row.pitMeans[2])}</td>{mode==='researcher'&&<td>{row.monteCarloSE.toFixed(3)} s</td>}</tr>)}</tbody>
      </table></div>
      <p className="desk-footnote">Regret measures the time a strategy loses to the fastest of these three schedules in the same simulation trial. The pit-loss columns show mean differences versus {ref.id} at each changed assumption.</p>
      <p className="desk-footnote ensemble-frontier"><strong>Time and downside trade-off</strong> {frontier.join(' · ')}. This frontier uses average and slowest-tenth differences versus {ref.id}. A schedule stays on it unless another improves one measure without worsening the other.</p>
    </div>}
  </section>;
}

function exportRun(result) {
  const record = {
    evidence:'Hypothetical scenarios under user assumptions',
    units:'Seconds versus the selected reference for paired outcomes',
    lap_convention:'Each pit stop occurs immediately before its numbered modeled lap.',
    version:result.version, reference:result.reference, inputs:result.config,
    green_pit_loss_sensitivity:result.pitCosts,
    scenarios:result.rows,
  };
  const url = URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:'application/json'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'apex-paired-strategy-comparison.json';
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

export default function StrategyComparison({race, mode='explorer'}) {
  const [initial] = useState(readSettings);
  const [settings,setSettings] = useState(initial.settings);
  const [reference,setReference] = useState(initial.reference);
  const [result,setResult] = useState(()=>pairedComparison(initial.settings,initial.reference));
  const [revision,setRevision] = useState(0);
  const [stale,setStale] = useState(false);
  const [error,setError] = useState('');
  function edit(update) {
    setSettings(update);
    setStale(true);
    setError('');
  }
  function updateField(key,value) {
    edit(previous=>({...previous,[key]:value}));
  }
  function run(event) {
    event.preventDefault();
    try {
      const next = pairedComparison(settings,reference);
      setSettings(next.config);
      setResult(next);
      setRevision(previous=>previous+1);
      setStale(false);
      setError('');
      if (window.matchMedia('(max-width:1099px)').matches) {
        requestAnimationFrame(()=>document.getElementById('ensemble-results')?.scrollIntoView({
          behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',
        }));
      }
      try {
        localStorage.setItem(storageKey,JSON.stringify({settings:next.config,reference}));
      } catch {
        // Storage may be disabled, while the comparison is still available.
      }
    } catch (failure) {
      setError(failure.message);
    }
  }
  return <article className="ensemble-workspace">
    <ViewTitle title="Compare pit strategies" tag="Illustrative simulation">
      Test how pit timing, fresh tyres and uncertain race conditions change the same remaining race.
    </ViewTitle>
    <div className="ensemble-layout">
    <Results key={revision} result={result} mode={mode} stale={stale}/>
    <form onSubmit={run} id="ensemble-inputs" className="ensemble-form">
      <section className="ensemble-controls desk-panel">
        <div className="desk-panel-title"><h2>Starting state</h2>
          {race?.name && <span>{race.name} is the archive context</span>}</div>
        <p className="desk-footnote">The settings are scenario assumptions and are shared by all three strategies.</p>
        <div className="ensemble-basic">{basic.map(key=><NumericField key={key} field={key} value={settings[key]} onChange={updateField}/>)}
          <label>Starting compound<CompoundSelect label="Starting compound" value={settings.startingCompound}
            onChange={value=>updateField('startingCompound',value)} /></label>
        </div>
      </section>
      <section className="ensemble-plans" aria-label="Pit schedules">
        <div className="ensemble-plan-intro"><h2>Pit schedules</h2><p>Each stop happens before the numbered lap of this simulation.</p></div>
        <div className="ensemble-plan-grid">{settings.plans.map((plan,index)=><PlanEditor key={plan.id} plan={plan} horizon={settings.horizon}
          onUpdate={next=>edit(previous=>({...previous,plans:previous.plans.map((item,i)=>i===index?next:item)}))} />)}</div>
      </section>
      {mode!=='explorer' && <details className="ensemble-assumptions desk-panel">
        <summary>Traffic, neutralisation and tyre assumptions</summary>
        <p className="desk-footnote">Chances and fractions use a 0–1 scale. A chance of 0.25 means 25%.</p>
        <div className="ensemble-advanced">{advanced.map(key=><NumericField key={key} field={key} value={settings[key]} onChange={updateField}/>)}
          {mode==='researcher'&&['seed','draws'].map(key=><NumericField key={key} field={key} value={settings[key]} onChange={updateField}/>)}
        </div>
        <div className="ensemble-tyres">{compounds.map(compound=><fieldset key={compound}><legend>{names[compound]}</legend>
          {[['offset','Fresh pace offset (s)'],['slope','Age cost per lap (s/lap)']].map(([key,label])=><label key={key}>{label}
            <input aria-label={`${names[compound]} ${label}`} type="number" value={settings.tyres[compound][key]} min={key==='offset'?-5:0}
              max={key==='offset'?5:2} step="any" required onChange={event=>{
                const value = event.target.value;
                edit(previous=>({...previous,tyres:{...previous.tyres,[compound]:{...previous.tyres[compound],[key]:value}}}));
              }}/></label>)}
        </fieldset>)}</div>
      </details>}
      <div className="ensemble-action">
        <label>Comparison reference<select value={reference} onChange={event=>{setReference(event.target.value);setStale(true);}}>
          {settings.plans.map(plan=><option key={plan.id} value={plan.id}>{plan.id} · {plan.label}</option>)}
        </select></label>
        <button className="desk-action" type="submit"><Play size={14}/>Run comparison</button>
        {mode==='researcher'&&<button className="desk-link" type="button" onClick={()=>exportRun(result)}><Download size={15}/>Export displayed run</button>}
      </div>
      {error&&<p role="alert" className="ensemble-error">{error}</p>}
    </form>
    <details className="ensemble-method desk-panel"><summary>How to read this simulation</summary>
      <p>Each trial gives every schedule the same neutralisation path, degradation shock, and lap-level pit and traffic draws. The lines compare elapsed-time differences within the same trial. A middle-80% range contains the middle eight out of ten modeled differences.</p>
      <p>Compound pace starts from a fresh-tyre offset and changes linearly with tyre age under the shared degradation multiplier. A two-lap rejoin penalty can occur on green-flag stops. The first green lap on a new tyre set may incur a warm-up cost. Neutralised laps use a lower tyre-pace multiplier and pit-loss factor.</p>
      <p>The distributions are conditional on the displayed assumptions. Opponent reactions, race order, regulations and stint constraints require separate models. More trials reduce sampling error. Assumption uncertainty is a separate source of error.</p>
      <dl className="ensemble-provenance">
        <div><dt>Model</dt><dd>{result.version}</dd></div>
        <div><dt>Seed</dt><dd>{result.config.seed}</dd></div>
        <div><dt>Neutralisation start / continuation</dt><dd>{probability(result.config.neutralChance)} / {probability(result.config.neutralStay)}</dd></div>
        <div><dt>Green rejoin traffic chance</dt><dd>{probability(result.config.rejoinChance)}</dd></div>
        <div><dt>Neutralised pit loss</dt><dd>{probability(result.config.neutralPitFraction)} of green</dd></div>
      </dl>
      {mode==='researcher'&&<p>The intervals describe simulated outcome variation. The standard error uses the sample standard deviation of paired differences divided by the square root of the trial count.</p>}
    </details>
    </div>
  </article>;
}
