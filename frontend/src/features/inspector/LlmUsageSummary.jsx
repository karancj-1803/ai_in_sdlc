import React from 'react';
import { Card, Field, FieldGrid } from '../../components/PanelKit';

const number = (value) => {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toLocaleString() : '0';
};

export default function LlmUsageSummary({ usage, runUsage, isClosure = false }) {
  const usageValue = usage || runUsage;
  if (!usageValue) return null;

  const overall = isClosure ? (usageValue.overall || runUsage || usageValue) : usageValue;
  // Jira ingestion makes no model call, so it never appears in the per-agent list.
  const byAgent = isClosure
    ? Object.fromEntries(Object.entries(usageValue.by_agent || usageValue.byAgent || runUsage?.by_agent || runUsage?.byAgent || {})
      .filter(([agentName]) => !/ingestion/i.test(agentName)))
    : {};

  const inputTokens = overall.input_tokens ?? overall.inputTokens ?? overall.prompt_tokens ?? overall.promptTokens ?? 0;
  const outputTokens = overall.output_tokens ?? overall.outputTokens ?? overall.completion_tokens ?? overall.completionTokens ?? 0;
  const totalTokens = overall.total_tokens ?? overall.totalTokens ?? (Number(inputTokens) + Number(outputTokens));
  const usageAvailable = overall.usage_available ?? overall.usageAvailable;

  const model = overall.model;
  const provider = overall.provider;

  return (
    <Card title={isClosure ? 'Overall LLM token usage' : 'LLM token usage'}>
      <FieldGrid cols={3}>
        <Field label="Input"><span className="font-mono font-semibold">{number(inputTokens)}</span></Field>
        <Field label="Output"><span className="font-mono font-semibold">{number(outputTokens)}</span></Field>
        <Field label="Total"><span className="font-mono font-semibold text-accent">{number(totalTokens)}</span></Field>
      </FieldGrid>
      {(model || provider) && (
        <p className="mt-3 break-words font-mono text-xs text-fg-subtle">{[provider, model].filter(Boolean).join(' · ')}</p>
      )}

      {isClosure && Object.keys(byAgent).length > 0 && (
        <div className="mt-3 border-t border-line pt-3">
          <div className="mb-1.5 text-xs font-semibold text-fg-muted">Tokens by agent</div>
          <div className="space-y-1 text-sm">
            {Object.entries(byAgent).map(([agentName, agentUsage]) => (
              <div key={agentName} className="flex items-center justify-between gap-2">
                <span className="truncate capitalize text-fg-subtle">{agentName.replaceAll('_', ' ')}</span>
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
    </Card>
  );
}
