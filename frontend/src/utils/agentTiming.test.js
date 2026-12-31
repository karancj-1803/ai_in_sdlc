// Run with: node --test src/components/agentTiming.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { agentSeconds, timerSeconds } from './agentTiming.js';

const START = '2026-12-28T10:00:00.000Z';
const at = (ms) => Date.parse(START) + ms;

test('the finished time is never lower than the last live time', () => {
  // The agent took 6.93s; the "finished" event reached the screen 0.3s later.
  const lastLive = timerSeconds({ startedAt: START, finished: null, now: at(7240) });
  const final = timerSeconds({ startedAt: START, finished: { ms: 6934 }, now: at(9000) });
  assert.equal(lastLive, 7);
  assert.equal(final, 7);
});

test('the timer has nothing to show before the agent starts', () => {
  assert.equal(timerSeconds({ startedAt: null, finished: null, now: at(0) }), null);
});

test('a running agent adds this attempt to its earlier ones', () => {
  assert.deepEqual(
    agentSeconds('code_review', { savedMs: 15000, runningAgent: 'code_review', startedAt: START, finished: null, now: at(2500) }),
    { seconds: 17, live: true }
  );
});

test('a finished agent is counted once, even when the saved time already includes it', () => {
  const finished = { agent: 'jira_analysis', ms: 6934, totalMs: 6934 };
  assert.deepEqual(
    agentSeconds('jira_analysis', { savedMs: 6934, runningAgent: 'jira_analysis', startedAt: null, finished, now: at(8000) }),
    { seconds: 7, live: false }
  );
});

test('the saved time reads the same as the time the screen stopped on', () => {
  assert.deepEqual(
    agentSeconds('jira_analysis', { savedMs: 6934, runningAgent: null, startedAt: null, finished: null, now: at(0) }),
    { seconds: 7, live: false }
  );
});

test('an agent with no time yet has none to show', () => {
  assert.deepEqual(
    agentSeconds('code_review', { savedMs: undefined, runningAgent: 'code_review', startedAt: null, finished: null, now: at(0) }),
    { seconds: null, live: false }
  );
});

test('an earlier attempt stays visible while the next one is starting', () => {
  assert.deepEqual(
    agentSeconds('jira_analysis', { savedMs: 6934, runningAgent: 'jira_analysis', startedAt: null, finished: null, now: at(0) }),
    { seconds: 7, live: false }
  );
});

test('a rerun never starts counting below the time already shown', () => {
  assert.deepEqual(
    agentSeconds('jira_analysis', { savedMs: 6934, runningAgent: 'jira_analysis', startedAt: START, finished: null, now: at(20) }),
    { seconds: 7, live: true }
  );
});
