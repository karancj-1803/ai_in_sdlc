import React, { useEffect, useState } from 'react';
import {
  X, CheckCircle, FileText, 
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

const STATUS_CHIP = {
  PAUSED: { label: 'Needs your approval', Icon: PauseCircle, cls: 'bg-warn-soft text-warn' },
  FAILED: { label: 'Failed', Icon: XCircle, cls: 'bg-danger-soft text-danger' },
  COMPLETED: { label: 'Completed', Icon: CheckCircle, cls: 'bg-ok-soft text-ok' },
  RUNNING: { label: 'Running', Icon: Loader2, cls: 'bg-run-soft text-run', spin: true },
  DISABLED: { label: 'Locked', Icon: Lock, cls: 'bg-surface-2 text-fg-subtle' },
  PENDING: { label: 'Pending', Icon: Clock, cls: 'bg-surface-2 text-fg-muted' }
};

const ARTIFACT_BOX = 'select-text';

const NodeInspectorSidebar = ({ selectedNode, graphState, onApproveStep, onGoHome, onClose, onUpdateJiraIngestionData, onUpdateJiraAnalysisData, theme }) => {
  const isVisible = !!selectedNode;
  const isDark = theme === 'dark';
  const [closureConfirmation, setClosureConfirmation] = useState('');

  const nodeId = selectedNode?.id;
  const nodeData = selectedNode?.data || {};
  const completedSteps = graphState?.completed_steps || [];
  const artifactData = graphState?.step_outputs?.[nodeId] || graphState?.[nodeId] || null;
  const llmUsage = artifactData?.llm_usage || artifactData?.llmUsage || graphState?.step_outputs?.[nodeId]?.analysis_report?.llm_usage || null;
  const isPaused = graphState?.pending_approval === nodeId;
  const isClosureTerminal = nodeId === 'jira_closure' && completedSteps.includes('jira_closure') && graphState?.current_step === 'completed';
  const isCompleted = (completedSteps.includes(nodeId) && !isPaused) || isClosureTerminal;
  // A development run that produced no patch ends the workflow with its error in the state.
  const developmentError = nodeId === 'code_development' && !artifactData && graphState?.current_step === 'code_development'
    ? graphState?.error || null
    : null;
  const isRunning = graphState?.current_step === nodeId && !isPaused && !developmentError;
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
  const effectiveStatus = isPaused
    ? 'PAUSED'
    : developmentError
      ? 'FAILED'
      : isCompleted
      ? 'COMPLETED'
      : isRunning
        ? 'RUNNING'
        : isUnlocked
          ? 'PENDING'
          : 'DISABLED';
  const status = effectiveStatus;

  useEffect(() => {
    setClosureConfirmation('');
  }, [nodeId]);

  const normalizeClosureConfirmation = (value) => (typeof value === 'string' ? value.trim().toLowerCase() : '');

  const handleApprove = () => {
    if (!nodeId) return;
    const confirmationValue = normalizeClosureConfirmation(closureConfirmation);
    const isValidClosureConfirmation = ['finished', 'finish', 'done', 'complete', 'completed', 'ok', 'okay'].includes(confirmationValue);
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

    onApproveStep(
      nodeId,
      nodeId === 'jira_closure'
        ? { confirmation: closureConfirmation.trim() }
        : jiraIngestionEdits || jiraAnalysisEdits
          ? { jira_ingestion_edits: jiraIngestionEdits, jira_analysis_edits: jiraAnalysisEdits }
          : null
    );
  };

  const chip = STATUS_CHIP[status] || STATUS_CHIP.PENDING;
  const ChipIcon = chip.Icon;

  return (
    <div
      role="complementary"
      aria-label="Agent details"
      inert={!isVisible}
      className={`absolute inset-x-2 bottom-2 top-[45%] z-30 overflow-hidden xl:inset-x-auto xl:bottom-3 xl:right-3 xl:top-3 xl:w-96 ${isVisible ? 'pointer-events-auto' : 'pointer-events-none'}`}
    >
      <div className={`flex h-full w-full transform-gpu flex-col overflow-hidden rounded-2xl border border-line bg-surface shadow-overlay transition-transform duration-300 ease-out ${isVisible ? 'translate-x-0 translate-y-0' : 'translate-y-[110%] xl:translate-y-0 xl:translate-x-[110%]'}`}>
        <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
          <div className="flex min-w-0 items-center gap-2">
            <FileText size={16} className="shrink-0 text-fg-subtle" aria-hidden="true" />
            <h2 className="truncate text-sm font-semibold text-fg">{nodeData.label}</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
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
          </span>
        </div>

        <div key={nodeId} className="anim-fade flex-1 space-y-3 overflow-y-auto bg-bg p-3">
          <div>
            <h3 className="uppercase mb-3 px-1 text-xs font-semibold text-fg-subtle">Agent output</h3>

            {artifactData ? (
              nodeId === 'jira_ingestion' ? (
                <div className={ARTIFACT_BOX}>
                  <JiraIngestionMetadata data={artifactData} onUpdateArtifact={onUpdateJiraIngestionData} />
                </div>
              ) : nodeId === 'jira_analysis' ? (
                <div className={ARTIFACT_BOX}>
                  <JiraAnalysisMetadata data={artifactData} onUpdateArtifact={onUpdateJiraAnalysisData} />
                </div>
              ) : nodeId === 'code_analysis' ? (
                <div className={ARTIFACT_BOX}>
                  <CodeAnalysisMetadata data={artifactData} />
                </div>
              ) : nodeId === 'code_development' ? (
                <div className={ARTIFACT_BOX}>
                  <CodeDevelopmentMetadata data={artifactData} />
                </div>
              ) : nodeId === 'code_review' ? (
                <div className={ARTIFACT_BOX}>
                  <CodeReviewMetadata data={artifactData} />
                </div>
              ) : nodeId === 'stp_preparation' ? (
                <div className={ARTIFACT_BOX}>
                  <STPPreparationMetadata data={artifactData} />
                </div>
              ) : nodeId === 'stp_execution' ? (
                <div className={ARTIFACT_BOX}>
                  <STPExecutionMetadata data={artifactData} />
                </div>
              ) : (
                <pre className="max-h-80 select-text overflow-auto whitespace-pre-wrap rounded-xl border border-line bg-surface p-4 font-mono text-xs text-fg-muted shadow-card">
                  {JSON.stringify(artifactData, null, 2)}
                </pre>
              )
            ) : developmentError ? (
              <div role="alert" className="rounded-lg border border-danger/30 bg-danger-soft p-3 text-xs text-danger">
                <div className="mb-1 font-semibold">Code development could not produce a patch</div>
                <div className="whitespace-pre-wrap break-words">{String(developmentError)}</div>
                <div className="mt-2 text-xs opacity-80">The run has ended. Nothing was changed in the repository.</div>
              </div>
            ) : (
              <div className="rounded-xl border border-dashed border-line-strong bg-surface p-6 text-center text-sm text-fg-subtle">
                Nothing to review yet. Output appears here when this step has run.
              </div>
            )}
          </div>

          {nodeId === 'code_analysis' && graphState?.needs_code_change !== undefined && (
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

          {(llmUsage || (nodeId === 'jira_closure' && graphState?.run_llm_usage)) && (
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
          {status === 'PAUSED' && (
            <>
              {nodeId === 'jira_closure' && (
                <div className="space-y-2">
                  <label htmlFor="closure-confirm" className="block text-sm font-medium text-fg">Type "finished" to confirm completion</label>
                  <input
                    id="closure-confirm"
                    value={closureConfirmation}
                    onChange={(event) => setClosureConfirmation(event.target.value)}
                    placeholder="finished"
                    autoComplete="off"
                    className="mt-2 h-10 w-full rounded-lg border border-line-strong bg-surface px-3 text-sm text-fg outline-none placeholder:text-fg-subtle focus:border-accent"
                  />
                </div>
              )}
              <button
                onClick={handleApprove}
                disabled={
                  effectiveStatus !== 'PAUSED' ||
                  (nodeId === 'jira_closure' && !['finished', 'finish', 'done', 'complete', 'completed', 'ok', 'okay'].includes(normalizeClosureConfirmation(closureConfirmation)))
                }
                className="uppercase inline-flex h-11 w-full items-center justify-center gap-2 rounded-full bg-accent-solid text-xs font-semibold text-on-accent shadow-card transition-colors hover:bg-accent-solid-hover disabled:cursor-not-allowed disabled:opacity-60">
                <CheckCircle size={16} aria-hidden="true" />
                {nodeId === 'jira_closure' ? 'Approve and complete' : 'Approve and continue'}
              </button>
            </>
          )}

          {nodeId === 'jira_closure' && status === 'COMPLETED' && (
            <button
              onClick={onGoHome}
              className="uppercase inline-flex h-11 w-full items-center justify-center gap-2 rounded-full bg-accent-solid text-xs font-semibold text-on-accent shadow-card transition-colors hover:bg-accent-solid-hover">
              <CheckCircle size={16} aria-hidden="true" />
              Run complete. Back to ticket entry
            </button>
          )}
        </div>
      </div>
    </div>
  );
};

export default NodeInspectorSidebar;
