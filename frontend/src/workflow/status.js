// Rules that turn backend run state into what each node shows.
import { INITIAL_NODES } from './nodes.js';
export const NODE_STATUS_WORDS = {
  PENDING: 'pending',
  DISABLED: 'locked',
  PAUSED: 'needs your approval',
  PAUSED_RUN: 'paused',
  RUNNING: 'running',
  COMPLETED: 'done',
  FAILED: 'failed',
  SKIPPED: 'skipped'
};

export const INCOMPLETE_RUN_STATUSES = new Set([
  'running',
  'pause_requested',
  'paused',
  'awaiting_approval',
  'paused_for_retry',
  'failed'
]);

const INTERNAL_STEP_NODES = {
  prepare_git_repository: 'code_analysis',
  create_ticket_branch: 'code_development'
};

export const visibleWorkflowNodeId = (stepId) => INTERNAL_STEP_NODES[stepId] || stepId;

export const pickNextNode = (state) => {
  const done = new Set(state?.completed_steps || []);
  const skipCode = state?.needs_code_change === false;
  return (state?.next_nodes || [])
    .map(visibleWorkflowNodeId)
    .find((id) => (
      !done.has(id) && !(skipCode && (id === 'code_development' || id === 'code_review'))
    )) || null;
};

export const getCurrentStepNodeId = (state) => {
  const currentStep = visibleWorkflowNodeId(state?.current_step);
  return INITIAL_NODES.some((node) => node.id === currentStep)
    ? currentStep
    : null
};

export const getWorkflowNodeStatus = (nodeId, state = {}) => {
  const completed = new Set(state?.completed_steps || []);
  const currentStep = visibleWorkflowNodeId(state?.current_step);
  const pendingApproval = state?.pending_approval;
  const issueScope = state?.issue_scope ?? null;
  const needsCodeChange = state?.needs_code_change;

  if (pendingApproval === nodeId) return 'PAUSED';
  if (
    state?.run_status === 'paused'
    && currentStep === nodeId
    && !state?.pending_retry
  ) return 'PAUSED_RUN';
  // A step that stops with an error in the state (and no result to approve) has failed;
  // code development additionally counts as failed only while it has produced no patch.
  if (currentStep === nodeId && state?.error && (nodeId !== 'code_development' || !state?.code_patch)) return 'FAILED';
  if (currentStep === nodeId) {
    // A rerun can leave the step in completed_steps from its earlier execution.
    return 'RUNNING';
  }
  if (completed.has(nodeId)) {
    if ((nodeId === 'code_development' || nodeId === 'code_review') && needsCodeChange === false) {
      return 'SKIPPED';
    }
    // A failed review is not done: it runs again after the rework patch.
    const review = state?.step_outputs?.code_review;
    if (nodeId === 'code_review' && String(review?.overallResult || review?.overall_result).toUpperCase() === 'FAIL') {
      return 'PENDING';
    }
    return 'COMPLETED';
  }

  if (nodeId === 'jira_ingestion') return 'PENDING';
  if (nodeId === 'jira_analysis') return completed.has('jira_ingestion') ? 'PENDING' : 'DISABLED';
  if (nodeId === 'code_analysis') {
    if (issueScope === 'external' || !issueScope) return 'DISABLED';
    return completed.has('jira_analysis') ? 'PENDING' : 'DISABLED';
  }
  if (nodeId === 'jira_closure') {
    if (issueScope === 'external') return completed.has('jira_analysis') ? 'PENDING' : 'DISABLED';
    return completed.has('stp_execution') || completed.has('code_review') || completed.has('stp_preparation') ? 'PENDING' : 'DISABLED';
  }
  if (nodeId === 'code_development') {
    if (issueScope !== 'application' || !completed.has('code_analysis')) return 'DISABLED';
    if (needsCodeChange === false) return 'SKIPPED';
    return 'PENDING';
  }
  if (nodeId === 'code_review') {
    if (issueScope !== 'application' || !completed.has('code_development')) return 'DISABLED';
    if (needsCodeChange === false) return 'SKIPPED';
    return 'PENDING';
  }
  if (nodeId === 'stp_preparation') {
    if (issueScope !== 'application' || !completed.has('code_analysis')) return 'DISABLED';
    return 'PENDING';
  }
  if (nodeId === 'stp_execution') {
    if (!completed.has('stp_preparation') && !completed.has('code_review')) return 'DISABLED';
    return 'PENDING';
  }

  return 'DISABLED';
};

export const isBackendRunActive = (status) => status === 'running' || status === 'pause_requested';
