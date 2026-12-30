import React, { useEffect } from 'react';
import { Loader2, RotateCw, Trash2, X } from 'lucide-react';

const runStatusLabels = {
  running: 'Running',
  pause_requested: 'Pausing',
  paused: 'Paused',
  awaiting_approval: 'Needs approval',
  paused_for_retry: 'Needs retry',
  completed: 'Completed',
  failed: 'Failed',
  rejected: 'Rejected'
};

export default function RunHistorySidebar({
  isOpen,
  runs,
  isLoading,
  error,
  openingRunId,
  deletingRunId,
  onClose,
  onRetry,
  onOpenRun,
  onRequestDeleteRun
}) {
  useEffect(() => {
    if (!isOpen) return undefined;
    const onKeyDown = (event) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isOpen, onClose]);

  return (
    <div
      aria-hidden={!isOpen}
      inert={!isOpen}
      className={`fixed inset-0 z-50 bg-black/40 transition-opacity duration-200 ease-out motion-reduce:transition-none ${
        isOpen ? 'opacity-100' : 'pointer-events-none opacity-0'
      }`}
      onMouseDown={(event) => {
        if (isOpen && event.target === event.currentTarget) onClose();
      }}
    >
      <aside
        role={isOpen ? 'dialog' : undefined}
        aria-modal={isOpen ? 'true' : undefined}
        aria-labelledby="run-history-title"
        className={`absolute inset-y-0 right-0 flex w-full max-w-md flex-col border-l border-line bg-surface text-fg shadow-overlay transition-[translate] duration-200 ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${
          isOpen ? 'translate-x-0' : 'translate-x-full'
        }`}
      >
        <div className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
  
            <h2 id="run-history-title" className="text-xl font-semibold">All runs</h2>
    
          <button
            type="button"
            onClick={onClose}
            aria-label="Close run history"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-fg-muted transition-colors hover:bg-surface-2 hover:text-fg"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          {isLoading ? (
            <p className="flex items-center gap-2 p-3 text-sm text-fg-muted" role="status">
              <Loader2 size={15} className="animate-spin" aria-hidden="true" />
              Loading run history…
            </p>
          ) : error ? (
            <div className="rounded-xl border border-danger/30 bg-danger-soft p-3 text-sm text-danger" role="alert">
              <p>{error}</p>
              <button type="button" onClick={onRetry} className="mt-2 inline-flex items-center gap-1 font-semibold underline">
                <RotateCw size={13} aria-hidden="true" />
                Retry
              </button>
            </div>
          ) : runs.length ? (
            <ul className="space-y-2">
              {runs.map((run) => (
                <li key={run.run_id}>
                  <div className="flex items-center gap-1 rounded-xl border border-line bg-surface p-2 transition-colors hover:bg-surface-2">
                    <button
                      type="button"
                      onClick={() => onOpenRun(run)}
                      disabled={openingRunId === run.run_id || deletingRunId === run.run_id}
                      className="flex min-w-0 flex-1 items-center justify-between gap-3 rounded-lg px-1 py-1 text-left disabled:cursor-wait disabled:opacity-60"
                    >
                      <span className="min-w-0">
                        <span className="block truncate font-mono text-sm font-semibold">{run.ticket_id}</span>
                        <span className="mt-1 block text-xs text-fg-muted">
                          {runStatusLabels[run.status] || run.status}
                          {run.current_step ? ` · ${run.current_step.replaceAll('_', ' ')}` : ''}
                        </span>
                        <span className="mt-1 block text-xs text-fg-subtle">
                          {new Date(run.started_at).toLocaleString()}
                        </span>
                      </span>
                      <span className="shrink-0 rounded-full bg-surface-2 px-3 py-1.5 text-xs font-semibold">
                        {openingRunId === run.run_id ? 'Opening…' : run.status === 'paused' ? 'Resume' : 'Open'}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => onRequestDeleteRun(run)}
                      disabled={openingRunId === run.run_id || deletingRunId === run.run_id}
                      aria-label={`Delete run for ${run.ticket_id}`}
                      title="Delete run"
                      className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-fg-muted transition-colors hover:bg-danger-soft hover:text-danger disabled:cursor-wait disabled:opacity-50"
                    >
                      {deletingRunId === run.run_id
                        ? <Loader2 size={15} className="animate-spin" aria-hidden="true" />
                        : <Trash2 size={15} aria-hidden="true" />}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="rounded-xl border border-dashed border-line-strong p-4 text-sm text-fg-subtle">
              No runs have been recorded yet.
            </p>
          )}
        </div>
      </aside>
    </div>
  );
}
