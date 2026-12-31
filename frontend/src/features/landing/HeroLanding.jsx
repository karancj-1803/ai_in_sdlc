import React, { useEffect, useRef, useState } from 'react';
import { ArrowRight, ArrowDown, Workflow, Loader2, Settings, History, Trash2 } from 'lucide-react';
import ThemeToggle from '../../components/ThemeToggle';
import LandingStory from './LandingStory';
import HeroDemoFlow from './HeroDemoFlow';
import SettingsDialog from '../settings/SettingsDialog';
import RunHistorySidebar from '../runs/RunHistorySidebar';

const TICKET_KEY =/^[A-Za-z][A-Za-z0-9_]*-\d+$/;
const MAX_TICKET_LENGTH = 40;
// How long a "that is not a ticket key" warning stays before the form's usual hint returns.
const WARNING_MS = 5000;

// Accepts a bare key or a pasted Jira link ("…/browse/PROJ-123"); returns the upper-cased key,
// or null when the text is not a ticket key at all.
const toTicketKey = (raw) => {
  const text = (raw || '').trim();
  const fromLink = text.match(/\/browse\/([A-Za-z][A-Za-z0-9_]*-\d+)/);
  const candidate = fromLink ? fromLink[1] : text;
  return candidate.length <= MAX_TICKET_LENGTH && TICKET_KEY.test(candidate) ? candidate.toUpperCase() : null;
};

const runStatusLabels = {
  running: 'Running',
  pause_requested: 'Pausing',
  paused: 'Paused',
  awaiting_approval: 'Needs approval',
  paused_for_retry: 'Needs retry',
  failed: 'Failed'
};

