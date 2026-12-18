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
