import React from 'react';
import { Card, Field, FieldGrid, Pill, Sub } from './PanelKit';

const formatText = (value) => {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) return value.length ? value.join(', ') : '—';
  if (typeof value === 'object') return JSON.stringify(value, null, 2);
  return String(value);
};

const normalizeList = (value) => {
  if (Array.isArray(value)) return value.filter((item) => item !== null && item !== undefined && item !== '');
  if (typeof value === 'string' && value.trim()) return [value.trim()];
  return [];
};

const resultTone = (result) => {
  const value = String(result || '').toUpperCase();
  if (value === 'PASS') return 'ok';
  if (value === 'PASS_WITH_COMMENTS') return 'run';
  if (value === 'FAIL') return 'danger';
  if (value === 'INSUFFICIENT_INPUT' || value === 'REVIEW_INCOMPLETE') return 'warn';
  return 'neutral';
};

const severityTone = (severity) => {
  const value = String(severity || '').toUpperCase();
  if (value === 'CRITICAL' || value === 'HIGH') return 'danger';
  if (value === 'MEDIUM') return 'warn';
  return 'run';
};

const number = (value) => {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toLocaleString() : '0';
};

const Detail = ({ label, value }) => <Sub label={label} value={value} />;

const BooleanBadge = ({ label, value }) => (
  <div className="flex items-center justify-between gap-2 border-t border-line pt-2.5 first:border-t-0 first:pt-0">
    <span className="text-xs text-fg-muted">{label}</span>
    <Pill tone={value ? 'ok' : 'neutral'}>{value ? 'Yes' : 'No'}</Pill>
  </div>
);

function FindingItem({ finding, index }) {
  const title = typeof finding === 'string' ? finding : finding.title;
  const description = typeof finding === 'object' ? finding.description : null;
  const recommendation = typeof finding === 'object' ? finding.recommendation : null;
  const category = typeof finding === 'object' ? finding.category : null;
  const source = typeof finding === 'object' ? finding.source : null;
  const confidence = typeof finding === 'object' ? finding.confidence : null;
  const location = typeof finding === 'object' && finding.file
    ? `${finding.file}${finding.line ? `:${finding.line}` : ''}`
    : null;

  return (
    <div key={`${title || 'finding'}-${index}`} className="border-t border-line pt-3 first:border-t-0 first:pt-0">
      <div className="flex items-start justify-between gap-2">
        <div className="text-xs font-semibold text-fg">{formatText(title)}</div>
        {typeof finding === 'object' && finding.severity && (
          <Pill tone={severityTone(finding.severity)}>{finding.severity}</Pill>
        )}
      </div>
      {(category || source) && (
        <div className="mt-1 text-xs text-fg-subtle">
          {[category, source === 'llm' ? 'LLM semantic' : source].filter(Boolean).join(' · ')}
        </div>
      )}
      {location && <div className="mt-1 break-all font-mono text-xs text-fg-muted">{location}</div>}
      {description && <div className="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-fg">{description}</div>}
      {recommendation && (
        <div className="mt-2 border-t border-line pt-2.5 text-xs leading-relaxed text-fg">
          <span className="font-semibold">Recommendation:</span> {recommendation}
        </div>
      )}
      {typeof confidence === 'number' && (
        <div className="mt-2 text-xs text-fg-subtle">
          Finding confidence: {Math.round(confidence <= 1 ? confidence * 100 : confidence)}%
        </div>
      )}
    </div>
  );
}

