import React, {useState} from 'react';
import {
  Activity, ArrowRight, ArrowUpRight, ChevronLeft, ChevronRight, CircleAlert,
  Crosshair, FlaskConical, LockKeyhole,
} from 'lucide-react';
import {racePath, useWorkstation} from './WorkstationData.js';
import './predictive-evidence.css';

const TARGETS = {
  overtake_3laps: {
    title: 'Three-lap overtake', question: 'Will the attacker complete a pass within three laps?',
    report: 'overtake_3laps', metric: 'Brier score', digits: 4,
  },
  next_lap_unconditional_ms: {
    title: 'Next-lap pace', question: 'How long will the next race lap take?',
    report: 'next_lap_time', metric: 'Mean absolute error (s)', digits: 3,
  },
  next_lap_conditional_green_ms: {
    title: 'Green-flag lap pace', question: 'How long will the next lap take under green-flag conditions?',
    report: null, metric: 'Mean absolute error (s)', digits: 3,
  },
  top10_finish: {
    title: 'Top-10 finish', question: 'Will the driver be classified in the top ten?',
    report: 'top10_finish', metric: 'Brier score', digits: 4,
  },
};

const HORIZONS = [
  {id:'corner',title:'Next corner',detail:'Corner-limited passing risk. The V4.1 research design treats pit stops and safety-car interruptions as censoring in the standalone overtake model.'},
  {id:'sector',title:'Next sector',detail:'Sector-limited passing risk. Comparing this with the shorter corner horizon requires matching prediction timestamps and eligible driver pairs.'},
  {id:'lap',title:'Next lap',detail:'Lap-limited passing risk. The horizon represents a passing outcome and is separate from the next-lap duration model.'},
  {id:'three_laps',title:'Next three laps',detail:'The archive contains a single-target development benchmark at this horizon. It reports evaluation scores rather than probabilities for the selected encounter.'},
];

const BASELINE_LABELS = {
  fuel_adjusted_persistence:'Fuel-adjusted persistence',
  expanding_ols_linear:'Expanding OLS',
};

const HEALTH_LABELS = {
  RESEARCH_ONLY:'Research only',
  FAILED_VALIDATION:'Failed validation',
  OPERATIONAL:'Operational',
  INSUFFICIENT_EVIDENCE:'Insufficient evidence',
};
const count = new Intl.NumberFormat('en');
const finite = Number.isFinite;
const number = (value, digits = 3) => finite(value) ? value.toFixed(digits) : '—';
const percent = (value, digits = 1) => finite(value) ? `${(value * 100).toFixed(digits)}%` : '—';
const rows = value => Array.isArray(value) ? value : [];
const words = value => typeof value === 'string' ? value.toLowerCase().replaceAll('_',' ') : 'Unavailable';
const statusText = value => HEALTH_LABELS[value] ?? 'Status unavailable';
const safeCount = value => Number.isSafeInteger(value) && value >= 0 ? count.format(value) : '—';
const archiveDate = value => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(value)
  ? value.slice(0,10) : null;

const titles = {
  overview:['Prediction command','Model readiness and the evidence behind each target'],
  validation:['Model validation','Development benchmark comparisons and calibration'],
  horizons:['Overtake horizons','Research horizons alongside retrospective race encounters'],
};

function Status({state}) {
  return <span className={`pe-status ${state === 'FAILED_VALIDATION' ? 'pe-status-failed' : state === 'RESEARCH_ONLY' ? 'pe-status-research' : ''}`}>
    {statusText(state)}
  </span>;
}

function ArchiveMessage({request,children}) {
  const text = request.error || (request.loading ? 'Reading the evidence archive…' : children);
  return <div className="pe-message" role="status"><CircleAlert size={17} aria-hidden="true"/><span>{text}</span></div>;
}

function Header({section,race}) {
  const [title,subtitle] = titles[section] ?? titles.overview;
  return <header className="pe-title">
    <div><h1>{title}</h1><p>{subtitle}</p></div>
    {section === 'horizons' && race && <span className="pe-race"><Crosshair size={15} aria-hidden="true"/>{race.name} · {race.season}</span>}
  </header>;
}

function ModelList({entries,selected,onSelect}) {
  return <div className="pe-model-list" role="group" aria-label="Model targets">
    {entries.map(([id,model]) => <button key={id} type="button" aria-pressed={selected === id} onClick={() => onSelect(id)}>
      <span><strong>{TARGETS[id]?.title ?? words(id)}</strong><small>{TARGETS[id]?.question ?? 'Registered prediction target'}</small></span>
      <Status state={model?.status}/>
      <ArrowRight size={16} aria-hidden="true"/>
    </button>)}
  </div>;
}

