// Run with: node --test src/utils/runLog.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { runLogLines } from './runLog.js';

const at = '2026-12-30T10:00:05+00:00';
const local = new Date(at).toTimeString().slice(0, 8);

test('events are shown in the order they happened, each with its own time', () => {
  const lines = runLogLines([
    { event_id: 2, message: '[B] second', created_at: at },
    { event_id: 1, message: '[A] first', created_at: at }
  ], ['[A] first, as the agent returned it']);
  assert.deepEqual(lines, [`[${local}] [A] first`, `[${local}] [B] second`]);
});

test('a run with no events still shows what its agents logged', () => {
  assert.deepEqual(runLogLines([], ['old line']), ['old line']);
});

test('a line with no time is shown as it is', () => {
  assert.deepEqual(runLogLines([{ event_id: 1, message: 'x' }]), ['x']);
});
