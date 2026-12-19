import test from 'node:test';
import assert from 'node:assert/strict';
import {findRoute, routeFromSearch, routeSearch} from './workspaceRoutes.js';

test('deep links preserve race, lap, corner and precise replay time across workspaces', () => {
  const original = {...findRoute('track','replay'),race:'2025-4',session:'R',mode:'researcher',
    context:{driver:'VER',lap:'VER-10',lapB:'PER-10',corner:'8',time:229.128,event:'pass:42',model:'top10_finish'}};
  assert.deepEqual(routeFromSearch(routeSearch(original)),original);
});
test('old workspace links resolve to the authoritative product routes', () => {
  assert.equal(routeFromSearch('?workspace=performance&season=2025&round=4').id,'racing-line');
  assert.equal(routeFromSearch('?workspace=coverage').domain,'research');
  assert.equal(routeFromSearch('?workspace=coverage&mode=invalid').mode,'explorer');
  assert.deepEqual(routeFromSearch('?domain=tyres&section=garbage&time=-2&driver=%3Csvg%3E').context,{});
});
