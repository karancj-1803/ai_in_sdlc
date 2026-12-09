import React from 'react';
import { Card, Pill, Sub } from './PanelKit';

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
  const normalized = String(result || '').toUpperCase();
  if (normalized === 'PASS') return 'ok';
  if (normalized === 'PASS_WITH_COMMENTS') return 'run';
  if (normalized === 'FAIL') return 'danger';
  if (normalized === 'INSUFFICIENT_INPUT') return 'neutral';
  return 'warn';
};

const Section = Card;

const Detail = ({ label, value }) => <Sub label={label} value={value} />;

const BooleanBadge = ({ label, value }) => (
  <div className="flex items-center justify-between gap-2 border-t border-line pt-2.5 first:border-t-0 first:pt-0">
    <span className="text-xs text-fg-muted">{label}</span>
    <Pill tone={value ? 'ok' : 'neutral'}>{value ? 'Yes' : 'No'}</Pill>
  </div>
);

const severityTone = (severity) => {
  const normalized = String(severity || '').toUpperCase();
  if (normalized === 'CRITICAL' || normalized === 'HIGH') return 'danger';
  if (normalized === 'MEDIUM') return 'warn';
  return 'run';
};

export default function CodeReviewMetadata({ data }) {
  const payload = data && typeof data === 'object'
    ? (data.code_review || data.review_feedback || data.review_report || data)
    : {};

  const ticketAlignment = payload.ticketAlignment || payload.ticket_alignment || {};
  const changedRegion = payload.changedRegion || payload.changed_region || {};
  const standardsAnalysis = payload.standardsAnalysis || payload.standards_analysis || {};
  const llmUsage = payload.llmUsage || payload.llm_usage || {};
  const confidence = payload.confidence && typeof payload.confidence === 'object' ? payload.confidence : {};

  const reviewFindings = normalizeList(payload.reviewFindings || payload.review_findings);
  const standardsFindings = normalizeList(standardsAnalysis.findings);
  const findings = reviewFindings.length > 0 ? reviewFindings : standardsFindings;
  const confidenceScore = typeof confidence.score === 'number' ? confidence.score : null;
  const confidenceReasoning = normalizeList(confidence.reasoning);

  const overallResult = payload.overallResult || payload.overall_result || 'REVIEW_INCOMPLETE';
  const readyForMerge = payload.readyForMerge ?? payload.ready_for_merge ?? payload.is_passed ?? false;
  const lineStart = changedRegion.lineStart ?? changedRegion.line_start;
  const lineEnd = changedRegion.lineEnd ?? changedRegion.line_end;
  const lineRange = lineStart || lineEnd ? `${lineStart || '—'}–${lineEnd || '—'}` : '—';
  const promptTokens = llmUsage.promptTokens ?? llmUsage.prompt_tokens ?? 0;
  const completionTokens = llmUsage.completionTokens ?? llmUsage.completion_tokens ?? 0;
  const totalTokens = llmUsage.totalTokens ?? llmUsage.total_tokens ?? (promptTokens + completionTokens);

  return (
    <div className="space-y-3 text-fg">
      <Section title="Review Decision">
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-3">
            <div className="min-w-0">
              <div className="text-xs font-medium text-fg-muted">Overall Result</div>
              <div className="mt-1 break-words font-mono text-sm font-semibold text-fg">{overallResult}</div>
            </div>
            <Pill tone={readyForMerge ? 'ok' : 'danger'}>{readyForMerge ? 'Ready for merge' : 'Not ready'}</Pill>
          </div>
          <Detail label="Summary" value={payload.summary} />
          <Detail label="Final Decision" value={payload.finalDecisionReason || payload.final_decision_reason || payload.recommendation} />
        </div>
      </Section>

      <Section title="Ticket Alignment">
        <div className="space-y-2">
          <BooleanBadge label="Issue Addressed" value={ticketAlignment.issueAddressed ?? ticketAlignment.issue_addressed} />
          <BooleanBadge label="Root Cause Resolved" value={ticketAlignment.rootCauseResolved ?? ticketAlignment.root_cause_resolved} />
          <BooleanBadge label="Acceptance Criteria Provided" value={ticketAlignment.acceptanceCriteriaProvided ?? ticketAlignment.acceptance_criteria_provided} />
        </div>
      </Section>

      <Section title="Changed Region">
        <div className="grid grid-cols-1 gap-2">
          <Detail label="File" value={changedRegion.file} />
          <div className="grid grid-cols-3 gap-2">
            <Detail label="Type" value={changedRegion.extension || '—'} />
            <Detail label="Lines" value={lineRange} />
            <Detail label="Status" value={changedRegion.changeStatus || changedRegion.change_status} />
          </div>
          {changedRegion.function && <Detail label="Function" value={changedRegion.function} />}
        </div>
      </Section>

      <Section title="Standards Analysis">
        <div className="grid grid-cols-2 gap-2">
          <Detail label="Profile" value={standardsAnalysis.profile} />
          <Detail label="Blocking Findings" value={standardsAnalysis.blockingFindings ?? standardsAnalysis.blocking_findings ?? 0} />
        </div>
      </Section>

      <Section title="Review Findings">
        {findings.length > 0 ? (
          <div className="space-y-2">
            {findings.map((finding, index) => {
              const title = typeof finding === 'string' ? finding : finding.title;
              const description = typeof finding === 'object' ? finding.description : null;
              const recommendation = typeof finding === 'object' ? finding.recommendation : null;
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
                  {typeof finding === 'object' && finding.category && <div className="mt-1 text-xs text-fg-subtle">{finding.category} · {finding.source || 'review'}</div>}
                  {location && <div className="mt-1 break-all font-mono text-xs text-fg-muted">{location}</div>}
                  {description && <div className="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-fg">{description}</div>}
                  {recommendation && <div className="mt-2 border-t border-line pt-2.5 first:border-t-0 first:pt-0 text-xs leading-relaxed text-fg"><span className="font-semibold">Recommendation:</span> {recommendation}</div>}
                </div>
              );
            })}
          </div>
        ) : <div className="text-xs text-fg-subtle">No review findings reported.</div>}
      </Section>

      <Section title="Confidence">
        {confidenceScore !== null ? (
          <div className="space-y-2">
            <div className="flex items-center justify-between border-t border-line pt-2.5 first:border-t-0 first:pt-0">
              <span className="text-xs text-fg-muted">Confidence Score</span>
              <span className="font-mono text-sm font-bold text-accent">{confidenceScore}%</span>
            </div>
            {confidenceReasoning.length > 0 && <Detail label="Reasoning" value={confidenceReasoning} />}
          </div>
        ) : <div className="text-xs text-fg-subtle">No confidence data available.</div>}
      </Section>

      <Section title="LLM Usage">
        <div className="grid grid-cols-2 gap-2">
          <Detail label="Provider" value={llmUsage.provider} />
          <Detail label="Model" value={llmUsage.model} />
          <Detail label="Prompt Tokens" value={promptTokens} />
          <Detail label="Completion Tokens" value={completionTokens} />
          <Detail label="Total Tokens" value={totalTokens} />
          <Detail label="Usage Source" value={llmUsage.source} />
        </div>
        {(payload.llmProviderError || payload.llm_provider_error) && (
          <div className="mt-2">
            <Detail label="Provider Error" value={payload.llmProviderError || payload.llm_provider_error} />
          </div>
        )}
      </Section>
    </div>
  );
}
