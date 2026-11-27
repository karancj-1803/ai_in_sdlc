import React from 'react';
import { Play, Pause, Cpu, ArrowLeft } from 'lucide-react';
import ThemeToggle from './ThemeToggle';

const HeaderBar = ({
  ticketId,
  setTicketId,
  onStartWorkflow,
  onResetToLanding,
  isWorkflowRunning,
  currentStep,
  theme,
  setTheme
}) => {
  return (
    <header className="h-14 border-b px-4 flex items-center justify-between z-20 bg-white/90 border-slate-200 shadow-sm dark:bg-slate-950/95 dark:border-slate-800 dark:shadow-none">
      {/* Brand & Logo */}
      <div className="flex items-center gap-3">
        <button
          onClick={onResetToLanding}
          className="p-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-600 hover:text-slate-900 border border-slate-200 text-xs flex items-center gap-1 transition-all duration-300 ease-out hover:-translate-y-0.5 dark:bg-slate-900 dark:hover:bg-slate-800 dark:text-slate-400 dark:hover:text-slate-200 dark:border-slate-800"
          title="Return to Hero Landing Screen"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> New Ticket
        </button>

        <div className="flex items-center gap-2.5">
          <div className="p-1.5 rounded-lg bg-cyan-100 border border-cyan-200 text-cyan-600 dark:bg-cyan-950/80 dark:border-cyan-800/80 dark:text-cyan-400">
            <Cpu className="w-4 h-4 animate-pulse" />
          </div>
          <div>
            <h1 className="text-xs font-bold text-slate-800 dark:text-slate-100 flex items-center gap-2">
              SDLC Workflow Orchestrator
            </h1>
          </div>
        </div>
      </div>

      {/* Ticket Input & Workflow Controller */}
      <div className="flex items-center gap-3">
        <ThemeToggle theme={theme} setTheme={setTheme} />

        <div className="flex items-center bg-slate-100 border border-slate-200 rounded-lg px-2.5 py-1 transition-all duration-300 ease-out dark:bg-slate-900 dark:border-slate-800">
          <span className="text-xs text-slate-500 font-mono mr-2 dark:text-slate-400">Ticket:</span>
          <input
            type="text"
            value={ticketId}
            onChange={(e) => setTicketId(e.target.value.toUpperCase())}
            placeholder="PROJ-101"
            className="w-24 bg-transparent text-xs font-mono text-cyan-600 font-bold focus:outline-none dark:text-cyan-300"
          />
        </div>

        <div className="flex items-center bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1 text-xs font-medium text-amber-700 dark:bg-slate-900 dark:border-slate-800 dark:text-amber-300">
          <Pause className="w-3 h-3 text-amber-500 mr-1.5 dark:text-amber-400" /> Step-by-Step
        </div>

        <button
          onClick={() => onStartWorkflow(ticketId, 'STEP_BY_STEP')}
          disabled={isWorkflowRunning}
          className="py-1.5 px-3.5 bg-gradient-to-r from-cyan-600 to-blue-600 hover:from-cyan-500 hover:to-blue-500 text-white font-semibold text-xs rounded-lg shadow-sm shadow-cyan-900/20 flex items-center gap-1.5 transition-all duration-300 ease-out hover:-translate-y-0.5 disabled:opacity-50 disabled:hover:-translate-y-0"
        >
          <Play className="w-3.5 h-3.5 fill-current" />
          {isWorkflowRunning ? 'Running...' : 'Restart Pipeline'}
        </button>
      </div>
    </header>
  );
};

export default HeaderBar;
