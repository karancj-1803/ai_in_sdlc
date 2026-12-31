import React, { useEffect, useState } from 'react';
import {
  X, CheckCircle, FileText, RotateCcw,
  PauseCircle, Clock, Loader2, XCircle, Lock, History
} from 'lucide-react';
import JiraIngestionMetadata from './panels/JiraIngestionMetadata';
import JiraAnalysisMetadata from './panels/JiraAnalysisMetadata';
import CodeAnalysisMetadata from './panels/CodeAnalysisMetadata';
import CodeDevelopmentMetadata from './panels/CodeDevelopmentMetadata';
import CodeReviewMetadata from './panels/CodeReviewMetadata.jsx';
import STPPreparationMetadata from './panels/STPPreparationMetadata';
import STPExecutionMetadata from './panels/STPExecutionMetadata';
import LlmUsageSummary from './LlmUsageSummary';
import ElapsedTimer from '../../components/ElapsedTimer';
import ConfirmDialog from '../../components/ConfirmDialog';
import RerunDialog from './RerunDialog';
import { Card, Field, FieldGrid } from '../../components/PanelKit';
import { visibleWorkflowNodeId } from '../../workflow/status';

const STATUS_CHIP = {
  PAUSED: { label: 'Needs your approval', Icon: PauseCircle, cls: 'bg-accent-soft text-accent' },
  PAUSED_RUN: { label: 'Paused', Icon: PauseCircle, cls: 'bg-surface-2 text-fg-muted' },
  FAILED: { label: 'Failed', Icon: XCircle, cls: 'bg-danger-soft text-danger' },
  COMPLETED: { label: 'Completed', Icon: CheckCircle, cls: 'bg-ok-soft text-ok' },
  RUNNING: { label: 'Running', Icon: Loader2, cls: 'bg-run-soft text-run', spin: true },
  DISABLED: { label: 'Locked', Icon: Lock, cls: 'bg-surface-2 text-fg-subtle' },
  PENDING: { label: 'Pending', Icon: Clock, cls: 'bg-surface-2 text-fg-muted' }
};

const ARTIFACT_BOX = 'select-text';
const MAX_REWORK_ATTEMPTS = 3;

// The words the backend accepts as closure confirmation.
const CLOSURE_WORDS = ['finished', 'done', 'complete', 'completed', 'ok', 'okay'];

const COMMENT_LIMIT = 2000;
// In these states whatever is stored belongs to an earlier attempt, not to the one on screen.
const STALE_STATUSES = new Set(['RUNNING', 'PAUSED_RUN', 'PENDING']);

const JiraClosureSummary = ({ data, draft, onDraftChange }) => (
  <Card title={data.posted ? 'Posted to Jira' : 'Summary to post'}>
    <FieldGrid cols={1}>
      <Field label="Jira status">
        {data.posted
          ? String(data.new_status)
          : data.target_status
            ? `${data.current_status} → ${data.target_status}`
            : `${data.current_status} (unchanged)`}
      </Field>
      <Field label={data.posted ? 'Comment posted' : 'Comment'}>
        {onDraftChange ? (
          <textarea
            aria-label="Jira comment"
            value={draft ?? String(data.comment || '')}
            onChange={(event) => onDraftChange(event.target.value)}
            maxLength={COMMENT_LIMIT}
            rows={9}
            className="w-full resize-y rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm leading-relaxed text-fg outline-none focus:border-accent"
          />
        ) : (
          <span className="block whitespace-pre-wrap break-words">
            {data.posted ? String(data.comment_posted) : draft ?? String(data.comment || '')}
          </span>
        )}
      </Field>
    </FieldGrid>
  </Card>
);

