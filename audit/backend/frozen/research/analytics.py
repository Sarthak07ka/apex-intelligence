"""Conservative, reproducible descriptive analytics; never diagnoses causation."""
import statistics

def stint_trends(laps,stints,race_control=None,pits=None):
    excluded={int(e["lap_number"])+delta for e in (race_control or []) if e.get("lap_number") is not None and (e.get("flag") in {"YELLOW","DOUBLE YELLOW","RED"} or "SAFETY CAR" in e.get("message", "")) for delta in (-1,0,1)}
    pit_laps={(e["driver_number"],e["lap_number"]+delta) for e in (pits or []) if e.get("lap_number") is not None for delta in (-1,0,1)}
    rows=[]
    for s in stints:
        points=[(l['lap_number']-s['lap_start']+s.get('tyre_age_at_start',0),l['lap_duration']) for l in laps if l['driver_number']==s['driver_number'] and s['lap_start']+1<=l['lap_number']<=s['lap_end']-1 and l.get('lap_duration') and not l.get('is_pit_out_lap') and l['lap_number'] not in excluded and (l['driver_number'],l['lap_number']) not in pit_laps]
        if len(points)<8:continue
        median=statistics.median(y for _,y in points)
        points=[(x,y) for x,y in points if abs(y-median)<median*.07]
        if len(points)<8:continue
        xbar=statistics.mean(x for x,_ in points);ybar=statistics.mean(y for _,y in points)
        ss=sum((x-xbar)**2 for x,_ in points)
        if not ss:continue
        slope=sum((x-xbar)*(y-ybar) for x,y in points)/ss
        residual=sum((y-ybar-slope*(x-xbar))**2 for x,y in points)
        se=(residual/(len(points)-2)/ss)**.5
        rows.append(dict(driver=s['driver_number'],compound=s['compound'],n=len(points),slope_seconds_per_lap=slope,standard_error=se,ci95=[slope-1.96*se,slope+1.96*se],evidence='statistical_estimate',caveat='Descriptive filtered stint pace trend; fuel, traffic, weather and track evolution uncontrolled. Not causal tyre degradation. Serial dependence makes confidence interval optimistic.'))
    return rows
