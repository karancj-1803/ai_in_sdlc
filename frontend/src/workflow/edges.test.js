// Run with: node --test src/workflow/edges.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { getRouteAwareEdges } from './edges.js';

const AROUND_STP_EXECUTION = ['e5-7', 'e6-7', 'e7-8'];
const BASE = ['jira_ingestion', 'jira_analysis', 'code_analysis', 'code_development', 'code_review'];
const run = (overrides) => ({
  issue_scope: 'application', route: 'code_analysis', needs_code_change: true,
  completed_steps: BASE, step_outputs: { code_review: { overallResult: 'PASS' } }, ...overrides
});
const states = (state) => Object.fromEntries(getRouteAwareEdges(state).map((edge) => [edge.id, edge.data.state]));

test('a rework leaves every edge around STP execution idle', () => {
  const edges = states(run({
    current_step: 'code_development', rework_count: 1,
    step_outputs: { code_review: { overallResult: 'FAIL' } }
  }));
  for (const id of [...AROUND_STP_EXECUTION, 'e3-6']) assert.equal(edges[id], 'idle', id);
});

test('STP preparation waiting for approval does not light them yet', () => {
  const edges = states(run({
    completed_steps: [...BASE, 'stp_preparation'],
    current_step: 'stp_preparation', pending_approval: 'stp_preparation'
  }));
  for (const id of AROUND_STP_EXECUTION) assert.equal(edges[id], 'idle', id);
});

test('an approved STP preparation lights them', () => {
  const edges = states(run({ completed_steps: [...BASE, 'stp_preparation'], current_step: 'stp_execution' }));
  for (const id of AROUND_STP_EXECUTION) assert.notEqual(edges[id], 'idle', id);
  assert.notEqual(edges['e3-6'], 'idle');
});

test('without a code change the code review edge stays idle', () => {
  const edges = states(run({
    needs_code_change: false,
    completed_steps: ['jira_ingestion', 'jira_analysis', 'code_analysis', 'stp_preparation'],
    current_step: 'stp_execution'
  }));
  assert.equal(edges['e5-7'], 'idle');
  assert.notEqual(edges['e6-7'], 'idle');
});
