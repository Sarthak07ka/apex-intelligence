import test from 'node:test';
import assert from 'node:assert/strict';
import {initialComparison, normalizeComparison, pairedComparison, paretoFrontier} from './strategyEnsemble.js';

const flat = () => {
  const config = initialComparison();
  Object.assign(config,{horizon:12,draws:128,greenPitLoss:20,pitVariation:0,rejoinChance:0,warmUpCost:0,
    degVariation:0,neutralChance:0,sensitivity:4});
  for (const compound of Object.keys(config.tyres)) config.tyres[compound] = {offset:0,slope:0};
  config.plans[0].stops = [];
  config.plans[1].stops = [{lap:1,compound:'SOFT'}];
  config.plans[2].stops = [{lap:3,compound:'SOFT'},{lap:9,compound:'HARD'}];
  return config;
};

test('flat strategy with no neutralisation differs only by its exact pit losses and sensitivity',()=>{
  const result = pairedComparison(flat());
  assert.deepEqual(result.rows.map(row=>row.mean),[0,20,40]);
  assert.deepEqual(result.rows.map(row=>row.worstTenth),[0,20,40]);
  assert.deepEqual(result.rows.map(row=>row.regret),[0,20,40]);
  assert.deepEqual(result.rows[1].pitMeans,[16,20,24]);
  assert.equal(result.rows[1].monteCarloSE,0);
});

test('full neutralisation reduces the modelled cost and updates the comparison reference',()=>{
  const config = {...flat(),neutralChance:1,neutralStay:1,neutralPitFraction:.5};
  const result = pairedComparison(config,'C');
  assert.deepEqual(result.rows.map(row=>row.mean),[-20,-10,0]);
  assert.deepEqual(result.rows.map(row=>row.faster),[1,1,0]);
  assert.deepEqual(result.rows.map(row=>row.tied),[0,0,1]);
  assert.deepEqual(result.rows.map(row=>row.regret),[0,10,20]);
});

test('shared shocks are reproducible and cancel exactly for identical strategies',()=>{
  const config = initialComparison();
  config.plans[1].stops = config.plans[0].stops;
  const result = pairedComparison(config);
  assert.deepEqual(result,pairedComparison(config));
  assert.equal(result.rows[1].tied,1);
  assert.equal(result.rows[1].median,0);
  assert.equal(result.rows[1].monteCarloSE,0);
  assert.ok(Math.abs(result.rows[2].mean)>0);
  assert.ok(result.rows[2].p90>result.rows[2].p10);
  assert.ok(result.rows[2].worstTenth>=result.rows[2].p90);
  assert.ok(result.rows[2].monteCarloSE>0);
});

test('duplicate or out-of-order stops, missing assumptions and invalid seeds are rejected',()=>{
  const config = flat();
  config.plans[2].stops[1].lap = 3;
  assert.throws(()=>normalizeComparison(config),/distinct pit laps/);
  assert.throws(()=>normalizeComparison({...flat(), horizon:''}),/Laps remaining/);
  assert.throws(()=>normalizeComparison({...flat(), seed:-1}),/Simulation seed/);
  assert.throws(()=>normalizeComparison({...flat(), neutralChance:2}),/Neutralisation/);
});

test('the two-metric frontier keeps trade-offs and identifies dominated schedules',()=>{
  const comparison = [{id:'A',mean:0,worstTenth:0},{id:'B',mean:-1,worstTenth:2},{id:'C',mean:0,worstTenth:3}];
  assert.deepEqual(paretoFrontier(comparison),['A','B']);
});
