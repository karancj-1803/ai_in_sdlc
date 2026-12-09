import React, { useMemo } from 'react';
import { Card, Sub } from './PanelKit';
import CopyButton from './CopyButton';

const normalizeList = (value) => {
  if (Array.isArray(value)) return value.filter((item) => item !== null && item !== undefined && item !== '');
  if (typeof value === 'string' && value.trim()) return [value.trim()];
  return [];
};

const Section = Card;

const Detail = ({ label, value }) => <Sub label={label} value={value} />;

// Turn a unified diff into numbered rows. The +/- sign is a real column, not only a colour,
// so added and removed lines stay distinguishable without relying on red versus green.
const parseDiff = (text) => {
  const rows = [];
  let oldLine = 0;
  let newLine = 0;
  let added = 0;
  let removed = 0;
  String(text || '').split(String.fromCharCode(10)).forEach((raw) => {
    if (/^(diff |index |--- |\+\+\+ )/.test(raw)) return;
    const hunk = raw.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$/);
    if (hunk) {
      oldLine = Number(hunk[1]);
      newLine = Number(hunk[2]);
      rows.push({ kind: 'hunk', text: raw });
    } else if (raw.startsWith('+')) {
      rows.push({ kind: 'add', no: newLine++, text: raw.slice(1) });
      added += 1;
    } else if (raw.startsWith('-')) {
      rows.push({ kind: 'del', no: oldLine++, text: raw.slice(1) });
      removed += 1;
    } else if (raw !== '' || rows.length) {
      rows.push({ kind: 'ctx', no: newLine++, text: raw.startsWith(' ') ? raw.slice(1) : raw });
      oldLine += 1;
    }
  });
  return { rows, added, removed };
};

const ROW_STYLE = {
  add: { row: 'bg-ok-soft text-fg', sign: '+', signCls: 'text-ok' },
  del: { row: 'bg-danger-soft text-fg', sign: '−', signCls: 'text-danger' },
  ctx: { row: 'text-fg-muted', sign: '', signCls: '' },
  hunk: { row: 'bg-surface-2 text-fg-subtle', sign: '', signCls: '' }
};

const FileDiff = ({ path, diff, defaultOpen }) => {
  const { rows, added, removed } = useMemo(() => parseDiff(diff), [diff]);
  return (
    <details open={defaultOpen} className="group overflow-hidden rounded-xl border border-line bg-surface shadow-card">
      <summary className="flex cursor-pointer list-none items-start justify-between gap-3 px-4 py-3 hover:bg-surface-2 [&::-webkit-details-marker]:hidden">
        <span className="min-w-0 break-all font-mono text-xs font-semibold text-fg">{path || 'Changes'}</span>
        <span className="flex shrink-0 items-center gap-2 font-mono text-xs tabular-nums">
          <span className="text-ok">+{added}</span>
          <span className="text-danger">{'−'}{removed}</span>
          <span aria-hidden="true" className="text-fg-subtle transition-transform group-open:rotate-90">&rsaquo;</span>
        </span>
      </summary>
      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line bg-surface px-3 py-2">
        {path && <CopyButton text={path} label="file path" shortLabel="path" showLabel />}
        <CopyButton text={diff} label="diff" shortLabel="diff" showLabel />
      </div>
      <div className="max-h-96 overflow-auto border-t border-line bg-bg font-mono text-xs leading-relaxed">
        <table className="w-full border-collapse">
          <tbody>
            {rows.map((row, index) => {
              const style = ROW_STYLE[row.kind];
              if (row.kind === 'hunk') {
                return <tr key={index} className={style.row}><td colSpan={3} className="px-3 py-1">{row.text}</td></tr>;
              }
              return (
                <tr key={index} className={style.row}>
                  <td className="w-10 select-none px-2 text-right tabular-nums text-fg-subtle">{row.no}</td>
                  <td className={`w-4 select-none text-center font-bold ${style.signCls}`} aria-label={row.kind === 'add' ? 'added' : row.kind === 'del' ? 'removed' : undefined}>{style.sign}</td>
                  <td className="whitespace-pre pr-3">{row.text || ' '}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </details>
  );
};

export default function CodeDevelopmentMetadata({ data }) {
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
      <Section title="Patch summary">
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
          <Detail label="Match count" value={validation.match_count ?? '—'} />
          <Detail label="Status" value={payload.status || 'Generated'} />
          <Detail label="Patch source" value={{
            model: 'Model-written patch',
            analysis_fixes_fallback: 'Checked fix from analysis (the model could not write a valid patch)',
            mixed: 'Model-written, with the checked fix from analysis for some files',
            analysis_fixes: 'Checked fixes from analysis',
          }[validation.source] || '—'} />
          <Detail label="Files changed" value={diffs.length || '—'} />
        </div>
        {normalizeList(validation.model_errors).length > 0 && (
          <div className="mt-2">
            <Detail label="Why the model patch was not used" value={normalizeList(validation.model_errors)} />
          </div>
        )}
        {normalizeList(payload.remaining_fixes).length > 0 && (
          <div className="mt-2">
            <Detail label="Edits not patched" value={normalizeList(payload.remaining_fixes).map((fix) => fix?.problem || fix?.file || String(fix))} />
          </div>
        )}
        {structuralWarnings.length > 0 && (
          <div className="mt-2">
            <Detail label="Structural warnings" value={structuralWarnings} />
          </div>
        )}
        {normalizeList(structuralValidation.warnings).length > 0 && (
          <div className="mt-2">
            <Detail label="Structural validation" value={normalizeList(structuralValidation.warnings)} />
          </div>
        )}
      </Section>

      {diffs.some((item) => item.diff) ? (
        <div className="space-y-3">
          <h4 className="px-1 text-sm font-semibold text-fg">
            Patched files <span className="font-normal text-fg-subtle">({diffs.length})</span>
          </h4>
          {diffs.filter((item) => item.diff).map((item, index) => (
            <FileDiff key={`${item.file_path || 'file'}-${index}`} path={item.file_path} diff={item.diff} defaultOpen={diffs.length === 1} />
          ))}
        </div>
      ) : diffText ? (
        <FileDiff path={diffs.length === 1 ? diffs[0].file_path : 'All changes'} diff={diffText} defaultOpen />
      ) : patchChanges.length > 0 ? (
        <Section title="Proposed changes">
          <div className="space-y-2">
            {patchChanges.map((change, index) => (
              <div key={index} className="space-y-2 border-t border-line pt-2.5 first:border-t-0 first:pt-0">
                {typeof change === 'object' && change.operation && (
                  <div className="text-xs font-semibold uppercase text-accent">{change.operation}</div>
                )}
                {typeof change === 'object' && change.old_code && (
                  <div>
                    <div className="mb-1 text-xs text-fg-subtle">Before</div>
                    <pre className="overflow-x-auto rounded border border-danger/30 bg-danger-soft p-2 text-xs leading-relaxed text-fg">{change.old_code}</pre>
                  </div>
                )}
                {typeof change === 'object' && change.new_code && (
                  <div>
                    <div className="mb-1 text-xs text-fg-subtle">After</div>
                    <pre className="overflow-x-auto rounded border border-ok/30 bg-ok-soft p-2 text-xs leading-relaxed text-fg">{change.new_code}</pre>
                  </div>
                )}
              </div>
            ))}
          </div>
        </Section>
      ) : (
        <Section title="Patched files"><div className="text-xs text-fg-subtle">No patched files reported.</div></Section>
      )}
    </div>
  );
}
