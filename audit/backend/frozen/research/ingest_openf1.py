"""Public historical OpenF1 ingestion with durable cache and explicit missing data."""
import json,time,urllib.request,ssl,hashlib
from urllib.error import HTTPError
from pathlib import Path
import certifi
BASE=Path(__file__).parent
PROVENANCE=[]

def fetch(endpoint,query):
    url='https://api.openf1.org/v1/'+endpoint+'?'+query
    cache=BASE/'cache'/'openf1';cache.mkdir(parents=True,exist_ok=True)
    path=cache/(hashlib.sha256(url.encode()).hexdigest()+'.json')
    if path.exists():
        raw=path.read_bytes();meta=path.with_suffix('.meta.json')
        PROVENANCE.append(json.loads(meta.read_text()) if meta.exists() else dict(url=url,sha256=hashlib.sha256(raw).hexdigest(),fetched_at=None,retrieval_status='legacy cache; original retrieval timestamp unrecorded'))
        return json.loads(raw)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url,context=ssl.create_default_context(cafile=certifi.where()),timeout=60) as r: data=json.load(r)
            if not isinstance(data,list): raise ValueError('Expected source array')
            raw=json.dumps(data).encode();tmp=path.with_suffix('.tmp');tmp.write_bytes(raw);tmp.replace(path)
            from datetime import datetime,timezone
            provenance=dict(url=url,sha256=hashlib.sha256(raw).hexdigest(),fetched_at=datetime.now(timezone.utc).isoformat(),retrieval_status='downloaded')
            path.with_suffix('.meta.json').write_text(json.dumps(provenance));PROVENANCE.append(provenance)
            time.sleep(.5);return data
        except HTTPError as error:
            if attempt == 3 or error.code not in (408, 425, 429, 500, 502, 503, 504):
                raise
            delay = 2 ** attempt
            retry_after = error.headers.get("Retry-After") if error.headers else None
            if retry_after:
                from datetime import datetime, timezone
                from email.utils import parsedate_to_datetime
                try:
                    advisory = (float(retry_after) if retry_after.isdecimal() else
                                (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds())
                except (TypeError, ValueError, OverflowError):
                    advisory = None
                if advisory is None or advisory > 120:
                    raise  # Let the operator resume later instead of retrying early.
                delay = max(delay, advisory)
            elif error.code == 429:
                delay = 15 * (attempt + 1)
            time.sleep(delay)
        except Exception:
            if attempt==3:raise
            time.sleep(2**attempt)

def main():
    session=9523;q='session_key=9523';out=dict(season=2024,round=8,race='Monaco Grand Prix',session_key=session,source='OpenF1 historical public API',source_url='https://openf1.org/docs/',missing=[],geometry=None,degradation=[],overtakes=[],overtake_status='Not validated; unavailable')
    for endpoint in ['laps','stints','weather','race_control','drivers','pit']:
        print('fetch',endpoint,flush=True)
        try:out[endpoint]=fetch(endpoint,q)
        except Exception as e:out[endpoint]=[];out['missing'].append(dict(dataset=endpoint,error=str(e)))
    valid=[l for l in out['laps'] if l.get('lap_duration') and l.get('date_start') and not l.get('is_pit_out_lap')]
    if valid:
        from datetime import datetime,timedelta
        lap=min(valid,key=lambda x:x['lap_duration']);start=datetime.fromisoformat(lap['date_start']);end=start+timedelta(seconds=lap['lap_duration'])
        query=q+'&driver_number='+str(lap['driver_number'])+'&date%3E='+start.isoformat().replace('+','%2B')+'&date%3C='+end.isoformat().replace('+','%2B')
        try:
            points=fetch('location',query)
            out['geometry']=dict(points=[dict(X=p['x'],Y=p['y'],Z=p['z'],date=p['date']) for p in points],corners=[],driver=lap['driver_number'],lap=lap['lap_number'],evidence='observed_position_samples',caveat='Fastest lap sampled racing line, source coordinates; corner labels unavailable. Not a surveyed map.')
            out['telemetry']=fetch('car_data',query)
        except Exception as e:out['missing'].append(dict(dataset='geometry/telemetry',error=str(e)))
    from analytics import stint_trends
    out['provenance']=PROVENANCE.copy()
    out['degradation']=stint_trends(out['laps'],out['stints'],out['race_control'],out['pit'])
    (BASE/'data').mkdir(exist_ok=True);path=BASE/'data'/'2024_8.json';tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(out,allow_nan=False));tmp.replace(path);print('saved',path)
if __name__=='__main__':main()
