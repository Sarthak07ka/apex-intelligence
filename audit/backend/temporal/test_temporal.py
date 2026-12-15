"""Independent adversarial fixtures. Synthetic data are not historical accuracy evidence."""
import copy
import dataclasses
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

AUDIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AUDIT/'frozen'))
from research import predict_gap as gap, predict_pace as pace, predict_strategy as strategy
from research import replicate_gap as replicate


def observed(n, start, duration, driver=44):
    return driver, start*1_000_000, {'lap_number':n,'lap_duration':duration,'is_pit_out_lap':False}


def gap_database(path, future=True):
    db=sqlite3.connect(path)
    db.executescript('CREATE TABLE identity(season,round,session,built_at); CREATE TABLE samples(endpoint,driver,time_us,payload);')
    db.execute('INSERT INTO identity VALUES(2023,1,7953,"audit-fixture")')
    records=[('race_control',0,0,{'message':'SESSION STARTED'}),
             ('race_control',0,50_000_000,{'flag':'CHEQUERED'}),('drivers',44,None,{})]
    records += [('intervals',44,t*1_000_000,{'interval':g,'gap_to_leader':9})
                for t,g in [(15,2),(20,.5),(25,2)]+([(30,.8),(35,2),(40,.7)] if future else [])]
    db.executemany('INSERT INTO samples VALUES(?,?,?,?)',[(a,b,c,json.dumps(d)) for a,b,c,d in records]);db.commit();db.close()


def race(day):
    return {'race':f'audit-{day}','date':f'2024-03-{day:02}','circuit':'audit', 'stops':8,'excluded':{},
            'observations':[{'planned_pit_lap':12,'target_s':day+20} for _ in range(8)]}


