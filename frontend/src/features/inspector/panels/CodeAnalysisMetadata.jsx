import React from 'react';
import { Card, Pill, Sub } from '../../../components/PanelKit';
import { formatText, normalizeList } from '../../../utils/format';

const GUIDANCE_LIMIT = 4000;

export default function CodeAnalysisMetadata({ data, canEdit = false, guidance = '', onGuidanceChange }) {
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
  const rejected = Array.isArray(payload.rejected_fixes) ? payload.rejected_fixes.filter((f) => f && typeof f === 'object') : [];
  const disputed = payload.review?.verdict === 'refuted' && payload.code_change_required === true;
  const confidence = typeof payload.confidence === 'number' ? `${Math.round(payload.confidence * 100)}%` : '—';
  const needsChange = payload.code_change_required ?? payload.needs_code_change;

  return (
    <div className="space-y-3 text-fg">
      {payload.investigation_status === 'analysis_failed' && (
        <div role="alert" className="rounded-xl border border-line bg-surface p-4 text-sm leading-relaxed break-words text-danger shadow-card">
          <div className="font-semibold">Analysis failed. No conclusion was reached about the code.</div>
          <div className="mt-1">{formatText(payload.decision_reason)}</div>
          <div className="mt-1">Approving this step ends the run. Start the ticket again once the cause is fixed.</div>
        </div>
      )}

      {disputed && (
        <div role="alert" className="rounded-xl border border-line bg-warn-soft p-4 text-sm leading-relaxed break-words text-warn shadow-card">
          <div className="font-semibold">The independent reviewer did not accept these findings.</div>
          <div className="mt-1">A code change is still expected. Read the reviewer notes before approving.</div>
        </div>
      )}

      {rejected.length > 0 && (
        <Card title={`Edits that still need attention (${rejected.length})`}>
          <p className="text-xs leading-5 text-fg-muted">These places also have to change, but analysis has no accepted edit for them. Code Development writes it.</p>
          <div className="mt-2 space-y-2">
            {rejected.map((item, index) => (
              <div key={`${item.file}-${index}`} className="border-t border-line pt-2.5 first:border-t-0 first:pt-0">
                <div className="break-all font-mono text-xs font-semibold text-fg">{`${item.file}:${item.start_line}-${item.end_line}`}</div>
                {item.why && <div className="mt-1 whitespace-pre-wrap text-xs leading-relaxed text-fg-muted">{item.why}</div>}
                {item.problem && <div className="mt-1 break-words text-xs text-warn">{item.problem}</div>}
              </div>
            ))}
          </div>
        </Card>
      )}

      {canEdit && payload.investigation_status !== 'analysis_failed' && onGuidanceChange ? (
        <Card title="Extra input for code development">
          <label htmlFor="analysis-guidance" className="block text-xs leading-5 text-fg-muted">
            Add notes the Code Development agent should follow, such as another file to check or a constraint to respect. They are sent when you approve.
          </label>
          <textarea
            id="analysis-guidance"
            value={guidance}
            onChange={(event) => onGuidanceChange(event.target.value.slice(0, GUIDANCE_LIMIT))}
            rows={4}
            placeholder="For example: also check how the login page validates the date"
            className="mt-2 w-full resize-y rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-fg outline-none placeholder:text-fg-subtle focus:border-accent"
          />
          <div className="mt-1 text-right text-xs tabular-nums text-fg-subtle">{guidance.length}/{GUIDANCE_LIMIT}</div>
        </Card>
      ) : payload.user_guidance ? (
        <Card title="Extra input for code development">
          <div className="whitespace-pre-wrap break-words text-sm text-fg">{payload.user_guidance}</div>
        </Card>
      ) : null}

      <Card title="Investigation summary">
        <div className="grid grid-cols-2 gap-2">
          <Sub label="Ticket" value={payload.ticket_id || 'N/A'} />
          <Sub label="Status" value={payload.investigation_status} />
          <Sub label="Confidence" value={confidence} />
          <Sub label="Code change" value={needsChange === true ? 'Required' : needsChange === false ? 'Not Required' : 'Unknown'} />
          <Sub label="Independent review" value={String(payload.review?.verdict || 'not_reviewed').replace('_', ' ')} />
        </div>
        {normalizeList(payload.review?.reasons).length > 0 && (
          <div className="mt-2">
            <Sub label="Reviewer notes" value={normalizeList(payload.review.reasons)} />
          </div>
        )}
        {payload.problem_summary && (
          <div className="mt-2">
            <Sub label="Problem summary" value={payload.problem_summary} />
          </div>
        )}
      </Card>

      <Card title="Routing decision">
        <div className="space-y-3 text-sm">
          <div className="flex items-center justify-between gap-3">
            <span className="font-medium text-fg-subtle">Recommended Route</span>
            <span className="font-mono font-semibold text-accent">{payload.recommended_route || payload.route || '—'}</span>
          </div>
          <Sub label="Decision reason" value={payload.decision_reason} />
        </div>
      </Card>

      <Card title="Likely files">
        {likelyFiles.length ? (
          <div className="space-y-2">
            {likelyFiles.map((item, index) => {
              const file = typeof item === 'string' ? item : item.file;
              const lineRange = typeof item === 'object' ? item.line_range : null;
              const score = typeof item === 'object' && item.score !== undefined ? `${Math.round(Number(item.score) * 100)}%` : null;
              const reason = typeof item === 'object' ? item.reason : null;
              return (
                <div key={`${file}-${index}`} className="border-t border-line pt-2.5 first:border-t-0 first:pt-0">
                  <div className="flex items-start justify-between gap-2">
                    <span className="break-all font-mono text-xs font-semibold text-fg">{formatText(file)}</span>
                    {score && <Pill tone="neutral">{score}</Pill>}
                  </div>
                  {lineRange && <div className="mt-1 text-xs text-fg-subtle">Lines {formatText(lineRange)}</div>}
                  {reason && <div className="mt-1 whitespace-pre-wrap text-xs leading-relaxed text-fg-muted">{formatText(reason)}</div>}
                </div>
              );
            })}
          </div>
        ) : <div className="text-xs text-fg-subtle">No likely files identified.</div>}
      </Card>

      <Card title="Root cause">
        <div className="space-y-2">
          <Sub label="Cause" value={rootCause.reason || payload.root_cause?.reason} />
          <Sub label="Primary location" value={rootCause.file ? `${rootCause.file}${rootCause.line_range ? ` (${rootCause.line_range})` : ''}` : 'Not identified'} />
          {normalizeList(rootCause.alternative_causes).length > 0 && (
            <Sub label="Alternative causes" value={normalizeList(rootCause.alternative_causes)} />
          )}
        </div>
      </Card>

      {evidence.length > 0 && (
        <Card title="Evidence">
          <div className="space-y-2">
            {evidence.slice(0, 8).map((item, index) => (
              <div key={`${item?.file || 'evidence'}-${index}`} className="border-t border-line pt-2.5 first:border-t-0 first:pt-0">
                <div className="break-all font-mono text-xs font-semibold text-fg">
                  {typeof item === 'object' ? `${item.file || 'Unknown file'}${item.line_range ? `:${item.line_range}` : ''}` : `Evidence ${index + 1}`}
                </div>
                {typeof item === 'object' && item.function && <div className="mt-1 text-xs text-fg-subtle">Function: {item.function}</div>}
                {typeof item === 'object' && item.snippet && <pre className="mt-2 overflow-x-auto rounded border border-line bg-surface-2 p-2 text-xs leading-relaxed text-fg">{item.snippet}</pre>}
                {typeof item === 'object' && item.reason && <div className="mt-2 text-xs leading-relaxed text-fg-muted">{item.reason}</div>}
              </div>
            ))}
          </div>
        </Card>
      )}

      <Card title="Impact assessment">
        <div className="grid grid-cols-1 gap-2">
          <Sub label="Impact level" value={impact.impact_level} />
          <Sub label="Affected files" value={normalizeList(impact.affected_files)} />
          <Sub label="Affected functions" value={normalizeList(impact.affected_functions)} />
          <Sub label="Affected screens" value={normalizeList(impact.affected_screens)} />
          <Sub label="Impact summary" value={payload.impact_assessment} />
        </div>
      </Card>

      <Card title="Fix recommendation">
        <div className="space-y-2">
          <Sub label="Recommended strategy" value={payload.recommended_fix_strategy} />
          <Sub label="Minimum safe change" value={payload.minimum_safe_change} />
          <Sub label="Code fix" value={singleProblem.code_fix_suggestion} />
          {alternativeFixes.length > 0 && <Sub label="Alternatives" value={alternativeFixes} />}
          {risks.length > 0 && <Sub label="Potential risks" value={risks} />}
        </div>
      </Card>

      {candidateFunctions.length > 0 && (
        <Card title="Candidate functions">
          <div className="space-y-2">
            {candidateFunctions.map((item, index) => (
              <div key={index} className="border-t border-line pt-2.5 first:border-t-0 first:pt-0 text-xs break-words whitespace-pre-wrap text-fg">{formatText(item)}</div>
            ))}
          </div>
        </Card>
      )}

      {dependencyPath.length > 0 && (
        <Card title="Dependency path">
          <div className="space-y-1.5">
            {dependencyPath.map((item, index) => (
              <div key={index} className="border-t border-line pt-2.5 first:border-t-0 first:pt-0 font-mono text-xs break-words text-fg">
                {typeof item === 'object' ? `${item.source || '—'} → ${item.target || '—'}${item.relation ? ` (${item.relation})` : ''}` : formatText(item)}
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
