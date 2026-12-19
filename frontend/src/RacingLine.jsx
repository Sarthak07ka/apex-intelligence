import React, {useEffect, useId, useMemo, useRef, useState} from 'react';
import {ChevronDown, Crosshair, Download, Focus, Layers3, Minus, Plus, RotateCcw} from 'lucide-react';
import {connected, elapsedAt, finite, nearest, prepareTrace, summarize} from './racingLineData.js';
import {archiveSelection, racePath, useWorkstation} from './WorkstationData.js';
import {GuideButton,useIntelligence} from './IntelligenceGuide.jsx';

const slotLetters = ['A', 'B', 'C'];
const colors = ['#ff917c', '#7dcaff', '#cbabff'];
const mapColors = ['#ff8065', '#96b8ff', '#d9aeff'];
const layerLabels = {drivers:'Trajectories', speed:'Speed', throttle:'Throttle', brake:'Brake', acceleration:'Acceleration'};
const heatColors = ['#92a5f1', '#80c7ed', '#9ad8b7', '#e7da8d', '#ff9b73'];
const accelerationColors = ['#9bc9ff','#748dcc','#d3cddb','#eda96b','#ff765b'];
const channels = [
  ['speed', 'Speed', 'km/h', 0, 350],
  ['throttle', 'Throttle', '%', 0, 100],
  ['brake', 'Brake switch', '0–1', 0, 1],
  ['delta', 'Elapsed delta', 's', null, null],
];
const format = (value, digits = 0) => finite(value) ? value.toFixed(digits) : '—';
const distanceLabel = value => `${format(value / 1000, 2)} km`;
const lapLabel = trace => `Lap ${trace.lap} · ${trace.compound || 'Unknown tyre'}`;

function lapTime(ms) {
  if (!finite(ms)) return '—';
  const minutes = Math.floor(ms / 60000);
  const seconds = ((ms % 60000) / 1000).toFixed(3).padStart(6, '0');
  return `${minutes}:${seconds}`;
}

