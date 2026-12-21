import test from 'node:test';
import assert from 'node:assert/strict';
import {elapsedAt, prepareTrace, summarize} from './racingLineData.js';

const point = (d,t,brake=0) => ({d,t,brake,speed:200});
test('elapsed time respects coverage and both time and distance gaps', () => {
  const samples = [point(0,0), point(50,1), point(100,4),point(400,5)];
  assert.equal(elapsedAt(samples,25),.5);
  for (const distance of [-1,75,200,401]) assert.equal(elapsedAt(samples,distance),null);
  assert.equal(elapsedAt(samples,400),5);
});
test('braking only reports a bracket across continuous off to on samples', () => {
  const samples = [point(0,0), point(50,1,1), point(100,4,0),point(150,7,1)];
  assert.deepEqual(summarize(samples,0,50).brake,[0,50]);
  assert.equal(summarize(samples,50,150).brake,null);
  assert.equal(summarize(samples,0,150).time,null);
});
test('archive decoding retains unknown brake and interpolation provenance', () => {
  const {samples} = prepareTrace({rows:[[100,500,0,2,240,90,null,'interpolation'],[101,550,1,3,200,0,true,'car_pos']]});
  assert.deepEqual(samples.map(({d,t,brake,source}) => [d,t,brake,source]),[[0,0,null,'interpolation'],[50,1,1,'car_pos']]);
});
test('derived acceleration leaves a gap across missing speed and irregular sample intervals', () => {
  const rows=[[10,100,0,0,180],[10.5,126,1,1,198],[10.55,129,1,1,199],
    [12.2,220,2,2,180],[12.5,237,2,2,null],[12.8,251,2,2,200]];
  assert.deepEqual(prepareTrace({rows}).samples.map(row=>row.acceleration),[null,10,null,null,null,null]);
});

test('trace preparation orders observations, collapses exact duplicates and drops conflicting timestamps', () => {
  const first = [10,100,1,2,180];
  const rows = [[11.4,180,6,7,200],first,[11,140,4,5,170],first,[11,140,9,5,170]];
  for (const input of [rows,[...rows].reverse()]) {
    const {samples} = prepareTrace({rows:input});
    assert.deepEqual(samples.map(({t,d,x})=>[t,d,x]),[[0,0,1],[11.4-10,80,6]]);
    assert.equal(elapsedAt(samples,40),null);
  }
});
