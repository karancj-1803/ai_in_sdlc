import React, { useEffect, useState } from 'react';
import {
  X, CheckCircle, FileText, CheckSquare,
  PauseCircle, Clock, Loader2, XCircle
} from 'lucide-react';
import JiraIngestionMetadata from './JiraIngestionMetadata';
import JiraAnalysisMetadata from './JiraAnalysisMetadata';
import CodeAnalysisMetadata from './CodeAnalysisMetadata';
import CodeDevelopmentMetadata from './CodeDevelopmentMetadata';
import CodeReviewMetadata from './CodeReviewMetadata';
import STPPreparationMetadata from './STPPreparationMetadata';
import LlmUsageSummary from './LlmUsageSummary';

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

  return (
    <div className={`absolute right-0 top-0 bottom-0 w-96 z-30 overflow-hidden transition-all duration-400 ease-out ${isVisible ? 'pointer-events-auto' : 'pointer-events-none'}`}>
      <div className={`h-full w-full bg-white/95 backdrop-blur-xl border-l border-slate-200 shadow-lg flex flex-col transition-all duration-400 ease-out transform-gpu dark:bg-slate-900/95 dark:border-slate-800 dark:shadow-2xl ${isVisible ? 'translate-x-0 opacity-100' : 'translate-x-full opacity-0'}`}>
        <div className="p-4 border-b border-slate-200 flex items-center justify-between bg-slate-50/80 transition-all duration-300 ease-out dark:bg-slate-950/60 dark:border-slate-800">
          <div className="flex items-center gap-2">
            <FileText className="w-4 h-4 text-cyan-500 transition-all duration-300 dark:text-cyan-400" />
            <h3 className="text-sm font-semibold text-slate-800 transition-all duration-300 ease-out dark:text-slate-100">{nodeData.label}</h3>
          </div>
          <button
            onClick={onClose}
            className="p-1 text-slate-500 hover:text-slate-700 rounded-md hover:bg-slate-200 transition-all duration-200 ease-out hover:scale-105 dark:text-slate-400 dark:hover:text-slate-200 dark:hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-4 py-2 bg-slate-50/40 border-b border-slate-200/60 flex items-center justify-between text-xs transition-all duration-300 ease-out dark:bg-slate-950/40 dark:border-slate-800/60">
          <span className="text-slate-500 font-mono dark:text-slate-400">Status:</span>
          {status === 'PAUSED' ? (
            <span className="text-amber-600 bg-amber-100 border flex items-center gap-1 border-amber-200 px-2 py-0.5 rounded font-semibold animate-pulse transition-all duration-300 ease-out dark:text-amber-400 dark:bg-amber-950/80 dark:border-amber-800">
              <PauseCircle className="w-3 h-3 text-amber-500 dark:text-amber-300" />Action Required (HITL)
            </span>
          ) : status === 'FAILED' ? (
            <span className="text-rose-600 bg-rose-100 border flex items-center gap-1 border-rose-200 px-2 py-0.5 rounded font-semibold dark:text-rose-400 dark:bg-rose-950/80 dark:border-rose-800">
              <XCircle className="w-3 h-3" />Failed
            </span>
          ) : status === 'COMPLETED' ? (
            <span className="text-emerald-600 bg-emerald-100 flex items-center gap-1 border border-emerald-200 px-2 py-0.5 rounded font-semibold transition-all duration-300 ease-out dark:text-emerald-400 dark:bg-emerald-950/80 dark:border-emerald-800">
              <CheckCircle className="w-3 h-3 text-emerald-500 dark:text-emerald-400" />Completed
            </span>
          ) : status === 'RUNNING' ? (
            <span className="text-sky-600 bg-sky-100 border flex items-center gap-1 border-sky-200 px-2 py-0.5 rounded font-semibold transition-all duration-300 ease-out dark:text-sky-400 dark:bg-sky-950/80 dark:border-sky-800">
              <Loader2 className="w-3 h-3 animate-spin text-sky-500 dark:text-sky-400" />Running Agent...
            </span>
          ) : status === 'DISABLED' ? (
            <span className="text-slate-500 bg-slate-200 flex items-center gap-1 px-2 py-0.5 rounded transition-all duration-300 ease-out dark:text-slate-400 dark:bg-slate-800">
              <Clock className="w-3 h-3" /> Locked
            </span>
          ) : (
            <span className="text-slate-500 bg-slate-200 flex items-center gap-1 px-2 py-0.5 rounded transition-all duration-300 ease-out dark:text-slate-400 dark:bg-slate-800">
              <Clock className="w-3 h-3" /> Pending
            </span>
          )}
        </div>

        <div className="flex-1 p-4 overflow-y-auto space-y-4 transition-all duration-300 ease-out">
          <div className="transition-all duration-300 ease-out">
            <div className="mb-1.5">
              <span className="text-xs font-semibold text-slate-600 uppercase tracking-wider dark:text-slate-300">
                Agent Output Artifact
              </span>
            </div>

            {artifactData ? (
              nodeId === 'jira_ingestion' ? (
                <div className="max-h-[28rem] overflow-y-auto rounded-lg border border-slate-200 bg-slate-50/80 p-3 transition-all duration-300 ease-out transform-gpu dark:border-slate-800 dark:bg-slate-950/60">
                  <JiraIngestionMetadata data={artifactData} onUpdateArtifact={onUpdateJiraIngestionData} />
                </div>
              ) : nodeId === 'jira_analysis' ? (
                <div className="max-h-[28rem] overflow-y-auto rounded-lg border border-slate-200 bg-slate-50/80 p-3 transition-all duration-300 ease-out transform-gpu dark:border-slate-800 dark:bg-slate-950/60">
                  <JiraAnalysisMetadata data={artifactData} onUpdateArtifact={onUpdateJiraAnalysisData} />
                </div>
              ) : nodeId === 'code_analysis' ? (
                <div className="max-h-[28rem] overflow-y-auto rounded-lg border border-slate-200 bg-slate-50/80 p-3 transition-all duration-300 ease-out transform-gpu dark:border-slate-800 dark:bg-slate-950/60">
                  <CodeAnalysisMetadata data={artifactData} />
                </div>
              ) : nodeId === 'code_development' ? (
                <div className="max-h-[28rem] overflow-y-auto rounded-lg border border-slate-200 bg-slate-50/80 p-3 transition-all duration-300 ease-out transform-gpu dark:border-slate-800 dark:bg-slate-950/60">
                  <CodeDevelopmentMetadata data={artifactData} />
                </div>
              ) : nodeId === 'code_review' ? (
                <div className="max-h-[28rem] overflow-y-auto rounded-lg border border-slate-200 bg-slate-50/80 p-3 transition-all duration-300 ease-out transform-gpu dark:border-slate-800 dark:bg-slate-950/60">
                  <CodeReviewMetadata data={artifactData} />
                </div>
              ) : nodeId === 'stp_preparation' ? (
                <div className="max-h-[28rem] overflow-y-auto rounded-lg border border-slate-200 bg-slate-50/80 p-3 transition-all duration-300 ease-out transform-gpu dark:border-slate-800 dark:bg-slate-950/60">
                  <STPPreparationMetadata data={artifactData} />
                </div>
              ) : (
                <pre className="bg-slate-50 border border-slate-200 rounded-lg p-3 text-[11px] font-mono text-slate-700 overflow-x-auto whitespace-pre-wrap max-h-80 border-l-2 border-l-cyan-500 transition-all duration-300 ease-out dark:bg-slate-950/80 dark:border-slate-800 dark:text-slate-300">
                  {JSON.stringify(artifactData, null, 2)}
                </pre>
              )
            ) : developmentError ? (
              <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
                <div className="mb-1 font-semibold">Code development could not produce a patch</div>
                <div className="whitespace-pre-wrap break-words">{String(developmentError)}</div>
                <div className="mt-2 text-[11px] opacity-80">The run has ended. Nothing was changed in the repository.</div>
              </div>
            ) : (
              <div className="p-6 border border-dashed border-slate-300 rounded-lg text-center text-xs text-slate-500 transition-all duration-300 ease-out dark:border-slate-800 dark:text-slate-500">
                No artifact generated yet. Trigger node to produce output.
              </div>
            )}
          </div>

          {nodeId === 'code_analysis' && graphState?.needs_code_change !== undefined && (
            <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-1 text-xs transition-all duration-300 ease-out dark:bg-slate-950/60 dark:border-slate-800">
              <div className="text-slate-600 font-medium dark:text-slate-400">Branching Decision:</div>
              <div className="flex items-center justify-between">
                <span className="text-slate-600 dark:text-slate-300">Needs Code Change:</span>
                <span className={`font-mono font-bold transition-all duration-300 ${graphState.needs_code_change ? 'text-amber-600 dark:text-amber-400' : 'text-emerald-600 dark:text-emerald-400'}`}>
                  {graphState.needs_code_change ? 'TRUE (Triggers Dev & Review)' : 'FALSE (Direct to STP)'}
                </span>
              </div>
            </div>
          )}

          {nodeId === 'stp_execution' && (
            <div className="p-3 bg-emerald-50 border border-emerald-200 rounded-lg space-y-1 text-xs transition-all duration-300 ease-out dark:bg-emerald-950/30 dark:border-emerald-900/60">
              <div className="text-emerald-700 font-semibold flex items-center gap-1.5 dark:text-emerald-300">
                <CheckSquare className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" /> Automated STP Result
              </div>
              <div className="text-slate-600 text-[11px] dark:text-slate-300">
                {artifactData ? (
                  `${artifactData.passed_tests ?? 0} of ${artifactData.total_tests ?? 0} test scenarios passed; ${artifactData.failed_tests ?? 0} failed; ${artifactData.errored_tests ?? 0} errored; ${artifactData.skipped_tests ?? 0} skipped. Status: ${artifactData.overall_status ?? 'PENDING'}.`
                ) : 'Execution has not produced an artifact yet.'}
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

        <div className="p-4 border-t border-slate-200 bg-slate-50/80 space-y-2 transition-all duration-300 ease-out dark:border-slate-800 dark:bg-slate-950/80">
          {status === 'PAUSED' && (
            <>
              {nodeId === 'jira_closure' && (
                <div className="space-y-2">
                  <label className="text-[11px] font-medium text-slate-600 dark:text-slate-300">Type "finished" to confirm completion</label>
                  <input
                    value={closureConfirmation}
                    onChange={(event) => setClosureConfirmation(event.target.value)}
                    placeholder="finished"
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-700 placeholder:text-slate-400 focus:border-cyan-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100 dark:placeholder:text-slate-500 mt-2"
                  />
                </div>
              )}
              <button
                onClick={handleApprove}
                disabled={
                  effectiveStatus !== 'PAUSED' ||
                  (nodeId === 'jira_closure' && !['finished', 'finish', 'done', 'complete', 'completed', 'ok', 'okay'].includes(normalizeClosureConfirmation(closureConfirmation)))
                }
                className="w-full py-2.5 px-4 bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 text-white font-medium text-xs rounded-lg shadow-md shadow-cyan-500/20 flex items-center justify-center gap-2 transition-all duration-300 ease-out hover:scale-[1.01] active:scale-[0.99] disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:scale-100"
              >
                <CheckCircle className="w-4 h-4 transition-transform duration-300 ease-out" />
                {nodeId === 'jira_closure' ? 'Approve & Complete' : 'Approve'}
              </button>
            </>
          )}

          {nodeId === 'jira_closure' && status === 'COMPLETED' && (
            <button
              onClick={onGoHome}
              className="w-full py-2.5 px-4 bg-gradient-to-r from-emerald-600 to-green-600 hover:from-emerald-500 hover:to-green-500 text-white font-medium text-xs rounded-lg shadow-md shadow-emerald-500/20 flex items-center justify-center gap-2 transition-all duration-300 ease-out hover:scale-[1.01] active:scale-[0.99]"
            >
              <CheckCircle className="w-4 h-4 transition-transform duration-300 ease-out" />
              Completed! Go to Home
            </button>
          )}
        </div>
      </div>
    </div>
  );
};

export default NodeInspectorSidebar;
