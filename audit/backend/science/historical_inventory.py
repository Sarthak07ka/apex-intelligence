"""Read-only assessment of copied historical case artifacts."""
from pathlib import Path
import collections,json
root=Path(__file__).resolve().parents[1]
result=[]
for p in sorted((root/'artifacts').glob('*events.json')):
 d=json.loads(p.read_text());events=d.get('overtakes',[]);incidents=d.get('incidents',[])
 result.append({'artifact':p.name,'season':d.get('season'),'round':d.get('round'),'candidate_rows':len(events),'classifications':dict(collections.Counter(e.get('classification') for e in events)),'duplicate_event_ids':len(events)-len({e.get('id') for e in events}),'invalid_event_timestamps':[e.get('id') for e in events if not isinstance(e.get('timestamp'),str)],'incidents':len(incidents),'incidents_missing_exact_timestamp':sum(e.get('timestamp') is None for e in incidents),'claimed_population_validation':d.get('summary',{}).get('independent_validation')})
print(json.dumps(result,indent=2))
