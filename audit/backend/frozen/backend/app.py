"""APEX local research API. Python 3.11+, only certifi is optional."""
from __future__ import annotations
import sys
import argparse, hashlib, json, os, sqlite3, ssl, threading, time, uuid, fcntl, statistics
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from email.utils import parsedate_to_datetime

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('APEX_DATA_DIR', ROOT / 'data'))
BASE = 'https://api.jolpi.ca/ergast/f1/'
LOCK = threading.Lock()

def now(): return datetime.now(timezone.utc).isoformat()
class CatalogConnection(sqlite3.Connection):
    """Commit or roll back on context exit, then release the file descriptor."""

    def __exit__(self, exc_type, exc, traceback):
        try:
            return super().__exit__(exc_type, exc, traceback)
        finally:
            self.close()


def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DATA / 'apex.sqlite', timeout=30, factory=CatalogConnection)
    c.row_factory = sqlite3.Row
    c.execute('pragma journal_mode=WAL')
    c.executescript('''CREATE TABLE IF NOT EXISTS cache(url TEXT PRIMARY KEY, fetched_at TEXT, body TEXT);
    CREATE TABLE IF NOT EXISTS races(season INTEGER, round INTEGER, body TEXT, PRIMARY KEY(season,round));
    CREATE TABLE IF NOT EXISTS details(season INTEGER, round INTEGER, kind TEXT, body TEXT, PRIMARY KEY(season,round,kind));
    CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,kind TEXT,status TEXT,started_at TEXT,finished_at TEXT,error TEXT,logs TEXT);
    ''')
    return c

def context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError: return ssl.create_default_context()

