import React from 'react';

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

const resultStyles = (result) => {
  const normalized = String(result || '').toUpperCase();
  if (normalized === 'PASS') return 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900/70 dark:bg-emerald-950/40 dark:text-emerald-300';
  if (normalized === 'PASS_WITH_COMMENTS') return 'border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-900/70 dark:bg-sky-950/40 dark:text-sky-300';
  if (normalized === 'FAIL') return 'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900/70 dark:bg-rose-950/40 dark:text-rose-300';
  if (normalized === 'INSUFFICIENT_INPUT') return 'border-slate-300 bg-slate-100 text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300';
  return 'border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900/70 dark:bg-amber-950/40 dark:text-amber-300';
};

const Section = ({ title, children }) => (
  <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
    <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">{title}</div>
    {children}
  </div>
);

const Detail = ({ label, value }) => (
  <div className="rounded-lg border border-slate-200 bg-white p-2.5 dark:border-slate-700 dark:bg-slate-900/60">
    <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">{label}</div>
    <div className="mt-1 whitespace-pre-wrap break-words text-xs leading-relaxed text-slate-700 dark:text-slate-200">{formatText(value)}</div>
  </div>
);

const BooleanBadge = ({ label, value }) => (
  <div className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-2.5 py-2 dark:border-slate-700 dark:bg-slate-900/60">
    <span className="text-[11px] text-slate-600 dark:text-slate-300">{label}</span>
    <span className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${value ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300' : 'bg-slate-200 text-slate-600 dark:bg-slate-800 dark:text-slate-300'}`}>
      {value ? 'YES' : 'NO'}
    </span>
  </div>
);

const findingStyles = (severity) => {
  const normalized = String(severity || '').toUpperCase();
  if (normalized === 'CRITICAL' || normalized === 'HIGH') return 'border-rose-200 bg-rose-50 dark:border-rose-900/70 dark:bg-rose-950/30';
  if (normalized === 'MEDIUM') return 'border-amber-200 bg-amber-50 dark:border-amber-900/70 dark:bg-amber-950/30';
  return 'border-sky-200 bg-sky-50 dark:border-sky-900/70 dark:bg-sky-950/30';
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
    <div className="space-y-3 text-slate-700 dark:text-slate-200">
      <Section title="Review Decision">
        <div className="space-y-2">
          <div className={`flex items-center justify-between gap-3 rounded-lg border px-3 py-2.5 ${resultStyles(overallResult)}`}>
            <div>
              <div className="text-[10px] font-semibold uppercase tracking-wide opacity-75">Overall Result</div>
              <div className="mt-0.5 font-mono text-sm font-bold">{overallResult}</div>
            </div>
            <div className={`rounded-md px-2 py-1 text-[10px] font-bold ${readyForMerge ? 'bg-emerald-600 text-white' : 'bg-slate-700 text-white'}`}>
              {readyForMerge ? 'READY FOR MERGE' : 'NOT READY'}
            </div>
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
                <div key={`${title || 'finding'}-${index}`} className={`rounded-lg border p-2.5 ${findingStyles(typeof finding === 'object' ? finding.severity : null)} `}>
                  <div className="flex items-start justify-between gap-2">
                    <div className="text-xs font-semibold text-slate-800 dark:text-slate-100">{formatText(title)}</div>
                    {typeof finding === 'object' && finding.severity && (
                      <span className="shrink-0 rounded bg-white/70 px-1.5 py-0.5 text-[9px] font-bold uppercase text-slate-700 dark:bg-slate-950/60 dark:text-slate-200">{finding.severity}</span>
                    )}
                  </div>
                  {typeof finding === 'object' && finding.category && <div className="mt-1 text-[10px] text-slate-500 dark:text-slate-400">{finding.category} · {finding.source || 'review'}</div>}
                  {location && <div className="mt-1 break-all font-mono text-[10px] text-slate-600 dark:text-slate-300">{location}</div>}
                  {description && <div className="mt-2 whitespace-pre-wrap text-[11px] leading-relaxed text-slate-700 dark:text-slate-200">{description}</div>}
                  {recommendation && <div className="mt-2 rounded border border-slate-200 bg-white/70 p-2 text-[11px] leading-relaxed text-slate-700 dark:border-slate-700 dark:bg-slate-950/50 dark:text-slate-200"><span className="font-semibold">Recommendation:</span> {recommendation}</div>}
                </div>
              );
            })}
          </div>
        ) : <div className="text-xs text-slate-500 dark:text-slate-400">No review findings reported.</div>}
      </Section>

      <Section title="Confidence">
        {confidenceScore !== null ? (
          <div className="space-y-2">
            <div className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-2.5 py-2 dark:border-slate-700 dark:bg-slate-900/60">
              <span className="text-[11px] text-slate-600 dark:text-slate-300">Confidence Score</span>
              <span className="font-mono text-sm font-bold text-cyan-700 dark:text-cyan-300">{confidenceScore}%</span>
            </div>
            {confidenceReasoning.length > 0 && <Detail label="Reasoning" value={confidenceReasoning} />}
          </div>
        ) : <div className="text-xs text-slate-500 dark:text-slate-400">No confidence data available.</div>}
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