function MapLegend({layer, traces, registered}) {
  if (layer === 'drivers') return <div className="rl-legend-items">
    {registered ? <span><i className="rl-route-key"/>Registered route</span> : <span>Sampled locations · route unavailable</span>}
    {traces.map(trace => <span key={trace.slot}><i style={{'--key':mapColors[trace.slot]}}/>
      {trace.driver} L{trace.lap}</span>)}
  </div>;
  if (layer === 'brake') return <div className="rl-legend-items">
    <span>Lap A</span><span><i style={{'--key':'#8fb3e0'}}/>Off</span>
    <span><i style={{'--key':'#ff8b69'}}/>On</span><span><i className="rl-route-key"/>Unavailable</span>
  </div>;
  const acceleration = layer==='acceleration';
  return <div className="rl-legend-items">
    <span>Lap A{acceleration?' · derived':''}</span><span>{layer === 'speed' ? '0 km/h' : acceleration? '≤ −10 m/s²':'0%'}</span>
    <span className="rl-heat-key" aria-hidden="true">
      {(acceleration?accelerationColors:heatColors).map(color => <i key={color} style={{background:color}}/>)}
    </span><span>{layer === 'speed' ? '350 km/h' : acceleration?'≥ 10 m/s²':'100%'}</span>
    <span><i className="rl-route-key"/>Unavailable</span>
  </div>;
}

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
  const clipId = useId();
  const [low, high] = useMemo(() => {
    if (fixedLow !== null) return [fixedLow, fixedHigh];
    const values = traces.flatMap(trace => trace.samples.filter(point => point.d >= from && point.d <= to)
      .map(point => point[key]).filter(finite));
    const extent = Math.max(.1, ...values.map(Math.abs));
    return [-extent, extent];
  }, [fixedLow, fixedHigh, from, to, traces, key]);
  const x = d => 42 + chartWidth * (d - from) / (to - from);
  const y = value => 86 - 74 * (value - low) / (high - low);
  const paths = useMemo(() => traces.map(trace => {
    let path = '';
    let previous = null;
    for (const point of trace.samples) {
      // Retain adjacent observations for clipping at a selected segment boundary.
      if (point.d < from - 130 || point.d > to + 130 || !finite(point[key])) {
        previous = null;
        continue;
      }
      const join = connected(previous, point);
      path += join && key === 'brake' ? `H${x(point.d)}V${y(point[key])}`
        : `${join ? 'L' : 'M'}${x(point.d)},${y(point[key])}`;
      previous = point;
    }
    return {slot:trace.slot, color:trace.color, path};
  }), [traces, from, to, key, chartWidth, low, high]);
  const eventDistance = event => {
    const bounds = event.currentTarget.getBoundingClientRect();
    const fraction = ((event.clientX - bounds.left) / bounds.width * width - 42) / chartWidth;
    return from + Math.max(0, Math.min(1, fraction)) * (to - from);
  };
  return <section className="rl-chart" ref={panel}>
    <header>
      <strong>{title} <small>{unit}{key === 'delta' ? ' · vs A' : ''}</small></strong>
      <div className="rl-chart-values" aria-label={`${title} near cursor`}>
        {traces.map(trace => {
          const sample = nearest(trace.samples,cursor,55);
          const value = sample?.[key];
          return <span key={trace.slot} style={{color:trace.color}} title={`${trace.driver} lap ${trace.lap}`}>
            {key === 'brake' && finite(value) ? (value ? 'On' : 'Off') : format(value, key === 'delta' ? 2 : 0)}
          </span>;
        })}
      </div>
    </header>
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
      <defs><clipPath id={clipId}><rect x="42" y="9" width={chartWidth} height="80"/></clipPath></defs>
      <g clipPath={`url(#${clipId})`}>
        {paths.map(({slot,color,path}) => <path key={slot} d={path} fill="none" stroke={color}
          strokeWidth="1.65" vectorEffect="non-scaling-stroke"/>)}
      </g>
      {selection && <rect x={x(Math.min(...selection))} width={Math.abs(x(selection[1]) - x(selection[0]))} y="12" height="74" className="rl-brush"/>}
      {cursor >= from && cursor <= to && <line className="rl-cursor" x1={x(cursor)} x2={x(cursor)} y1="9" y2="88"/>}
    </svg>
  </section>;
}

