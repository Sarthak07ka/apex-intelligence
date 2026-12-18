import React, {useEffect, useMemo, useRef, useState} from 'react';
import {Crosshair, Minus, Plus, RotateCcw} from 'lucide-react';
import {connected, elapsedAt, finite, nearest, prepareTrace, summarize} from './racingLineData.js';
import './racing-line.css';

const colors = ['#61e2cc', '#ff9b71', '#a4a9ff'];
const channels = [
  ['speed', 'Speed', 'km/h', 0, 350],
  ['throttle', 'Throttle', '%', 0, 100],
  ['brake', 'Brake switch', '0–1', 0, 1],
  ['delta', 'Elapsed delta', 's', null, null],
];
const format = (value, digits = 0) => finite(value) ? value.toFixed(digits) : '—';
const distanceLabel = value => `${format(value / 1000, 2)} km`;
const lapLabel = trace => `${trace.driver} · L${trace.lap} · ${trace.compound || 'Unknown tyre'}`;

function Chart({channel, traces, range, cursor, onCursor, onRange}) {
  const [key, title, unit, fixedLow, fixedHigh] = channel;
  const drag = useRef(null);
  const panel = useRef(null);
  const [width, setWidth] = useState(420);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(180, Math.round(entry.contentRect.width))));
    observer.observe(panel.current);
    return () => observer.disconnect();
  }, []);
  const chartWidth = width - 56;
  const [selection, setSelection] = useState(null);
  const [from, to] = range;
  const values = traces.flatMap(trace => trace.samples
    .filter(point => point.d >= from && point.d <= to)
    .map(point => point[key]).filter(finite));
  const extent = Math.max(.1, ...values.map(Math.abs));
  const low = fixedLow ?? -extent;
  const high = fixedHigh ?? extent;
  const x = d => 42 + chartWidth * (d - from) / (to - from);
  const y = value => 86 - 74 * (value - low) / (high - low);
  const eventDistance = event => {
    const bounds = event.currentTarget.getBoundingClientRect();
    const fraction = ((event.clientX - bounds.left) / bounds.width * width - 42) / chartWidth;
    return from + Math.max(0, Math.min(1, fraction)) * (to - from);
  };
  return <section className="rl-chart" ref={panel}>
    <header><strong>{title}</strong><span>{unit}{key === 'delta' ? ' · derived vs A' : ''}</span></header>
    <svg viewBox={`0 0 ${width} 109`} preserveAspectRatio="none" role="img" aria-label={`${title} by distance. Drag to select a distance window.`}
      onPointerDown={event => {drag.current = eventDistance(event); event.currentTarget.setPointerCapture(event.pointerId);}}
      onPointerMove={event => {const d = eventDistance(event); onCursor(d); if (drag.current !== null) setSelection([drag.current, d]);}}
      onPointerCancel={() => {drag.current = null; setSelection(null);}}
      onPointerUp={event => {
        const d = eventDistance(event);
        if (drag.current !== null && Math.abs(d - drag.current) >= 40) {
          onRange([Math.min(d, drag.current), Math.max(d, drag.current)]);
        }
        drag.current = null; setSelection(null); onCursor(d);
      }}>
      {[low, (low + high) / 2, high].map(value => <g key={value}>
        <line x1="42" x2={width - 14} y1={y(value)} y2={y(value)} className="rl-gridline"/>
        <text x="37" y={y(value) + 3} textAnchor="end">{format(value, key === 'delta' ? 2 : key === 'brake' ? 1 : 0)}</text>
      </g>)}
      {(width < 350 ? [0,.5,1] : [0,.25,.5,.75,1]).map(f => {const d = from + f * (to - from); return <g key={f}>
        <line x1={x(d)} x2={x(d)} y1="12" y2="86" className="rl-gridline"/>
        <text x={x(d)} y="104" textAnchor={f === 1 ? 'end' : f === 0 ? 'start' : 'middle'}>{distanceLabel(d)}</text>
      </g>;})}
      {traces.map(trace => {
        let path = '';
        let previous = null;
        for (const point of trace.samples) {
          if (point.d < from || point.d > to || !finite(point[key])) {previous = null; continue;}
          const join = connected(previous, point);
          path += join && key === 'brake' ? `H${x(point.d)}V${y(point[key])}`
            : `${join ? 'L' : 'M'}${x(point.d)},${y(point[key])}`;
          previous = point;
        }
        return <path key={trace.slot} d={path} fill="none" stroke={trace.color} strokeWidth="1.65" vectorEffect="non-scaling-stroke"/>;
      })}
      {selection && <rect x={x(Math.min(...selection))} width={Math.abs(x(selection[1]) - x(selection[0]))} y="12" height="74" fill="#61e2cc33"/>}
      {cursor >= from && cursor <= to && <line className="rl-cursor" x1={x(cursor)} x2={x(cursor)} y1="9" y2="88"/>}
    </svg>
  </section>;
}