class TemporalAudit(unittest.TestCase):
    def test_gap_future_missingness_keeps_issuance_but_changes_scored_training_cohort(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/'a.sqlite',Path(tmp)/'b.sqlite';gap_database(a);gap_database(b,False)
            complete,missing=gap.race_examples(a),gap.race_examples(b)
            self.assertGreaterEqual(complete['eligible_forecasts'],missing['eligible_forecasts'])
            # Compare the forecast issued at 20s directly; its eligibility is identical.
            prefix=[(15_000_000,{'interval':2,'gap_to_leader':9}),(20_000_000,{'interval':.5,'gap_to_leader':9})]
            future=prefix+[(30_000_000,{'interval':.8,'gap_to_leader':9})]
            self.assertEqual(gap.feature_vector(prefix,[x[0] for x in prefix],20_000_000),
                             gap.feature_vector(future,[x[0] for x in future],20_000_000))
            self.assertGreater(complete['scoreable_forecasts'],missing['scoreable_forecasts'])
            self.assertGreater(len(complete['x']),len(missing['x']))

    def test_censoring_can_create_apparently_perfect_calibration(self):
        result=gap.scores([0],[.01])
        all_outcomes=gap.scores([0,1],[.01,.01])
        self.assertLess(result['brier'],.001)
        self.assertGreater(all_outcomes['brier'],.49)

    def test_gap_future_packet_cannot_change_cutoff_feature(self):
        rows=[(5_000_000,{'interval':1.4,'gap_to_leader':9}),(10_000_000,{'interval':.5,'gap_to_leader':9})]
        altered=rows+[(11_000_000,{'interval':999,'gap_to_leader':999})]
        self.assertEqual(gap.feature_vector(rows,[r[0] for r in rows],10_000_000),
                         gap.feature_vector(altered,[r[0] for r in altered],10_000_000))

    def test_conflicting_duplicate_gap_order_changes_prediction_input(self):
        a=(10_000_000,{'interval':.2,'gap_to_leader':9});b=(10_000_000,{'interval':8,'gap_to_leader':9})
        old=(5_000_000,{'interval':2,'gap_to_leader':9})
        first=gap.feature_vector([old,a,b],[5_000_000,10_000_000,10_000_000],10_000_000)
        second=gap.feature_vector([old,b,a],[5_000_000,10_000_000,10_000_000],10_000_000)
        self.assertNotEqual(first,second)

    def test_lapped_future_label_is_censored_not_negative(self):
        self.assertIsNone(gap.numeric_gap({'interval':'+1 LAP','gap_to_leader':'+1 LAP'}))

    def test_pace_future_target_perturbation_keeps_prior_feature(self):
        rows=[observed(1,0,90),observed(2,90,89)]
        a=pace.make_rows('audit',rows+[observed(3,179,88)])[1]
        b=pace.make_rows('audit',rows+[observed(3,179,188)])[1]
        self.assertEqual((a.as_of_us,a.features,a.last_s,a.rolling_s),(b.as_of_us,b.features,b.last_s,b.rolling_s))
        self.assertNotEqual(a.target_s,b.target_s)

    def test_pace_permutation_of_identical_records_is_deterministic(self):
        rows=[observed(1,0,90),observed(2,90,89),observed(3,179,88)]
        self.assertEqual(pace.make_rows('audit',rows+rows),pace.make_rows('audit',rows[::-1]))

    def test_pace_overlapping_target_can_already_be_running_at_issue(self):
        rows=pace.make_rows('audit',[observed(1,0,90),observed(2,85,90)])
        self.assertEqual(rows[0].as_of_us,90_000_000)
        self.assertEqual(rows[0].target_s,90)
        self.assertLess(85_000_000,rows[0].as_of_us)

    def test_pace_duplicate_target_changes_scoreability(self):
        prefix=[observed(1,0,90)]
        a=pace.make_rows('audit',prefix+[observed(2,90,89)])[0]
        b=pace.make_rows('audit',prefix+[observed(2,90,89),observed(2,90,90)])[0]
        self.assertEqual(a.features,b.features)
        self.assertIsNotNone(a.target_s);self.assertIsNone(b.target_s)

    def test_unseen_driver_does_not_mix_pace_histories(self):
        a=pace.make_rows('audit',[observed(1,0,90,44),observed(2,90,89,44)])
        b=pace.make_rows('audit',[observed(1,0,90,44),observed(2,90,89,44),observed(1,0,200,999)])
        self.assertEqual(a,[r for r in b if r.driver==44])

    def test_pit_unseen_circuit_uses_global_baseline(self):
        params=strategy.fit([race(i) for i in range(1,7)])
        r={**race(20),'circuit':'unseen'}
        self.assertEqual(strategy.forecast('shrunken_circuit_window',params,r,r['observations'][0]),params['global_median_s'])

    def test_pit_next_lap_second_stop_changes_extraction_eligibility(self):
        laps=[{'number':str(i),'Timings':[{'driverId':'d','time':'1:30.000'}]} for i in range(2,16)]
        a,_,_=strategy.extract(laps,[{'driverId':'d','lap':'10'}])
        b,excluded,_=strategy.extract(laps,[{'driverId':'d','lap':'10'},{'driverId':'d','lap':'11'}])
        self.assertEqual(len(a),1);self.assertFalse(any(row['planned_pit_lap']==10 for row in b))
        self.assertEqual(excluded['next_lap_second_stop'],1)

    def test_pit_holdout_targets_cannot_change_fit_or_calibration(self):
        races=[race(i) for i in range(1,15)]
        a=strategy.backtest(races)
        races[-1]['observations'][0]['target_s']=999
        b=strategy.backtest(races)
        self.assertEqual(a['parameters'],b['parameters'])
        self.assertEqual(a['models']['historical_median']['radius_s'],b['models']['historical_median']['radius_s'])
        self.assertNotEqual(a['models']['historical_median']['race_weighted_mae_s'],b['models']['historical_median']['race_weighted_mae_s'])

    def test_pit_chronological_sort_and_race_disjoint_splits(self):
        report=strategy.backtest([race(i) for i in range(14,0,-1)])
        groups=[set(report['split'][k]) for k in ('train','calibration','holdout')]
        self.assertFalse(groups[0]&groups[1] or groups[0]&groups[2] or groups[1]&groups[2])
        self.assertEqual(report['split']['train'],[f'audit-{i}' for i in range(1,7)])

    def test_pit_duplicate_dates_abstains(self):
        races=[race(i) for i in range(1,15)];races[-1]['date']=races[0]['date']
        self.assertEqual(strategy.backtest(races)['status'],'abstained')

    def test_pit_too_few_calibration_blocks_abstains_interval(self):
        self.assertIsNone(strategy.calibrated_radius([1,2,3]))
        self.assertEqual(strategy.calibrated_radius([1,2,3,9]),9)

    def test_replication_overlap_refused_before_loading_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'model.json';p.write_bytes((AUDIT/'artifacts/predictive_gap.json').read_bytes())
            with patch.object(replicate,'race_examples') as load:
                with self.assertRaises(ValueError):replicate.replicate(p,[(2023,1)])
                load.assert_not_called()

    def test_replication_wrong_version_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'model.json';p.write_text(json.dumps({'version':'wrong'}))
            with self.assertRaises(ValueError):replicate.replicate(p,[])

    def test_tampered_same_version_model_is_not_authenticated(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'model.json';obj=json.loads((AUDIT/'artifacts/predictive_gap.json').read_text())
            obj['fit']['coefficients'][0]=123456
            p.write_text(json.dumps(obj))
            result=replicate.replicate(p,[])
            self.assertEqual(result['version'],gap.VERSION)
            self.assertEqual(result['races'],[])

    def test_real_reports_research_only_and_censoring_counts(self):
        report=json.loads((AUDIT/'artifacts/predictive_gap.json').read_text())
        self.assertEqual(report['status'],'research_backtest_only')
        sample=report['holdout'][0]['sample']
        self.assertLess(sample['scoreable_forecasts'],sample['eligible_forecasts'])
        self.assertLess(sample['eligible_forecasts'],sample['opportunities'])
        splits=[{tuple(r) for r in report['splits'][s]} for s in ('train','calibration','test')]
        self.assertFalse(splits[0]&splits[1] or splits[0]&splits[2] or splits[1]&splits[2])

if __name__=='__main__':unittest.main(verbosity=2)
