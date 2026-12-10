import React, { useEffect, useRef } from 'react';
import { AlertTriangle } from 'lucide-react';

// Confirms an action that throws away the run on screen. Focus starts on the safe
// choice (Keep run) and Esc cancels, so a stray Enter or keypress never destroys work.
const ConfirmDialog = ({ title, message, confirmLabel, cancelLabel = 'Keep run', onConfirm, onCancel }) => {
  const cancelRef = useRef(null);

  useEffect(() => {
    cancelRef.current?.focus();
    const onKeyDown = (event) => {
      if (event.key === 'Escape') onCancel();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onCancel]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 px-4">
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        aria-describedby="confirm-message"
        className="w-full max-w-md rounded-2xl border border-line bg-surface p-6 shadow-overlay"
      >
        <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-full bg-warn-soft text-warn">
          <AlertTriangle size={20} aria-hidden="true" />
        </div>

        <h2 id="confirm-title" className="text-lg font-semibold text-fg">{title}</h2>
        <p id="confirm-message" className="mt-2 text-sm leading-6 text-fg-muted">{message}</p>

        <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button
            type="button"
            onClick={onConfirm}
            className="inline-flex h-11 items-center justify-center rounded-full border border-line-strong bg-surface px-5 text-sm font-medium text-danger transition-colors hover:bg-danger-soft"
          >
            {confirmLabel}
          </button>
          <button
            ref={cancelRef}
            type="button"
            onClick={onCancel}
            className="inline-flex h-11 items-center justify-center rounded-full bg-fg px-5 text-sm font-medium text-bg transition-opacity hover:opacity-90"
          >
            {cancelLabel}
          </button>
        </div>
      </div>
    </div>
  );
};

export default ConfirmDialog;