function CircuitMap({data, traces, cursor, range, layer, setLayer, anchor, selectCorner, onCursor, expertTools}) {
  const [camera, setCamera] = useState({zoom:1, x:0, y:0});
  const drag = useRef(null);
  const [panning, setPanning] = useState(false);
  const svg = useRef(null);
  const plane = useRef(null);
  const framed = useRef('');
  const [size,setSize] = useState({width:660,height:370});
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      const {width,height} = entry.contentRect;
      if (width > 0 && height > 0) setSize({width,height});
    });
    observer.observe(svg.current);
    return () => observer.disconnect();
  }, []);
  const coordinates = data.geometry.length ? data.geometry : traces.flatMap(trace => trace.samples
    .filter(p => finite(p.x) && finite(p.y)));
  const xs = coordinates.length ? coordinates.map(p => p.x) : [0,1];
  const ys = coordinates.length ? coordinates.map(p => p.y) : [0,1];
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
  const cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  const center = {x:size.width / 2,y:size.height / 2};
  const padding = Math.min(59, Math.max(35, size.width * .12));
  const scale = Math.min(
    Math.max(1,size.width - padding) / Math.max(1, Math.max(...ys) - Math.min(...ys)),
    Math.max(1,size.height - padding) / Math.max(1, Math.max(...xs) - Math.min(...xs)),
  );
  // Rotate the source plane for landscape framing without stretching either axis.
  const xy = p => [(p.y - cy) * scale + center.x, (p.x - cx) * scale + center.y];
  const markerScale = {transform:`scale(${1 / camera.zoom})`};
  const focusPoints = (traces[0]?.samples || []).filter(point =>
    point.d >= range[0] && point.d <= range[1] && finite(point.x) && finite(point.y));
  const segmentSelected = range[0] > 0 || range[1] < Math.floor(traces[0]?.samples.at(-1)?.d ?? 0);

  function frameSegment() {
    if (focusPoints.length < 2) return;
    const mapped = focusPoints.map(xy);
    const minX = Math.min(...mapped.map(point=>point[0])), maxX = Math.max(...mapped.map(point=>point[0]));
    const minY = Math.min(...mapped.map(point=>point[1])), maxY = Math.max(...mapped.map(point=>point[1]));
    const zoom = Math.min(4,Math.max(.75,Math.min(
      Math.max(1,size.width-68)/Math.max(1,maxX-minX),
      Math.max(1,size.height-68)/Math.max(1,maxY-minY),
    )));
    setCamera({zoom,x:center.x-(minX+maxX)/2*zoom,y:center.y-(minY+maxY)/2*zoom});
  }
  useEffect(()=>{
    if (anchor && focusPoints.length>1) {
      frameSegment();
      framed.current=anchor;
    } else if (!anchor && framed.current) {
      framed.current='';
      setCamera({zoom:1,x:0,y:0});
    }
  },[anchor,range[0],range[1],size.width,size.height,traces]);
  const coords = event => {
    const matrix = svg.current.getScreenCTM();
    return new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
  };
  function zoomBy(factor) {
    setCamera(current => {
      const zoom = Math.max(.75, Math.min(4, current.zoom * factor));
      const ratio = zoom / current.zoom;
      return {zoom, x:center.x + (current.x - center.x) * ratio, y:center.y + (current.y - center.y) * ratio};
    });
  }
  function endPan(event) {
    const gesture = drag.current;
    drag.current = null;
    setPanning(false);
    if (event.type === 'pointerup' && gesture && gesture.distance < 4) inspect(event);
  }
  function inspect(event) {
    const matrix = plane.current.getScreenCTM();
    if (!matrix) return;
    const {x, y} = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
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
    if (layer === 'drivers') return mapColors[trace.slot];
    if (!finite(point[layer])) return '#64717e';
    if (layer === 'brake') return point.brake ? '#ff8b69' : '#8fb3e0';
    const fraction = layer === 'acceleration' ? (point[layer]+10)/20 : point[layer] / (layer === 'speed' ? 350 : 100);
    const band = Math.floor(Math.max(0, Math.min(.9999, fraction)) * heatColors.length);
    return (layer==='acceleration'?accelerationColors:heatColors)[band];
  };
  return <section className="rl-map">
    <div className="rl-panel-head">
      <div><h2>Circuit map</h2><span>Drag to pan · Select a turn or sample</span></div>
      <div className="rl-map-tools">
        <button aria-label="Zoom out" title="Zoom out" disabled={camera.zoom <= .75} onClick={() => zoomBy(.8)}><Minus size={15}/></button>
        <button aria-label="Zoom in" title="Zoom in" disabled={camera.zoom >= 4} onClick={() => zoomBy(1.25)}><Plus size={15}/></button>
        {segmentSelected && <button aria-label="Frame selected segment" title="Frame selected segment"
          disabled={focusPoints.length < 2} onClick={frameSegment}><Focus size={15}/></button>}
        <button aria-label="Fit circuit" title="Fit circuit" onClick={() => setCamera({zoom:1,x:0,y:0})}><Crosshair size={15}/></button>
      </div>
    </div>
    <div className="rl-map-layers" role="group" aria-label="Map layer">
      <Layers3 size={14} aria-hidden="true"/>
      {Object.entries(layerLabels).filter(([key])=>key!=='acceleration' || expertTools || layer===key).map(([key, label]) => <button key={key} aria-pressed={layer === key}
        onClick={() => setLayer(key)}>{label}</button>)}
    </div>
    <svg className={panning ? 'rl-map-canvas is-panning' : 'rl-map-canvas'} ref={svg} viewBox={`0 0 ${size.width} ${size.height}`}
      aria-label="Circuit map with archive trajectories and registered corner anchors"
      onPointerDown={event => {
        if (event.button !== 0 || event.target.closest('[data-corner]')) return;
        drag.current = {point:coords(event), distance:0};
        event.currentTarget.setPointerCapture(event.pointerId);
      }}
      onPointerMove={event => {
        if (!drag.current) {inspect(event); return;}
        const point = coords(event);
        const dx = point.x - drag.current.point.x;
        const dy = point.y - drag.current.point.y;
        drag.current = {point, distance:drag.current.distance + Math.hypot(dx,dy)};
        if (drag.current.distance < 4) return;
        setPanning(true);
        setCamera(current => ({...current, x:current.x + dx, y:current.y + dy}));
      }}
      onPointerUp={endPan} onPointerCancel={endPan} onLostPointerCapture={endPan}>
      <g ref={plane} className="rl-map-plane" style={{transform:`translate(${camera.x}px, ${camera.y}px) scale(${camera.zoom})`}}>
        <polyline className="rl-route" points={data.geometry.map(p => xy(p).join(',')).join(' ')}/>
        {[...traces].reverse().map(trace => <g key={trace.slot}>
          {trace.samples.slice(1).map((p, index) => {
            const previous = trace.samples[index];
            if (!connected(previous,p) || ![previous.x,previous.y,p.x,p.y].every(finite)) return null;
            if (layer !== 'drivers' && trace.slot !== 0) return null;
            const [x1,y1] = xy(previous), [x2,y2] = xy(p);
            const inRange = p.d >= range[0] && p.d <= range[1];
            return <line key={p.d} className="rl-map-sample" {...{x1,y1,x2,y2}} stroke={colorFor(p,trace)} opacity={inRange ? .95 : .24}
              strokeDasharray={p.source === 'interpolation' || previous.source === 'interpolation' ? '2 3' : undefined}
              strokeWidth={trace.slot === 0 ? 3.2 : 2.1}/>;
          })}
        </g>)}
        {data.corners.map(corner => {
          const [x,y] = xy(corner);
          const name = `${corner.number}${corner.letter || ''}`;
          return <g data-corner key={name} transform={`translate(${x} ${y})`} className="rl-corner"
            role="button" tabIndex={0} aria-label={`Inspect registered turn ${name}`} aria-pressed={anchor === name}
            onClick={() => selectCorner(name)} onKeyDown={e => {if (e.key === 'Enter' || e.key === ' ') {e.preventDefault();selectCorner(name);}}}>
            <g className="rl-map-marker" style={markerScale}>
              <circle className="rl-corner-ring" r="14"/><circle className="rl-corner-pin" r="9.5"/>
              <text textAnchor="middle" y="3.5">{name}</text>
            </g>
          </g>;
        })}
        {traces.map(trace => {
          const point = nearest(trace.samples, cursor, 55);
          if (!point || !finite(point.x) || !finite(point.y)) return null;
          const [x,y] = xy(point);
          return <g key={trace.slot} transform={`translate(${x} ${y})`} pointerEvents="none">
            <circle r="5.5" fill={mapColors[trace.slot]} className="rl-location rl-map-marker" style={markerScale}/>
          </g>;
        })}
      </g>
    </svg>
    <div className="rl-map-legend">
      <MapLegend layer={layer} traces={traces} registered={Boolean(data.geometry.length)}/>
      {anchor && <span className="rl-map-focus" key={anchor}>Turn {anchor} selected</span>}
    </div>
  </section>;
}

