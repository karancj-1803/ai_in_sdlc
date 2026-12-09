import React, { useEffect, useState } from 'react';
import {
  ArrowRight, Check, Workflow,
  Inbox, FileSearch, Code, GitPullRequest, ShieldCheck, ListChecks, PlayCircle, CheckCircle
} from 'lucide-react';
import ThemeToggle from './ThemeToggle';

// The eight agents in run order. Code development and review only run when
// code analysis decides the ticket needs a code change.
const STEPS = [
  { name: 'Jira ingestion', Icon: Inbox },
  { name: 'Jira analysis', Icon: FileSearch },
  { name: 'Code analysis', Icon: Code },
  { name: 'Code development', Icon: GitPullRequest, conditional: true },
  { name: 'Code review', Icon: ShieldCheck, conditional: true },
  { name: 'STP preparation', Icon: ListChecks },
  { name: 'STP execution', Icon: PlayCircle },
  { name: 'Jira closure', Icon: CheckCircle }
];

const Gate = ({ delay = 0 }) => (
  <div className="relative mt-8 hidden h-px w-8 shrink-0 bg-line-strong sm:block sm:w-10" aria-hidden="true">
    <span style={{ animationDelay: `${delay}ms` }} className="anim-pop absolute left-1/2 top-1/2 flex h-[18px] w-[18px] -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full bg-accent-solid text-on-accent">
      <Check size={11} strokeWidth={3} />
    </span>
  </div>
);

const HeroLanding = ({ onStartWorkflow, theme, setTheme }) => {
  const [ticketId, setTicketId] = useState('');
  const [seen] = useState(() => sessionStorage.getItem('hero-seen') === '1');
  useEffect(() => { sessionStorage.setItem('hero-seen', '1'); }, []);
  const hitlMode = 'STEP_BY_STEP';

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!ticketId.trim()) return;
    onStartWorkflow(ticketId.trim(), hitlMode);
  };

  return (
    <div data-seen={seen ? '' : undefined} className="dotted-ground flex h-screen w-screen flex-col overflow-y-auto bg-bg text-fg">
      <header className="sticky top-3 z-10 mx-auto mt-3 flex w-[min(68rem,calc(100%-1.5rem))] shrink-0 items-center justify-between rounded-full border border-line bg-surface px-3 py-2 shadow-raised">
        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-accent-solid text-on-accent" aria-hidden="true">
            <Workflow size={16} />
          </span>
          <span className="uppercase text-xs font-semibold">AI SDLC Orchestrator</span>
        </div>
        <div className="flex items-center gap-3">
          <ThemeToggle theme={theme} setTheme={setTheme} />
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 pb-16 pt-14 sm:px-6 sm:pt-20">
        <section aria-labelledby="hero-title" className="text-center">
          <h1
            id="hero-title"
            style={{ "--i": 0 }}
            className="anim-rise mx-auto max-w-4xl text-[clamp(2.05rem,6.4vw,4.9rem)] font-semibold leading-[1.02] tracking-[-0.035em]"
          >
            Ship the fix.<br />Approve every step.
          </h1>
          <p style={{ "--i": 1 }} className="anim-rise mx-auto mt-6 max-w-xl text-base leading-relaxed text-fg-muted sm:text-lg">
            Eight AI agents take a Jira ticket from analysis to a tested patch. Each one stops
            and waits for you before the next begins.
          </p>

          <form onSubmit={handleSubmit} style={{ "--i": 2 }} className="anim-rise mx-auto mt-9 max-w-xl">
            <label htmlFor="ticket-id" className="sr-only">Jira ticket ID</label>
            <div className="flex items-center gap-2 rounded-full border border-line-strong bg-surface p-1.5 shadow-raised transition-[border-color,box-shadow] focus-within:border-accent focus-within:shadow-[0_0_0_3px_var(--accent-soft)]">
              <input
                id="ticket-id"
                type="text"
                value={ticketId}
                onChange={(e) => setTicketId(e.target.value.toUpperCase())}
                placeholder="Jira ticket, e.g. PROJ-123"
                required
                autoComplete="off"
                spellCheck="false"
                className="bare-field h-11 min-w-0 flex-1 bg-transparent pl-5 pr-2 font-mono text-base font-medium text-fg outline-none placeholder:font-sans placeholder:font-normal placeholder:text-fg-subtle"
              />
              <button
                type="submit"
                className="inline-flex h-11 shrink-0 items-center gap-2 rounded-full bg-accent-solid px-5 text-sm font-semibold text-on-accent transition-colors hover:bg-accent-solid-hover active:translate-y-px"
              >
                Start pipeline
                <ArrowRight size={14} aria-hidden="true" />
              </button>
            </div>
          </form>
        </section>

        <section
          aria-labelledby="stage-title"
          style={{ "--i": 5 }}
          className="mt-14 overflow-hidden anim-rise rounded-3xl border border-line bg-surface p-5 shadow-raised sm:mt-20 sm:p-7"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="stage-title" className="uppercase text-xs font-semibold text-fg">
              What happens to your ticket
            </h2>
            <ul className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
              <li className="uppercase inline-flex items-center gap-2 rounded-full bg-surface-2 px-3 py-1">
                <span className="flex h-3.5 w-3.5 items-center justify-center rounded-full bg-accent-solid text-on-accent" aria-hidden="true"><Check size={9} strokeWidth={3} /></span>
                You approve
              </li>
              <li className="uppercase inline-flex items-center gap-2 rounded-full bg-surface-2 px-3 py-1">
                <span className="h-3.5 w-3.5 rounded-md border border-dashed border-fg-subtle" aria-hidden="true" />
                Only if code changes
              </li>
            </ul>
          </div>

          <ol className="mt-8 grid grid-cols-2 gap-x-3 gap-y-7 sm:flex sm:items-start sm:gap-0 sm:overflow-x-auto sm:pb-3">
            {STEPS.map(({ name, Icon, conditional }, index) => (
              <React.Fragment key={name}>
                <li style={{ "--i": 6 + index }} className="anim-rise flex w-full flex-col sm:w-[5.5rem] sm:shrink-0 items-center gap-3 text-center">
                  <span
                    className={`flex h-16 w-16 items-center justify-center rounded-2xl text-fg transition-transform duration-200 hover:-translate-y-1 ${conditional ? 'border border-dashed border-line-strong bg-transparent' : 'border border-line bg-surface-2'}`}
                  >
                    <Icon size={24} strokeWidth={1.75} aria-hidden="true" />
                  </span>
                  <span className="uppercase text-xs leading-snug text-fg-muted">{name}</span>
                </li>
                {index < STEPS.length - 1 && <Gate delay={120 + index * 30} />}
              </React.Fragment>
            ))}
          </ol>
        </section>
      </main>
    </div>
  );
};

export default HeroLanding;