function Overview({registry,entries,selected,onSelect,onNavigate,evidence}) {
  const approval = registry.data?.independent_approval;
  const model = entries.find(([id]) => id === selected)?.[1];
  const target = TARGETS[selected];
  const report = target?.report ? evidence.data?.model_validation?.[target.report] : null;
  const approvedTargets = approval === 'GRANTED' ? entries.filter(([,entry]) => entry?.status === 'OPERATIONAL').length : 0;
  const approvalDisplay = !approval ? 'Approval evidence unavailable' :
    approvedTargets ? `${approvedTargets} approved ${approvedTargets === 1 ? 'target' : 'targets'}` :
    'No operational forecasts';
  return <>
    <section className="pe-banner" aria-label="Independent release gate">
      <div><span><LockKeyhole size={15} aria-hidden="true"/> Independent release gate</span>
        <h2>{approvalDisplay}</h2>
        <p>{!approval ? 'A model registry response is required before operational readiness can be shown.' :
          'Forecast availability depends on the model status and independent approval. Use the archived evidence to evaluate individual targets.'}</p></div>
      <dl>
        <div><dt>Targets in registry</dt><dd>{registry.data ? safeCount(entries.length) : '—'}</dd></div>
        <div><dt>Research only</dt><dd>{registry.data ? safeCount(entries.filter(([,entry]) => entry?.status === 'RESEARCH_ONLY').length) : '—'}</dd></div>
        <div><dt>Failed validation</dt><dd>{registry.data ? safeCount(entries.filter(([,entry]) => entry?.status === 'FAILED_VALIDATION').length) : '—'}</dd></div>
      </dl>
    </section>
    {entries.length ? <div className="pe-dossier">
      <section className="desk-panel">
        <div className="desk-panel-title"><h2>Registered targets</h2><span>Readiness registry</span></div>
        <ModelList {...{entries,selected,onSelect}}/>
      </section>
      <section className="desk-panel pe-detail">
        <div className="desk-panel-title"><h2>Decision record</h2><Status state={model?.status}/></div>
        <div className="pe-detail-body">
          <h3>{target?.title ?? words(selected)}</h3>
          <p>{model?.reason || 'No decision reason is available.'}</p>
          {report && <div className="pe-record-count"><strong>{safeCount(report.test_rows)}</strong> development rows across <strong>{safeCount(report.test_races)}</strong> races</div>}
          <div className="pe-actions">
            {onNavigate && <button className="desk-action" type="button" onClick={() => onNavigate('validation')}>Review benchmarks <ArrowUpRight size={14}/></button>}
            {onNavigate && <button className="desk-link" type="button" onClick={() => onNavigate('horizons')}>Inspect overtake horizons <ArrowUpRight size={14}/></button>}
          </div>
        </div>
      </section>
    </div> : <ArchiveMessage request={registry}>No targets are present in the readiness registry.</ArchiveMessage>}
  </>;
}

function safeIntervals(report) {
  const baseline = report?.baseline_comparisons;
  if (!baseline || Array.isArray(baseline) || typeof baseline !== 'object') return [];
  const comparisons = finite(baseline.mean_improvement) ? [[null,baseline]] : Object.entries(baseline);
  return comparisons.flatMap(([key,value]) => {
    const bounds = rows(value?.improvement_ci95);
    const estimate = value?.mean_improvement;
    if (bounds.length !== 2 || !bounds.every(finite) || !finite(estimate) || bounds[0] > bounds[1]) return [];
    return [{
      key:key ?? 'archive_baseline',
      name:key ? (BASELINE_LABELS[key] ?? words(key)) : 'Archived baseline',
      low:bounds[0], high:bounds[1], estimate,
      model:value.model_mean, baseline:value.baseline_mean,
    }];
  });
}

