import test from 'node:test';
import assert from 'node:assert/strict';
import {cleanRaceLaps,median,pairedRacePace} from './fieldAnalysis.js';

const fixture = (driver_code,lap_number,details={})=>({
  driver_code,lap_number,track_status:'1',is_pit_in_lap:false,is_pit_out_lap:false,
  compound:'HARD',tyre_life:8,lap_time_ms:92000,...details,
});

test('matched race pace requires green unique non-pit laps with comparable tyre usage',()=>{
  const laps = cleanRaceLaps([
    fixture('AAA',1),fixture('AAA',2),fixture('AAA',3),
    fixture('AAA',3,{lap_time_ms:74000}),fixture('AAA',4),fixture('AAA',5),fixture('AAA',6),fixture('AAA',7),
    fixture('BBB',1),fixture('BBB',2,{lap_time_ms:92500,tyre_life:9}),fixture('BBB',3),
    fixture('BBB',4,{track_status:'2'}),fixture('BBB',5,{compound:'SOFT'}),
    fixture('BBB',6,{is_pit_out_lap:true}),fixture('BBB',7,{tyre_life:null}),
  ]);
  assert.deepEqual(pairedRacePace(laps,'AAA','BBB',3),[
    {lap:2,compound:'HARD',referenceAge:8,comparisonAge:9,delta:.5},
  ]);
  assert.deepEqual(pairedRacePace(laps,'AAA','BBB',0),[]);
  assert.equal(median([4,0]),2);
  assert.equal(median([]),null);
});
