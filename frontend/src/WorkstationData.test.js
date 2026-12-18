import test from 'node:test';
import assert from 'node:assert/strict';
import {archiveSelection, tyreRuns} from './WorkstationData.js';

test('race lap selection keeps a valid initial lap across the archive adapter', () => {
  const laps = [{id:'VER-10',driver:'VER',lap:10},{id:'PER-10',driver:'PER',lap:10},{id:'PER-40',driver:'PER',lap:40}];
  assert.deepEqual(archiveSelection(laps,[]), ['VER-10','PER-10','']);
  assert.deepEqual(archiveSelection(laps,['PER-40','','']), ['PER-40','','']);
  assert.deepEqual(archiveSelection(laps,['MISSING-8','PER-40','PER-40']), ['PER-40','','']);
  assert.deepEqual(archiveSelection(laps,['VER-10','VER-10','PER-40']), ['VER-10','','PER-40']);
  assert.deepEqual(archiveSelection([],['PER-40','','']), ['','','']);
});

test('tyre timelines leave archive gaps and conflicting compounds unresolved', () => {
  const driver_code = 'PER';
  const laps = [
    {driver_code,lap_number:1,compound:'SOFT',stint:1},
    {driver_code,lap_number:2,compound:'SOFT',stint:1},
    {driver_code,lap_number:4,compound:'SOFT',stint:1},
    {driver_code,lap_number:5,compound:'HARD',stint:2},
    {driver_code,lap_number:5,compound:'SOFT',stint:2},
  ];
  assert.deepEqual(tyreRuns(laps).get('PER'),[
    {start:1,end:2,compound:'SOFT',stint:1},
    {start:4,end:4,compound:'SOFT',stint:1},
    {start:5,end:5,compound:'UNKNOWN',stint:null},
  ]);
});
