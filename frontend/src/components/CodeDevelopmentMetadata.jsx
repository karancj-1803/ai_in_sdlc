import React, { useMemo, useState } from 'react';
import { Card, Sub } from './PanelKit';

const formatText = (value) => {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) return value.join(', ');
  if (typeof value === 'object') return JSON.stringify(value, null, 2);
  return String(value);
};

const normalizeList = (value) => {
  if (Array.isArray(value)) return value.filter((item) => item !== null && item !== undefined && item !== '');
  if (typeof value === 'string' && value.trim()) return [value.trim()];
  return [];
};

const Section = Card;

const Detail = ({ label, value }) => <Sub label={label} value={value} />;

const fileNameFromPath = (path) => {
  if (!path) return 'Unknown file';
  const normalized = String(path).replace(/\\/g, '/');
  return normalized.split('/').filter(Boolean).pop() || normalized;
};

export default function CodeDevelopmentMetadata({ data }) {
  const [expandedDiff, setExpandedDiff] = useState(true);
  const payload = data && typeof data === 'object'
    ? (data.code_development || data.code_patch || data)
    : {};

  const patchedFiles = normalizeList(payload.patched_files);
  const validation = payload.validation && typeof payload.validation === 'object' ? payload.validation : {};
  const structuralWarnings = normalizeList(validation.structural_warnings);
  const patch = payload.patch && typeof payload.patch === 'object' ? payload.patch : {};
  const patchChanges = normalizeList(patch.changes);
  const structuralValidation = payload.structural_validation && typeof payload.structural_validation === 'object'
    ? payload.structural_validation
    : {};

  const diffs = useMemo(() => patchedFiles
    .map((item) => typeof item === 'object' ? item : { file_path: null, diff: String(item) })
    .filter((item) => item.diff || item.file_path), [patchedFiles]);

  const diffText = payload.diff || (diffs.length ? diffs.map((item) => item.diff).filter(Boolean).join('\n') : '');

  return (
    <div className="space-y-3 text-fg">
      <Section title="Patch Summary">
        <div className="grid grid-cols-2 gap-2">
          <Detail label="Ticket" value={payload.ticket_id || 'N/A'} />
          <Detail label="Risk" value={payload.risk || patch.risk} />
        </div>
        <div className="mt-2">
          <Detail label="Summary" value={payload.summary || patch.summary} />
        </div>
      </Section>

      <Section title="Validation">
        <div className="grid grid-cols-2 gap-2">
          <Detail label="Match Count" value={validation.match_count ?? '—'} />
          <Detail label="Status" value={payload.status || 'Generated'} />
          <Detail label="Patch Source" value={{
            model: 'Model-written patch',
            analysis_fixes_fallback: 'Checked fix from analysis (the model could not write a valid patch)',
            mixed: 'Model-written, with the checked fix from analysis for some files',
            analysis_fixes: 'Checked fixes from analysis',
          }[validation.source] || '—'} />
          <Detail label="Files Changed" value={diffs.length || '—'} />
        </div>
        {normalizeList(validation.model_errors).length > 0 && (
          <div className="mt-2">
            <Detail label="Why The Model Patch Was Not Used" value={normalizeList(validation.model_errors)} />
          </div>
        )}
        {normalizeList(payload.remaining_fixes).length > 0 && (
          <div className="mt-2">
            <Detail label="Edits Not Patched" value={normalizeList(payload.remaining_fixes).map((fix) => fix?.problem || fix?.file || String(fix))} />
          </div>
        )}
        {structuralWarnings.length > 0 && (
          <div className="mt-2">
            <Detail label="Structural Warnings" value={structuralWarnings} />
          </div>
        )}
        {normalizeList(structuralValidation.warnings).length > 0 && (
          <div className="mt-2">
            <Detail label="Structural Validation" value={normalizeList(structuralValidation.warnings)} />
          </div>
        )}
      </Section>

      <Section title="Patched Files">
        {diffs.length > 0 ? (
          <div className="space-y-2">
            {diffs.map((item, index) => (
              <button
                type="button"
                key={`${item.file_path || 'file'}-${index}`}
                onClick={() => setExpandedDiff((current) => !current)}
                className="flex w-full items-center justify-between gap-2 rounded-lg px-2 py-2 text-left hover:bg-surface-2"
              >
                <span className="break-all font-mono text-xs font-semibold text-fg">{fileNameFromPath(item.file_path)}</span>
                <span className="shrink-0 text-xs text-fg-subtle">{expandedDiff ? 'Hide diff' : 'Show diff'}</span>
              </button>
            ))}
          </div>
        ) : <div className="text-xs text-fg-subtle">No patched files reported.</div>}
      </Section>

      {patchChanges.length > 0 && (
        <Section title="Proposed Changes">
          <div className="space-y-2">
            {patchChanges.map((change, index) => (
              <div key={index} className="space-y-2 border-t border-line pt-2.5 first:border-t-0 first:pt-0">
                {typeof change === 'object' && change.operation && (
                  <div className="text-xs font-semibold uppercase text-accent">{change.operation}</div>
                )}
                {typeof change === 'object' && change.old_code && (
                  <div>
                    <div className="mb-1 text-xs text-fg-subtle">Before</div>
                    <pre className="overflow-x-auto rounded border border-danger/30 bg-danger-soft p-2 text-xs leading-relaxed text-danger">{change.old_code}</pre>
                  </div>
                )}
                {typeof change === 'object' && change.new_code && (
                  <div>
                    <div className="mb-1 text-xs text-fg-subtle">After</div>
                    <pre className="overflow-x-auto rounded border border-ok/30 bg-ok-soft p-2 text-xs leading-relaxed text-ok">{change.new_code}</pre>
                  </div>
                )}
              </div>
            ))}
          </div>
        </Section>
      )}

      {expandedDiff && diffText && (
        <Section title="Unified Diff">
          <pre className="max-h-96 overflow-auto rounded-lg border border-line bg-surface-2 p-3 font-mono text-xs leading-relaxed text-fg">
            {diffText.split('\n').map((line, index) => {
              const lineColor = line.startsWith('+') && !line.startsWith('+++')
                ? 'text-ok'
                : line.startsWith('-') && !line.startsWith('---')
                  ? 'text-danger'
                  : line.startsWith('@@')
                    ? 'text-accent'
                    : 'text-fg-subtle';
              return <div key={index} className={lineColor}>{line || ' '}</div>;
            })}
          </pre>
        </Section>
      )}

      {diffs.length > 0 && diffs.map((item, index) => item.file_path && (
        <Section key={`path-${index}`} title="Full File Path">
          <div className="break-all font-mono text-xs text-fg-muted">{item.file_path}</div>
        </Section>
      ))}
    </div>
  );
}