function CircuitMap({data, traces, cursor, range, layer, anchor, selectCorner, onCursor}) {
  const [camera, setCamera] = useState({zoom:1, x:0, y:0});
  const drag = useRef(null);
  const svg = useRef(null);
  const xs = data.geometry.map(p => p.x);
  const ys = data.geometry.map(p => p.y);
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
  const cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  const scale = Math.min(550 / (Math.max(...ys) - Math.min(...ys)), 300 / (Math.max(...xs) - Math.min(...xs)));
  // Rotate the source plane for a landscape view while preserving its aspect ratio.
  const xy = p => [(p.y - cy) * scale + 330, (p.x - cx) * scale + 185];
  const coords = event => {
    const matrix = svg.current.getScreenCTM();
    return new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
  };
  const local = point => [(point.x - camera.x) / camera.zoom, (point.y - camera.y) / camera.zoom];
  function inspect(event) {
    const [x, y] = local(coords(event));
    let best = null;
    let error = 18 / camera.zoom;
    for (const point of traces[0]?.samples || []) {
      if (!finite(point.x) || !finite(point.y)) continue;
      const [px, py] = xy(point);
      const distance = Math.hypot(x - px, y - py);
      if (distance < error) {best = point; error = distance;}
    }
    if (best) onCursor(best.d);
  }
  const colorFor = (point, trace) => {
    if (layer === 'drivers') return trace.color;
    if (!finite(point[layer])) return '#64717e';
    if (layer === 'brake') return point.brake ? '#ff916e' : '#3b7682';
    const fraction = point[layer] / (layer === 'speed' ? 350 : 100);
    return `hsl(${30 + 150 * Math.max(0, Math.min(1, fraction))} 77% 61%)`;
  };
  return <section className="rl-map">
    <div className="rl-panel-head"><div><h2>Circuit map</h2><span>Archive coordinates · drag to pan</span></div>
      <div className="rl-map-tools">
        <button aria-label="Zoom in" onClick={() => setCamera(c => ({...c,zoom:Math.min(5,c.zoom * 1.25)}))}><Plus size={16}/></button>
        <button aria-label="Zoom out" onClick={() => setCamera(c => ({...c,zoom:Math.max(.65,c.zoom / 1.25)}))}><Minus size={16}/></button>
        <button aria-label="Fit circuit" onClick={() => setCamera({zoom:1,x:0,y:0})}><Crosshair size={16}/></button>
      </div>
    </div>
    <svg ref={svg} viewBox="0 0 660 370" aria-label="Circuit map with archive trajectories and registered corner anchors"
      onPointerDown={event => {if (event.target.closest('[data-corner]')) return; drag.current = coords(event); event.currentTarget.setPointerCapture(event.pointerId);}}
      onPointerMove={event => {
        if (!drag.current) {inspect(event); return;}
        const point = coords(event);
        const dx = point.x - drag.current.x, dy = point.y - drag.current.y;
        setCamera(c => ({...c,x:c.x + dx,y:c.y + dy})); drag.current = point;
      }}
      onPointerUp={() => {drag.current = null;}} onPointerCancel={() => {drag.current = null;}}>
      <g transform={`translate(${camera.x} ${camera.y}) scale(${camera.zoom})`}>
        <polyline points={data.geometry.map(p => xy(p).join(',')).join(' ')} fill="none" stroke="#43515d" strokeWidth="5" strokeLinejoin="round"/>
        {[...traces].reverse().map(trace => <g key={trace.slot}>
          {trace.samples.slice(1).map((p, index) => {
            const previous = trace.samples[index];
            if (!connected(previous,p) || ![previous.x,previous.y,p.x,p.y].every(finite)) return null;
            if (layer !== 'drivers' && trace.slot !== 0) return null;
            const [x1,y1] = xy(previous), [x2,y2] = xy(p);
            const inRange = p.d >= range[0] && p.d <= range[1];
            return <line key={p.d} {...{x1,y1,x2,y2}} stroke={colorFor(p,trace)} opacity={inRange ? .95 : .25}
              strokeDasharray={p.source === 'interpolation' || previous.source === 'interpolation' ? '2 3' : undefined}
              strokeWidth={trace.slot === 0 ? 2.7 : 1.7}/>;
          })}
        </g>)}
        {data.corners.map(corner => {
          const [x,y] = xy(corner);
          const name = `${corner.number}${corner.letter || ''}`;
          return <g data-corner key={name} transform={`translate(${x} ${y})`} className="rl-corner"
            role="button" tabIndex={0} aria-label={`Inspect registered turn ${name}`} aria-pressed={anchor === name}
            onClick={() => selectCorner(name)} onKeyDown={e => {if (e.key === 'Enter' || e.key === ' ') {e.preventDefault();selectCorner(name);}}}>
            <circle r={10}/><text textAnchor="middle" y="3.5">{name}</text>
          </g>;
        })}
        {traces.map(trace => {
          const point = nearest(trace.samples, cursor, 55);
          if (!point || !finite(point.x) || !finite(point.y)) return null;
          const [x,y] = xy(point);
          return <circle key={trace.slot} cx={x} cy={y} r="5.5" fill={trace.color} stroke="#111821" strokeWidth="2" pointerEvents="none"/>;
        })}
      </g>
    </svg>
    <div className="rl-map-legend">{layer === 'drivers' ? 'Grey · registered route   /   Colour · sampled trajectories' :
      layer === 'brake' ? 'Lap A · Blue off / Coral on / Grey unavailable' :
      `Lap A · Orange low → Teal high · ${layer === 'speed' ? '0–350 km/h' : '0–100%'} · Grey unavailable`}</div>
  </section>;
}

