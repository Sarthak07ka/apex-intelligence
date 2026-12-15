import test from 'node:test';
import assert from 'node:assert/strict';
import {numeric,raceRoute,request,createRaceRequest} from './api.js';
test('unknown numeric channels stay null; zero remains valid',()=>{assert.equal(numeric(null),null);assert.equal(numeric(''),null);assert.equal(numeric(0),0);assert.equal(numeric('12'),12);assert.equal(numeric('bad'),null)});
test('race routes preserve numeric driver identifiers and encode UTC',()=>{assert.equal(raceRoute(2024,8,'state',{driver:44,at:'2000-01-01T00:00:00Z'}),'/api/v1/races/2024-8/state?driver=44&at=2000-01-01T00%3A00%3A00Z');assert.throws(()=>raceRoute(2024,8,'cornerAnalysis'),{kind:'unsupported'})});
test('404 and network failure remain different',async()=>{await assert.rejects(request('/api/test',{fetcher:async()=>({ok:false,status:404})}),{kind:'unavailable'});await assert.rejects(request('/api/test',{fetcher:async()=>{throw Error()}}),{kind:'network'})});
test('rejects malformed response without silently loading fixtures',async()=>{await assert.rejects(request('/api/test',{fetcher:async()=>({ok:true,json:async()=>null})}),{kind:'schema'})});
test('cancel propagates abort',async()=>{const task=createRaceRequest(2024,8,'coverage',{}, {fetcher:async(_,{signal})=>new Promise((_,reject)=>signal.addEventListener('abort',()=>reject(Object.assign(new Error('cancelled'),{name:'AbortError'}))))});task.cancel();await assert.rejects(task.promise,{name:'AbortError'})});