export default function CodeReviewMetadataPanel({ data }) {
  const payload = data && typeof data === 'object'
    ? (data.code_review || data.review_feedback || data.review_report || data)
    : {};

  const ticketAlignment = payload.ticketAlignment || payload.ticket_alignment || {};
  const primaryRegion = payload.changedRegion || payload.changed_region || {};
  const rawRegions = payload.changedRegions || payload.changed_regions;
  const changedRegions = Array.isArray(rawRegions) && rawRegions.length
    ? rawRegions
    : primaryRegion.file ? [primaryRegion] : [];

  const confidence = payload.confidence && typeof payload.confidence === 'object' ? payload.confidence : {};
  const llmAnalysis = payload.llmAnalysis || payload.llm_analysis || {};
  const llmFindings = normalizeList(llmAnalysis.findings).length
    ? normalizeList(llmAnalysis.findings)
    : normalizeList(payload.reviewFindings || payload.review_findings).filter(
      (finding) => typeof finding !== 'object' || finding.source !== 'static'
    );

  const llmUsage = payload.llmUsage || payload.llm_usage || {};
  const inputTokens = llmUsage.input_tokens ?? llmUsage.inputTokens ?? llmUsage.prompt_tokens ?? llmUsage.promptTokens ?? 0;
  const outputTokens = llmUsage.output_tokens ?? llmUsage.outputTokens ?? llmUsage.completion_tokens ?? llmUsage.completionTokens ?? 0;
  const totalTokens = llmUsage.total_tokens ?? llmUsage.totalTokens ?? (Number(inputTokens) + Number(outputTokens));
  const usageAvailable = llmUsage.usage_available ?? llmUsage.usageAvailable;

  const overallResult = payload.overallResult || payload.overall_result || 'REVIEW_INCOMPLETE';
  const readyForMerge = payload.readyForMerge ?? payload.ready_for_merge ?? payload.is_passed ?? false;
  const providerError = payload.llmProviderError || payload.llm_provider_error || '';

  return (
    <div className="space-y-3 text-fg">
      <Card title="Review decision">
        <div className="flex items-center justify-between gap-3">
          <Pill tone={resultTone(overallResult)}>{overallResult}</Pill>
          <Pill tone={readyForMerge ? 'ok' : 'danger'}>{readyForMerge ? 'Ready for merge' : 'Not ready'}</Pill>
        </div>
        <div className="mt-3 space-y-3">
          {payload.ticketId || payload.ticket_id ? <Detail label="Ticket" value={payload.ticketId || payload.ticket_id} /> : null}
          <Detail label="Summary" value={payload.summary} />
          <Detail label="Final decision" value={payload.finalDecisionReason || payload.final_decision_reason || payload.recommendation} />
          {typeof confidence.score === 'number' && <Detail label="Confidence" value={`${confidence.score}%`} />}
          {normalizeList(confidence.reasoning).length > 0 && <Detail label="Confidence reasoning" value={normalizeList(confidence.reasoning)} />}
        </div>
      </Card>

      <Card title="Ticket alignment">
        <BooleanBadge label="Issue addressed" value={ticketAlignment.issueAddressed ?? ticketAlignment.issue_addressed} />
        <BooleanBadge label="Root cause resolved" value={ticketAlignment.rootCauseResolved ?? ticketAlignment.root_cause_resolved} />
        <BooleanBadge label="Acceptance criteria provided" value={ticketAlignment.acceptanceCriteriaProvided ?? ticketAlignment.acceptance_criteria_provided} />
      </Card>

      <Card title="Per-file review results">
        {changedRegions.length > 0 ? (
          <div className="space-y-3">
            {changedRegions.map((region, index) => {
              const file = region.file;
              const lineStart = region.lineStart ?? region.line_start;
              const lineEnd = region.lineEnd ?? region.line_end;
              const lineRange = lineStart || lineEnd ? `${lineStart || '—'}–${lineEnd || '—'}` : '—';
              const regionResult = region.overallResult || region.overall_result;
              const regionFindings = normalizeList(region.findings);

              return (
                <div key={`${file || 'region'}-${index}`} className="border-t border-line pt-3 first:border-t-0 first:pt-0">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0 break-all font-mono text-xs font-semibold text-fg">{formatText(file)}</div>
                    {regionResult && <Pill tone={resultTone(regionResult)}>{regionResult}</Pill>}
                  </div>
                  <FieldGrid cols={2}>
                    <Field label="Type">{region.extension || (file ? file.match(/\.[^.]+$/)?.[0] : null) || '—'}</Field>
                    <Field label="Lines" mono>{lineRange}</Field>
                    <Field label="Function">{region.function || '—'}</Field>
                    <Field label="Change status">{region.changeStatus || region.change_status || '—'}</Field>
                    <Field label="Blocking findings">{region.blockingFindings ?? region.blocking_findings ?? 0}</Field>
                  </FieldGrid>
                  {regionFindings.length > 0 && (
                    <div className="mt-3 space-y-2">
                      {regionFindings.map((finding, findingIndex) => (
                        <FindingItem key={findingIndex} finding={finding} index={findingIndex} />
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        ) : <p className="text-xs text-fg-subtle">No changed-file results reported.</p>}
      </Card>

      <Card title="LLM semantic analysis">
        <FieldGrid cols={2}>
          <Field label="Executed">{llmAnalysis.executed === true ? 'Yes' : llmAnalysis.executed === false ? 'No' : 'Unknown'}</Field>
          <Field label="Provider">{llmAnalysis.provider || llmUsage.provider || '—'}</Field>
          <Field label="Model">{llmAnalysis.model || llmUsage.model || '—'}</Field>
          <Field label="Confidence">{typeof llmAnalysis.confidence === 'number' ? `${llmAnalysis.confidence}%` : '—'}</Field>
        </FieldGrid>
        {llmAnalysis.summary && <div className="mt-3"><Detail label="Summary" value={llmAnalysis.summary} /></div>}
        {normalizeList(llmAnalysis.reasoning).length > 0 && <div className="mt-3"><Detail label="Reasoning" value={normalizeList(llmAnalysis.reasoning)} /></div>}
        <div className="mt-3">
          <div className="mb-2 text-xs font-semibold text-fg-muted">Semantic findings</div>
          {llmFindings.length > 0 ? llmFindings.map((finding, index) => (
            <FindingItem key={index} finding={finding} index={index} />
          )) : <p className="text-xs text-fg-subtle">No LLM semantic findings reported.</p>}
        </div>
      </Card>

      <Card title="LLM usage">
        <FieldGrid cols={3}>
          <Field label="Input">{number(inputTokens)}</Field>
          <Field label="Output">{number(outputTokens)}</Field>
          <Field label="Total">{number(totalTokens)}</Field>
        </FieldGrid>
        <div className="mt-3 space-y-3">
          <Detail label="Provider" value={llmUsage.provider || llmAnalysis.provider || '—'} />
          <Detail label="Model" value={llmUsage.model || llmAnalysis.model || '—'} />
          {usageAvailable !== undefined && <Detail label="Usage available" value={usageAvailable ? 'Yes' : 'No'} />}
          {(llmUsage.source || usageAvailable === false) && <Detail label="Usage source" value={llmUsage.source || 'estimated'} />}
          {(llmUsage.callCount ?? llmUsage.call_count) !== undefined && <Detail label="LLM calls" value={llmUsage.callCount ?? llmUsage.call_count} />}
        </div>
      </Card>

      {providerError && (
        <Card title="Provider / review error">
          <Detail label="Message" value={providerError} />
        </Card>
      )}
    </div>
  );
}