export default function RacingLine() {
  const [archive, setArchive] = useState(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [slots, setSlots] = useState(['VER-10','PER-10','']);
  const [layer,setLayer] = useState('drivers');
  const [window,setWindow] = useState(null);
  const [cursor,setCursor] = useState(0);
  const [anchor,setAnchor] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    setError('');
    fetch(import.meta.env.BASE_URL + 'archive/bahrain-2024-racing-line.json', {signal:controller.signal})
      .then(response => {
        if (!response.ok) throw Error('The historical data extract could not be loaded.');
        return response.json();
      })
      .then(data => {
        if (!data.traces?.length || !data.geometry?.length) throw Error('The extract is missing geometry or telemetry.');
        setArchive({...data,traces:data.traces.map(prepareTrace)});
      })
      .catch(error => {if (error.name !== 'AbortError') setError(error.message);});
    return () => controller.abort();
  }, [retry]);
  const traces = useMemo(() => {
    if (!archive) return [];
    const reference = archive.traces.find(trace => trace.id === slots[0]);
    return slots.flatMap((id, slot) => {
      const trace = archive.traces.find(item => item.id === id);
      if (!trace) return [];
      return [{...trace, slot, color:colors[slot], samples:trace.samples.map(point => {
        const referenceTime = elapsedAt(reference.samples, point.d);
        return {...point, delta: referenceTime === null ? null : point.t - referenceTime};
      })}];
    });
  }, [archive,slots]);
  if (!archive) return <div className="rl-workbench"><h1>Racing Line Analysis</h1>
    <p role="status">{error || 'Loading historical laps…'}</p>
    {error && <button onClick={() => setRetry(x => x + 1)}>Retry</button>}</div>;
  const maximum = Math.floor(Math.max(...traces.map(trace => trace.samples.at(-1)?.d || 0)));
  const range = window ?? [0, maximum];
  const updateBoundary = (index, value) => {
    if (!finite(value) || value === Math.round(range[index])) return;
    const bounds = [...range];
    bounds[index] = index === 0 ? Math.min(bounds[1] - 1, Math.max(0, value))
      : Math.max(bounds[0] + 1, Math.min(maximum, value));
    setAnchor(''); setWindow(bounds);
  };
  const activeCorner = archive.corners.find(c => `${c.number}${c.letter || ''}` === anchor);
  function anchorPoint(corner) {
    if (!corner) return null;
    return traces[0].samples.filter(p => finite(p.x) && finite(p.y)).reduce((best,p) => {
      const distance = Math.hypot(p.x-corner.x,p.y-corner.y);
      return !best || distance < best.distance ? {d:p.d,distance} : best;
    },null);
  }
  function selectCorner(name) {
    const corner = archive.corners.find(c => `${c.number}${c.letter || ''}` === name);
    setAnchor(name);
    const point = anchorPoint(corner);
    if (point) {
      setWindow([Math.max(0,point.d-200),Math.min(maximum,point.d+200)]);
      setCursor(point.d);
    }
  }
  function resetWindow() {setWindow(null);setAnchor('');}
  const referenceAnchor = anchorPoint(activeCorner)?.d ?? null;
  const summaries = traces.map(trace => summarize(trace.samples,...range,referenceAnchor));
  const cursorReadings = traces.map(trace => nearest(trace.samples,cursor,55));
  return <article className="rl-workbench">
    <div className="rl-title"><div>
      <p className="rl-kicker">PERFORMANCE LABORATORY</p>
      <h1>Racing Line Analysis</h1>
      <p>{archive.race} · {archive.season} · {archive.session}</p>
    </div><span className="rl-source"><i/> Historical archive extract</span></div>
    <div className="rl-controls">
      {slots.map((id,index) => <label key={index}><span style={{color:colors[index]}}>
        {['A · Reference lap','B · Comparison lap','C · Optional lap'][index]}</span>
        <select aria-label={['Reference lap','Comparison lap','Optional lap'][index]} value={id} onChange={event => {
          const next = event.currentTarget.value;
          if (next && slots.some((item,slot) => slot !== index && item === next)) return;
          setSlots(items => items.map((item,slot) => slot === index ? next : item));
          resetWindow(); setCursor(0);
        }}>
          {index > 0 && <option value="">None</option>}
          {archive.traces.map(trace => <option key={trace.id} value={trace.id}
            disabled={slots.some((slot,i) => i !== index && slot === trace.id)}>{lapLabel(trace)}</option>)}
        </select></label>)}
      <label><span>Map layer</span><select aria-label="Map layer" value={layer} onChange={event => setLayer(event.target.value)}>
        <option value="drivers">Driver trajectories</option><option value="speed">Speed</option>
        <option value="throttle">Throttle</option><option value="brake">Brake switch</option>
      </select></label>
    </div>
    <div className="rl-spatial">
      <CircuitMap data={archive} {...{traces,cursor,range,layer,anchor,selectCorner}} onCursor={setCursor}/>
      <section className="rl-inspector">
        <div className="rl-panel-head"><div><h2>{anchor ? `Turn ${anchor} vicinity` : 'Segment inspector'}</h2>
          <span>{distanceLabel(range[0])} – {distanceLabel(range[1])}</span></div>
          <button aria-label="Reset segment" title="Reset segment" onClick={resetWindow}><RotateCcw size={16}/></button>
        </div>
        <label className="rl-corner-select">Registered corner<select aria-label="Registered corner" value={anchor} onChange={event =>
          event.target.value ? selectCorner(event.target.value) : resetWindow()}>
          <option value="">Full lap / custom segment</option>
          {archive.corners.map(c => {const n = `${c.number}${c.letter || ''}`; return <option key={n} value={n}>Turn {n}</option>;})}
        </select></label>
        <table><thead><tr><th>Lap evidence</th>{traces.map(trace => <th key={trace.slot} style={{color:trace.color}}>{trace.driver}<small>L{trace.lap}</small></th>)}</tr></thead>
          <tbody>
            <tr><th scope="row">Tyre</th>{traces.map(t => <td key={t.slot}>{t.compound}<small>{format(t.age)} laps</small></td>)}</tr>
            <tr><th scope="row">Entry / exit <small>km/h, nearest sample</small></th>{summaries.map((s,i) => <td key={i}>{format(s.entry)} / {format(s.exit)}</td>)}</tr>
            <tr><th scope="row">Anchor speed <small>km/h, matched distance</small></th>{summaries.map((s,i) => <td key={i}>{format(s.apex)}</td>)}</tr>
            <tr><th scope="row">Minimum <small>km/h</small></th>{summaries.map((s,i) => <td key={i}>{format(s.minimum)}</td>)}</tr>
            <tr><th scope="row">First brake transition <small>sample bracket, m</small></th>{summaries.map((s,i) => <td key={i}>{s.brake ? s.brake.map(d => format(d)).join('–') : '—'}</td>)}</tr>
            <tr><th scope="row">Brake offset vs A <small>possible range, m</small></th>{summaries.map((s,i) => {
              const reference = summaries[0].brake;
              return <td key={i}>{reference && s.brake && i > 0
                ? `${format(s.brake[0] - reference[1])} to ${format(s.brake[1] - reference[0])}`
                : '—'}</td>;
            })}</tr>
            <tr><th scope="row">Segment elapsed <small>derived, s</small></th>{summaries.map((s,i) => <td key={i}>{format(s.time,2)}</td>)}</tr>
            <tr><th scope="row">Samples</th>{summaries.map((s,i) => <td key={i}>{s.count}</td>)}</tr>
          </tbody></table>
        <div className="rl-bounds">{range.map((bound,index) => <label key={index}>{index ? 'End (m)' : 'Start (m)'}
          <input key={Math.round(bound)} type="number" defaultValue={Math.round(bound)} min={0} max={maximum} step={1}
            onBlur={event => updateBoundary(index,event.target.valueAsNumber)}
            onKeyDown={event => {if (event.key === 'Enter') event.currentTarget.blur();}}/>
        </label>)}</div>
      </section>
    </div>
    <section className="rl-telemetry">
      <div className="rl-panel-head"><div><h2>Linked telemetry</h2>
        <span>Drag a chart to select a segment. Hover the map or charts to move the cursor.</span></div>
        <output>{distanceLabel(cursor)}</output></div>
      <label className="rl-scrub"><span>Distance cursor</span><input type="range" aria-label="Distance cursor" min={0}
        max={maximum} step={1} value={cursor} onChange={event => setCursor(Number(event.target.value))}/></label>
      <div className="rl-readings">{traces.map((trace,index) => {
        const sample = cursorReadings[index];
        return <div key={trace.slot}><strong style={{color:trace.color}}>{trace.driver} L{trace.lap}</strong>
          {sample ? <><span>{format(sample.speed)} km/h</span><span>{format(sample.throttle)}%</span>
            <span>{trace.slot > 0 ? `Δ ${format(sample.delta,2)} s` : 'Reference'}</span><span>Brake {sample.brake === 1 ? 'on' : sample.brake === 0 ? 'off' : '—'}</span>
            <small>{sample.source === 'interpolation' ? 'Interpolated' : sample.source === 'car_pos' ? 'Archived · aligned channels' : sample.source || 'Source unavailable'} · {format(sample.d)} m</small></>
            : <span>Unavailable near cursor</span>}</div>;
      })}</div>
      <div className="rl-charts">{channels.map(channel => <Chart key={channel[0]} {...{channel,traces,range,cursor}}
        onCursor={setCursor} onRange={bounds => {setAnchor('');setWindow(bounds);}}/>)}</div>
    </section>
    <details className="rl-method"><summary>Sources and measurement limits</summary>
      <p>{archive.source}. Registered geometry: {archive.geometrySource}, layout {archive.layout}. Line widths are visual only. Archive position traces cannot resolve precise lateral positioning, track boundaries, or physical apexes.</p>
      <p>Distance and elapsed time start at each lap’s first retained sample. Elapsed delta uses bounded interpolation to compare sample-relative elapsed times at the same travelled distance. It is an approximate comparison and can include start-sample offsets.</p>
      <p>Archived channels may already be aligned by the ingestion pipeline. Dashed map segments flag explicitly interpolated archive rows. The corner window uses the reference lap sample nearest the registered anchor, and comparisons use its approximate travelled distance. Chart and map links stop across large gaps. Brake is binary. The first off-to-on interval gives a bracket, with no estimate of pedal pressure or exact onset.</p>
    </details>
  </article>;
}