def retry_delay(header, fallback):
    if not header:
        return fallback
    try:
        return max(fallback, float(int(header)))
    except ValueError:
        try:
            return max(fallback, (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return fallback


def throttle_request():
    # A disk lock keeps the request budget shared across API and command-line workers.
    with (DATA / "request-budget").open("a+") as marker:
        fcntl.flock(marker, fcntl.LOCK_EX)
        marker.seek(0)
        stored = marker.read().strip()
        if stored:
            time.sleep(max(0, float(stored) - time.time()))
        marker.seek(0)
        marker.truncate()
        marker.write(str(time.time() + 8))
        marker.flush()


def fetch(path, refresh=False):
    url = BASE + path
    with connect() as c:
        row = c.execute('select * from cache where url=?',(url,)).fetchone()
    if row and not refresh: return json.loads(row['body'])
    for attempt in range(5):
        try:
            throttle_request()
            req = Request(url, headers={'User-Agent':'APEX-Research/0.1 (local historical research)'})
            with urlopen(req, timeout=45, context=context()) as r: body=json.load(r)
            if 'MRData' not in body: raise ValueError('Missing MRData source envelope')
            with connect() as c: c.execute('insert or replace into cache values(?,?,?)',(url,now(),json.dumps(body)))
            return body
        except HTTPError as error:
            if attempt == 4 or (error.code < 500 and error.code not in (408, 429)):
                raise
            delay = retry_delay(error.headers.get("Retry-After"), 60 if error.code == 429 else 2**attempt)
            time.sleep(delay)
        except (TimeoutError, OSError):
            if attempt == 4: raise
            time.sleep(min(2**attempt,16))

def paginated(path):
    offset=0; records=[]
    while True:
        m=fetch(path+f'?limit=100&offset={offset}')['MRData']
        races=m.get('RaceTable',{}).get('Races',[])
        if not races: break
        race=races[0]
        key=next((k for k in ('Laps','PitStops','Results') if k in race),None)
        if key: records.extend(race[key])
        offset += int(m.get('limit',100))
        if offset >= int(m.get('total',0)): break
    return records

def log(job,message):
    if not job: return
    with connect() as c:
        row=c.execute('select logs from jobs where id=?',(job,)).fetchone()
        logs=json.loads(row['logs']);logs.append({'time':now(),'message':message})
        c.execute('update jobs set logs=? where id=?',(json.dumps(logs),job))

def ingest(season,round_=None,detail=False,job=None):
    if not 2022 <= season <= 2026: raise ValueError('Season must be 2022–2026')
    path=f'{season}/'+(f'{round_}/' if round_ else '')+'results.json'
    offset=0; count=0
    while True:
        m=fetch(path+f'?limit=100&offset={offset}')['MRData']
        for race in m.get('RaceTable',{}).get('Races',[]):
            s,r=int(race['season']),int(race['round'])
            with connect() as c:
                old=c.execute('select body from races where season=? and round=?',(s,r)).fetchone()
                if old:
                    existing=json.loads(old['body']);merged={v['Driver']['driverId']:v for v in existing.get('Results',[])}
                    merged.update({v['Driver']['driverId']:v for v in race.get('Results',[])})
                    race['Results']=sorted(merged.values(),key=lambda x:int(x['position']))
                c.execute('insert or replace into races values(?,?,?)',(s,r,json.dumps(race)))
            count+=1
        offset+=int(m.get('limit',100))
        log(job,f'{season}: cached results page through record {min(offset,int(m.get("total",0)))}')
        if offset>=int(m.get('total',0)): break
    if detail:
        with connect() as c:
            rounds=[row['round'] for row in c.execute('select round from races where season=?'+(' and round=?' if round_ else ''),(season,round_) if round_ else (season,))]
        for r in rounds:
            for kind,endpoint in [('laps','laps'),('pitStops','pitstops')]:
                with connect() as c:
                    existing = c.execute('select 1 from details where season=? and round=? and kind=?',
                                         (season, r, kind)).fetchone()
                if existing:
                    continue
                records=paginated(f'{season}/{r}/{endpoint}.json')
                # Jolpica paginates lap timing records; merge duplicated lap containers.
                if kind=='laps':
                    laps={}
                    for lap in records:
                        slot=laps.setdefault(lap['number'],{})
                        slot.update({t['driverId']:t for t in lap['Timings']})
                    records=[{'number':n,'Timings':list(v.values())} for n,v in sorted(laps.items(),key=lambda p:int(p[0]))]
                with connect() as c: c.execute('insert or replace into details values(?,?,?,?)',(season,r,kind,json.dumps(records)))
                log(job,f'{season} round {r}: stored {len(records)} {kind} containers')
    return count

def recover_interrupted_jobs():
    # Only mark orphaned jobs when no process owns the ingestion lock.
    DATA.mkdir(parents=True,exist_ok=True)
    with open(DATA/'ingestion.lock','a+') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return
        try:
            with connect() as c:
                c.execute("update jobs set status='interrupted',finished_at=?,error='Worker exited before completion; retry resumes cached pages.' where status='running'",(now(),))
        finally: fcntl.flock(lock,fcntl.LOCK_UN)

def jobs():
    recover_interrupted_jobs()
    with connect() as c: rows=c.execute('select * from jobs order by started_at desc limit 30').fetchall()
    return [{**dict(r),'logs':json.loads(r['logs'])} for r in rows]

def start_job(season,round_=None,detail=False):
    if not LOCK.acquire(blocking=False): raise ValueError('An ingestion job is already running in this process')
    DATA.mkdir(parents=True,exist_ok=True)
    job_lock=open(DATA/'ingestion.lock','a+')
    try: fcntl.flock(job_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        job_lock.close();LOCK.release();raise ValueError('Another ingestion process is running')
    ident=uuid.uuid4().hex
    with connect() as c: c.execute('insert into jobs values(?,?,?,?,?,?,?)',(ident,f'ingest {season}'+(f'/{round_}' if round_ else ''),'running',now(),None,None,'[]'))
    def run():
        try:
            ingest(season,round_,detail,ident)
            with connect() as c: c.execute('update jobs set status=?,finished_at=? where id=?',('completed',now(),ident))
        except Exception as exc:
            with connect() as c: c.execute('update jobs set status=?,finished_at=?,error=? where id=?',('failed',now(),str(exc),ident))
        finally:
            fcntl.flock(job_lock,fcntl.LOCK_UN);job_lock.close();LOCK.release()
    threading.Thread(target=run,daemon=True).start()
    return ident

def race_data(season,round_):
    with connect() as c:
        row=c.execute('select body from races where season=? and round=?',(season,round_)).fetchone()
        if not row: return None
        details={r['kind']:json.loads(r['body']) for r in c.execute('select * from details where season=? and round=?',(season,round_))}
        provenance=[{'url':r['url'],'fetched_at':r['fetched_at'],'classification':'observed source record'} for r in c.execute('select url,fetched_at from cache where url like ? or url like ?',(BASE+f'{season}/{round_}/%',BASE+f'{season}/results.json%'))]
    race=json.loads(row['body']);laps=details.get('laps',[]);stops=details.get('pitStops',[])
    changes=[];previous={}
    for lap in laps:
        for t in lap['Timings']:
            driver=t['driverId'];p=int(t['position'])
            if driver in previous and previous[driver]!=p:
                changes.append({'lap':int(lap['number']),'driverId':driver,'from':previous[driver],'to':p,'classification':'timing position change — not validated overtake','evidence':'derived','location':None})
            previous[driver]=p
    return {'race':race,'laps':laps,'pitStops':stops,'positionChanges':changes,'provenance':provenance,'coverage':{'results':len(race.get('Results',[])),'lap_records':sum(len(l['Timings']) for l in laps),'pit_stops':len(stops),'telemetry':False,'validated_overtakes':None,'incidents':None}}

def coverage():
    seasons=[]
    with connect() as c:
        for season in range(2022,2027):
            rows=c.execute('select body from races where season=?',(season,)).fetchall()
            summary={'season':season,'races':len(rows),'results':sum(len(json.loads(r['body']).get('Results',[])) for r in rows),'lap_records':0,'pit_stops':0}
            for row in c.execute('select kind,body from details where season=?',(season,)):
                data=json.loads(row['body'])
                summary['lap_records' if row['kind']=='laps' else 'pit_stops']+=sum(len(l['Timings']) for l in data) if row['kind']=='laps' else len(data)
            seasons.append(summary)
    return {'seasons':seasons,'totals':{k:sum(s[k] for s in seasons) for k in ('races','results','lap_records','pit_stops')},'limitations':['Jolpica lap positions are not validated overtakes.','Telemetry, tyres, weather, incidents and circuit geometry require additional sources.','Counts describe ingested source records, not independently verified historical completeness.','2026 availability follows source coverage; no future records are fabricated.']}

def comparison(season):
    """Descriptive classification aggregation, never a causal driver skill model."""
    if not 2022 <= season <= 2026: raise ValueError('Season must be 2022–2026')
    with connect() as c:
        races=[json.loads(r['body']) for r in c.execute('select body from races where season=? order by round',(season,))]
    drivers={};constructors={}
    for race in races:
        for result in race.get('Results',[]):
            d=result['Driver'];team=result['Constructor'];status=result.get('status','Unknown')
            started=status.casefold() not in ('did not start','did not qualify','did not prequalify','withdrew','withdrawn')
            finished=status in ('Finished','Lapped') or (status.startswith('+') and 'Lap' in status)
            record={'round':int(race['round']),'raceName':race['raceName'],'position':int(result['position']),'grid':int(result.get('grid',0)),'points':float(result['points']),'status':status,'started':started,'finished':finished,'driverId':d['driverId'],'constructorId':team['constructorId']}
            driver=drivers.setdefault(d['driverId'],{'driverId':d['driverId'],'name':d['givenName']+' '+d['familyName'],'code':d.get('code'),'constructors':{},'series':[]})
            driver['constructors'][team['constructorId']]=team['name'];driver['series'].append(record)
            constructor=constructors.setdefault(team['constructorId'],{'constructorId':team['constructorId'],'name':team['name'],'drivers':{},'series':[]})
            constructor['drivers'][d['driverId']]=driver['name'];constructor['series'].append(record)
    def aggregate(entity):
        records=entity['series'];started=[r for r in records if r['started']];positions=[r['position'] for r in started]
        points=sum(r['points'] for r in records);starts=len(started)
        return {**entity,'entries':len(records),'starts':starts,'points':points,'wins':sum(r['position']==1 for r in started),'podiums':sum(r['position']<=3 for r in started),'classified_finishes':sum(r['finished'] for r in started),'non_finishes':sum(not r['finished'] for r in started),'mean_position':round(statistics.mean(positions),3) if positions else None,'position_stddev':round(statistics.pstdev(positions),3) if positions else None,'points_per_start':round(points/starts,3) if starts else None,'points_finish_rate':round(sum(r['points']>0 for r in started)/starts,4) if starts else None}
    return {'season':season,'races':len(races),'drivers':sorted((aggregate(d) for d in drivers.values()),key=lambda d:(-d['points'],d['name'])),'constructors':sorted((aggregate(d) for d in constructors.values()),key=lambda d:(-d['points'],d['name'])),'methodology':{'classification':'derived descriptive aggregation','scope':'Grand Prix results only; excludes sprint points and championship penalty adjustments. Not official championship standings.','starts':'Entries excluding source statuses Did not start, Did not qualify, Did not prequalify, Withdrew, Withdrawn.','consistency':'Population standard deviation of classification position across started entries, including non-finishes. Lower spread does not establish stronger driving.','finishes':'Finished, Lapped or +N Lap(s) statuses; non-finishes include disqualifications and retirements and do not identify mechanical cause.','constructor_denominator':'Car starts, not race weekends; driver changes reconciled by source constructorId.','points_finish_rate':'Fraction of starts with positive points, including historical fastest-lap points.','confounding':'Car performance, reliability, field size, schedule and teammate strength confound comparisons.','source':'Jolpica cached race classifications','uncertainty':'No predictive or causal confidence interval is claimed.'}}

def archive_worker(path):
    """Classify heartbeat freshness without inferring liveness from old rows."""
    try:
        heartbeat = json.loads(path.read_text())
        timestamp = datetime.fromisoformat(heartbeat["heartbeat_at"])
        age = (datetime.now(timezone.utc) - timestamp).total_seconds()
        state = heartbeat["status"]
        if state == "running":
            state = "recent_heartbeat" if 0 <= age <= 45 else "stale_or_unknown"
        return {**heartbeat, "state": state}
    except (OSError, ValueError, TypeError, KeyError):
        return {"state": "unknown"}


def archive_coverage():
    """Report checkpointed source partitions without loading raw samples."""
    path = ROOT.parent / "research/data/archive.sqlite"
    worker = archive_worker(path.with_name("archive-worker.json"))
    processor = archive_worker(path.with_name("processing-worker.json"))
    try:
        recorded = json.loads(path.with_name("processing-state.json").read_text())
        indexes = [{"race_id": key, **{field: value[field] for field in
                    ("status", "started_at", "finished_at", "bytes", "adopted") if field in value}}
                   for key, value in sorted(recorded.items())]
    except (OSError, ValueError, TypeError, AttributeError):
        indexes = []
    processing = {"worker": processor, "indexes": indexes}
    if not path.exists():
        return {"partitions": [], "worker": worker, "processing": processing, "scope": "OpenF1 archive has not run"}
    from contextlib import closing
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""
            SELECT season, round, session, endpoint, status, count(*) AS partitions,
                   sum(rows) AS source_rows, max(updated_at) AS updated_at
            FROM partitions GROUP BY season, round, session, endpoint, status
            ORDER BY season, round, endpoint, status
        """)
        return {"partitions": [dict(row) for row in rows], "worker": worker, "processing": processing,
                "scope": "Checkpointed OpenF1 partitions. Rows are source samples, not proof of completeness."}


sys.path.insert(0, str(ROOT.parent))
from backend.analysis_api import dispatch
from backend.catalog_api import catalog
from research.strategy_scenarios import evaluate_scenarios


class Handler(BaseHTTPRequestHandler):
    def send(self,data,status=200):
        body=json.dumps(data).encode();self.send_response(status)
        self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)))
        self.send_header('Access-Control-Allow-Origin','*');self.end_headers();self.wfile.write(body)
    def do_OPTIONS(self):
        self.send_response(204);self.send_header('Access-Control-Allow-Origin','*');self.send_header('Access-Control-Allow-Headers','Content-Type');self.send_header('Access-Control-Allow-Methods','GET,POST,OPTIONS');self.end_headers()
    def do_GET(self):
        p=urlparse(self.path);q=parse_qs(p.query)
        try:
            if p.path in ('/api/v1/races', '/api/v1/circuits'):
                return self.send(catalog(connect, ROOT.parent/'research/data', q, circuits=p.path.endswith('/circuits')))
            if p.path in ('/api/v1/drivers','/api/v1/constructors'):
                season = int(q.get('season',['2024'])[0])
                key = p.path.rsplit('/',1)[1]
                comparison_data = comparison(season)
                return self.send({'season': season, 'races': comparison_data['races'],
                                  key: comparison_data[key], 'methodology': comparison_data['methodology']})
            if p.path.startswith('/api/v1/'):
                payload, status = dispatch(p.path, q, coverage, archive_coverage, jobs)
                return self.send(payload, status)
            if p.path=='/api/health': return self.send({'status':'ok','time':now()})
            if p.path=='/api/coverage': return self.send(coverage())
            if p.path=='/api/jobs': return self.send({'jobs':jobs()})
            if p.path=='/api/archive': return self.send(archive_coverage())
            season=int(q.get('season',['2024'])[0])
            if p.path=='/api/comparison': return self.send(comparison(season))
            if p.path=='/api/races':
                with connect() as c: races=[json.loads(r['body']) for r in c.execute('select body from races where season=? order by round',(season,))]
                return self.send({'races':[{k:v for k,v in r.items() if k!='Results'} for r in races]})
            if p.path=='/api/research':
                file=ROOT.parent/'research'/'data'/f'{season}_{int(q.get("round",["8"])[0])}.json'
                return self.send(json.loads(file.read_text()) if file.exists() else {'available':False,'reason':'Research pipeline has not produced this race yet'},200)
            if p.path=='/api/race':
                data=race_data(season,int(q.get('round',['1'])[0]));return self.send(data or {'error':'Race not ingested'},200 if data else 404)
            return self.send({'error':'Not found'},404)
        except (ValueError,KeyError,TypeError) as exc: self.send({'error':str(exc)},400)
        except sqlite3.Error:
            self.send({'error':'Research store temporarily unavailable'},503)
    def do_POST(self):
        origin=self.headers.get('Origin')
        if origin and urlparse(origin).hostname not in ('localhost','127.0.0.1','::1'): return self.send({'error':'Only local origins may submit requests'},403)
        if self.path not in ('/api/ingest', '/api/v1/strategy/scenarios'):
            return self.send({'error':'Not found'},404)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if size<0: raise ValueError('Invalid Content-Length')
            if size>4096: return self.send({'error':'Request too large'},413)
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict): raise ValueError('Expected a JSON object')
            if self.path == '/api/v1/strategy/scenarios':
                return self.send(evaluate_scenarios(**data))
            season=int(data['season']);r=data.get('round')
            if not 2022<=season<=2026 or (r is not None and not 1<=int(r)<=30): raise ValueError('Invalid season or round')
            return self.send({'job_id':start_job(season,int(r) if r else None,bool(data.get('detail',False)))},202)
        except (ValueError,KeyError,TypeError) as exc: self.send({'error':str(exc)},400)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8000);parser.add_argument('--ingest',type=int);parser.add_argument('--round',type=int);parser.add_argument('--detail',action='store_true');args=parser.parse_args()
    connect().close()
    if args.ingest:
        job=start_job(args.ingest,args.round,args.detail)
        while next(j for j in jobs() if j['id']==job)['status']=='running': time.sleep(.2)
        result = next(j for j in jobs() if j['id']==job)
        print(json.dumps(result,indent=2))
        if result['status'] != 'completed':
            raise SystemExit(1)
        return
    print(f'APEX API http://127.0.0.1:{args.port}',flush=True)
    ThreadingHTTPServer(('127.0.0.1',args.port),Handler).serve_forever()
if __name__=='__main__': main()
