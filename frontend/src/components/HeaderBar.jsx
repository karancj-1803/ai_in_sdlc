import React from 'react';
import { RotateCw, ArrowLeft, Workflow, Hand } from 'lucide-react';
import ThemeToggle from './ThemeToggle';

const HeaderBar = ({
  ticketId,
  setTicketId,
  onStartWorkflow,
  onResetToLanding,
  isWorkflowRunning,
  completedCount = 0,
  totalSteps = 8,
  awaitingLabel = null,
  onSelectAwaiting,
  theme,
  setTheme
}) => {
  const approveName = awaitingLabel ? awaitingLabel.replace(/ Agent$/, '') : null;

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
          <span className="hidden sm:inline">New ticket</span>
          <span className="sr-only sm:hidden">New ticket</span>
        </button>

        <div className="hidden items-center gap-2.5 md:flex">
          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-accent-solid text-on-accent" aria-hidden="true">
            <Workflow size={16} />
          </span>
          <span className="uppercase text-xs font-semibold text-fg">SDLC Orchestrator</span>
        </div>
      </div>

      <div className="hidden min-w-0 items-center gap-4 lg:flex" role="status" aria-live="polite">
        <div className="flex items-center gap-2" aria-label={`${completedCount} of ${totalSteps} steps done`}>
          <div className="flex gap-1" aria-hidden="true">
            {Array.from({ length: totalSteps }, (_, i) => (
              <span key={i} className={`h-1.5 w-5 rounded-full transition-colors duration-500 ${i < completedCount ? 'bg-ok' : 'bg-line-strong'}`} />
            ))}
          </div>
          <span className="uppercase text-xs tabular-nums text-fg-muted">{completedCount}/{totalSteps} done</span>
        </div>
        {awaitingLabel && (
          <button
            type="button"
            onClick={onSelectAwaiting}
            className="uppercase inline-flex h-8 items-center gap-2 rounded-full bg-accent-solid px-3.5 text-xs font-semibold text-on-accent transition-colors hover:bg-accent-solid-hover"
          >
            <Hand size={14} aria-hidden="true" />
            Approve: {awaitingLabel.replace(/ Agent$/, '')}
          </button>
        )}
      </div>

      <div className="flex min-w-0 items-center gap-2 sm:gap-3">
        <label className="flex h-9 items-center gap-2 rounded-full border border-line-strong bg-surface px-3.5 focus-within:border-accent">
          <span className="uppercase hidden text-xs text-fg-subtle sm:inline">Ticket</span>
          <input
            type="text"
            value={ticketId}
            onChange={(e) => setTicketId(e.target.value.toUpperCase())}
            placeholder="PROJ-101"
            aria-label="Jira ticket ID"
            className="w-20 bg-transparent font-mono text-sm font-medium text-fg outline-none placeholder:text-fg-subtle"
          />
        </label>

        <button
          type="button"
          onClick={() => onStartWorkflow(ticketId, 'STEP_BY_STEP')}
          disabled={isWorkflowRunning}
          title="Start this ticket again from the first step"
          className="uppercase inline-flex h-9 items-center gap-2 rounded-full bg-fg px-4 text-xs font-semibold text-bg transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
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
      </div>
      {approveName && (
        <button
          type="button"
          onClick={onSelectAwaiting}
          className="uppercase inline-flex h-8 min-w-0 items-center gap-1.5 rounded-full bg-accent-solid px-3 text-xs font-semibold text-on-accent"
        >
          <Hand size={14} aria-hidden="true" />
          <span className="truncate">Approve: {approveName}</span>
        </button>
      )}
    </div>
    </>
  );
};

export default HeaderBar;
