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
    <div className="rounded-lg border border-slate-200 bg-white p-3 text-xs transition-all duration-300 dark:border-slate-800 dark:bg-slate-950/60">
      <div className="mb-2 font-semibold text-slate-700 dark:text-slate-200">
        {isClosure ? 'Overall LLM Token Usage' : 'LLM Token Usage'}
      </div>
      <div className="grid grid-cols-3 gap-2">
        <div><div className="text-slate-500 dark:text-slate-400">Input</div><div className="font-mono font-bold text-slate-800 dark:text-slate-100">{number(inputTokens)}</div></div>
        <div><div className="text-slate-500 dark:text-slate-400">Output</div><div className="font-mono font-bold text-slate-800 dark:text-slate-100">{number(outputTokens)}</div></div>
        <div><div className="text-slate-500 dark:text-slate-400">Total</div><div className="font-mono font-bold text-cyan-700 dark:text-cyan-300">{number(totalTokens)}</div></div>
      </div>

      {isClosure && Object.keys(byAgent).length > 0 && (
        <div className="mt-3 border-t border-slate-200 pt-2 dark:border-slate-800">
          <div className="mb-1.5 font-medium text-slate-600 dark:text-slate-300">Tokens by Agent</div>
          <div className="space-y-1">
            {Object.entries(byAgent).map(([agentName, agentUsage]) => (
              <div key={agentName} className="flex items-center justify-between gap-2">
                <span className="truncate text-slate-500 dark:text-slate-400">{agentName.replaceAll('_', ' ')}</span>
                <span className="font-mono font-semibold text-slate-800 dark:text-slate-100">
                  {number(agentUsage.total_tokens ?? agentUsage.totalTokens ?? 0)}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {usageAvailable === false && (
        <div className="mt-2 text-[10px] text-slate-400 dark:text-slate-500">Provider usage was not reported</div>
      )}
    </div>
  );
}