function IntervalBenchmarks({report,target}) {
  const comparisons = safeIntervals(report);
  if (!comparisons.length) return <p className="pe-muted">No paired baseline intervals are available in this record.</p>;
  const max = Math.max(.00001,...comparisons.flatMap(row=>[row.high,row.low,row.estimate]).map(Math.abs)) * 1.13;
  const location = value => `${50+50*value/max}%`;
  const digits = target?.digits ?? 4;
  return <section className="desk-panel pe-benchmark">
    <div className="desk-panel-title"><h2>Baseline comparison</h2><span>{target?.metric ?? 'Archived metric'}</span></div>
    <div className="pe-benchmark-body">
      <div className="pe-axis-labels"><span>Favours baseline</span><span>No difference</span><span>Favours model</span></div>
      {comparisons.map(row => {
        const positive = row.low > 0;
        const description = `Change ${number(row.estimate,digits)}, 95% interval ${number(row.low,digits)} to ${number(row.high,digits)}`;
        return <div className="pe-benchmark-row" key={row.key}>
          <span className="pe-baseline-name">{row.name}</span>
          <div className="pe-interval" role="img" aria-label={description}>
            <i style={{left:location(row.low),width:`${(row.high-row.low)*50/max}%`}} data-positive={positive}/>
            <b style={{left:location(row.estimate)}} data-positive={positive}/>
          </div>
          <span className="pe-interval-value">{number(row.estimate,digits)} <small>[{number(row.low,digits)}, {number(row.high,digits)}]</small></span>
          <p>Model {number(row.model,digits)} <span>·</span> Baseline {number(row.baseline,digits)}</p>
        </div>;
      })}
      <p className="pe-note">Lower loss is better. Points show baseline loss minus model loss. Lines show the archived race-clustered 95% interval.</p>
    </div>
  </section>;
}

function Calibration({report}) {
  const cal = report?.calibration;
  const interval = cal?.pi90_coverage_audit;
  const coverage = interval?.coverage;
  const bounds = rows(interval?.ci95);
  const hasInterval = bounds.length === 2 && bounds.every(v=>finite(v) && v >= 0 && v <= 1) && bounds[0] <= bounds[1];
  const pos = value => `${Math.max(0,Math.min(1,value))*100}%`;
  const eces = [cal?.ece_model,cal?.ece_baseline];
  return <section className="desk-panel pe-calibration">
    <div className="desk-panel-title"><h2>Calibration</h2><span>Development sample</span></div>
    <div className="pe-detail-body">
      {finite(coverage) ? <>
        <div className="pe-coverage-title"><strong>{percent(coverage)}</strong><span>Observed coverage of nominal 90% intervals</span></div>
        <div className="pe-coverage" role="img" aria-label={`Observed coverage ${percent(coverage)}${hasInterval ? `, 95% interval ${percent(bounds[0])} to ${percent(bounds[1])}` : ''}, nominal target 90%`}>
          {hasInterval && <i style={{left:pos(bounds[0]),width:pos(bounds[1]-bounds[0])}}/>}
          <b style={{left:pos(coverage)}}/>
          <span className="pe-nominal"/>
        </div>
        <div className="pe-coverage-legend"><span>0%</span><span>90% nominal</span><span>100%</span></div>
        <p className="pe-note">{hasInterval ? `95% coverage interval ${percent(bounds[0])}–${percent(bounds[1])}. ` : ''}
          Average interval width {number(cal.mean_pi90_width_s,2)} s.</p>
      </> : eces.some(finite) ? <>
        <div className="pe-ece">
          {['Model','Baseline'].map((label,index) => <div key={label}><span>{label}</span><strong>{percent(eces[index],2)}</strong></div>)}
        </div>
        <p className="pe-note">Expected calibration error in the archived benchmark. Lower values indicate closer agreement between estimated probabilities and observed frequencies.</p>
      </> : <p className="pe-muted">Calibration statistics are unavailable for this target.</p>}
    </div>
  </section>;
}

function Validation({registry,evidence,entries,selected,onSelect}) {
  const target = TARGETS[selected];
  const registered = entries.find(([key]) => key === selected)?.[1];
  const report = target?.report ? evidence.data?.model_validation?.[target.report] : null;
  const recorded = archiveDate(evidence.data?.generated_at_utc);
  return <>
    <div className="pe-validation-head desk-panel">
      <label>Prediction target
        <select value={selected} onChange={event => onSelect(event.currentTarget.value)} disabled={!entries.length}>
          {entries.length ? entries.map(([id]) => <option key={id} value={id}>{TARGETS[id]?.title ?? words(id)}</option>) :
            <option value={selected}>No model targets available</option>}
        </select>
      </label>
      <div><Status state={registered?.status}/><p>{registered?.reason || registry.error || 'Waiting for the readiness registry.'}</p></div>
    </div>
    {report ? <>
      <div className="pe-validation-layout">
        <IntervalBenchmarks {...{report,target}}/>
        <Calibration report={report}/>
      </div>
      <aside className="pe-provenance">
        <FlaskConical size={17} aria-hidden="true"/>
        <div><strong>Archived development evidence</strong>
          <p>{safeCount(report.test_rows)} evaluation rows across {safeCount(report.test_races)} races.
            {evidence.data.validation_scope ? ` ${evidence.data.validation_scope}` : ''}</p>
          {recorded && <p>Report generated <time dateTime={recorded}>{recorded} UTC</time>.</p>}
        </div>
      </aside>
    </> : <section className="desk-panel pe-unavailable">
      <div className="desk-panel-title"><h2>Benchmark archive</h2></div>
      {evidence.loading || evidence.error ? <ArchiveMessage request={evidence}>Benchmark unavailable.</ArchiveMessage> :
        <p className="pe-muted">A separate development benchmark is unavailable for this target. The registry decision remains applicable.</p>}
    </section>}
  </>;
}

