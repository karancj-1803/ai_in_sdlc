import React from 'react';
import { AlertTriangle, House } from 'lucide-react';

const ErrorModal = ({ title, message, onGoHome }) => {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 backdrop-blur-sm px-4">
      <div className="w-full max-w-md rounded-2xl border border-rose-200 bg-white p-6 shadow-2xl shadow-slate-900/20 dark:border-rose-900/60 dark:bg-slate-900 dark:shadow-slate-950/60">
        <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-full bg-rose-100 text-rose-600 dark:bg-rose-950/60 dark:text-rose-300">
          <AlertTriangle className="h-7 w-7" />
        </div>

        <h2 className="text-center text-xl font-bold text-slate-900 dark:text-slate-100">
          {title}
        </h2>

        <p className="mt-3 text-center text-sm leading-6 text-slate-600 dark:text-slate-300">
          {message}
        </p>

        <button
          onClick={onGoHome}
          className="mt-6 flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-rose-500 to-orange-500 px-4 py-3 text-sm font-semibold text-white shadow-lg shadow-rose-500/20 transition-transform duration-200 hover:-translate-y-0.5 hover:shadow-xl"
        >
          <House className="h-4 w-4" />
          Go to Home
        </button>
      </div>
    </div>
  );
};

export default ErrorModal;
