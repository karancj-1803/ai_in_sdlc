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

const Section = ({ title, children }) => (
  <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
    <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">{title}</div>
    {children}
  </div>
);

const Detail = ({ label, value }) => (
  <div className="rounded-lg border border-slate-200 bg-white p-2.5 dark:border-slate-700 dark:bg-slate-900/60">
    <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">{label}</div>
    <div className="mt-1 text-xs leading-relaxed break-words whitespace-pre-wrap text-slate-700 dark:text-slate-200">{formatText(value)}</div>
  </div>
);

export default function CodeAnalysisMetadata({ data }) {
  const payload = data && typeof data === 'object'
    ? (data.code_analysis_report || data.code_analysis || data.analysis_report || data)
    : {};

  const rootCause = payload.root_cause && typeof payload.root_cause === 'object' ? payload.root_cause : {};
  const impact = payload.impact_analysis && typeof payload.impact_analysis === 'object' ? payload.impact_analysis : {};
  const singleProblem = payload.single_problem_file && typeof payload.single_problem_file === 'object' ? payload.single_problem_file : {};
  const likelyFiles = normalizeList(payload.likely_files);
  const evidence = normalizeList(payload.evidence);
  const dependencyPath = normalizeList(payload.dependency_path);
  const candidateFunctions = normalizeList(payload.candidate_functions);
  const risks = normalizeList(payload.potential_risks);
  const alternativeFixes = normalizeList(payload.alternative_fix_strategies);
  const fixes = Array.isArray(payload.fixes) ? payload.fixes.filter((f) => f && typeof f === 'object') : [];
  const confidence = typeof payload.confidence === 'number' ? `${Math.round(payload.confidence * 100)}%` : '—';
  const needsChange = payload.code_change_required ?? payload.needs_code_change;

  return (
    <div className="space-y-3 text-slate-700 dark:text-slate-200">
      {payload.investigation_status === 'analysis_failed' && (
        <div role="alert" className="rounded-xl border border-red-300 bg-red-50 p-3 text-xs leading-relaxed break-words text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
          <div className="font-semibold">Analysis failed. No conclusion was reached about the code.</div>
          <div className="mt-1">{formatText(payload.decision_reason)}</div>
          <div className="mt-1">Approving this step ends the run. Start the ticket again once the cause is fixed.</div>
        </div>
      )}

      <Section title="Investigation Summary">
        <div className="grid grid-cols-2 gap-2">
          <Detail label="Ticket" value={payload.ticket_id || 'N/A'} />
          <Detail label="Status" value={payload.investigation_status} />
          <Detail label="Confidence" value={confidence} />
          <Detail label="Code Change" value={needsChange === true ? 'Required' : needsChange === false ? 'Not Required' : 'Unknown'} />
          <Detail label="Independent Review" value={String(payload.review?.verdict || 'not_reviewed').replace('_', ' ')} />
        </div>
        {normalizeList(payload.review?.reasons).length > 0 && (
          <div className="mt-2">
            <Detail label="Reviewer Notes" value={normalizeList(payload.review.reasons)} />
          </div>
        )}
        {payload.problem_summary && (
          <div className="mt-2">
            <Detail label="Problem Summary" value={payload.problem_summary} />
          </div>
        )}
      </Section>

      <Section title="Routing Decision">
        <div className="space-y-2 text-xs">
          <div className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white p-2 dark:border-slate-700 dark:bg-slate-900/60">
            <span className="font-medium text-slate-500 dark:text-slate-400">Recommended Route</span>
            <span className="font-mono font-semibold text-cyan-700 dark:text-cyan-300">{payload.recommended_route || payload.route || '—'}</span>
          </div>
          <Detail label="Decision Reason" value={payload.decision_reason} />
        </div>
      </Section>

      <Section title="Likely Files">
        {likelyFiles.length ? (
          <div className="space-y-2">
            {likelyFiles.map((item, index) => {
              const file = typeof item === 'string' ? item : item.file;
              const lineRange = typeof item === 'object' ? item.line_range : null;
              const score = typeof item === 'object' && item.score !== undefined ? `${Math.round(Number(item.score) * 100)}%` : null;
              const reason = typeof item === 'object' ? item.reason : null;
              return (
                <div key={`${file}-${index}`} className="rounded-lg border border-slate-200 bg-white p-2.5 dark:border-slate-700 dark:bg-slate-900/60">
                  <div className="flex items-start justify-between gap-2">
                    <span className="break-all font-mono text-[11px] font-semibold text-slate-800 dark:text-slate-100">{formatText(file)}</span>
                    {score && <span className="shrink-0 rounded bg-cyan-100 px-1.5 py-0.5 text-[10px] font-semibold text-cyan-700 dark:bg-cyan-950/60 dark:text-cyan-300">{score}</span>}
                  </div>
                  {lineRange && <div className="mt-1 text-[10px] text-slate-500 dark:text-slate-400">Lines {formatText(lineRange)}</div>}
                  {reason && <div className="mt-1 whitespace-pre-wrap text-[11px] leading-relaxed text-slate-600 dark:text-slate-300">{formatText(reason)}</div>}
                </div>
              );
            })}
          </div>
        ) : <div className="text-xs text-slate-500 dark:text-slate-400">No likely files identified.</div>}
      </Section>

      <Section title="Root Cause">
        <div className="space-y-2">
          <Detail label="Cause" value={rootCause.reason || payload.root_cause?.reason} />
          <Detail label="Primary Location" value={rootCause.file ? `${rootCause.file}${rootCause.line_range ? ` (${rootCause.line_range})` : ''}` : 'Not identified'} />
          {normalizeList(rootCause.alternative_causes).length > 0 && (
            <Detail label="Alternative Causes" value={normalizeList(rootCause.alternative_causes)} />
          )}
        </div>
      </Section>

      {evidence.length > 0 && (
        <Section title="Evidence">
          <div className="space-y-2">
            {evidence.slice(0, 8).map((item, index) => (
              <div key={`${item?.file || 'evidence'}-${index}`} className="rounded-lg border border-slate-200 bg-white p-2.5 dark:border-slate-700 dark:bg-slate-900/60">
                <div className="break-all font-mono text-[10px] font-semibold text-slate-700 dark:text-slate-200">
                  {typeof item === 'object' ? `${item.file || 'Unknown file'}${item.line_range ? `:${item.line_range}` : ''}` : `Evidence ${index + 1}`}
                </div>
                {typeof item === 'object' && item.function && <div className="mt-1 text-[10px] text-slate-500 dark:text-slate-400">Function: {item.function}</div>}
                {typeof item === 'object' && item.snippet && <pre className="mt-2 overflow-x-auto rounded border border-slate-200 bg-slate-950 p-2 text-[10px] leading-relaxed text-slate-100 dark:border-slate-700">{item.snippet}</pre>}
                {typeof item === 'object' && item.reason && <div className="mt-2 text-[11px] leading-relaxed text-slate-600 dark:text-slate-300">{item.reason}</div>}
              </div>
            ))}
          </div>
        </Section>
      )}

      <Section title="Impact Assessment">
        <div className="grid grid-cols-1 gap-2">
          <Detail label="Impact Level" value={impact.impact_level} />
          <Detail label="Affected Files" value={normalizeList(impact.affected_files)} />
          <Detail label="Affected Functions" value={normalizeList(impact.affected_functions)} />
          <Detail label="Affected Screens" value={normalizeList(impact.affected_screens)} />
          <Detail label="Impact Summary" value={payload.impact_assessment} />
        </div>
      </Section>

      <Section title="Fix Recommendation">
        <div className="space-y-2">
          <Detail label="Recommended Strategy" value={payload.recommended_fix_strategy} />
          <Detail label="Minimum Safe Change" value={payload.minimum_safe_change} />
          <Detail label="Code Fix" value={singleProblem.code_fix_suggestion} />
          {alternativeFixes.length > 0 && <Detail label="Alternatives" value={alternativeFixes} />}
          {risks.length > 0 && <Detail label="Potential Risks" value={risks} />}
        </div>
      </Section>

      {candidateFunctions.length > 0 && (
        <Section title="Candidate Functions">
          <div className="space-y-2">
            {candidateFunctions.map((item, index) => (
              <div key={index} className="rounded-lg border border-slate-200 bg-white p-2.5 text-[11px] break-words whitespace-pre-wrap text-slate-700 dark:border-slate-700 dark:bg-slate-900/60 dark:text-slate-300">{formatText(item)}</div>
            ))}
          </div>
        </Section>
      )}

      {dependencyPath.length > 0 && (
        <Section title="Dependency Path">
          <div className="space-y-1.5">
            {dependencyPath.map((item, index) => (
              <div key={index} className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 font-mono text-[10px] break-words text-slate-700 dark:border-slate-700 dark:bg-slate-900/60 dark:text-slate-300">
                {typeof item === 'object' ? `${item.source || '—'} → ${item.target || '—'}${item.relation ? ` (${item.relation})` : ''}` : formatText(item)}
              </div>
            ))}
          </div>
        </Section>
      )}
    </div>
  );
}