const OUTCOME_LABELS = {
  converted_pass:'Pass recorded',
  successful_defence:'Position retained',
  interrupted_pit:'Pit interruption',
  race_end_or_dnf:'Race end or retirement',
};

function EncounterLapSpan({events,picked}) {
  if (!Number.isInteger(picked.lap_start) || !Number.isInteger(picked.lap_end) || picked.lap_end < picked.lap_start) return null;
  const starts = events.map(row => row.lap_start).filter(Number.isInteger);
  const ends = events.map(row => row.lap_end).filter(Number.isInteger);
  const from = Math.min(...starts);
  const to = Math.max(...ends);
  const position = lap => `${100*(lap-from)/(to-from+1)}%`;
  return <div className="pe-span" role="img" aria-label={`Archived encounter starts on lap ${picked.lap_start} and ends on lap ${picked.lap_end}, among records from laps ${from} to ${to} on this page`}>
    <div aria-hidden="true"><span>Archived laps on this page</span><span>Selected encounter</span></div>
    <div className="pe-span-track" aria-hidden="true"><i style={{left:position(picked.lap_start),right:`calc(100% - ${position(picked.lap_end+1)})`}}/></div>
    <div aria-hidden="true"><span>Lap {from}</span><span>Lap {to}</span></div>
  </div>;
}

function EncounterPage({race,onReplay,onAnalysis}) {
  const [offset,setOffset] = useState(0);
  const [pair,setPair] = useState('');
  const [selectedId,setSelectedId] = useState(null);
  const root = racePath(race);
  const request = useWorkstation(root ? `${root}/events/encounters?offset=${offset}` : null);
  const events = rows(request.data?.rows);
  const pairKey = row => row.attacker && row.defender ? `${row.attacker} / ${row.defender}` : 'Drivers unavailable';
  const pairs = [...new Set(events.map(pairKey))].sort();
  const filtered = pair ? events.filter(row => pairKey(row) === pair) : events;
  const picked = filtered.find(row => row.encounter_id === selectedId) ?? filtered[0];
  const outcome = row => OUTCOME_LABELS[row.event_class?.toLowerCase()] ?? (row.event_class ? words(row.event_class) : 'Outcome unavailable');
  function setPage(next) {
    setPair('');setSelectedId(null);setOffset(next);
  }
  const pageFrom = events.length ? offset + 1 : 0;
  return <section className="desk-panel pe-encounters">
    <div className="desk-panel-title"><h2>Encounter archive</h2>
      <span>{root ? `Retrospective evidence · rows ${pageFrom}–${offset+events.length}` : 'Historical race required'}</span></div>
    {!root || request.loading || request.error || !events.length
      ? <ArchiveMessage request={request}>{root ? 'This archive page contains no encounter records.' : 'Choose a historical race to inspect recorded encounters.'}</ArchiveMessage>
      : <div className="pe-encounter-layout">
        <div className="pe-encounter-list">
          <label>Driver pair on this page<select value={pair} onChange={event => {setPair(event.currentTarget.value);setSelectedId(null);}}>
            <option value="">All pairs</option>{pairs.map(value => <option key={value}>{value}</option>)}
          </select></label>
          <div role="group" aria-label="Archived encounters">
            {filtered.map((row,index) => <button type="button" key={row.encounter_id ?? index} aria-pressed={picked === row}
              onClick={() => setSelectedId(row.encounter_id)}>
              <b>{pairKey(row)}</b><span>Lap {row.lap_start ?? '—'}</span><small>{outcome(row)}</small>
            </button>)}
          </div>
        </div>
        {picked && <div className="pe-encounter-detail">
          <span>Attacker / defender</span>
          <h3>{pairKey(picked)}</h3>
          <dl>
            <div><dt>Archived outcome</dt><dd>{outcome(picked)}</dd></div>
            <div><dt>Recorded lap range</dt><dd>{picked.lap_start ?? '—'}–{picked.lap_end ?? '—'}</dd></div>
            <div><dt>Minimum gap</dt><dd>{finite(picked.min_gap_s) ? `${number(picked.min_gap_s,2)} s` : 'Unavailable'}</dd></div>
            <div><dt>Inferred corners</dt><dd>{picked.origin_corner ?? '—'} → {picked.conversion_corner ?? '—'}</dd></div>
          </dl>
          <EncounterLapSpan {...{events,picked}}/>
          <p className="pe-note">This row summarizes a detected encounter after it happened. Its outcome and minimum gap cannot stand in for inputs available at an earlier prediction timestamp.</p>
          <div className="pe-actions">
            {onReplay && finite(picked.event_time_s) && <button className="desk-action" type="button"
              onClick={() => onReplay({time:picked.event_time_s,driver:picked.attacker})}>Open replay <ArrowUpRight size={14}/></button>}
            {onAnalysis && picked.attacker && picked.lap_start && <button className="desk-link" type="button"
              onClick={() => onAnalysis({lap:`${picked.attacker}-${picked.lap_start}`})}>Compare lap <ArrowUpRight size={14}/></button>}
          </div>
        </div>}
      </div>}
    {root && <div className="desk-pagination">
      <button type="button" onClick={() => setPage(Math.max(0,offset-50))} disabled={offset === 0 || request.loading}><ChevronLeft size={14}/>Earlier</button>
      <button type="button" onClick={() => setPage(request.data?.next_offset)} disabled={!finite(request.data?.next_offset) || request.loading}>Later<ChevronRight size={14}/></button>
    </div>}
  </section>;
}

