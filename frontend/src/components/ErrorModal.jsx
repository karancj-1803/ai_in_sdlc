import React, { useEffect, useRef } from 'react';
import { AlertTriangle, House } from 'lucide-react';

// `detail` is the backend's own message and is shown verbatim: it is what names the
// problem. With `onDismiss` the run is still valid (the screen was re-synced), so
// dismissing is the primary action and leaving the run is the secondary one.
const ErrorModal = ({ title, message, detail, onGoHome, onDismiss }) => {
  const actionRef = useRef(null);

  // Move focus into the dialog so keyboard and screen-reader users land on it.
  useEffect(() => {
    actionRef.current?.focus();
  }, []);

  useEffect(() => {
    if (!onDismiss) return undefined;
    const onKeyDown = (event) => {
      if (event.key === 'Escape') onDismiss();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onDismiss]);

  const primaryCls = 'inline-flex h-11 w-full items-center justify-center gap-2 rounded-full bg-accent-solid px-4 text-sm font-semibold text-on-accent transition-colors hover:bg-accent-solid-hover';

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 px-4">
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="error-title"
        aria-describedby="error-message"
        className="w-full max-w-md rounded-2xl border border-line bg-surface p-6 shadow-overlay"
      >
        <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-full bg-danger-soft text-danger">
          <AlertTriangle size={20} aria-hidden="true" />
        </div>

        <h2 id="error-title" className="text-lg font-semibold text-fg">{title}</h2>
        <p id="error-message" className="mt-2 text-sm leading-6 text-fg-muted">{message}</p>
        {detail && (
          <p className="mt-3 select-text break-words rounded-lg border border-line bg-surface-2 px-3 py-2 font-mono text-xs leading-5 text-fg">
            {detail}
          </p>
        )}

        {onDismiss ? (
          <div className="mt-6 flex flex-col gap-2">
            <button ref={actionRef} type="button" onClick={onDismiss} className={primaryCls}>
              Dismiss and review
            </button>
            <button
              type="button"
              onClick={onGoHome}
              className="inline-flex h-10 w-full items-center justify-center rounded-full text-sm font-medium text-fg-muted transition-colors hover:bg-surface-2 hover:text-fg"
            >
              Back to ticket entry
            </button>
          </div>
        ) : (
          <button ref={actionRef} type="button" onClick={onGoHome} className={`${primaryCls} mt-6`}>
            <House size={16} aria-hidden="true" />
            Back to ticket entry
          </button>
        )}
      </div>
    </div>
  );
};

export default ErrorModal;
