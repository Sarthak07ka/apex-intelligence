"""Reproducible one-race timing and geometry export; no inferred passes."""
import argparse, json, os
from pathlib import Path
import fastf1
import pandas as pd
from scipy.stats import linregress
BASE=Path(__file__).parent

def fit_degradation(laps):
    """Unadjusted within-stint slope: descriptive pace trend, not causal tyre wear."""
    rows=[]
    for (driver,stint),g in laps.groupby(['Driver','Stint']):
        clean=g[(g.IsAccurate==True)&g.PitInTime.isna()&g.PitOutTime.isna()&(g.TrackStatus=='1')].copy()
        clean['seconds']=clean.LapTime.dt.total_seconds()
        clean=clean.dropna(subset=['TyreLife','seconds'])
        if len(clean)<6 or clean.TyreLife.nunique()<3: continue
        fit=linregress(clean.TyreLife,clean.seconds)
        rows.append(dict(driver=driver,stint=int(stint),compound=str(clean.Compound.iloc[0]),n=len(clean),slope_seconds_per_lap=fit.slope,standard_error=fit.stderr,ci95=[fit.slope-1.96*fit.stderr,fit.slope+1.96*fit.stderr],r_squared=fit.rvalue**2,evidence='statistical_estimate',caveat='Unadjusted for fuel, traffic, weather and track evolution; slope is not isolated tyre degradation.'))
    return rows

def main():
    p=argparse.ArgumentParser();p.add_argument('--season',type=int,default=2024);p.add_argument('--round',type=int,default=8);a=p.parse_args()
    cache=BASE/'cache';cache.mkdir(exist_ok=True);(BASE/'data').mkdir(exist_ok=True)
    fastf1.Cache.enable_cache(str(cache))
    session=fastf1.get_session(a.season,a.round,'R');session.load()
    laps=session.laps
    export=[]
    for _,l in laps.iterrows():
        def val(k):
            v=l.get(k);return None if pd.isna(v) else v.total_seconds() if hasattr(v,'total_seconds') else v.item() if hasattr(v,'item') else v
        export.append({k:val(k) for k in ['Driver','DriverNumber','Team','LapNumber','LapTime','Position','Stint','Compound','TyreLife','TrackStatus','IsAccurate','PitInTime','PitOutTime','Sector1Time','Sector2Time','Sector3Time']})
    fastest=laps.pick_fastest();tel=fastest.get_telemetry();info=session.get_circuit_info()
    track=tel.iloc[::3][['X','Y','Distance','Speed','Throttle','Brake','nGear']].rename(columns={'nGear':'gear'}).to_dict('records')
    corners=info.corners[['Number','Letter','X','Y','Distance','Angle']].to_dict('records')
    out=dict(season=a.season,round=a.round,race=session.event.EventName,source='FastF1 / Formula 1 live timing',source_url='https://docs.fastf1.dev/',geometry=dict(points=track,corners=corners,driver=str(fastest.Driver),lap=int(fastest.LapNumber),evidence='observed_position_samples',caveat='Sampled racing line; not a surveyed circuit boundary. Coordinate units are source coordinates.'),laps=export,degradation=fit_degradation(laps),overtakes=[],overtake_status='Unavailable: timing position changes alone are insufficient to validate on-track overtakes.',race_control=json.loads(session.race_control_messages.to_json(orient='records',date_format='iso')))
    path=BASE/'data'/f'{a.season}_{a.round}_fastf1.json';tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(out,allow_nan=False,default=str));tmp.replace(path);print(path)
if __name__=='__main__':main()
