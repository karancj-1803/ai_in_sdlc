import React from 'react';

const number = (value) => {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toLocaleString() : '0';
};

export default function LlmUsageSummary({ usage, runUsage, isClosure = false }) {
  const usageValue = usage || runUsage;
  if (!usageValue) return null;

  const overall = isClosure ? (usageValue.overall || runUsage || usageValue) : usageValue;
  const byAgent = isClosure
    ? (usageValue.by_agent || usageValue.byAgent || runUsage?.by_agent || runUsage?.byAgent || {})
    : {};

  const inputTokens = overall.input_tokens ?? overall.inputTokens ?? overall.prompt_tokens ?? 0;
  const outputTokens = overall.output_tokens ?? overall.outputTokens ?? overall.completion_tokens ?? 0;
  const totalTokens = overall.total_tokens ?? overall.totalTokens ?? (Number(inputTokens) + Number(outputTokens));
  const usageAvailable = overall.usage_available ?? overall.usageAvailable;

  return (
    <div className="rounded-xl border border-line bg-surface p-4 text-sm shadow-card">
      <div className="-mx-4 mb-3 border-b border-line px-4 pb-3 text-sm font-semibold text-fg">
        {isClosure ? 'Overall LLM token usage' : 'LLM token usage'}
      </div>
      <div className="grid grid-cols-3 gap-2">
        <div><div className="text-xs font-medium text-fg-muted">Input</div><div className="font-mono font-bold text-fg">{number(inputTokens)}</div></div>
        <div><div className="text-xs font-medium text-fg-muted">Output</div><div className="font-mono font-bold text-fg">{number(outputTokens)}</div></div>
        <div><div className="text-xs font-medium text-fg-muted">Total</div><div className="font-mono font-bold text-accent">{number(totalTokens)}</div></div>
      </div>

      {isClosure && Object.keys(byAgent).length > 0 && (
        <div className="mt-3 border-t border-line pt-2">
          <div className="mb-1.5 font-medium text-fg-muted">Tokens by Agent</div>
          <div className="space-y-1">
            {Object.entries(byAgent).map(([agentName, agentUsage]) => (
              <div key={agentName} className="flex items-center justify-between gap-2">
                <span className="truncate text-fg-subtle">{agentName.replaceAll('_', ' ')}</span>
                <span className="font-mono font-semibold text-fg">
                  {number(agentUsage.total_tokens ?? agentUsage.totalTokens ?? 0)}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {usageAvailable === false && (
        <div className="mt-2 text-xs text-fg-subtle">Provider usage was not reported</div>
      )}
    </div>
  );
}