function HorizonView({race,evidence,onReplay,onAnalysis,onNavigate}) {
  const [horizon,setHorizon] = useState('three_laps');
  const selected = HORIZONS.find(item => item.id === horizon);
  const benchmark = evidence.data?.model_validation?.overtake_3laps;
  return <>
    <section className="desk-panel pe-horizons">
      <div className="desk-panel-title"><h2>Research horizons</h2><span>No operational probability series</span></div>
      <div className="pe-horizon-options" role="group" aria-label="Research horizons">
        {HORIZONS.map(item => <button key={item.id} type="button" aria-pressed={horizon === item.id} onClick={() => setHorizon(item.id)}>
          <Activity size={16} aria-hidden="true"/><strong>{item.title}</strong>
        </button>)}
      </div>
      <div className="pe-horizon-info">
        <div><h3>{selected.title}</h3><p>{selected.detail}</p></div>
        {horizon === 'three_laps' && benchmark && <div className="pe-horizon-metric">
          <span>Single-target benchmark Brier score</span>
          <strong>{number(benchmark.baseline_comparisons?.model_mean,4)}</strong>
          {onNavigate && <button className="desk-link" type="button" onClick={() => onNavigate('validation','overtake_3laps')}>Review validation <ArrowUpRight size={13}/></button>}
        </div>}
      </div>
    </section>
    <EncounterPage key={racePath(race)} {...{race,onReplay,onAnalysis}}/>
  </>;
}

export default function PredictiveEvidence({race,section='overview',target='overtake_3laps',onTarget,onNavigate,onReplay,onAnalysis}) {
  const registry = useWorkstation('/readiness');
  const evidence = useWorkstation('/prediction-evidence');
  const entries = Object.entries(registry.data?.models ?? {}).sort(([a],[b]) => {
    const order = Object.keys(TARGETS);
    return (order.includes(a) ? order.indexOf(a) : order.length) - (order.includes(b) ? order.indexOf(b) : order.length);
  });
  const selected = entries.find(([id])=>id === target)?.[0] ?? entries[0]?.[0] ?? target;
  return <article className="pe-workspace">
    <Header {...{section,race}}/>
    {section === 'validation' ? <Validation {...{registry,evidence,entries,selected}} onSelect={onTarget}/>
      : section === 'horizons' ? <HorizonView {...{race,evidence,onReplay,onAnalysis}} onNavigate={onNavigate}/>
      : <Overview {...{registry,entries,selected,evidence}} onSelect={onTarget} onNavigate={onNavigate}/>}
  </article>;
}