const HeroLanding = ({
  onStartWorkflow,
  theme,
  setTheme,
  incompleteRuns = [],
  incompleteRunCount = 0,
  showAllRuns = false,
  isLoadingRuns = false,
  runsError = '',
  openingRunId = null,
  deletingRunId = null,
  onRequestDeleteRun,
  onToggleAllRuns,
  onRetryRunList,
  onOpenRun,
  isRunHistoryOpen = false,
  runHistory = [],
  isLoadingRunHistory = false,
  runHistoryError = '',
  onOpenRunHistory,
  onCloseRunHistory,
  onRetryRunHistory
}) => {
  const [ticketId, setTicketId] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const inputRef = useRef(null);
  const warningTimer = useRef(null);
  useEffect(() => () => clearTimeout(warningTimer.current), []);
  // A typing slip is a warning, not a failure: show it briefly, then put the usual hint back.
  const showWarning = (message) => {
    clearTimeout(warningTimer.current);
    setError(message);
    warningTimer.current = setTimeout(() => setError(''), WARNING_MS);
  };
  // Ready to type on desktop; on touch devices focusing would raise the keyboard over the page.
  useEffect(() => {
    if (window.matchMedia('(pointer: fine)').matches) inputRef.current?.focus({ preventScroll: true });
  }, []);
  const focusField = () => {
    const input = inputRef.current;
    if (!input) return;
    const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    input.scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block: 'center' });
    input.focus({ preventScroll: true });
  };
  const [seen] = useState(() => sessionStorage.getItem('hero-seen') === '1');
  useEffect(() => { sessionStorage.setItem('hero-seen', '1'); }, []);
  const hitlMode = 'STEP_BY_STEP';

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (busy) return;
    const key = toTicketKey(ticketId);
    if (!key) {
      showWarning(ticketId.trim()
        ? 'That is not a Jira ticket key. Use a key like PROJ-123.'
        : 'Enter a Jira ticket key, like PROJ-123.');
      inputRef.current?.focus();
      return;
    }
    clearTimeout(warningTimer.current);
    setError('');
    setBusy(true);
    // The app resolves once the backend has answered. On success this page is replaced;
    // on failure it stays, with what the reviewer typed, so they can correct it.
    const result = await onStartWorkflow(key, hitlMode);
    if (result && result.ok === false) {
      setBusy(false);
      setError(result.message);
      inputRef.current?.focus();
    }
  };

  return (
    <div data-seen={seen ? '' : undefined} className="dotted-ground flex h-screen w-screen flex-col overflow-y-auto bg-bg text-fg">
      <header className="mx-auto mt-4 flex w-full max-w-6xl min-[1280px]:max-w-7xl min-[1600px]:max-w-[96rem] min-[2200px]:max-w-[120rem] shrink-0 items-center justify-between px-4 sm:px-6">
        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-full border border-line bg-surface text-fg" aria-hidden="true">
            <Workflow size={16} />
          </span>
          <span className="uppercase text-xs font-semibold">AI SDLC Orchestrator</span>
        </div>
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onOpenRunHistory}
            className="inline-flex h-9 items-center gap-2 rounded-full border border-line-strong bg-surface px-3 text-sm font-semibold text-fg shadow-card transition-colors hover:bg-surface-2"
          >
            <History size={15} aria-hidden="true" />
            View all runs
          </button>
          <button
            type="button"
            onClick={() => setSettingsOpen(true)}
            aria-label="Open application settings"
            title="Application settings"
            className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-line-strong bg-surface text-fg-muted shadow-card transition-colors hover:bg-surface-2 hover:text-fg"
          >
            <Settings size={16} aria-hidden="true" />
          </button>
          <ThemeToggle theme={theme} setTheme={setTheme} />
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl min-[1280px]:max-w-7xl min-[1600px]:max-w-[96rem] min-[2200px]:max-w-[120rem] flex-1 px-4 pb-24 sm:px-6">
        <section aria-labelledby="hero-title" className="relative grid min-h-[calc(100vh-5.5rem)] content-center items-center gap-12 pb-24 text-center md:grid-cols-[minmax(0,1fr)_clamp(240px,min(23vw,40vh),480px)] md:gap-16 min-[1600px]:gap-28 md:text-left">
          <div>
          <h1
            id="hero-title"
            style={{ "--i": 0 }}
            className="anim-rise mx-auto max-w-4xl min-[1600px]:max-w-5xl text-[clamp(2.05rem,5.2vw,6.5rem)] font-semibold leading-[1.02] tracking-[-0.035em] md:mx-0"
          >
            AI does the work.<br />You hold the gate.
          </h1>
          <p style={{ "--i": 1 }} className="anim-rise mx-auto mt-6 max-w-xl text-base leading-relaxed text-fg-muted sm:text-lg md:mx-0 min-[1600px]:max-w-2xl min-[1600px]:text-xl">
            Eight AI agents work a Jira ticket from ingestion to closure. You approve each
            step before the next one runs.
          </p>

          <form onSubmit={handleSubmit} noValidate style={{ "--i": 2 }} className="anim-rise mx-auto mt-9 max-w-xl md:mx-0 min-[1600px]:max-w-2xl">
            <label htmlFor="ticket-id" className="sr-only">Jira ticket ID</label>
            <div className={`flex flex-col gap-2 rounded-3xl border bg-surface min-[480px]:flex-row min-[480px]:items-center shadow-raised transition-[border-color,box-shadow] focus-within:shadow-[0_0_0_3px_var(--accent-soft)] p-2 ${error ? 'border-danger' : 'border-line-strong focus-within:border-accent'}`}>
              <input
                ref={inputRef}
                id="ticket-id"
                type="text"
                value={ticketId}
                onChange={(e) => { setTicketId(e.target.value); if (error) setError(''); }}
                placeholder="Enter the Ticket ID"
                maxLength={200}
                inputMode="text"
                autoCapitalize="characters"
                autoComplete="off"
                spellCheck="false"
                disabled={busy}
                aria-invalid={error ? 'true' : undefined}
                aria-describedby={error ? 'ticket-error' : 'ticket-hint'}
                style={{ textTransform: 'uppercase' }}
                className="bare-field h-11 min-w-0 flex-1 bg-transparent pl-5 pr-2 font-mono text-base font-medium text-fg outline-none placeholder:font-sans placeholder:font-normal placeholder:normal-case placeholder:text-fg-subtle disabled:opacity-70"
              />
              <button
                type="submit"
                disabled={busy}
                aria-busy={busy}
                className="inline-flex h-11 w-full shrink-0 items-center justify-center gap-2 rounded-2xl min-[480px]:w-auto bg-accent-solid px-5 text-sm font-semibold text-on-accent transition-colors hover:bg-accent-solid-hover active:translate-y-px disabled:cursor-wait disabled:opacity-80"
              >
                {busy ? 'Starting…' : 'Start run'}
                {busy
                  ? <Loader2 size={14} className="animate-spin" aria-hidden="true" />
                  : <ArrowRight size={14} aria-hidden="true" />}
              </button>
            </div>
            {error ? (
              <p id="ticket-error" role="alert" className="mt-3 min-h-[2.5rem] px-2 text-sm text-danger">{error}</p>
            ) : (
              <p id="ticket-hint" className="mt-3 min-h-[2.5rem] px-2 text-sm text-fg-muted">
                Paste a ticket key or Jira link. Starting only reads the ticket; nothing in Jira changes.
              </p>
            )}
          </form>
          {(incompleteRuns.length > 0 || isLoadingRuns || runsError) && (
            <section aria-labelledby="incomplete-runs-title" className="mx-auto mt-5 max-w-xl text-left md:mx-0 min-[1600px]:max-w-2xl">
              <div className="flex items-center justify-between gap-3">
                <h2 id="incomplete-runs-title" className="text-sm font-semibold text-fg">
                  Recent incomplete runs
                </h2>
                {incompleteRunCount > 3 && (
                  <button
                    type="button"
                    onClick={onToggleAllRuns}
                    className="shrink-0 text-sm font-medium text-accent transition-colors hover:text-accent-hover"
                  >
                    {showAllRuns ? 'Show recent' : `See all runs (${incompleteRunCount})`}
                  </button>
                )}
              </div>
              {isLoadingRuns ? (
                <p className="mt-2 text-sm text-fg-muted" role="status">Loading incomplete runs…</p>
              ) : runsError ? (
                <div className="mt-2 flex items-center justify-between gap-3 rounded-xl border border-danger/30 bg-danger-soft px-3 py-2 text-sm text-danger" role="alert">
                  <span>{runsError}</span>
                  <button type="button" onClick={onRetryRunList} className="shrink-0 font-semibold underline">
                    Retry
                  </button>
                </div>
              ) : (
                <ul className="mt-2 space-y-2">
                  {incompleteRuns.map((run) => (
                    <li key={run.run_id} className="flex items-center justify-between gap-3 rounded-xl border border-line bg-surface/90 px-3 py-2.5 shadow-sm">
                      <div className="min-w-0">
                        <p className="truncate font-mono text-sm font-semibold text-fg">{run.ticket_id}</p>
                        <p className="mt-0.5 text-xs text-fg-muted">
                          {runStatusLabels[run.status] || run.status}
                          {run.current_step ? ` · ${run.current_step.replaceAll('_', ' ')}` : ''}
                          {' · '}
                          {new Date(run.updated_at).toLocaleString()}
                        </p>
                      </div>
                      <div className="flex shrink-0 items-center gap-1">
                        <button
                          type="button"
                          onClick={() => onOpenRun(run)}
                          disabled={openingRunId === run.run_id || deletingRunId === run.run_id}
                          className="rounded-full bg-surface-2 px-3 py-1.5 text-sm font-semibold text-fg transition-colors hover:bg-accent-soft disabled:cursor-wait disabled:opacity-60"
                        >
                          {openingRunId === run.run_id ? 'Opening…' : run.status === 'paused' ? 'Resume' : 'Open run'}
                        </button>
                        <button
                          type="button"
                          onClick={() => onRequestDeleteRun(run)}
                          disabled={openingRunId === run.run_id || deletingRunId === run.run_id}
                          aria-label={`Delete run for ${run.ticket_id}`}
                          title="Delete run"
                          className="inline-flex h-9 w-9 items-center justify-center rounded-full text-fg-muted transition-colors hover:bg-danger-soft hover:text-danger disabled:cursor-wait disabled:opacity-50"
                        >
                          {deletingRunId === run.run_id
                            ? <Loader2 size={15} className="animate-spin" aria-hidden="true" />
                            : <Trash2 size={15} aria-hidden="true" />}
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
          </div>
          <div style={{ "--i": 3 }} className="anim-rise">
            <HeroDemoFlow />
          </div>
          <button
            type="button"
            onClick={() => document.getElementById('story-title')?.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' })}
            className="absolute bottom-4 left-1/2 inline-flex -translate-x-1/2 flex-col items-center gap-1 rounded-full px-4 py-2 text-sm text-fg-muted transition-colors hover:text-fg"
          >
            Scroll to see how the eight agents work
            <ArrowDown size={16} aria-hidden="true" className="motion-safe:animate-bounce" />
          </button>
        </section>

        <LandingStory onStart={focusField} />
      </main>
      {settingsOpen && <SettingsDialog onClose={() => setSettingsOpen(false)} />}
      <RunHistorySidebar
        isOpen={isRunHistoryOpen}
        runs={runHistory}
        isLoading={isLoadingRunHistory}
        error={runHistoryError}
        openingRunId={openingRunId}
        deletingRunId={deletingRunId}
        onRequestDeleteRun={onRequestDeleteRun}
        onClose={onCloseRunHistory}
        onRetry={onRetryRunHistory}
        onOpenRun={onOpenRun}
      />
    </div>
  );
};

export default HeroLanding;
