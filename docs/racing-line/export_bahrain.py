import argparse
import duckdb,json,math
from pathlib import Path
parser = argparse.ArgumentParser(description='Export the bounded 2024 Bahrain development sample.')
parser.add_argument('archive_root', type=Path)
parser.add_argument('race_detail_json', type=Path)
args = parser.parse_args()
root = args.archive_root
detail = json.loads(args.race_detail_json.read_text())['response']
assert (detail['race']['season'],detail['race']['round_number'])==(2024,1)
c=duckdb.connect(str(root/'apex_analytical.duckdb'),read_only=True)
p=root/'parquet/telemetry/season=2024/round=01/R.parquet'
traces=[]
for driver in ('VER','PER','SAI'):
 for lap in (10,11,30):
  meta=c.execute("select compound,tyre_life,lap_time_ms from laps where season=2024 and round_number=1 and session_code='R' and driver_code=? and lap_number=?",[driver,lap]).fetchone()
  rows=c.execute("""select session_time_s,distance_m,x,y,speed_kmh,throttle_pct,brake,provenance_source
  from read_parquet(?) where season=2024 and round_number=1 and session_code='R' and driver_code=? and lap_number=? order by session_time_s""",[str(p),driver,lap]).fetchall()
  if rows and meta:traces.append(dict(id=f'{driver}-{lap}',driver=driver,lap=lap,compound=meta[0],age=meta[1],lapTime=meta[2],rows=rows))
layout=detail['circuit']
out=dict(race=detail['race']['race_name'],season=2024,round=1,session='Race',source='APEX development archive · OpenF1 telemetry',layout=layout['layout_version'],geometrySource=layout['source'],geometry=layout['geometry'],corners=layout['corners'],traces=traces)
def clean(v):
 if isinstance(v,(tuple,list)):return [clean(x) for x in v]
 if isinstance(v,dict):return {k:clean(x) for k,x in v.items()}
 return None if isinstance(v,float) and not math.isfinite(v) else v
Path('frontend/public/archive/bahrain-2024-racing-line.json').write_text(json.dumps(clean(out),separators=(',',':'),allow_nan=False))
