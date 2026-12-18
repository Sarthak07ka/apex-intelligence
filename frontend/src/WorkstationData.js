import {useEffect, useState} from 'react';

export function useWorkstation(path, retry = 0) {
  const [request, setRequest] = useState({path:null, retry:0, data:null, error:''});
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    fetch('/api/v1/workstation' + path, {signal:controller.signal})
      .then(async response => {
        const payload = await response.json();
        if (!response.ok) throw Error(typeof payload.detail === 'string' ? payload.detail : 'The archive request failed.');
        return payload;
      })
      .then(data => {
        if (!controller.signal.aborted) setRequest({path,retry,data,error:''});
      })
      .catch(error => {
        if (!controller.signal.aborted) setRequest({path,retry,data:null,error:error.message});
      });
    return () => controller.abort();
  }, [path,retry]);
  if (path !== request.path || retry !== request.retry) {
    return {data:null,error:'',loading:Boolean(path)};
  }
  return {...request,loading:false};
}

export const racePath = race => race ? `/races/${race.season}/${race.round_number}` : null;

export function archiveSelection(laps, selected) {
  const available = new Set(laps.map(lap=>lap.id));
  const seen = new Set();
  const slots = selected.map(id=>{
    if (!available.has(id) || seen.has(id)) return '';
    seen.add(id);
    return id;
  });
  if (slots[0]) return slots;
  const usable = slots.filter(Boolean);
  if (usable.length) return [...usable,'','',''].slice(0,3);
  const first = laps.find(lap => lap.id === 'VER-10') ?? laps.find(lap => lap.lap === 10) ?? laps[0];
  const second = first && laps.find(lap => lap.driver !== first.driver && lap.lap === first.lap);
  return [first?.id ?? '', second?.id ?? '', ''];
}

export function tyreRuns(laps) {
  const drivers = new Map();
  const unique = new Map();
  for (const lap of laps) {
    if (typeof lap.driver_code !== 'string' || !Number.isInteger(lap.lap_number) || lap.lap_number < 1) continue;
    const key = `${lap.driver_code}:${lap.lap_number}`;
    const previous = unique.get(key);
    if (previous && (previous.compound !== lap.compound || previous.stint !== lap.stint)) {
      unique.set(key, {...lap,compound:null,stint:null});
    } else if (!previous) unique.set(key,lap);
  }
  for (const lap of [...unique.values()].sort((a,b) => a.lap_number - b.lap_number)) {
    if (!drivers.has(lap.driver_code)) drivers.set(lap.driver_code,[]);
    const runs = drivers.get(lap.driver_code);
    const previous = runs.at(-1);
    const compound = lap.compound || 'UNKNOWN';
    if (previous && previous.end + 1 === lap.lap_number && previous.compound === compound && previous.stint === lap.stint) {
      previous.end = lap.lap_number;
    } else {
      runs.push({start:lap.lap_number,end:lap.lap_number,stint:lap.stint,compound});
    }
  }
  return drivers;
}
