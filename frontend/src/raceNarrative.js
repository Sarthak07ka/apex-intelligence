const isOnTrack = value=>value===true || value===1;

const eventNames = {
  GENUINE_ON_TRACK:'On-track pass (detector classification)',
  START_GAIN:'Opening-lap position gain',
  START_LOSS:'Opening-lap position loss',
  SUCCESSFUL_DEFENCE:'Position retained',
  CONVERTED_PASS:'Pass recorded',
  RACE_END_OR_DNF:'Race end or retirement',
  INTERRUPTED_PIT:'Pit interruption',
};

export const eventLabel = name=>Object.hasOwn(eventNames,name) ? eventNames[name] : typeof name==='string'
  ? name.replaceAll('_',' ').replace(/^([A-Z\s]+)$/,value=>value[0]+value.slice(1).toLowerCase()) : null;

export function raceNarrative(results,passes) {
  const ranked = results.filter(result=>Number.isInteger(result.grid_position) && result.grid_position>0
    && Number.isInteger(result.position) && result.position>0 && result.status!=='Disqualified')
    .map(row=>({driver:row.driver_code,name:row.driver_name || row.driver_code,start:row.grid_position,
      finish:row.position,gain:row.grid_position-row.position}))
    .sort((a,b)=>b.gain-a.gain || a.finish-b.finish);
  const progress = ranked[0]?.gain>0 ? ranked[0] : null;
  const pass = passes.find(row=>isOnTrack(row.is_genuine_on_track) && row.attacker && row.defender
    && row.overtake_id && Number.isInteger(row.lap_number) && row.lap_number>0);
  return {progress,pass:pass ?? null,classified:ranked.length};
}

export function archiveTyreContext(laps,driver) {
  const candidates = laps.filter(row=>row.driver_code===driver && Number.isInteger(row.lap_number)
    && typeof row.compound==='string' && row.compound!=='UNKNOWN');
  const rows = new Map();
  for (const row of candidates) {
    const old = rows.get(row.lap_number);
    if (old && (old.compound!==row.compound || old.tyre_life!==row.tyre_life)) {
      rows.set(row.lap_number,{compound:null,tyre_life:null});
    } else if (!old) rows.set(row.lap_number,row);
  }
  return rows;
}
