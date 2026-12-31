import React, { useEffect, useState } from 'react';
import {
  X, CheckCircle, FileText, RotateCcw,
  PauseCircle, Clock, Loader2, XCircle, Lock
} from 'lucide-react';
import JiraIngestionMetadata from './JiraIngestionMetadata';
import JiraAnalysisMetadata from './JiraAnalysisMetadata';
import CodeAnalysisMetadata from './CodeAnalysisMetadata';
import CodeDevelopmentMetadata from './CodeDevelopmentMetadata';
import CodeReviewMetadata from './CodeReviewMetadata';
import STPPreparationMetadata from './STPPreparationMetadata';
import STPExecutionMetadata from './STPExecutionMetadata';
import LlmUsageSummary from './LlmUsageSummary';
import ElapsedTimer from './ElapsedTimer';
import ConfirmDialog from './ConfirmDialog';
import RerunDialog from './RerunDialog';
import { Card, Field, FieldGrid } from './PanelKit';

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

// Same layout the backend puts on the ticket (add_developer_notes).
const withNotes = (comment, notes) => {
  const points = notes.split('\n').map((line) => line.trim().replace(/^[-*• ]+/, '')).filter(Boolean);
  return points.length ? [comment, 'Developer notes:', ...points.map((point) => `- ${point}`)].join('\n') : comment;
};