// One step's output. Without the edit props it renders read-only, which is how earlier attempts show.
const StepOutput = ({ nodeId, data, edit = {} }) => {
  let panel;
  if (nodeId === 'jira_ingestion') {
    panel = <JiraIngestionMetadata data={data} onUpdateArtifact={edit.onUpdateIngestion} onEditingChange={edit.onEditingChange} />;
  } else if (nodeId === 'jira_analysis') {
    panel = <JiraAnalysisMetadata data={data} onUpdateArtifact={edit.onUpdateAnalysis} onEditingChange={edit.onEditingChange} />;
  } else if (nodeId === 'code_analysis') {
    panel = <CodeAnalysisMetadata data={data} canEdit={edit.canEdit} guidance={edit.guidance ?? ''} onGuidanceChange={edit.onGuidanceChange} />;
  } else if (nodeId === 'code_development') {
    panel = <CodeDevelopmentMetadata data={data} canEdit={edit.canEdit} edits={edit.patchEdits ?? null} onEditsChange={edit.onEditsChange} onEditingChange={edit.onEditingChange} />;
  } else if (nodeId === 'code_review') {
    panel = <CodeReviewMetadata data={data} />;
  } else if (nodeId === 'stp_preparation') {
    panel = <STPPreparationMetadata data={data} canEdit={edit.canEdit} newCases={edit.newCases ?? []} onNewCasesChange={edit.onNewCasesChange} onEditingChange={edit.onEditingChange} />;
  } else if (nodeId === 'stp_execution') {
    panel = <STPExecutionMetadata data={data} />;
  } else if (nodeId === 'jira_closure') {
    panel = <JiraClosureSummary data={data} draft={edit.closureDraft} onDraftChange={edit.onClosureDraftChange} />;
  } else {
    panel = (
      <pre className="max-h-80 select-text overflow-auto whitespace-pre-wrap rounded-xl border border-line bg-surface p-4 font-mono text-xs text-fg-muted shadow-card">
        {JSON.stringify(data, null, 2)}
      </pre>
    );
  }
  return <div className={ARTIFACT_BOX}>{panel}</div>;
};

// Outputs that reruns and reworks replaced, hidden until the reviewer asks for them.
const EarlierOutputs = ({ nodeId, entries }) => {
  const [isOpen, setIsOpen] = useState(false);
  const [index, setIndex] = useState(null);
  if (!entries.length) return null;
  const selected = Math.min(index ?? entries.length - 1, entries.length - 1);
  const entry = entries[selected];

  return (
    <section aria-label="Earlier outputs" className="space-y-3">
      <button
        type="button"
        onClick={() => setIsOpen((open) => !open)}
        aria-expanded={isOpen}
        className="flex w-full items-center justify-between gap-2 rounded-xl border border-line bg-surface px-4 py-2.5 text-sm font-medium text-fg shadow-card transition-colors hover:bg-surface-2"
      >
        <span className="flex items-center gap-2">
          <History size={15} className="text-fg-subtle" aria-hidden="true" />
          {isOpen ? 'Hide old output' : 'Show old output'}
        </span>
        <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs tabular-nums text-fg-muted">{entries.length}</span>
      </button>
      {isOpen && (
        <div className="space-y-3 rounded-xl border border-dashed border-line-strong p-2">
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Choose an earlier attempt">
            {entries.map((item, position) => (
              <button
                key={position}
                type="button"
                onClick={() => setIndex(position)}
                aria-pressed={position === selected}
                className={`rounded-full border px-3 py-1 text-xs font-medium ${position === selected ? 'border-accent bg-accent-soft text-accent' : 'border-line-strong bg-surface text-fg-muted hover:bg-surface-2'}`}
              >
                Attempt {position + 1}
              </button>
            ))}
          </div>
          {(entry.kind || entry.reason) && (
            <p className="px-1 text-xs leading-5 text-fg-muted">
              Replaced by a {entry.kind}{entry.reason ? `: ${entry.reason}` : '.'}
            </p>
          )}
          <StepOutput key={`${nodeId}-${selected}`} nodeId={nodeId} data={entry.output} />
        </div>
      )}
    </section>
  );
};

