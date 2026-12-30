import React from 'react';
import { useState } from 'react';
import { RotateCw, ArrowLeft, Pause, Play, AlertTriangle, Activity } from 'lucide-react';
import ThemeToggle from './ThemeToggle';
import CopyButton from './CopyButton';
import RunMetricsDialog from '../features/runs/RunMetricsDialog';

const HeaderBar = ({
  ticketId,
  onRestart,
  onPauseRun,
  onResumeRun,
  canPauseRun,
  canResumeRun,
  runTransition,
  runStatus,
  onResetToLanding,
  isWorkflowRunning,
  completedCount = 0,
  totalSteps = 8,
  awaitingLabel = null,
  onSelectAwaiting,
  failedLabel = null,
  onSelectFailed,
  runMetrics,
  currentRunningNode,
  currentAgentStartedAt,
  theme,
  setTheme
}) => {
  const [metricsOpen, setMetricsOpen] = useState(false);
  const approveName = awaitingLabel ? awaitingLabel.replace(/ Agent$/, '') : null;
  const failedName = failedLabel ? failedLabel.replace(/ Agent$/, '') : null;
  const isRunPaused = runStatus === 'paused';
  const isPauseRequested = runStatus === 'pause_requested';
  const isPausing = runTransition === 'pausing' || isPauseRequested;
  const isResuming = runTransition === 'resuming';
  const runControlTitle = isResuming
    ? 'Resuming the workflow'
    : isPausing
      ? 'Stopping the current agent'
      : isRunPaused
        ? 'Resume the workflow from its saved checkpoint'
        : runStatus === 'awaiting_approval' || runStatus === 'paused_for_retry'
          ? 'Pause at the current checkpoint'
          : 'Stop the current agent now; it will restart from the beginning when resumed';
  const pausedIndicator = isRunPaused && (
    <span className="inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-xs font-semibold text-fg">
      <Pause size={12} fill="currentColor" aria-hidden="true" />
      Paused
    </span>
  );
  const runControlLabel = isResuming
    ? 'Resuming…'
    : isPausing
      ? 'Pausing…'
      : isRunPaused
        ? 'Resume'
        : 'Pause';
  const failedChip = failedName && (
    <button
      type="button"
      onClick={onSelectFailed}
      className="inline-flex h-8 min-w-0 items-center gap-2 rounded-full bg-danger px-3.5 text-sm font-semibold text-surface"
    >
      <AlertTriangle size={14} aria-hidden="true" />
      <span className="truncate">Failed: {failedName}</span>
    </button>
  );

  return (
    <>
    <header className="z-20 flex h-14 shrink-0 items-center justify-between gap-3 border-b border-line bg-surface px-3 sm:px-4">
      <div className="flex min-w-0 items-center gap-2 sm:gap-3">
        <button
          type="button"
          onClick={onResetToLanding}
          className="inline-flex h-9 items-center gap-1.5 rounded-full border border-line-strong bg-surface px-3 text-sm font-medium text-fg transition-colors hover:bg-surface-2"
          title="Back to ticket entry"
        >
          <ArrowLeft size={16} aria-hidden="true" />
          <span className="hidden sm:inline">Back to home</span>
          <span className="sr-only sm:hidden">Back to home</span>
        </button>
      </div>

      <div className="hidden min-w-0 items-center gap-4 lg:flex" role="status" aria-live="polite">
        <div className="flex items-center gap-2" aria-label={`${completedCount} of ${totalSteps} steps done`}>
          <div className="flex gap-1" aria-hidden="true">
            {Array.from({ length: totalSteps }, (_, i) => (
              <span key={i} className={`h-1.5 w-5 rounded-full transition-colors duration-500 ${i < completedCount ? 'bg-ok' : 'bg-line-strong'}`} />
            ))}
          </div>
          <span className="uppercase text-xs tabular-nums text-fg-muted">{completedCount}/{totalSteps} done</span>
          {pausedIndicator}
        </div>
        {failedChip}
        {awaitingLabel && (
          <button
            type="button"
            onClick={onSelectAwaiting}
            className="inline-flex h-8 items-center gap-2 rounded-full bg-accent-solid px-3.5 text-sm font-semibold text-on-accent transition-colors hover:bg-accent-solid-hover"
          >
            <Pause size={14} fill="currentColor" aria-hidden="true" />
            Approve: {awaitingLabel.replace(/ Agent$/, '')}
          </button>
        )}
      </div>

      <div className="flex min-w-0 items-center gap-2 sm:gap-3">
        {/* Read-only during a run: approvals and Restart post for this ticket, so it
            must not change under the reviewer. Use "New ticket" to switch. */}
        <div className="flex h-9 shrink-0 items-center gap-2 whitespace-nowrap rounded-full border border-line bg-surface-2 px-3.5" aria-label={`Jira ticket ${ticketId}`}>
          <span className="uppercase hidden text-xs text-fg-subtle sm:inline">Ticket</span>
          <span className="select-text font-mono text-sm font-medium text-fg">{ticketId}</span>
          <CopyButton text={ticketId} label="ticket ID" className="-mr-1.5" />
        </div>

        <button
          type="button"
          onClick={() => setMetricsOpen(true)}
          aria-label="Open run metrics"
          title="View LLM usage and run time"
          className="inline-flex h-9 items-center gap-2 rounded-full border border-line-strong bg-surface px-3 text-sm font-semibold text-fg transition-colors hover:bg-surface-2"
        >
          <Activity size={15} aria-hidden="true" />
          <span className="hidden sm:inline">Metrics</span>
        </button>

        <button
          type="button"
          onClick={isRunPaused ? onResumeRun : onPauseRun}
          disabled={
            Boolean(runTransition)
            || isPauseRequested
            || (isRunPaused ? !canResumeRun : !canPauseRun)
          }
          aria-label={isRunPaused ? 'Resume workflow' : 'Pause workflow'}
          title={runControlTitle}
          className="inline-flex h-9 items-center gap-2 rounded-full border border-line-strong bg-surface px-3 text-sm font-semibold text-fg transition-colors hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isRunPaused ? <Play size={14} aria-hidden="true" fill="currentColor" /> : <Pause size={14} aria-hidden="true" fill="currentColor" />}
          <span className="hidden sm:inline">{runControlLabel}</span>
          <span className="sr-only sm:hidden">{runControlLabel.replace('…', '')} workflow</span>
        </button>

        <button
          type="button"
          onClick={onRestart}
          disabled={isWorkflowRunning}
          title="Start this ticket again from the first step"
          className="inline-flex h-9 items-center gap-2 rounded-full border border-line-strong bg-surface px-4 text-sm font-semibold text-fg transition-colors hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RotateCw size={14} className={isWorkflowRunning ? 'animate-spin' : ''} aria-hidden="true" />
          <span className="hidden sm:inline">{isWorkflowRunning ? 'Running…' : 'Restart'}</span>
          <span className="sr-only sm:hidden">Restart pipeline</span>
        </button>

        <ThemeToggle theme={theme} setTheme={setTheme} />
      </div>
    </header>

    <div className="flex shrink-0 items-center justify-between gap-3 border-b border-line bg-surface px-3 py-2 lg:hidden" role="status" aria-live="polite">
      <div className="flex items-center gap-2" aria-label={`${completedCount} of ${totalSteps} steps done`}>
        <div className="flex gap-1" aria-hidden="true">
          {Array.from({ length: totalSteps }, (_, i) => (
            <span key={i} className={`h-1.5 w-3 rounded-full transition-colors duration-500 ${i < completedCount ? 'bg-ok' : 'bg-line-strong'}`} />
          ))}
        </div>
        <span className="uppercase text-xs tabular-nums text-fg-muted">{completedCount}/{totalSteps}</span>
        {pausedIndicator}
      </div>
      {failedChip}
      {approveName && (
        <button
          type="button"
          onClick={onSelectAwaiting}
          className="inline-flex h-8 min-w-0 items-center gap-1.5 rounded-full bg-accent-solid px-3 text-sm font-semibold text-on-accent"
        >
          <Pause size={14} fill="currentColor" aria-hidden="true" />
          <span className="truncate">Approve: {approveName}</span>
        </button>
      )}
    </div>
    <RunMetricsDialog
      isOpen={metricsOpen}
      runMetrics={runMetrics}
      isWorkflowRunning={isWorkflowRunning}
      currentRunningNode={currentRunningNode}
      currentAgentStartedAt={currentAgentStartedAt}
      onClose={() => setMetricsOpen(false)}
    />
    </>
  );
};

export default HeaderBar;
