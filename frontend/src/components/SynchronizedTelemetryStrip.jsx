import React, { useMemo } from 'react';

function buildPolyline(distArr, valArr, minV, maxV, width, height, pad = 6) {
  if (!distArr?.length || !valArr?.length) return '';
  const maxD = distArr[distArr.length - 1] || 1;
  const spanV = Math.max(1e-6, maxV - minV);
  const parts = [];
  let penDown = false;
  for (let i = 0; i < distArr.length; i++) {
    const v = valArr[i];
    if (v === null || v === undefined || !Number.isFinite(Number(v))) {
      penDown = false;
      continue;
    }
    const x = (distArr[i] / maxD) * width;
    const y = height - pad - ((Number(v) - minV) / spanV) * (height - pad * 2);
    parts.push(`${penDown ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`);
    penDown = true;
  }
  return parts.join(' ');
}

function sampleAtFraction(arr, frac) {
  if (!Array.isArray(arr) || !arr.length) return null;
  const idx = Math.min(arr.length - 1, Math.max(0, Math.round(frac * (arr.length - 1))));
  const v = arr[idx];
  return v === null || v === undefined || !Number.isFinite(Number(v)) ? null : Number(v);
}

export default function SynchronizedTelemetryStrip({
  compareData,
  driver1,
  driver2,
  lapProgress = 0,
  loading = false,
  error = '',
  demo = false,
}) {
  const series = compareData?.series || {};
  const s1 = driver1 ? series[driver1] : null;
  const s2 = driver2 && driver2 !== driver1 ? series[driver2] : null;
  const dist = s1?.distance_m || s2?.distance_m || [];
  const frac = Math.min(1, Math.max(0, lapProgress));
  const cursorX = (frac * 100).toFixed(2);

  const channels = useMemo(() => {
    if (!dist.length) return [];
    const list = [
      { key: 'speed_kmh', label: 'Speed', unit: 'km/h', min: 40, max: 350, h: 64 },
      { key: 'throttle_pct', label: 'Throttle', unit: '%', min: 0, max: 105, h: 40 },
      { key: 'brake', label: 'Brake', unit: '', min: 0, max: 1.1, h: 28 },
      { key: 'gear', label: 'Gear', unit: '', min: 0, max: 8.5, h: 32 },
    ];
    if (s1?.rpm?.some((v) => v != null) || s2?.rpm?.some((v) => v != null)) {
      list.push({ key: 'rpm', label: 'RPM', unit: '', min: 4000, max: 13500, h: 36 });
    }
    if (s2?.delta_to_ref_s?.some((v) => v != null)) {
      const vals = s2.delta_to_ref_s.filter((v) => v != null);
      const maxAbs = Math.max(0.5, ...vals.map((v) => Math.abs(v)));
      list.push({ key: 'delta_to_ref_s', label: `Delta (${driver2} vs ${driver1})`, unit: 's', min: -maxAbs, max: maxAbs, h: 42 });
    }
    return list;
  }, [dist.length, s1, s2, driver1, driver2]);

  if (loading && !dist.length) {
    return <div className="rc-empty">Loading distance-aligned lap telemetry…</div>;
  }
  if (error) {
    return (
      <div className="rc-empty rc-warn" role="status">
        {error} (Zero synthetic telemetry substituted.)
      </div>
    );
  }
  if (!dist.length || (!s1 && !s2)) {
    return (
      <div className="rc-empty">
        Distance-aligned lap telemetry unavailable for current selection. Scrub to an active lap or switch to a supported race.
      </div>
    );
  }

  return (
    <div className="rc-telemetry-strip">
      <div className="rc-telem-legend">
        <span>
          {driver1 && (
            <strong style={{ color: '#F22D40' }}>
              ■ {driver1} (L{s1?.lap_number ?? '—'})
            </strong>
          )}
          {driver2 && s2 && (
            <strong style={{ color: '#27F4D2', marginLeft: 12 }}>
              ■ {driver2} (L{s2?.lap_number ?? '—'})
            </strong>
          )}
        </span>
        <span className="rc-muted">
          {demo ? 'SYNTHETIC DEMO PROFILES' : 'DISTANCE-ALIGNED TELEMETRY · INDEPENDENT DRIVER TRACES'}
        </span>
      </div>

      <div className="rc-telem-channels">
        {channels.map((ch) => {
          const v1 = s1 ? sampleAtFraction(s1[ch.key], frac) : null;
          const v2 = s2 ? sampleAtFraction(s2[ch.key], frac) : null;
          const d1 = s1 ? buildPolyline(s1.distance_m, s1[ch.key], ch.min, ch.max, 600, ch.h) : '';
          const d2 = s2 ? buildPolyline(s2.distance_m, s2[ch.key], ch.min, ch.max, 600, ch.h) : '';
          return (
            <div className="rc-channel-row" key={ch.key}>
              <div className="rc-channel-meta">
                <span className="rc-ch-name">{ch.label}</span>
                <span className="rc-ch-vals">
                  {driver1 && <b style={{ color: '#F1F4F7' }}>{v1 !== null ? v1 : '—'}</b>}
                  {driver2 && s2 && (
                    <b style={{ color: '#27F4D2', marginLeft: 8 }}>{v2 !== null ? v2 : '—'}</b>
                  )}
                  {ch.unit && <small> {ch.unit}</small>}
                </span>
              </div>
              <div className="rc-channel-svg-wrap">
                <svg viewBox={`0 0 600 ${ch.h}`} preserveAspectRatio="none" className="rc-channel-svg" role="img" aria-label={`${ch.label} comparison`}>
                  {ch.key === 'delta_to_ref_s' && (
                    <line x1="0" y1={ch.h / 2} x2="600" y2={ch.h / 2} stroke="#283546" strokeWidth="1" strokeDasharray="3 3" />
                  )}
                  {d2 && <path d={d2} fill="none" stroke="#27F4D2" strokeWidth="1.75" />}
                  {d1 && <path d={d1} fill="none" stroke="#F22D40" strokeWidth="1.9" />}
                </svg>
                <div className="rc-telem-cursor" style={{ left: `${cursorX}%` }} />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