const NodeInspectorSidebar = ({ selectedNode, nodeStatus, graphState, onApproveStep, onGitHubAction, isGitActionBusy, gitActionError, onRerunStep, onGoHome, onClose, onUpdateJiraIngestionData, onUpdateJiraAnalysisData, nextStepLabel, theme, isSubmitting }) => {
  const isVisible = !!selectedNode;
  const isDark = theme === 'dark';
  const [closureConfirmation, setClosureConfirmation] = useState('');
  // Closing takes two steps: approve the summary (with any notes), then type "finished".
  const [closureNotes, setClosureNotes] = useState('');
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
  const gitPublishingRequired = graphState?.git_integration_enabled && !!graphState?.git_ticket_branch;
  const gitMerged = !gitPublishingRequired || gitPublish.merged === true;

  const nodeId = selectedNode?.id;
  const nodeData = selectedNode?.data || {};
  const nodeLabel = typeof nodeData.label === 'string'
    ? nodeData.label.replace(/ Agent$/, '')
    : 'workflow step';
  const completedSteps = graphState?.completed_steps || [];
  const isRerunning = graphState?.rerunning_step === nodeId;
  const artifactData = isRerunning ? null : graphState?.step_outputs?.[nodeId] || graphState?.[nodeId] || null;
  const nestedReview = artifactData?.code_review || artifactData?.review_feedback || artifactData?.review_report;
  const reviewReport = nestedReview || artifactData || graphState?.review_feedback || graphState?.step_outputs?.code_review || {};
  const reviewResult = String(reviewReport?.overallResult || reviewReport?.overall_result || '').trim().toUpperCase();
  const isPaused = nodeStatus === 'PAUSED' || graphState?.pending_approval === nodeId;
  const isFailedCodeReview = nodeId === 'code_review' && isPaused && reviewResult === 'FAIL';
  const reworkCount = Math.max(0, Number(graphState?.rework_count) || 0);
  const reworkLimitReached = isFailedCodeReview && reworkCount >= MAX_REWORK_ATTEMPTS;
  const canApproveCodeReview = nodeId !== 'code_review' || ['PASS', 'PASS_WITH_COMMENTS'].includes(reviewResult);
  const llmUsage = isRerunning
    ? null
    : artifactData?.llm_usage || artifactData?.llmUsage || nestedReview?.llmUsage || nestedReview?.llm_usage || graphState?.step_outputs?.[nodeId]?.analysis_report?.llm_usage || null;
  const isPausedAtCurrentStep = nodeStatus === 'PAUSED_RUN' || (
    graphState?.run_status === 'paused'
    && graphState?.current_step === nodeId
    && !graphState?.pending_approval
    && !graphState?.pending_retry
  );
  const isPausedStatus = isPaused || isPausedAtCurrentStep;
  const isRetryPending = graphState?.pending_retry === nodeId;
  const isClosureTerminal = nodeId === 'jira_closure' && completedSteps.includes('jira_closure') && graphState?.current_step === 'completed';
  const isCompleted = (completedSteps.includes(nodeId) && !isPaused && graphState?.current_step !== nodeId) || isClosureTerminal;
  // A step that stops with an error ends the workflow; the error text lives in the state.
  const stepError = !isCompleted && !isPausedStatus && graphState?.current_step === nodeId
    && (nodeId !== 'code_development' || !artifactData)
    ? graphState?.error || null
    : null;
  const isRunning = graphState?.current_step === nodeId && !isPausedStatus && !stepError;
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
    setClosureNotes('');
    setSummaryApproved(false);
  }, [graphState?.ticket_id]);

  useEffect(() => {
    if (artifactData?.user_guidance) setGuidance('');
    if (artifactData?.edited_by_user) setPatchEdits(null);
    const cases = artifactData?.test_cases || artifactData?.stp_plan?.test_cases;
    if (Array.isArray(cases) && cases.some((item) => item?.source === 'user')) setNewTestCases([]);
  }, [artifactData]);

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
        ? { confirmation: closureConfirmation.trim(), jira_closure_notes: closureNotes.trim() || null }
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
          <div>
            {stepError && (
              <div role="alert" className="mb-3 rounded-lg border border-danger/30 bg-danger-soft p-3 text-xs text-danger">
                <div className="mb-1 font-semibold">
                  {graphState?.git_setup_error ? 'Git workflow setup failed' : `${nodeData.label.replace(/ Agent$/, '')} could not finish`}
                </div>
                <div className="whitespace-pre-wrap break-words">{String(stepError)}</div>
                <div className="mt-2 text-xs opacity-80">The run has stopped at this step.{nodeId === 'code_development' ? ' Nothing was changed in the repository.' : ''}</div>
              </div>
            )}
            {graphState?.git_integration_enabled && (
              <div className="mb-3 space-y-1 rounded-xl border border-line bg-surface p-3 text-xs">
                <div className="font-semibold text-fg">Git workflow</div>
                {graphState.git_setup_error ? (
                  <p role="alert" className="whitespace-pre-wrap text-danger">{graphState.git_setup_error}</p>
                ) : graphState.git_ticket_branch ? (
                  <p className="text-fg-muted">
                    Ticket branch: <code className="break-all text-fg">{graphState.git_ticket_branch}</code>
                  </p>
                ) : completedSteps.includes('code_analysis') && graphState.needs_code_change === false ? (
                  <p className="text-fg-muted">No ticket branch was created because Code Analysis found no code change was needed.</p>
                ) : graphState.git_repository_ready ? (
                  <p className="text-fg-muted">Repository ready. A ticket branch is created after Code Analysis approval when a code change is required.</p>
                ) : (
                  <p className="text-fg-muted">Git integration is enabled. Repository setup will run after Jira Analysis approval.</p>
                )}
              </div>
            )}
            {artifactData ? (
              nodeId === 'jira_ingestion' ? (
                <div className={ARTIFACT_BOX}>
                  <JiraIngestionMetadata data={artifactData} onUpdateArtifact={onUpdateJiraIngestionData} onEditingChange={setIsEditingArtifact} />
                </div>
              ) : nodeId === 'jira_analysis' ? (
                <div className={ARTIFACT_BOX}>
                  <JiraAnalysisMetadata data={artifactData} onUpdateArtifact={onUpdateJiraAnalysisData} onEditingChange={setIsEditingArtifact} />
                </div>
              ) : nodeId === 'code_analysis' ? (
                <div className={ARTIFACT_BOX}>
                  <CodeAnalysisMetadata data={artifactData} canEdit={isPaused} guidance={guidance} onGuidanceChange={setGuidance} />
                </div>
              ) : nodeId === 'code_development' ? (
                <div className={ARTIFACT_BOX}>
                  <CodeDevelopmentMetadata data={artifactData} canEdit={isPaused} edits={patchEdits} onEditsChange={setPatchEdits} onEditingChange={setIsEditingArtifact} />
                </div>
              ) : nodeId === 'code_review' ? (
                <div className={ARTIFACT_BOX}>
                  <CodeReviewMetadata data={artifactData} />
                </div>
              ) : nodeId === 'stp_preparation' ? (
                <div className={ARTIFACT_BOX}>
                  <STPPreparationMetadata data={artifactData} canEdit={isPaused} newCases={newTestCases} onNewCasesChange={setNewTestCases} onEditingChange={setIsEditingArtifact} />
                </div>
              ) : nodeId === 'stp_execution' ? (
                <div className={ARTIFACT_BOX}>
                  <STPExecutionMetadata data={artifactData} />
                </div>
              ) : nodeId === 'jira_closure' ? (
                <div className={ARTIFACT_BOX}>
                  <Card title={artifactData.posted ? 'Posted to Jira' : 'Summary to post'}>
                    <FieldGrid cols={1}>
                      <Field label="Jira status">
                        {artifactData.posted
                          ? String(artifactData.new_status)
                          : artifactData.target_status
                            ? `${artifactData.current_status} → ${artifactData.target_status}`
                            : `${artifactData.current_status} (unchanged)`}
                      </Field>
                      <Field label={artifactData.posted ? 'Comment posted' : 'Comment'}>
                        <span className="block whitespace-pre-wrap break-words">
                          {artifactData.posted
                            ? String(artifactData.comment_posted)
                            : withNotes(String(artifactData.comment || ''), closureNotes)}
                        </span>
                      </Field>
                    </FieldGrid>
                  </Card>
                </div>
              ) : (
                <pre className="max-h-80 select-text overflow-auto whitespace-pre-wrap rounded-xl border border-line bg-surface p-4 font-mono text-xs text-fg-muted shadow-card">
                  {JSON.stringify(artifactData, null, 2)}
                </pre>
              )
            ) : (
              <div className="rounded-xl border border-dashed border-line-strong bg-surface p-6 text-center text-sm text-fg-subtle">
                {isRerunning
                  ? 'Rerunning this step. Previous output is hidden until the new result is ready.'
                  : stepError
                    ? 'This step produced no output.'
                    : 'Nothing to review yet. Output appears here when this step has run.'}
              </div>
            )}
          </div>

          {!isRerunning && nodeId === 'code_analysis' && graphState?.needs_code_change !== undefined && (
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
          {nodeId !== 'jira_ingestion' && (llmUsage || (nodeId === 'jira_closure' && graphState?.run_llm_usage)) && (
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
              {gitActionError && <p role="alert" className="whitespace-pre-wrap text-xs text-danger">{gitActionError}</p>}
              {gitActions.merge?.message && <p role="status" className="text-xs text-ok">{gitActions.merge.message}</p>}
            </div>
          )}

          {status === 'PAUSED' && nodeId === 'jira_closure' && !summaryApproved && (
            <>
              <label htmlFor="closure-notes" className="block text-sm font-medium text-fg">Add your own points (optional)</label>
              <textarea
                id="closure-notes"
                value={closureNotes}
                onChange={(event) => setClosureNotes(event.target.value)}
                placeholder="One point per line"
                maxLength={1000}
                rows={3}
                className="w-full resize-y rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-fg outline-none placeholder:text-fg-subtle focus:border-accent"
              />
              <p className="text-xs leading-5 text-fg-muted">Nothing is sent to Jira yet. Next you type finished to post it.</p>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setSummaryApproved(true)}
                  disabled={isSubmitting}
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
                    Back to notes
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
                  {nodeId === 'jira_closure' ? (isSubmitting ? 'Posting to Jira…' : 'Post to Jira and finish') : 'Approve'}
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
