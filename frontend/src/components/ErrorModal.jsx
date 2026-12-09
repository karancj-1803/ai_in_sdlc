import React, { useEffect, useRef } from 'react';
import { AlertTriangle, House } from 'lucide-react';

const ErrorModal = ({ title, message, onGoHome }) => {
  const actionRef = useRef(null);

  // Move focus into the dialog so keyboard and screen-reader users land on it.
  useEffect(() => {
    actionRef.current?.focus();
  }, []);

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

        <button
          ref={actionRef}
          type="button"
          onClick={onGoHome}
          className="uppercase mt-6 inline-flex h-11 w-full items-center justify-center gap-2 rounded-full bg-accent-solid px-4 text-xs font-semibold text-on-accent transition-colors hover:bg-accent-solid-hover"
        >
          <House size={16} aria-hidden="true" />
          Back to ticket entry
        </button>
      </div>
    </div>
  );
};

export default ErrorModal;
