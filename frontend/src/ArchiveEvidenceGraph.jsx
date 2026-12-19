import React, {useId, useState} from 'react';
import {CircleDot, GitBranch} from 'lucide-react';
import {eventLabel} from './raceNarrative.js';
import './archive-evidence.css';

const STAGE_NAMES = {
  OPPORTUNITY_ORIGIN:'Opportunity origin estimate',
  CLOSING_PHASE:'Closing phase estimate',
  PASS_COMPLETION:'Pass completion estimate',
  LAP_COMPARISON:'Lap timing comparison',
};

function payload(value) {
  try {
    const data = typeof value === 'string' ? JSON.parse(value) : value;
    return data && typeof data === 'object' && !Array.isArray(data) ? data : {};
  } catch {
    return {};
  }
}

function words(value) {
  if (typeof value !== 'string' || !value.trim()) return null;
  if (!value.includes('_') && value !== value.toUpperCase()) return value;
  const title = value.replaceAll('_', ' ').toLowerCase();
  return title.charAt(0).toUpperCase() + title.slice(1);
}

function measure(value, unit, digits = 2) {
  return Number.isFinite(value) ? `${Number(value.toFixed(digits))} ${unit}` : null;
}

function turn(value) {
  return Number.isInteger(value) && value > 0 ? `T${value}` : null;
}

function yesNo(value) {
  return typeof value === 'boolean' ? value ? 'Yes' : 'No' : null;
}

function branch(id, title, role, fields = [], extras = {}) {
  return {
    id, title, role,
    fields:fields.filter(([, value]) => value !== null && value !== undefined && value !== ''),
    ...extras,
  };
}

function recordGraph(record) {
  const encounter = payload(record.evidence_json);
  const pass = payload(record.autopsy_json ?? record.autopsy);
  const incident = Boolean(record.incident_id || record.incident_type);
  const rootTitle = record.overtake_id ? 'Overtake record'
    : record.encounter_id ? 'Encounter record'
    : incident ? 'Incident record' : 'Race-control record';
  const root = branch('record', rootTitle, 'Archive record', [
    ['Attacker', record.attacker],
    ['Defender', record.defender === 'FIELD_L1' ? 'Starting field' : record.defender],
    ['Driver', record.driver_code],
    ['Lap', record.lap_number],
    ['First lap', record.lap_start],
    ['Last lap', record.lap_end],
    ['Stored session time', measure(record.event_time_s, 's')],
    ['Control category', words(record.category)],
    ['Flag', words(record.flag)],
    ['Provider', record.source],
    ['Archive reference', record.overtake_id ?? record.encounter_id ?? record.incident_id],
  ], {note:record.message});

  const classification = branch('classification', 'Event class',
    incident ? 'Archived assessment' : 'Detector output', [
      ['Stored category', eventLabel(record.event_class ?? record.incident_type)],
      ['Evidence tier', words(pass.evidence_tier)],
      ['Marked on track by detector', yesNo(record.is_genuine_on_track)],
      ['Telemetry-crossing flag', yesNo(pass.telemetry_verified)],
      ['Heuristic evidence score', Number.isFinite(record.confidence) ? record.confidence : null],
      ['Score marked calibrated', yesNo(pass.confidence_is_calibrated)],
      ['Recorded severity', record.severity],
    ], {note:pass.classification_reason ?? record.evidence_text});
  const location = branch('location', 'Corner assignments', 'Inferred', [
    ['Origin estimate', turn(record.origin_corner)],
    ['Conversion estimate', turn(record.conversion_corner)],
    ['Completion estimate', turn(record.completion_corner)],
    ['Incident corner estimate', turn(record.corner_number)],
    ['Origin method', words(pass.origin_detection_method)],
  ], {note:'These are stored assignments. They do not establish the exact place or cause of the event.'});
  const gaps = Array.isArray(encounter.gap_trajectory_s) ? encounter.gap_trajectory_s : [];
  const timing = branch('timing', 'Timing evidence', 'Derived from archive timing', [
    ['Minimum gap', measure(record.min_gap_s, 's', 3)],
    ['Timing observations counted', Number.isInteger(encounter.laps_observed) ? encounter.laps_observed : null],
    ['Telemetry support flag', yesNo(encounter.telemetry_supported)],
    ['Prior-lap pace delta', measure(pass.prior_lap_pace_delta_s, 's', 3)],
    ['Tyre age delta (defender − attacker)', measure(pass.tyre_age_delta_laps, 'laps', 0)],
    ['Grid position', Number.isInteger(pass.grid_position) ? pass.grid_position : null],
    ['End-of-first-lap position', Number.isInteger(pass.lap1_position) ? pass.lap1_position : null],
  ], {gaps:gaps.some(Number.isFinite) ? gaps : []});
  const phases = (Array.isArray(pass.stages) ? pass.stages : [])
    .filter(stage => stage && STAGE_NAMES[stage.stage])
    .map(stage => ({
      title:STAGE_NAMES[stage.stage],
      time:measure(stage.time_s, 's'),
      corner:turn(stage.corner),
    }));
  const alternatives = (Array.isArray(pass.alternative_explanations) ? pass.alternative_explanations : [])
    .filter(item => typeof item === 'string' && item.trim());

  const leaves = [
    classification.fields.length || classification.note ? classification : null,
    location.fields.some(([label]) => label !== 'Origin method') ? location : null,
    timing.fields.length || timing.gaps.length ? timing : null,
    phases.length ? branch('phases', 'Reconstruction stages', 'Detector reconstruction', [], {phases}) : null,
    alternatives.length ? branch('limits', 'Alternative explanations', 'Unverified hypotheses', [], {alternatives}) : null,
  ].filter(Boolean);
  return {root, leaves};
}

