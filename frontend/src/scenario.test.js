import test from 'node:test';import assert from 'node:assert/strict';import {simulateAssumptions} from './scenario.js';
test('flat identical pace costs exactly pit loss',()=>{const r=simulateAssumptions({laps_remaining:10,old_age:0,old_slope:0,new_slope:0,new_delta:0,pit_cost:20});assert.ok(r.options.every(o=>o.delta_vs_stay_out_s===20))});
test('reject invalid horizon',()=>assert.throws(()=>simulateAssumptions({laps_remaining:0})));
