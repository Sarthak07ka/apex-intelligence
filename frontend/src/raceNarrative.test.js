import test from 'node:test';
import assert from 'node:assert/strict';
import {archiveTyreContext,raceNarrative} from './raceNarrative.js';

test('race narrative separates recorded grid gains from detector events',()=>{
  const results=[{driver_code:'A',grid_position:20,position:2,status:'Disqualified'},
    {driver_code:'B',grid_position:5,position:3},{driver_code:'C',grid_position:null,position:1}];
  const passes=[{attacker:'B',defender:null,lap_number:1,is_genuine_on_track:true,overtake_id:'grid'},
    {attacker:'B',defender:'C',lap_number:10,is_genuine_on_track:true,overtake_id:'pass'}];
  const {progress,pass,classified}=raceNarrative(results,passes);
  assert.equal(progress.gain,2);
  assert.equal(classified,1);
  assert.equal(pass.overtake_id,'pass');
  assert.deepEqual(raceNarrative([],[]),{progress:null,pass:null,classified:0});
});

test('conflicting compound or age stays unavailable in replay',()=>{
  const common={driver_code:'A',lap_number:2,compound:'SOFT',tyre_life:1};
  const rows=archiveTyreContext([common,{...common,compound:'HARD'},common,{...common,lap_number:3}], 'A');
  assert.equal(rows.get(2).compound,null);
  assert.equal(rows.get(3).compound,'SOFT');
});
