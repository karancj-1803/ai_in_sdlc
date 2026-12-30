import React, { useEffect, useMemo, useState } from 'react';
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

// Lets the reviewer rewrite the replacement code of each proposed change. old_code is shown but
// cannot change, so an edit can never point the patch at different text. The backend checks the
// result again and refuses an edit whose change no longer fits the file.
const PatchEditor = ({ patches, files, savedEdits, onSave, onEditingChange }) => {
  const [isEditing, setIsEditing] = useState(false);
  const [draft, setDraft] = useState({});

  useEffect(() => {
    onEditingChange?.(isEditing);
    return () => onEditingChange?.(false);
  }, [isEditing, onEditingChange]);

  const original = (i, j) => patches[i]?.patch?.changes?.[j]?.new_code ?? '';
  const saved = (i, j) => {
    const edit = (savedEdits || []).find((e) => e.file_path === files[i]);
    return edit?.changes.find((c) => c.index === j)?.new_code;
  };
  const current = (i, j) => draft[`${i}:${j}`] ?? saved(i, j) ?? original(i, j);

  const startEditing = () => { setDraft({}); setIsEditing(true); };
  const save = () => {
    const edits = [];
    patches.forEach((entry, i) => {
      const changes = [];
      (entry?.patch?.changes || []).forEach((_, j) => {
        const value = current(i, j);
        if (value !== original(i, j)) changes.push({ index: j, new_code: value });
      });
      if (changes.length) edits.push({ file_path: files[i], changes });
    });
    onSave(edits);
    setIsEditing(false);
  };
  const hasEmpty = patches.some((entry, i) => (entry?.patch?.changes || []).some((_, j) => !current(i, j).trim()));
  const editedCount = (savedEdits || []).reduce((n, e) => n + e.changes.length, 0);

  return (
    <Section
      title="Edit patch"
      action={!isEditing ? (
        <button type="button" onClick={startEditing} className="rounded-full border border-line-strong bg-surface px-3 py-1 text-xs font-medium text-fg hover:bg-surface-2">
          {editedCount ? 'Edit again' : 'Edit patch'}
        </button>
      ) : null}
    >
      {!isEditing ? (
        <p className="text-xs leading-5 text-fg-muted" role="status">
          {editedCount
            ? `${editedCount} edited ${editedCount === 1 ? 'change' : 'changes'} will be checked and applied when you approve. The diff below refreshes after that.`
            : 'Change the replacement code before it is written to the files. Your edits are checked against the file when you approve.'}
        </p>
      ) : (
        <div className="space-y-4">
          <p className="text-xs font-medium text-warn" role="status">Unsaved edits. Save or cancel before approving.</p>
          {patches.map((entry, i) => (entry?.patch?.changes || []).map((change, j) => (
            <div key={`${i}:${j}`} className="space-y-2 border-t border-line pt-3 first:border-t-0 first:pt-0">
              <div className="break-all font-mono text-xs font-semibold text-fg">{files[i]} <span className="font-normal text-fg-subtle">change {j + 1}</span></div>
              <div>
                <div className="mb-1 text-xs text-fg-subtle">Current code (cannot be changed)</div>
                <pre className="max-h-40 overflow-auto rounded border border-danger/30 bg-danger-soft p-2 font-mono text-xs leading-relaxed text-fg">{change.old_code}</pre>
              </div>
              <div>
                <label htmlFor={`patch-${i}-${j}`} className="mb-1 block text-xs text-fg-subtle">Replacement code</label>
                <textarea
                  id={`patch-${i}-${j}`}
                  value={current(i, j)}
                  onChange={(event) => setDraft((prev) => ({ ...prev, [`${i}:${j}`]: event.target.value }))}
                  rows={Math.min(14, Math.max(4, current(i, j).split(String.fromCharCode(10)).length + 1))}
                  spellCheck={false}
                  className="w-full resize-y rounded-lg border border-line-strong bg-surface px-3 py-2 font-mono text-xs leading-relaxed text-fg outline-none focus:border-accent"
                />
              </div>
            </div>
          )))}
          {hasEmpty && <p className="text-xs text-danger" role="alert">A change cannot have empty replacement code.</p>}
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setIsEditing(false)} className="rounded-full border border-line-strong bg-surface px-4 py-1.5 text-sm font-medium text-fg hover:bg-surface-2">Cancel</button>
            <button type="button" onClick={save} disabled={hasEmpty} className="rounded-full bg-accent-solid px-4 py-1.5 text-sm font-semibold text-on-accent hover:bg-accent-solid-hover disabled:cursor-not-allowed disabled:opacity-60">Save edits</button>
          </div>
        </div>
      )}
    </Section>
  );
};

export default function CodeDevelopmentMetadata({ data, canEdit = false, edits = null, onEditsChange, onEditingChange }) {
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

  // Edits are matched to files by the path shown in the diffs, never by the server's own path.
  const patchEntries = Array.isArray(payload.patches) ? payload.patches : [];
  const displayFiles = patchedFiles.map((item) => (typeof item === 'object' ? item.file_path : null));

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

      {canEdit && onEditsChange && patchEntries.length > 0 && patchEntries.length === displayFiles.length && (
        <PatchEditor patches={patchEntries} files={displayFiles} savedEdits={edits} onSave={onEditsChange} onEditingChange={onEditingChange} />
      )}

      <Section title="Validation">
        <div className="grid grid-cols-2 gap-2">
          <Detail label="Match count" value={validation.match_count ?? '—'} />
          <Detail label="Status" value={payload.status || 'Generated'} />
          <Detail label="Patch source" value={{
            edited: 'Edited by you',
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
