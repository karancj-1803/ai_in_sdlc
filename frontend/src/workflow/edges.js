import { MarkerType } from '@xyflow/react';
import { getWorkflowNodeStatus } from './status.js';

// Decision-tree graph aligned to the intended workflow plan.
const EDGE_DEFS = [
  { id: 'e1-2', source: 'jira_ingestion', target: 'jira_analysis', directional: true },
  { id: 'e2-3', source: 'jira_analysis', target: 'code_analysis', directional: true },
  { id: 'e2-8', source: 'jira_analysis', target: 'jira_closure', sourceHandle: 'right-source', targetHandle: 'right-target', offset: 340, quiet: true, directional: true },
  { id: 'e3-4', source: 'code_analysis', target: 'code_development', centerY: 298, directional: true },
  { id: 'e3-6', source: 'code_analysis', target: 'stp_preparation', centerY: 298, directional: true },
  { id: 'e4-5', source: 'code_development', target: 'code_review', directional: true },
  { id: 'e5-4-rework', source: 'code_review', target: 'code_development', sourceHandle: 'rework-source', targetHandle: 'rework-target', offset: 50, directional: true },
  { id: 'e5-7', source: 'code_review', target: 'stp_execution', centerY: 540, directional: true },
  { id: 'e6-7', source: 'stp_preparation', target: 'stp_execution', centerY: 540, directional: true },
  { id: 'e7-8', source: 'stp_execution', target: 'jira_closure', directional: true }
];

const buildEdge = (def, edgeState) => ({
  id: def.id,
  source: def.source,
  target: def.target,
  sourceHandle: def.sourceHandle ?? 'source',
  targetHandle: def.targetHandle ?? 'target',
  type: 'flow',
  ...(def.directional && {
    markerEnd: {
      type: MarkerType.ArrowClosed,
        width: 10,
        height: 10,
      color: edgeState === 'done' ? 'var(--ok)' : edgeState === 'live' ? 'var(--accent-solid)' : 'var(--line-strong)'
    }
  }),
  data: {
    state: edgeState,
    offset: def.offset,
    quiet: def.quiet,
    centerY: def.centerY,
    label: def.label
  }
});

export const INITIAL_EDGES = EDGE_DEFS.map((def) => buildEdge(def, def.id === 'e1-2' ? 'live' : 'idle'));

export const getRouteAwareEdges = (state = null) => {
  const issueScope = state?.issue_scope ?? null;
  const routeResolved = Boolean(issueScope && state?.route);
  const needsCodeChange = state?.needs_code_change;
  const completed = new Set(state?.completed_steps || []);
  const isApp = issueScope === 'application';
  const reworkCount = Number(state?.rework_count) || 0;
  // The run is linear: STP preparation follows an approved review (or code analysis when no code
  // changes), and nothing around STP execution is taken until that plan is approved.
  const approved = (step) => getWorkflowNodeStatus(step, state ?? {}) === 'COMPLETED';
  const planReady = isApp && approved('stp_preparation');

  // Which edges belong to the route that is actually being taken.
  const taken = {
    'e1-2': true,
    'e2-3': isApp && completed.has('jira_analysis'),
    'e2-8': routeResolved && issueScope !== 'application',
    'e3-4': isApp && completed.has('code_analysis') && needsCodeChange === true,
    'e3-6': isApp && completed.has('code_analysis')
      && (needsCodeChange === false || approved('code_review') || completed.has('stp_preparation')),
    'e4-5': isApp && needsCodeChange === true && completed.has('code_development'),
    'e5-4-rework': isApp && reworkCount > 0 && completed.has('code_review'),
    'e5-7': planReady && needsCodeChange === true,
    'e6-7': planReady,
    'e7-8': routeResolved && planReady
  };

  return EDGE_DEFS.map((def) => {
    if (!taken[def.id]) return buildEdge(def, 'idle');
    const isReworkInProgress = def.id === 'e5-4-rework'
      && state?.current_step === 'code_development'
      && state?.pending_approval !== 'code_development';
    return buildEdge(def, isReworkInProgress ? 'live' : (completed.has(def.target) ? 'done' : 'live'));
  });
};

// First upcoming step that is neither done nor skipped (the code branch is skipped
// when no code change is needed, but backend next_nodes may still list it first).
