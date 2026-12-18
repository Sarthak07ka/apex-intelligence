export function median(values) {
  if (!values.length) return null;
  const ordered = [...values].sort((a,b)=>a-b);
  const mid = Math.floor(ordered.length/2);
  return ordered.length%2 ? ordered[mid] : (ordered[mid-1]+ordered[mid])/2;
}

export function cleanRaceLaps(laps) {
  const counts = new Map();
  for (const row of laps) {
    const key = `${row.driver_code}:${row.lap_number}`;
    counts.set(key,(counts.get(key) ?? 0)+1);
  }
  return laps.filter(row => Number.isInteger(row.lap_number) && row.lap_number>1
    && counts.get(`${row.driver_code}:${row.lap_number}`) === 1
    && row.track_status==='1' && row.is_pit_in_lap===false && row.is_pit_out_lap===false
    && Number.isFinite(row.lap_time_ms) && row.lap_time_ms>0);
}

export function pairedRacePace(laps, reference, comparison, ageTolerance) {
  if (reference===comparison) return [];
  const first = new Map(laps.filter(row=>row.driver_code===reference).map(row=>[row.lap_number,row]));
  return laps.flatMap(row=>{
    if (row.driver_code!==comparison) return [];
    const base = first.get(row.lap_number);
    if (!base?.compound || base.compound==='UNKNOWN' || base.compound!==row.compound
      || !Number.isFinite(base.tyre_life) || !Number.isFinite(row.tyre_life)
      || Math.abs(base.tyre_life-row.tyre_life)>ageTolerance) return [];
    return [{lap:row.lap_number, compound:row.compound, referenceAge:base.tyre_life,
      comparisonAge:row.tyre_life, delta:(row.lap_time_ms-base.lap_time_ms)/1000}];
  }).sort((a,b)=>a.lap-b.lap);
}