function EvidenceDetails({node, titleId, detailsId}) {
  return <div id={detailsId} role="region" aria-labelledby={titleId} className="archive-proof-details">
    <header>
      <h4 id={titleId}>{node.title}</h4>
      <span>{node.role}</span>
    </header>
    {node.fields.length > 0 && <dl>
      {node.fields.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl>}
    {node.gaps?.length > 0 && <div className="archive-proof-series">
      <h5>Stored gap samples</h5>
      <GapPlot values={node.gaps}/>
      <ol aria-label="Gap samples in stored order">{node.gaps.map((gap, index) =>
        <li key={index} title={`Sample ${index + 1}`}>
          {Number.isFinite(gap) ? measure(gap, 's', 3) : 'Unavailable'}
        </li>)}</ol>
    </div>}
    {node.phases && <>
      <ul className="archive-proof-phases">
        {node.phases.map((phase, index) => <li key={index}>
          <strong>{phase.title}</strong>
          <span>Reference time {phase.time ?? 'unavailable'} · Inferred corner {phase.corner ?? 'unavailable'}</span>
        </li>)}
      </ul>
      <p>Stage reference times come from the reconstruction and may differ from the physical onset of the event.</p>
    </>}
    {node.alternatives && <ul className="archive-proof-hypotheses">
      {node.alternatives.map((item, index) => <li key={index}>{item}</li>)}
    </ul>}
    {node.note && <p>{node.note}</p>}
    {node.id === 'classification' && node.fields.some(([label]) => label === 'Heuristic evidence score') &&
      <p>The score summarizes detector evidence and does not estimate the probability that a pass occurred.</p>}
    {!node.fields.length && !node.note && !node.phases && !node.gaps?.length && !node.alternatives &&
      <p>No additional source fields are available.</p>}
  </div>;
}

function GapPlot({values}) {
  const observed = values.filter(Number.isFinite);
  if (!observed.length || values.length>400) return null;
  const maximum = Math.max(.1,...observed);
  const x = index=>29+166*index/Math.max(1,values.length-1);
  const y = value=>60-47*value/maximum;
  return <svg viewBox="0 0 207 77" className="archive-gap-plot" role="img" aria-label="Stored encounter gaps in seconds by observed sample order. Point spacing does not represent elapsed time.">
    <line x1="29" x2="197" y1="60" y2="60"/>
    <text x="25" y={y(maximum)+3} textAnchor="end">{maximum.toFixed(2)}</text>
    {values.map((value,index)=>Number.isFinite(value) && <circle key={index} cx={x(index)} cy={y(value)} r="2.4">
      <title>{`Sample ${index+1}: ${measure(value,'s',3)}`}</title></circle>)}
    <text x="110" y="73" textAnchor="middle">Sample order</text>
  </svg>;
}

export default function ArchiveEvidenceGraph({record}) {
  const headingId = useId();
  const detailId = useId();
  const detailTitleId = useId();
  const [selection, setSelection] = useState(null);
  if (!record) return null;

  const {root, leaves} = recordGraph(record);
  const nodes = [root, ...leaves];
  const active = (selection?.record === record && nodes.find(node => node.id === selection.id)) || root;
  const renderNode = node => <button
    type="button"
    className="archive-proof-node"
    aria-pressed={active.id === node.id}
    aria-controls={detailId}
    onClick={() => setSelection({record, id:node.id})}
  >
    <CircleDot size={15} aria-hidden="true"/>
    <span><strong>{node.title}</strong><small>{node.role}</small></span>
  </button>;

  return <section className="archive-proof" aria-labelledby={headingId}>
    <header className="archive-proof-header">
      <GitBranch size={17} aria-hidden="true"/>
      <h3 id={headingId}>Evidence graph</h3>
    </header>
    <div className="archive-proof-layout">
      <div className="archive-proof-map" role="group" aria-label="Stored evidence nodes">
        {renderNode(root)}
        {leaves.length > 0 && <ul className="archive-proof-branches" aria-label="Evidence linked to this record">
          {leaves.map(node => <li key={node.id}>{renderNode(node)}</li>)}
        </ul>}
      </div>
      <EvidenceDetails node={active} titleId={detailTitleId} detailsId={detailId}/>
    </div>
  </section>;
}
