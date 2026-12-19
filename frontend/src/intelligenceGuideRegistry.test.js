import test from 'node:test';
import assert from 'node:assert/strict';
import {ROUTE_TOPICS,TOPICS,searchTopics} from './intelligenceGuideRegistry.js';
import {domains} from './workspaceRoutes.js';

test('all navigable environments have method-specific annotated topics',()=>{
  for (const domain of domains) {
    for (const section of domain.sections) {
      const topics=ROUTE_TOPICS[`${domain.id}/${section.id}`];
      assert.ok(topics?.length,`missing guide for ${domain.id}/${section.id}`);
      for (const key of topics) {
        const topic=TOPICS[key];
        assert.ok(topic && topic.read && topic.method && topic.limit && topic.source);
      }
    }
  }
});

test('the deterministic guide retrieves scientific meanings and abstains on unsupported forecasts',()=>{
  assert.equal(searchTopics('What is a Brier score?')[0],'calibration');
  assert.equal(searchTopics('How do I read tyre degradation?',['degradation'])[0],'degradation');
  assert.deepEqual(searchTopics('Who will win the next grand prix?'),[]);
  assert.deepEqual(searchTopics('Why did the team pit right now?'),[]);
  assert.deepEqual(searchTopics('Private energy deployment temperature history'),[]);
});
