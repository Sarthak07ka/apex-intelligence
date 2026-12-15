"""Audit-only candidate guards. Not installed in or approved for the backend."""
import hashlib
import json
import math


class EvidenceMismatch(ValueError):
 pass


def reconciled_observations(rows, timestamp=lambda row:row[0]):
 """Drop conflicting time-key groups and retain only exact duplicate copies once."""
 groups={}
 for row in rows:
  key=timestamp(row)
  groups.setdefault(key,[]).append(row)
 result=[]
 for key,entries in sorted(groups.items()):
  distinct={json.dumps(row,sort_keys=True,allow_nan=False) for row in entries}
  if len(distinct)==1:
   result.append(entries[0])
 return result


def validated_cache(raw, proof, session, driver=0):
 if hashlib.sha256(raw).hexdigest()!=proof["sha256"]:
  raise EvidenceMismatch("Cache hash mismatch")
 rows=json.loads(raw,parse_constant=lambda value: (_ for _ in ()).throw(EvidenceMismatch("Nonfinite number")))
 if not isinstance(rows,list) or len(rows)!=proof["rows"]:
  raise EvidenceMismatch("Cache count mismatch")
 if any(not isinstance(row,dict) or row.get("session_key")!=session or
        driver and row.get("driver_number")!=driver for row in rows):
  raise EvidenceMismatch("Cache identity mismatch")
 return rows


def validate_identity(identity, season, round_number):
 if (identity.get("season"),identity.get("round"))!=(season,round_number):
  raise EvidenceMismatch("Race index mismatch")


def censoring_bounds(issued, observed_squared_errors):
 if issued<1 or len(observed_squared_errors)>issued:
  raise ValueError("Invalid issued and scored count")
 total=sum(observed_squared_errors)
 return {"brier_lower":total/issued,"brier_upper":(total+issued-len(observed_squared_errors))/issued,
         "scope":"Worst-case bounds for unobserved binary labels, assuming forecasts lie in [0,1]."}
