import React, { useContext, useEffect, useState } from 'react';
import { AgentTimingContext, agentSeconds } from './agentTiming';
import { X } from 'lucide-react';

const formatNumber = (value) => {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toLocaleString() : '0';
};

const formatDuration = (milliseconds) => {
  const seconds = Math.max(0, Math.floor(milliseconds / 1000));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remainder = seconds % 60;
  if (hours) return `${hours}h ${minutes}m ${remainder}s`;
  return `${minutes}m ${remainder}s`;
};

const agentLabel = (name) => name.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase());

export default function RunMetricsDialog({
  isOpen,
  runMetrics,
  isWorkflowRunning,
  currentRunningNode,
  currentAgentStartedAt,
  onClose
}) {
  const [clockNow, setClockNow] = useState(Date.now);
  const { finished } = useContext(AgentTimingContext);
  const startedAt = Date.parse(runMetrics?.run_started_at || '');
  const finishedAt = Date.parse(runMetrics?.run_finished_at || '');
  const runElapsed = Number.isFinite(startedAt)
    ? Math.max(0, Number.isFinite(finishedAt) ? finishedAt - startedAt : clockNow - startedAt)
    : null;
  const runUsage = runMetrics?.run_llm_usage || {};
  const byAgent = runUsage.by_agent || runUsage.byAgent || {};
  const agentDurations = runMetrics?.agent_durations || {};
  const agentNames = Array.from(new Set([
    ...Object.keys(byAgent),
    ...Object.keys(agentDurations),
    ...(currentRunningNode ? [currentRunningNode] : [])
  ]))
    .filter((name) => !/^human[_\s-]*approval$/i.test(name));
  const inputTokens = runUsage.input_tokens ?? runUsage.inputTokens ?? 0;
  const outputTokens = runUsage.output_tokens ?? runUsage.outputTokens ?? 0;
  const totalTokens = runUsage.total_tokens ?? runUsage.totalTokens ?? (Number(inputTokens) + Number(outputTokens));
  const callCount = runUsage.call_count ?? runUsage.callCount ?? 0;

  // Saved durations hold finished attempts; a running agent adds its current attempt on top.
  const timings = Object.fromEntries(agentNames.map((name) => [name, agentSeconds(name, {
    savedMs: agentDurations[name],
    runningAgent: isWorkflowRunning ? currentRunningNode : null,
    startedAt: currentAgentStartedAt,
    finished,
    now: clockNow
  })]));
  // The sum of the rows as shown, so the total always matches them.
  const agentTime = agentNames.reduce((sum, name) => sum + (timings[name].seconds || 0), 0) * 1000;
  const hasLiveAgent = agentNames.some((name) => timings[name].live);

  useEffect(() => {
    if (!isOpen) return undefined;
    if (runMetrics?.run_finished_at) return undefined;
    const timer = setInterval(() => setClockNow(Date.now()), 250);
    return () => clearInterval(timer);
  }, [isOpen, runMetrics?.run_started_at, runMetrics?.run_finished_at]);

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
      className={`fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-3 pt-16 transition-opacity duration-200 ease-out motion-reduce:transition-none sm:justify-end sm:p-5 sm:pt-16 ${
        isOpen ? 'opacity-100' : 'pointer-events-none opacity-0'
      }`}
      onMouseDown={(event) => {
        if (isOpen && event.target === event.currentTarget) onClose();
      }}
    >
      <section
        role={isOpen ? 'dialog' : undefined}
        aria-modal={isOpen ? 'true' : undefined}
        aria-labelledby="run-metrics-title"
        className={`w-full max-w-2xl origin-top-right overflow-hidden rounded-2xl border border-line bg-surface text-fg shadow-overlay transition-[opacity,transform] duration-200 ease-out motion-reduce:transition-none ${
          isOpen ? 'translate-y-0 scale-100 opacity-100' : 'translate-y-2 scale-[0.96] opacity-0'
        }`}
      >
        <div className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
          <div>
            <h2 id="run-metrics-title" className="text-base font-semibold">Run metrics</h2>
            <p className="mt-1 text-xs text-fg-subtle">LLM token usage and elapsed time for this workflow run.</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close run metrics"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-fg-muted transition-colors hover:bg-surface-2 hover:text-fg"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        <div className="max-h-[calc(100vh-9rem)] space-y-5 overflow-y-auto p-5">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <Metric label="Input tokens" value={formatNumber(inputTokens)} />
            <Metric label="Output tokens" value={formatNumber(outputTokens)} />
            <Metric label="Total tokens" value={formatNumber(totalTokens)} emphasized />
            <Metric label="LLM calls" value={formatNumber(callCount)} />
            <Metric label="Agent time" value={formatDuration(agentTime)} live={hasLiveAgent} />
            <Metric
              label="Total elapsed"
              value={runElapsed === null ? '—' : formatDuration(runElapsed)}
              live={Boolean(runElapsed !== null && !Number.isFinite(finishedAt))}
            />
          </div>
          <p className="text-xs text-fg-subtle">
            Agent time is the work of all agents, including reruns. Total elapsed also counts the time spent waiting for your approval.
          </p>

          {runUsage.usage_available === false && (
            <p className="text-xs text-fg-subtle">Provider token usage was not reported for this run.</p>
          )}

          <div>
            <h3 className="mb-2 text-sm font-semibold">Agent breakdown</h3>
            {agentNames.length > 0 ? (
              <div className="overflow-x-auto rounded-xl border border-line">
                <table className="w-full min-w-[560px] text-left text-xs">
                  <thead className="bg-surface-2 text-fg-muted">
                    <tr>
                      <th scope="col" className="px-3 py-2 font-medium">Agent</th>
                      <th scope="col" className="px-3 py-2 text-right font-medium">Input</th>
                      <th scope="col" className="px-3 py-2 text-right font-medium">Output</th>
                      <th scope="col" className="px-3 py-2 text-right font-medium">Total</th>
                      <th scope="col" className="px-3 py-2 text-right font-medium">Duration</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {agentNames.map((name) => {
                      const usage = byAgent[name] || {};
                      const input = usage.input_tokens ?? usage.inputTokens ?? usage.prompt_tokens ?? 0;
                      const output = usage.output_tokens ?? usage.outputTokens ?? usage.completion_tokens ?? 0;
                      const total = usage.total_tokens ?? usage.totalTokens ?? (Number(input) + Number(output));
                      const { seconds, live } = timings[name];
                      const isStarting = seconds === null && isWorkflowRunning && currentRunningNode === name;
                      return (
                        <tr key={name}>
                          <th scope="row" className="px-3 py-2 font-medium text-fg-subtle">{agentLabel(name)}</th>
                          <td className="px-3 py-2 text-right font-mono">{formatNumber(input)}</td>
                          <td className="px-3 py-2 text-right font-mono">{formatNumber(output)}</td>
                          <td className="px-3 py-2 text-right font-mono font-semibold">{formatNumber(total)}</td>
                          <td className="px-3 py-2 text-right font-mono">
                            {isStarting
                              ? 'Starting…'
                              : seconds === null ? '—' : formatDuration(seconds * 1000)}
                            {live && (
                              <span className="ml-1 text-[10px] font-sans text-fg-muted">live</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="rounded-xl border border-dashed border-line-strong p-4 text-sm text-fg-subtle">
                No agent usage has been recorded yet.
              </p>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}

function Metric({ label, value, emphasized = false, live = false }) {
  return (
    <div className="min-w-0 rounded-xl border border-line bg-surface-2 p-3">
      <div className="text-[11px] text-fg-muted">{label}</div>
      <div className={`mt-1 truncate font-mono text-sm font-semibold tabular-nums ${emphasized ? 'text-accent' : 'text-fg'}`}>
        {value}{live && <span className="ml-1 text-[10px] font-normal text-fg-muted">live</span>}
      </div>
    </div>
  );
}
