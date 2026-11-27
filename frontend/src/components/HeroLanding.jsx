import React, { useState } from 'react';
import { Cpu, ArrowRight, Ticket } from 'lucide-react';
import ThemeToggle from './ThemeToggle';

const HeroLanding = ({ onStartWorkflow, theme, setTheme }) => {
  const [ticketId, setTicketId] = useState('');
  const hitlMode = 'STEP_BY_STEP';

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!ticketId.trim()) return;
    onStartWorkflow(ticketId.trim(), hitlMode);
  };

  return (
    <div className="min-h-screen w-screen bg-slate-50 text-slate-900 flex flex-col items-center justify-center p-6 relative overflow-hidden select-none transition-colors duration-300 dark:bg-slate-950 dark:text-slate-100">
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_50%_30%,rgba(14,116,144,0.09),transparent_70%)] pointer-events-none dark:bg-[radial-gradient(circle_at_50%_50%,rgba(56,189,248,0.35),transparent_70%)]" />
      <div className="absolute inset-0 bg-[linear-gradient(to_right,rgba(148,163,184,0.12)_1px,transparent_1px),linear-gradient(to_bottom,rgba(148,163,184,0.12)_1px,transparent_1px)] bg-[size:4rem_4rem] [mask-image:radial-gradient(ellipse_60%_50%_at_50%_50%,#000_70%,transparent_100%)] pointer-events-none dark:bg-[linear-gradient(to_right,rgba(51,65,85,0.22)_1px,transparent_1px),linear-gradient(to_bottom,rgba(51,65,85,0.22)_1px,transparent_1px)]" />
      <div className='inline absolute top-8 right-20'>
          <ThemeToggle theme={theme} setTheme={setTheme} />
        </div>

      <div className="max-w-3xl w-full text-center space-y-8 z-10 relative">
        <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-white/80 border border-slate-200 text-cyan-600 text-xs font-semibold shadow-sm shadow-cyan-500/10 backdrop-blur-xl dark:bg-slate-900/90 dark:border-slate-800 dark:text-cyan-400 dark:shadow-cyan-950/40">
          <Cpu className="w-4 h-4 animate-pulse" />
          <span>Automate Your Entire SDLC Like a Expert</span>
        </div>

        <div className="space-y-4">
          <span className="text-xl font-heading md:text-6xl font-extrabold uppercase text-sky-950 tracking-tight leading-tight md:leading-[1.05] dark:text-slate-100">
            Autonomous SDLC <br /> Multi-Agent Orchestrator
          </span>

          <p className="text-slate-600 text-sm md:text-base max-w-2xl mx-auto leading-relaxed font-normal mt-4 dark:text-slate-400">
            Driven by 8 specialized AI agents with continuous test planning, conditional code generation, and step-by-step Human-in-the-Loop guardrails.
          </p>
        </div>

        <div className="bg-white/85 backdrop-blur-xl border border-slate-200/90 rounded-2xl p-6 shadow-lg shadow-slate-200/70 text-left space-y-5 max-w-xl mx-auto dark:bg-slate-900/90 dark:border-slate-800/90 dark:shadow-slate-950/40">
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-2 uppercase tracking-wider flex items-center justify-between dark:text-slate-300">
                <span>Enter Jira Ticket ID</span>
              </label>

              <div className="relative flex items-center">
                <div className="absolute left-3.5 text-slate-500 pointer-events-none dark:text-slate-400">
                  <Ticket className="w-5 h-5 text-cyan-800 dark:text-cyan-300" />
                </div>
                <input
                  type="text"
                  value={ticketId}
                  onChange={(e) => setTicketId(e.target.value.toUpperCase())}
                  placeholder="e.g. PROJ-101"
                  required
                  className="w-full pl-11 pr-4 py-3.5 bg-slate-100 border border-slate-200 hover:border-slate-300 focus:border-cyan-800 rounded-xl text-base font-mono text-cyan-800 font-bold placeholder-slate-500/40 focus:outline-none focus:ring-2 focus:ring-cyan-100/20 transition-all duration-300 ease-out dark:bg-slate-950 dark:border-slate-800 dark:hover:border-slate-700 dark:text-cyan-300 dark:placeholder-slate-600"
                />
              </div>
            </div>

            <button
              type="submit"
              className="w-full py-4 px-6 bg-gradient-to-r from-cyan-500 via-sky-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white font-bold text-sm rounded-xl shadow-md shadow-cyan-500/20 flex items-center justify-center gap-2 transition-all duration-300 ease-out transform hover:-translate-y-0.5 active:scale-[0.99]"
            >
              <span>Launch Autonomous SDLC Pipeline</span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </form>
        </div>

        <div className="pt-4 flex flex-wrap items-center justify-center gap-2 text-[11px] text-slate-500 font-mono dark:text-slate-500">
          <span className="text-slate-600 dark:text-slate-400">Pipeline Agents:</span>
          {['1. Jira Ingestion', '2. Jira Analysis', '3. Code Analysis', '4 & 5. Code Development/Review (Conditional)', '6. STP Preparation', '7. STP Execution', '8. Jira Closure'].map((chip, index) => (
            <React.Fragment key={chip}>
              <span className="px-2 py-0.5 rounded bg-white/80 border border-slate-200 text-slate-700 hover:bg-cyan-100 hover:border-cyan-400 hover:text-slate-900 transition-all dark:bg-slate-900 dark:border-slate-800 dark:text-slate-300 dark:hover:bg-cyan-900 dark:hover:border-cyan-500 dark:hover:text-white">{chip}</span>
              {index < 6 && <span className="text-slate-500 dark:text-slate-400">→</span>}
            </React.Fragment>
          ))}
        </div>
      </div>
    </div>
  );
};

export default HeroLanding;
