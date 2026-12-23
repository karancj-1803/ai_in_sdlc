import React, { useEffect, useRef, useState } from 'react';

export default function RerunDialog({ agentLabel, isSubmitting, onSubmit, onCancel }) {
  const [reason, setReason] = useState('');
  const reasonRef = useRef(null);

  useEffect(() => {
    reasonRef.current?.focus();
    const handleKeyDown = (event) => {
      if (event.key === 'Escape' && !isSubmitting) onCancel();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isSubmitting, onCancel]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 px-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="rerun-title"
        aria-describedby="rerun-description"
        className="w-full max-w-md rounded-2xl border border-line bg-surface p-6 shadow-overlay"
      >
        <h2 id="rerun-title" className="text-lg font-semibold text-fg">Rerun {agentLabel}?</h2>
        <p id="rerun-description" className="mt-2 text-sm leading-6 text-fg-muted">
          The agent will review its previous draft and generate a new one. The next agent will not run until you approve it.
        </p>
        <label htmlFor="rerun-reason" className="mt-4 block text-sm font-medium text-fg">
          Reason or instructions (optional)
        </label>
        <textarea
          ref={reasonRef}
          id="rerun-reason"
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          placeholder="What should the agent reconsider or improve?"
          maxLength={2000}
          rows={4}
          disabled={isSubmitting}
          className="mt-2 w-full resize-y rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-fg outline-none placeholder:text-fg-subtle focus:border-accent disabled:opacity-60"
        />
        <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button
            type="button"
            onClick={onCancel}
            disabled={isSubmitting}
            className="inline-flex h-10 items-center justify-center rounded-full border border-line-strong bg-surface px-5 text-sm font-medium text-fg transition-colors hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-60"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => onSubmit(reason.trim())}
            disabled={isSubmitting}
            className="inline-flex h-10 items-center justify-center rounded-full bg-accent-solid px-5 text-sm font-semibold text-on-accent transition-colors hover:bg-accent-solid-hover disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isSubmitting ? 'Rerunning…' : 'Rerun agent'}
          </button>
        </div>
      </div>
    </div>
  );
}