const NodeInspectorSidebar = ({
  selectedNode,
  nodeStatus,
  graphState,
  onApproveStep,
  onGitHubAction,
  isGitActionBusy,
  gitActionError,
  onRerunStep,
  onGoHome,
  onClose,
  onUpdateJiraIngestionData,
  onUpdateJiraAnalysisData,
  nextStepLabel,
  isSubmitting
}) => {
  const isVisible = !!selectedNode;
  const [closureConfirmation, setClosureConfirmation] = useState('');
  // Closing takes two steps: approve the summary (with any notes), then type "finished".
  // null until the reviewer edits the drafted comment.
  const [closureDraft, setClosureDraft] = useState(null);
  const [summaryApproved, setSummaryApproved] = useState(false);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [showRerunDialog, setShowRerunDialog] = useState(false);
  // True while a metadata panel has an open edit draft. Approving then would send the
  // last saved copy and silently drop the draft, so Approve waits for Save or Cancel.
  const [isEditingArtifact, setIsEditingArtifact] = useState(false);
  // Changes made on a step's panel that travel with Approve: notes for code development,
  // edited replacement code, and test cases added to the STP.
  const [guidance, setGuidance] = useState('');
  const [patchEdits, setPatchEdits] = useState(null);
  const [newTestCases, setNewTestCases] = useState([]);
  const gitPublish = graphState?.git_publish || {};
  const gitActions = gitPublish.actions || {};
  const mergeConflicts = Array.isArray(gitPublish.merge_conflicts) ? gitPublish.merge_conflicts : [];
  const gitPublishingRequired = graphState?.git_integration_enabled && !!graphState?.git_ticket_branch;
  const gitMerged = !gitPublishingRequired || gitPublish.merged === true;

  const nodeId = selectedNode?.id;
  const nodeData = selectedNode?.data || {};
  const nodeLabel = typeof nodeData.label === 'string'
    ? nodeData.label.replace(/ Agent$/, '')
    : 'workflow step';
  const completedSteps = graphState?.completed_steps || [];
  const currentStepNodeId = visibleWorkflowNodeId(graphState?.current_step);
  const isRerunning = graphState?.rerunning_step === nodeId;
  const storedOutput = graphState?.step_outputs?.[nodeId] || graphState?.[nodeId] || null;
  const isPaused = nodeStatus === 'PAUSED' || graphState?.pending_approval === nodeId;
  const isPausedAtCurrentStep = nodeStatus === 'PAUSED_RUN' || (
    graphState?.run_status === 'paused'
    && currentStepNodeId === nodeId
    && !graphState?.pending_approval
    && !graphState?.pending_retry
  );
  const isPausedStatus = isPaused || isPausedAtCurrentStep;
  const isRetryPending = graphState?.pending_retry === nodeId;
  const isClosureTerminal = nodeId === 'jira_closure' && completedSteps.includes('jira_closure') && graphState?.current_step === 'completed';
  const isCompleted = (completedSteps.includes(nodeId) && !isPaused && currentStepNodeId !== nodeId) || isClosureTerminal;
  // A step that stops with an error ends the workflow; the error text lives in the state.
  const stepError = !isCompleted && !isPausedStatus && currentStepNodeId === nodeId
    && (nodeId !== 'code_development' || !storedOutput)
    ? graphState?.error || null
    : null;
  const isRunning = currentStepNodeId === nodeId && !isPausedStatus && !stepError;
  const isUnlocked = (() => {
    if (!graphState) return nodeId === 'jira_ingestion';
    if (nodeId === 'jira_ingestion') return true;
    if (nodeId === 'jira_analysis') return completedSteps.includes('jira_ingestion');
    if (nodeId === 'code_analysis') return completedSteps.includes('jira_analysis') && graphState.issue_scope !== 'external';
    if (nodeId === 'jira_closure') {
      if (graphState.issue_scope === 'external') return completedSteps.includes('jira_analysis');
      return completedSteps.includes('stp_execution') || completedSteps.includes('code_review') || completedSteps.includes('stp_preparation');
    }
    if (nodeId === 'code_development') return graphState.issue_scope !== 'external' && completedSteps.includes('code_analysis') && graphState.needs_code_change !== false;
    if (nodeId === 'code_review') return graphState.issue_scope !== 'external' && completedSteps.includes('code_development');
    if (nodeId === 'stp_preparation') return graphState.issue_scope !== 'external' && completedSteps.includes('code_analysis') && graphState.needs_code_change === false;
    if (nodeId === 'stp_execution') return completedSteps.includes('stp_preparation') || completedSteps.includes('code_review');
    return false;
  })();
  const derivedStatus = stepError
      ? 'FAILED'
      : isPausedStatus
      ? 'PAUSED_RUN'
      : isCompleted
      ? 'COMPLETED'
      : isRunning
        ? 'RUNNING'
        : isUnlocked
          ? 'PENDING'
          : 'DISABLED';
  const effectiveStatus = nodeStatus || derivedStatus;
  const status = effectiveStatus;

  const isStale = isRerunning || STALE_STATUSES.has(status);
  const artifactData = isStale ? null : storedOutput;
  const earlierOutputs = [
    ...(graphState?.output_history?.[nodeId] || []),
    // While the step runs again, its last output has not been moved into the history yet.
    ...(isStale && storedOutput ? [{ output: storedOutput }] : [])
  ];
  const nestedReview = artifactData?.code_review || artifactData?.review_feedback || artifactData?.review_report;
  const reviewReport = nestedReview || artifactData || graphState?.review_feedback || graphState?.step_outputs?.code_review || {};
  const reviewResult = String(reviewReport?.overallResult || reviewReport?.overall_result || '').trim().toUpperCase();
  const isFailedCodeReview = nodeId === 'code_review' && isPaused && reviewResult === 'FAIL';
  const reworkCount = Math.max(0, Number(graphState?.rework_count) || 0);
  const reworkLimitReached = isFailedCodeReview && reworkCount >= MAX_REWORK_ATTEMPTS;
  const canApproveCodeReview = nodeId !== 'code_review' || ['PASS', 'PASS_WITH_COMMENTS'].includes(reviewResult);
  const llmUsage = artifactData?.llm_usage || artifactData?.llmUsage || nestedReview?.llmUsage || nestedReview?.llm_usage || artifactData?.analysis_report?.llm_usage || null;
  const closureComment = closureDraft ?? String(artifactData?.comment || '');
  useEffect(() => {
    if (artifactData?.user_guidance) setGuidance('');
    if (artifactData?.edited_by_user) setPatchEdits(null);
    const cases = artifactData?.test_cases || artifactData?.stp_plan?.test_cases;
    if (Array.isArray(cases) && cases.some((item) => item?.source === 'user')) setNewTestCases([]);
  }, [artifactData]);

  useEffect(() => {
    setClosureDraft(null);
  }, [artifactData?.comment]);


  useEffect(() => {
    setClosureConfirmation('');
    setSummaryApproved(false);
    setIsEditingArtifact(false);
    setShowRerunDialog(false);
  }, [nodeId]);

  // These drafts survive a refused approval, so the reviewer can fix them. They are cleared once
  // the backend's own copy of the step carries them, or when another ticket is loaded.
  useEffect(() => {
    setGuidance('');
    setPatchEdits(null);
    setNewTestCases([]);
    setClosureDraft(null);
    setSummaryApproved(false);
  }, [graphState?.ticket_id]);

  const normalizeClosureConfirmation = (value) => (typeof value === 'string' ? value.trim().toLowerCase() : '');

  const isValidClosureConfirmation = CLOSURE_WORDS.includes(normalizeClosureConfirmation(closureConfirmation));

  const handleApprove = () => {
    if (!nodeId || isEditingArtifact || isSubmitting) return;
    if (nodeId === 'jira_closure' && !isValidClosureConfirmation) return;

    const jiraIngestionArtifact = nodeId === 'jira_ingestion'
      ? (graphState?.step_outputs?.jira_ingestion || graphState?.jira_raw_data || null)
      : null;

    const jiraAnalysisArtifact = nodeId === 'jira_analysis'
      ? (graphState?.step_outputs?.jira_analysis || graphState?.analysis_report || null)
      : null;

    const jiraIngestionEdits = jiraIngestionArtifact ? {
      Summary: jiraIngestionArtifact.Summary || jiraIngestionArtifact.summary || null,
      Description: jiraIngestionArtifact.Description || jiraIngestionArtifact.description || null,
      Comments: jiraIngestionArtifact.Comments || jiraIngestionArtifact.comments || null,
    } : null;

    const jiraAnalysisEdits = jiraAnalysisArtifact ? jiraAnalysisArtifact : null;

    const stepEdits = nodeId === 'code_analysis' && guidance.trim()
      ? { code_analysis_guidance: guidance.trim() }
      : nodeId === 'code_development' && patchEdits?.length
        ? { code_development_edits: patchEdits }
        : nodeId === 'stp_preparation' && newTestCases.length
          ? { stp_new_test_cases: newTestCases }
          : null;

    onApproveStep(
      nodeId,
      nodeId === 'jira_closure'
        ? { confirmation: closureConfirmation.trim(), jira_closure_comment: closureDraft?.trim() || null }
        : stepEdits
          ? stepEdits
          : jiraIngestionEdits || jiraAnalysisEdits
          ? { jira_ingestion_edits: jiraIngestionEdits, jira_analysis_edits: jiraAnalysisEdits }
          : null
    );
  };

  const handleRerun = async (reason) => {
    if (!nodeId || isEditingArtifact || isSubmitting) return;
    setShowRerunDialog(false);
    const succeeded = await onRerunStep(nodeId, reason || null);
    if (succeeded) {
      setPatchEdits(null);
      setNewTestCases([]);
      setIsEditingArtifact(false);
      if (nodeId === 'jira_closure') {
        setClosureConfirmation('');
        setSummaryApproved(false);
      }
    }
  };

  const handleRework = () => {
    if (!isFailedCodeReview || isSubmitting || reworkLimitReached) return;
    onApproveStep(nodeId, { decision: 'rework' });
  };

  const rerunButton = (
    <button
      type="button"
      onClick={() => setShowRerunDialog(true)}
      disabled={isEditingArtifact || isSubmitting || (!isPaused && !isRetryPending)}
      aria-label={isRetryPending ? `Retry ${nodeLabel}` : `Rerun ${nodeLabel}`}
      className="inline-flex h-11 flex-1 items-center justify-center gap-2 rounded-full border border-line-strong bg-surface px-3 text-sm font-semibold text-fg transition-colors hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-60"
    >
      <RotateCcw size={16} aria-hidden="true" />
      {isRetryPending ? 'Retry' : 'Rerun'}
    </button>
  );

  const chip = STATUS_CHIP[status] || STATUS_CHIP.PENDING;
  const ChipIcon = chip.Icon;

  return (
    <div
      role="complementary"
      aria-label="Agent details"
      inert={!isVisible}
      onKeyDown={(event) => { if (event.key === 'Escape' && !event.defaultPrevented && !isEditingArtifact) onClose(); }}
      className={`absolute inset-x-2 bottom-2 top-[32%] z-30 overflow-hidden rounded-2xl xl:inset-x-auto xl:bottom-3 xl:right-3 xl:top-3 xl:w-96 ${isVisible ? 'pointer-events-auto' : 'pointer-events-none'}`}
    >
      <div className={`flex h-full w-full transform-gpu flex-col overflow-hidden rounded-2xl border border-line bg-surface shadow-overlay transition-transform duration-300 ease-out ${isVisible ? 'translate-x-0 translate-y-0' : 'translate-y-[110%] xl:translate-y-0 xl:translate-x-[110%]'}`}>
        <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
          <div className="flex min-w-0 items-center gap-2">
            <FileText size={16} className="shrink-0 text-fg-subtle" aria-hidden="true" />
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold text-fg">{nodeData.label}</h2>
              {nodeData.subtitle && <p className="truncate text-xs text-fg-subtle">{nodeData.subtitle}</p>}
            </div>
          </div>
          <button
            type="button"
            onClick={() => (isEditingArtifact ? setConfirmDiscard(true) : onClose())}
            aria-label="Close details"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-fg-muted transition-colors hover:bg-surface-2 hover:text-fg"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        <div className="flex items-center justify-between border-b border-line px-4 py-2 text-sm" role="status" aria-live="polite">
          <span className="text-fg-subtle">Status</span>
          <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${chip.cls}`}>
            <ChipIcon size={12} className={chip.spin ? 'animate-spin' : ''} aria-hidden="true" />
            {chip.label}
            {status === 'RUNNING' && <ElapsedTimer className="font-mono" />}
          </span>
        </div>

        <div key={nodeId} className="anim-fade flex-1 space-y-3 overflow-y-auto bg-bg p-3">
          {nodeId === 'code_development' && graphState?.git_integration_enabled && (
            <div role="status" className="space-y-1 rounded-xl border border-line bg-surface p-3 text-xs shadow-card">
              <div className="font-semibold text-fg">Ticket branch</div>
              {graphState?.git_ticket_branch ? (
                <>
                  <div className="text-ok">Created and checked out for this run</div>
                  <code className="block break-all font-mono text-fg-muted">{graphState.git_ticket_branch}</code>
                </>
              ) : graphState?.git_setup_error ? (
                <div className="whitespace-pre-wrap break-words text-danger">{graphState.git_setup_error}</div>
              ) : (
                <div className="text-fg-muted">Preparing the ticket branch before code development.</div>
              )}
            </div>
          )}
          <div>
            {stepError && (
              <div role="alert" className="mb-3 rounded-lg border border-danger/30 bg-danger-soft p-3 text-xs text-danger">
                <div className="mb-1 font-semibold">
                  {graphState?.git_setup_error ? 'Git workflow setup failed' : `${nodeData.label.replace(/ Agent$/, '')} could not finish`}
                </div>
                <div className="whitespace-pre-wrap break-words">{String(stepError)}</div>
                <div className="mt-2 text-xs opacity-80">The run has stopped at this step.{nodeId === 'code_development' ? (reworkCount > 0 ? ' Patches you approved earlier are still applied.' : ' Nothing was changed in the repository.') : ''}</div>
              </div>
            )}
            {artifactData ? (
              <StepOutput
                nodeId={nodeId}
                data={artifactData}
                edit={{
                  canEdit: isPaused,
                  onEditingChange: setIsEditingArtifact,
                  onUpdateIngestion: onUpdateJiraIngestionData,
                  onUpdateAnalysis: onUpdateJiraAnalysisData,
                  guidance,
                  onGuidanceChange: setGuidance,
                  patchEdits,
                  onEditsChange: setPatchEdits,
                  newCases: newTestCases,
                  onNewCasesChange: setNewTestCases,
                  closureDraft,
                  onClosureDraftChange: status === 'PAUSED' && !summaryApproved ? setClosureDraft : null
                }}
              />
            ) : (
              <div className="rounded-xl border border-dashed border-line-strong bg-surface p-6 text-center text-sm text-fg-subtle">
                {status === 'RUNNING'
                  ? 'Running this step. The new output appears here when it is ready.'
                  : stepError
                    ? 'This step produced no output.'
                    : 'Nothing to review yet. Output appears here when this step has run.'}
              </div>
            )}
          </div>

          <EarlierOutputs key={`earlier-${nodeId}`} nodeId={nodeId} entries={earlierOutputs} />

          {artifactData && nodeId === 'code_analysis' && graphState?.needs_code_change !== undefined && (
            <div className="rounded-xl border border-line bg-surface p-4 shadow-card space-y-1 text-xs">
              <div className="text-fg-muted font-medium">Branching Decision:</div>
              <div className="flex items-center justify-between">
                <span className="text-fg-muted">Needs Code Change:</span>
                <span className={`font-mono font-bold transition-all duration-300 ${graphState.needs_code_change ? 'text-warn' : 'text-ok'}`}>
                  {graphState.needs_code_change ? 'TRUE (Triggers Dev & Review)' : 'FALSE (Direct to STP)'}
                </span>
              </div>
            </div>
          )}

          {/* Jira ingestion only reads the ticket; it makes no model call, so it has no usage to show. */}
          {artifactData && nodeId !== 'jira_ingestion' && (llmUsage || (nodeId === 'jira_closure' && graphState?.run_llm_usage)) && (
            <LlmUsageSummary
              usage={
                nodeId === 'jira_closure'
                  ? (artifactData?.llm_usage || artifactData?.run_llm_usage || graphState?.run_llm_usage)
                  : llmUsage
              }
              runUsage={graphState?.run_llm_usage}
              isClosure={nodeId === 'jira_closure'}
            />
          )}
        </div>

        <div className="space-y-2 border-t border-line bg-surface p-4">
          {nodeId === 'jira_closure' && status === 'PAUSED' && gitPublishingRequired && (
            <div className="space-y-2 rounded-xl border border-line bg-bg p-3">
              <div className="text-sm font-semibold text-fg">Publish reviewed ticket branch</div>
              <p className="text-xs leading-5 text-fg-muted">
                Commit and publish the tested changes, then merge the pull request. Jira closure stays blocked until the merge succeeds.
              </p>
              {[
                { action: 'commit', label: 'Commit changes', ready: true, done: !!gitPublish.commit_sha },
                { action: 'push', label: 'Push branch', ready: !!gitPublish.commit_sha, done: !!gitPublish.pushed },
                { action: 'create_pr', label: 'Create pull request', ready: !!gitPublish.pushed, done: !!gitPublish.pull_request_url },
                { action: 'merge', label: 'Merge pull request', ready: !!gitPublish.pull_request_url, done: !!gitPublish.merged }
              ].map(({ action, label, ready, done }) => (
                <button
                  key={action}
                  type="button"
                  onClick={() => onGitHubAction?.(action)}
                  disabled={isGitActionBusy || !ready || done}
                  className="inline-flex h-9 w-full items-center justify-center gap-2 rounded-lg border border-line-strong bg-surface px-3 text-xs font-semibold text-fg hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-50">
                  {done ? `${label} complete` : isGitActionBusy ? 'Working…' : label}
                </button>
              ))}
              {gitPublish.pull_request_url && (
                <a
                  className="block break-all text-xs text-accent underline"
                  href={gitPublish.pull_request_url}
                  target="_blank"
                  rel="noreferrer">
                  {gitPublish.pull_request_url}
                </a>
              )}
              {(gitActionError || gitPublish.merge_error) && (
                <p role="alert" className="whitespace-pre-wrap text-xs text-danger">
                  {gitActionError || gitPublish.merge_error}
                </p>
              )}
              {gitActions.merge?.message && <p role="status" className="text-xs text-ok">{gitActions.merge.message}</p>}
              {mergeConflicts.length > 0 && (
                <div className="space-y-3 rounded-lg border border-danger/30 bg-danger-soft p-3" aria-label="Merge conflict details">
                  <p className="text-sm font-semibold text-danger">
                    Conflicting files ({mergeConflicts.length})
                  </p>
                  {mergeConflicts.map((conflict) => (
                    <details key={conflict.path} open className="rounded border border-line bg-surface p-2">
                      <summary className="cursor-pointer break-all text-xs font-semibold text-fg">
                        {conflict.path}
                      </summary>
                      <div className="mt-2 space-y-3">
                        {[
                          { key: 'ticket', label: `Ticket branch (${graphState?.git_ticket_branch || 'current'})` },
                          { key: 'base', label: `Base branch (${graphState?.git_base_branch || 'configured'})` },
                          ...(conflict.ancestor?.exists ? [{ key: 'ancestor', label: 'Common ancestor' }] : [])
                        ].map(({ key, label }) => {
                          const side = conflict[key];
                          return (
                            <section key={key} className="space-y-1">
                              <h4 className="text-xs font-semibold text-fg">{label}</h4>
                              {!side?.exists ? (
                                <p className="text-xs text-fg-muted">File is absent on this side.</p>
                              ) : side.binary ? (
                                <p className="text-xs text-fg-muted">Binary content cannot be displayed.</p>
                              ) : (
                                <>
                                  {side.truncated && (
                                    <p className="text-xs text-fg-muted">
                                      Showing the first 128 KiB of this file.
                                    </p>
                                  )}
                                  <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words rounded bg-bg p-2 text-xs text-fg">
                                    {side.content || ''}
                                  </pre>
                                </>
                              )}
                            </section>
                          );
                        })}
                      </div>
                    </details>
                  ))}
                </div>
              )}
            </div>
          )}

          {status === 'PAUSED' && nodeId === 'jira_closure' && !summaryApproved && (
            <>
              <p className="text-xs leading-5 text-fg-muted">
                {closureComment.trim()
                  ? 'Edit the comment above if needed. Nothing is sent to Jira yet: next you type finished to post it.'
                  : 'The comment is empty. Write one to continue.'}
              </p>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setSummaryApproved(true)}
                  disabled={isSubmitting || !closureComment.trim()}
                  className="inline-flex h-11 flex-1 items-center justify-center gap-2 rounded-full bg-accent-solid text-sm font-semibold text-on-accent shadow-card transition-colors hover:bg-accent-solid-hover disabled:cursor-not-allowed disabled:opacity-60">
                  <CheckCircle size={16} aria-hidden="true" />
                  Approve
                </button>
                {rerunButton}
              </div>
            </>
          )}

          {status === 'FAILED' && isRetryPending && (
            <div className="space-y-2">
              <p className="text-xs leading-5 text-fg-muted">
                This step stopped before producing an approvable result. Retry it after resolving the reported issue.
              </p>
              {rerunButton}
            </div>
          )}

          {isFailedCodeReview && (
            <div className="space-y-2">
              <p className="text-xs leading-5 text-fg-muted">
                {reworkLimitReached
                  ? `Rework limit reached (${reworkCount}/${MAX_REWORK_ATTEMPTS}). This failed review remains paused.`
                  : `The review failed. Rework attempts: ${reworkCount}/${MAX_REWORK_ATTEMPTS}. Rework sends the review findings and current patch back to Code Development.`}
              </p>
              <div className="flex gap-2">
                {!reworkLimitReached && (
                  <button
                    type="button"
                    onClick={handleRework}
                    disabled={isSubmitting || isEditingArtifact}
                    className="inline-flex h-11 flex-1 items-center justify-center gap-2 rounded-full bg-accent-solid text-sm font-semibold text-on-accent shadow-card transition-colors hover:bg-accent-solid-hover disabled:cursor-not-allowed disabled:opacity-60">
                    {isSubmitting ? 'Starting rework…' : 'Rework'}
                  </button>
                )}
                {rerunButton}
              </div>
            </div>
          )}

          {status === 'PAUSED' && !isFailedCodeReview && canApproveCodeReview && (nodeId !== 'jira_closure' || summaryApproved) && (
            <>
              {nodeId === 'jira_closure' && (
                <div className="space-y-2">
                  <label htmlFor="closure-confirm" className="block text-sm font-medium text-fg">Type <span className="font-mono">finished</span> and press Enter</label>
                  <input
                    id="closure-confirm"
                    value={closureConfirmation}
                    onChange={(event) => setClosureConfirmation(event.target.value)}
                    onKeyDown={(event) => { if (event.key === 'Enter') handleApprove(); }}
                    placeholder="finished"
                    autoComplete="off"
                    autoFocus
                    disabled={isSubmitting}
                    className="mt-2 h-10 w-full rounded-lg border border-line-strong bg-surface px-3 text-sm text-fg outline-none placeholder:text-fg-subtle focus:border-accent"
                  />
                  <button type="button" onClick={() => setSummaryApproved(false)} disabled={isSubmitting} className="text-xs font-medium text-accent hover:underline disabled:opacity-60">
                    Back to editing
                  </button>
                </div>
              )}
              <p id="approve-consequence" className="text-xs leading-5 text-fg-muted">
                {isEditingArtifact
                  ? 'You have unsaved edits. Save or cancel them to enable approval.'
                  : nodeId === 'jira_closure'
                    ? !gitMerged
                      ? 'Merge the ticket pull request before posting the closure to Jira.'
                      : artifactData?.target_status
                        ? `This posts the comment to Jira, moves the ticket to ${artifactData.target_status}, and ends this run.`
                        : 'This posts the comment to Jira, leaves the status unchanged, and ends this run.'
                    : nextStepLabel
                      ? <>Approving runs <span className="font-semibold text-fg">{nextStepLabel}</span> next.</>
                      : 'Approving moves the run to its next step.'}
              </p>
              <div className="flex gap-2">
                <button
                  onClick={handleApprove}
                  aria-describedby="approve-consequence"
                  disabled={
                    isEditingArtifact ||
                    isSubmitting ||
                    effectiveStatus !== 'PAUSED' ||
                    (nodeId === 'jira_closure' && (!isValidClosureConfirmation || !gitMerged))
                  }
                  className="inline-flex h-11 flex-1 items-center justify-center gap-2 rounded-full bg-accent-solid px-3 text-sm font-semibold text-on-accent shadow-card transition-colors hover:bg-accent-solid-hover disabled:cursor-not-allowed disabled:opacity-60">
                  <CheckCircle size={16} aria-hidden="true" />
                  {nodeId === 'jira_closure' ? (isSubmitting ? 'Posting to Jira…' : 'Post to Jira') : 'Approve'}
                </button>
                {rerunButton}
              </div>
            </>
          )}

          {status === 'PAUSED' && nodeId === 'code_review' && !isFailedCodeReview && !canApproveCodeReview && (
            <p role="alert" className="text-xs leading-5 text-danger">
              This review is not a pass or a reported failure, so it cannot be approved or sent for rework.
            </p>
          )}

          {nodeId === 'jira_closure' && status === 'COMPLETED' && (
            <button
              onClick={onGoHome}
              className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-full bg-accent-solid text-sm font-semibold text-on-accent shadow-card transition-colors hover:bg-accent-solid-hover">
              <CheckCircle size={16} aria-hidden="true" />
              Run complete. Start another ticket
            </button>
          )}
        </div>
      </div>
      {confirmDiscard && (
        <ConfirmDialog
          title="Discard unsaved edits?"
          message="Closing this panel will lose the edits you have not saved."
          confirmLabel="Discard edits"
          cancelLabel="Keep editing"
          onConfirm={() => { setConfirmDiscard(false); onClose(); }}
          onCancel={() => setConfirmDiscard(false)}
        />
      )}
      {showRerunDialog && (
        <RerunDialog
          agentLabel={nodeData.label.replace(/ Agent$/, '')}
          isSubmitting={isSubmitting}
          onSubmit={handleRerun}
          onCancel={() => { if (!isSubmitting) setShowRerunDialog(false); }}
        />
      )}
    </div>
  );
};

export default NodeInspectorSidebar;