export default function RacingLine({race = null, session = 'R', initialLap = '', initialLapB = '',
  initialLapC = '', initialCorner = '', initialDriver = '', onContext}) {
  const {mode} = useIntelligence();
  const [advanced,setAdvanced] = useState(false);
  const expertTools = mode!=='explorer' || advanced;
  const [extract, setExtract] = useState(null);
  const [extractError, setExtractError] = useState('');
  const [retry, setRetry] = useState(0);
  const [slots, setSlots] = useState(initialLap || initialLapB || initialLapC ? [initialLap,initialLapB,initialLapC] : []);
  const [layer,setLayer] = useState('drivers');
  const [window,setWindow] = useState(null);
  const [cursor,setCursor] = useState(0);
  const [anchor,setAnchor] = useState('');
  const initialAnchorApplied = useRef(false);
  const path = racePath(race);
  const catalogue = useWorkstation(path && `${path}/laps?session=${session}`, retry);
  const available = path ? catalogue.data?.laps ?? [] : extract?.traces ?? [];
  const driverLap = initialDriver && (available.find(row=>row.driver===initialDriver && row.lap===10)
    ?? available.find(row=>row.driver===initialDriver));
  const preferred = slots.length ? slots : driverLap ? [driverLap.id,'',''] : slots;
  const selected = archiveSelection(available, preferred);
  const unavailableLaps = [...new Set(slots)].filter(id=>id && !available.some(row=>row.id===id));
  const query = new URLSearchParams({session});
  selected.filter(Boolean).forEach(id => query.append('laps',id));
  const live = useWorkstation(path && selected.some(Boolean) && `${path}/telemetry?${query}`, retry);
  const sourceData = path ? live.data : extract;
  const archive = useMemo(() => sourceData ? {...sourceData,traces:sourceData.traces.map(prepareTrace)} : null, [sourceData]);
  const error = path ? catalogue.error || live.error : extractError;
  useEffect(() => {
    if (path) return;
    const controller = new AbortController();
    setExtractError('');
    fetch(import.meta.env.BASE_URL + 'archive/bahrain-2024-racing-line.json', {signal:controller.signal})
      .then(response => {
        if (!response.ok) throw Error('The historical data extract could not be loaded.');
        return response.json();
      })
      .then(data => {
        if (!data.traces?.length || !data.geometry?.length) throw Error('The extract is missing geometry or telemetry.');
        if (!controller.signal.aborted) setExtract(data);
      })
      .catch(error => {if (!controller.signal.aborted) setExtractError(error.message);});
    return () => controller.abort();
  }, [retry,path]);
  const traces = useMemo(() => {
    if (!archive) return [];
    const reference = archive.traces.find(trace => trace.id === selected[0]) ?? archive.traces[0];
    return selected.flatMap((id, slot) => {
      const trace = archive.traces.find(item => item.id === id);
      if (!trace) return [];
      return [{...trace, slot, color:colors[slot], samples:trace.samples.map(point => {
        const referenceTime = elapsedAt(reference.samples, point.d);
        return {...point, delta: referenceTime === null ? null : point.t - referenceTime};
      })}];
    });
  }, [archive,selected[0],selected[1],selected[2]]);
  useEffect(() => {
    if (archive && initialCorner && !initialAnchorApplied.current) {
      initialAnchorApplied.current = true;
      selectCorner(initialCorner, false);
    }
  }, [archive, initialCorner]);
  if (!available.length) return <div className="rl-workbench"><h1>Racing Line Analysis</h1>
    <p role="status">{error || (catalogue.data ? 'Lap telemetry is unavailable for this session.' : 'Loading historical laps…')}</p>
    {error && <button onClick={() => setRetry(x => x + 1)}>Retry</button>}</div>;
  const maximum = Math.floor(Math.max(1,...traces.map(trace => trace.samples.at(-1)?.d || 0)));
  const range = window ?? [0, maximum];
  const updateBoundary = (index, value) => {
    if (!finite(value) || value === Math.round(range[index])) return;
    const bounds = [...range];
    bounds[index] = index === 0 ? Math.min(bounds[1] - 1, Math.max(0, value))
      : Math.max(bounds[0] + 1, Math.min(maximum, value));
    setAnchor(''); setWindow(bounds); onContext?.({corner:''});
  };
  function changeLap(index,next) {
    if (next && selected.some((item,slot) => slot !== index && item === next)) return;
    const nextSlots = selected.map((item,slot) => slot === index ? next : item);
    setSlots(nextSlots);
    setWindow(null); setAnchor(''); setCursor(0);
    onContext?.({lap:nextSlots[0],lapB:nextSlots[1],lapC:nextSlots[2],driver:nextSlots[0]?.split('-')[0],corner:''});
  }
  const drivers = [...new Set(available.map(item => item.driver))];
  const activeCorner = archive?.corners.find(c => `${c.number}${c.letter || ''}` === anchor);
  function anchorPoint(corner) {
    if (!corner || !traces[0]) return null;
    return traces[0].samples.filter(p => finite(p.x) && finite(p.y)).reduce((best,p) => {
      const distance = Math.hypot(p.x-corner.x,p.y-corner.y);
      return !best || distance < best.distance ? {d:p.d,distance} : best;
    },null);
  }
  function selectCorner(name, sync = true) {
    const corner = archive?.corners.find(c => `${c.number}${c.letter || ''}` === name);
    if (!corner) return;
    setAnchor(name);
    const point = anchorPoint(corner);
    if (point) {
      setWindow([Math.max(0,point.d-200),Math.min(maximum,point.d+200)]);
      setCursor(point.d);
    }
    if (sync) onContext?.({corner:name});
  }
  function resetWindow() {setWindow(null);setAnchor('');onContext?.({corner:''});}
  const referenceAnchor = anchorPoint(activeCorner)?.d ?? null;
  const summaries = traces.map(trace => summarize(trace.samples,...range,referenceAnchor));
  const comparisonTraces = traces.filter(trace=>trace.slot!==traces[0]?.slot);
  function exportSegment() {
    const data = {
      race:archive.race, season:archive.season, round:archive.round, session:archive.session,
      source:archive.source, range_m:range, registration:archive.geometrySource ?? null,
      method:'Distances and elapsed times use each lap’s first retained sample. Delta uses bounded alignment to the reference.',
      traces:traces.map(({driver,lap,compound,samples}) => ({
        driver,lap,compound,samples:samples.filter(sample=>sample.d>=range[0] && sample.d<=range[1]),
      })),
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
    const link = document.createElement('a');
    link.href = url; link.download = `apex-${archive.season}-${archive.round}-segment.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url),1000);
  }
  const cursorReadings = traces.map(trace => nearest(trace.samples,cursor,55));
  return <article className="rl-workbench">
    <div className="rl-title">
      <div>
        <h1>Racing line analysis</h1>
        <p>{archive?.race ?? race?.name} <span aria-hidden="true">/</span> {archive?.season ?? race?.season} <span aria-hidden="true">/</span> {session === 'R' ? 'Race' : session}</p>
      </div>
      <div className="rl-title-tools">
        <span className="rl-source"><i/>{path ? 'Historical archive' : 'Bundled historical extract'}</span>
        {mode==='explorer' && <button className="desk-action" aria-expanded={expertTools} onClick={()=>setAdvanced(value=>!value)}>
          {advanced?'Fewer controls':'More controls'}
        </button>}
        {expertTools && <button className="desk-action" disabled={!archive} onClick={exportSegment}><Download size={14}/> Export segment</button>}
      </div>
    </div>
    <div className="rl-controls" aria-label="Lap comparison">
      {selected.map((id,index) => {
        if (index===2 && !id && !expertTools) return null;
        const trace = available.find(item => item.id === id);
        const label = ['Reference lap','Comparison lap','Optional lap'][index];
        const usedByOtherSlot = item => selected.some((slot,i) => i !== index && slot === item.id);
        const driverLaps = available.filter(item => item.driver === trace?.driver);
        return <div className="rl-lap-slot" key={index} style={{'--slot':colors[index]}}>
          <span className="rl-slot-id" aria-hidden="true">{slotLetters[index]}</span>
          <div className="rl-slot-control">
            <span>{label}</span>
            <div className="rl-slot-fields">
              <select aria-label={`${label} driver`} value={trace?.driver || ''} onChange={event => {
                const driver = event.currentTarget.value;
                const options = available.filter(item => item.driver === driver && !usedByOtherSlot(item));
                const matching = options.find(item => item.lap === trace?.lap) ?? options.find(item => item.lap === 10) ?? options[0];
                changeLap(index,matching?.id ?? '');
              }}>
                {index > 0 && <option value="">{index === 2 ? 'Add driver' : 'None'}</option>}
                {drivers.map(driver => <option key={driver} value={driver}
                  disabled={!available.some(item => item.driver === driver && !usedByOtherSlot(item))}>{driver}</option>)}
              </select>
              {trace && <><select aria-label={label} value={id} onChange={event => changeLap(index,event.currentTarget.value)}>
                {driverLaps.map(item => <option key={item.id} value={item.id} disabled={usedByOtherSlot(item)}>{lapLabel(item)}</option>)}
              </select><ChevronDown size={12} aria-hidden="true"/></>}
            </div>
          </div>
          {trace && <span className="rl-lap-time" title="Recorded lap time">{lapTime(trace.lapTime)}</span>}
        </div>;
      })}
    </div>
    {unavailableLaps.length>0 && <p className="desk-footnote">
      Requested {unavailableLaps.length===1?'lap':'laps'} unavailable in this session: {unavailableLaps.join(', ')}.
      The selectors show laps with archive samples.
    </p>}
    {!initialLap && initialDriver && !driverLap && <p className="desk-footnote">
      No lap telemetry is available for {initialDriver} in this session. The selectors show laps with archive samples.
    </p>}
    {!archive && <div className="desk-empty" role="status">
      {error || 'Loading selected lap samples…'} {error && <button onClick={() => setRetry(x => x + 1)}>Retry</button>}
    </div>}
    {archive && <><div className="rl-analysis">
      <CircuitMap data={archive} {...{traces,cursor,range,layer,setLayer,anchor,selectCorner,expertTools}} onCursor={setCursor}/>
      <section className="rl-telemetry">
        <div className="rl-panel-head"><div><h2>Telemetry</h2>
          <span>{mode==='explorer'?'Choose two laps, then select a turn or move the distance cursor.':'Hover to inspect · Drag to select a segment'}</span></div>
          <output aria-label="Cursor distance"><Crosshair size={14} aria-hidden="true"/>{distanceLabel(cursor)}</output></div>
        <label className="rl-scrub"><span>Distance cursor</span><input type="range" aria-label="Distance cursor" min={0}
          max={maximum} step={1} value={cursor} onChange={event => setCursor(Number(event.target.value))}/></label>
        <div className="rl-readings" aria-label="Sample provenance near cursor">{traces.map((trace,index) => {
          const sample = cursorReadings[index];
          const source = sample?.source;
          const label = source === 'interpolation' ? 'Interpolated'
            : source === 'car_pos' ? 'Aligned sample'
            : source === 'pos' ? 'Position stream'
            : source === 'car' ? 'Car stream'
            : source || 'Source unavailable';
          return <div key={trace.slot}><strong style={{color:trace.color}}>{trace.driver}</strong>
            <small>{sample ? `${label} · ${format(sample.d)} m` : 'No nearby sample'}</small></div>;
        })}</div>
        <div className="rl-charts">{channels.map(channel => channel[0] === 'delta' && !comparisonTraces.length
          ? <div className="rl-chart rl-delta-empty" key={channel[0]}><header><strong>Elapsed delta <small>s · vs A</small></strong></header>
            <p>Choose a comparison lap to see the time difference.</p></div>
          : <Chart key={channel[0]} {...{channel,range,cursor}}
            traces={channel[0] === 'delta' ? comparisonTraces : traces}
            onCursor={setCursor} onRange={bounds => {setAnchor('');setWindow(bounds);onContext?.({corner:''});}}/>)}</div>
      </section>
      <section className="rl-inspector">
        <div className="rl-inspector-controls">
          <div className="rl-panel-head"><div><h2>Segment inspector</h2>
            <span className="rl-segment" key={anchor || 'range'}>{anchor ? `Turn ${anchor} vicinity · ` : window ? 'Custom · ' : 'Full lap · '}
              {distanceLabel(range[0])}–{distanceLabel(range[1])}</span></div>
            <button aria-label="Reset segment" title="Reset segment" onClick={resetWindow}><RotateCcw size={16}/></button>
          </div>
          <div className="rl-segment-controls"><label className="rl-corner-select"><span>Registered corner</span><select aria-label="Registered corner" value={anchor} onChange={event =>
            event.target.value ? selectCorner(event.target.value) : resetWindow()}>
            <option value="">Full lap / custom segment</option>
            {archive.corners.map(c => {const n = `${c.number}${c.letter || ''}`; return <option key={n} value={n}>Turn {n}</option>;})}
          </select></label>
          {expertTools && <div className="rl-bounds">{range.map((bound,index) => <label key={index}>{index ? 'End (m)' : 'Start (m)'}
            <input key={Math.round(bound)} type="number" defaultValue={Math.round(bound)} min={0} max={maximum} step={1}
              onBlur={event => updateBoundary(index,event.target.valueAsNumber)}
              onKeyDown={event => {if (event.key === 'Enter') event.currentTarget.blur();}}/>
          </label>)}</div>}
          </div>
        </div>
        <table><thead><tr><th scope="col">Metric</th>{traces.map(trace => <th key={trace.slot} style={{color:trace.color}}>{trace.driver}<small>Lap {trace.lap}</small></th>)}</tr></thead>
          <tbody>
            <tr><th scope="row">Tyre</th>{traces.map(t => <td key={t.slot}><span className={`rl-compound ${t.compound === 'SOFT' ? 'rl-soft' : ''}`}>{t.compound || 'Unknown'}</span><small>{format(t.age)} laps</small></td>)}</tr>
            <tr><th scope="row">Entry / exit <small>km/h · nearest sample</small></th>{summaries.map((s,i) => <td key={i}>{format(s.entry)} / {format(s.exit)}</td>)}</tr>
            <tr><th scope="row">Anchor speed <small>km/h · matched distance</small></th>{summaries.map((s,i) => <td key={i}>{format(s.apex)}</td>)}</tr>
            <tr><th scope="row">Minimum <small>km/h</small></th>{summaries.map((s,i) => <td key={i}>{format(s.minimum)}</td>)}</tr>
            <tr><th scope="row">First brake transition <small>bracket · m</small></th>{summaries.map((s,i) => <td key={i}>{s.brake ? s.brake.map(d => format(d)).join('–') : '—'}</td>)}</tr>
            <tr><th scope="row">Brake offset vs A <small>range · m</small></th>{summaries.map((s,i) => {
              const reference = summaries[0].brake;
              return <td key={i}>{reference && s.brake && i > 0
                ? `${format(s.brake[0] - reference[1])} to ${format(s.brake[1] - reference[0])}`
                : '—'}</td>;
            })}</tr>
            <tr><th scope="row">Segment elapsed <small>derived · s</small></th>{summaries.map((s,i) => <td key={i}>{format(s.time,2)}</td>)}</tr>
            <tr><th scope="row">Samples</th>{summaries.map((s,i) => <td key={i}>{s.count}</td>)}</tr>
          </tbody></table>
      </section>
    </div>
    <details className="rl-method" open={mode==='researcher'}><summary>Sources and measurement limits</summary>
      <GuideButton topic="trajectories">Metric definitions</GuideButton>
      {layer==='acceleration' && <p>The map derives acceleration from adjacent recorded speed samples at least 0.10 s apart. Colour saturates at ±10 m/s² and gaps stay unconnected.</p>}
      <p>{archive.source}. {archive.geometrySource ? `Registered geometry: ${archive.geometrySource}, layout ${archive.layout}.` : 'Registered geometry is unavailable for this season.'} Line widths are visual only. Archive position traces cannot resolve precise lateral positioning, track boundaries, or physical apexes.</p>
      <p>Distance and elapsed time start at each lap’s first retained sample. Elapsed delta uses bounded interpolation to compare sample-relative elapsed times at the same travelled distance. It is an approximate comparison and can include start-sample offsets.</p>
      <p>Archived channels may already be aligned by the ingestion pipeline. Dashed map segments flag explicitly interpolated archive rows. The corner window uses the reference lap sample nearest the registered anchor, and comparisons use its approximate travelled distance. Chart and map links stop across large gaps. Brake is binary. The first off-to-on interval gives a bracket, with no estimate of pedal pressure or exact onset.</p>
    </details></>}
  </article>;
}
