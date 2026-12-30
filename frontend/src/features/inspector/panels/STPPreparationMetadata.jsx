import React, { useEffect, useMemo, useState } from 'react';
import { Card, Sub } from './PanelKit';
import { API_BASE_URL } from '../config';
import AttachmentPreviewModal from './AttachmentPreviewModal';

const formatText = (value) => {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) return value.length ? value.join(', ') : '—';
  if (typeof value === 'object') return JSON.stringify(value, null, 2);
  return String(value);
};

const DetailRow = ({ label, value }) => <Sub label={label} value={value} />;

const normalizeOutputFile = (value) => {
  if (!value) return null;
  if (typeof value !== 'string') return null;

  const trimmed = value.trim();
  if (!trimmed) return null;

  if (/^https?:\/\//i.test(trimmed) || trimmed.startsWith('/')) {
    return trimmed;
  }

  const normalized = trimmed.replace(/\\/g, '/');
  const fileName = normalized.split('/').filter(Boolean).pop();

  if (!fileName) return null;
  return `${API_BASE_URL}/stp-output/${encodeURIComponent(fileName)}`;
};

const EMPTY_CASE = { description: '', precondition: '', steps: '', expected_result: '', priority: 'medium' };
const FIELD = 'w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-fg outline-none placeholder:text-fg-subtle focus:border-accent';

// Test cases the reviewer adds by hand. They are sent when the step is approved: the backend numbers
// them, adds them to the plan and rebuilds the workbook, so STP execution runs them too.
const AddTestCase = ({ cases, onChange, onEditingChange }) => {
  const [isOpen, setIsOpen] = useState(false);
  const [form, setForm] = useState(EMPTY_CASE);

  useEffect(() => {
    onEditingChange?.(isOpen);
    return () => onEditingChange?.(false);
  }, [isOpen, onEditingChange]);

  const set = (key) => (event) => setForm((prev) => ({ ...prev, [key]: event.target.value }));
  const steps = form.steps.split(String.fromCharCode(10)).map((line) => line.trim()).filter(Boolean);
  const isComplete = form.description.trim() && form.expected_result.trim() && steps.length > 0;

  const add = () => {
    onChange([...cases, { ...form, description: form.description.trim(), expected_result: form.expected_result.trim(), precondition: form.precondition.trim(), steps }]);
    setForm(EMPTY_CASE);
    setIsOpen(false);
  };

  return (
    <Card
      title="Add a test case"
      action={!isOpen ? (
        <button type="button" onClick={() => setIsOpen(true)} className="rounded-full border border-line-strong bg-surface px-3 py-1 text-xs font-medium text-fg hover:bg-surface-2">
          Add test case
        </button>
      ) : null}
    >
      {cases.length > 0 && (
        <ul className="mb-3 space-y-2" aria-label="Test cases to add">
          {cases.map((item, index) => (
            <li key={index} className="flex items-start justify-between gap-3 border-t border-line pt-2 text-sm first:border-t-0 first:pt-0">
              <span className="min-w-0 break-words text-fg">{item.description} <span className="text-xs text-fg-subtle">· {item.steps.length} {item.steps.length === 1 ? 'step' : 'steps'} · {item.priority}</span></span>
              <button type="button" onClick={() => onChange(cases.filter((_, i) => i !== index))} className="shrink-0 text-xs font-medium text-danger hover:underline" aria-label={`Remove test case ${item.description}`}>Remove</button>
            </li>
          ))}
        </ul>
      )}
      {!isOpen ? (
        <p className="text-xs leading-5 text-fg-muted" role="status">
          {cases.length
            ? `${cases.length} new ${cases.length === 1 ? 'test case' : 'test cases'} will be added to the plan and workbook when you approve.`
            : 'Cover a case the plan missed. It is added to the plan and workbook when you approve, and STP execution runs it with the others.'}
        </p>
      ) : (
        <div className="space-y-3">
          <p className="text-xs font-medium text-warn" role="status">Unsaved test case. Add it or cancel before approving.</p>
          <div>
            <label htmlFor="tc-description" className="mb-1 block text-xs font-semibold text-fg-muted">What does it test?</label>
            <textarea id="tc-description" rows={2} value={form.description} onChange={set('description')} className={FIELD} placeholder="Login is refused when the password is wrong" />
          </div>
          <div>
            <label htmlFor="tc-precondition" className="mb-1 block text-xs font-semibold text-fg-muted">Precondition (optional)</label>
            <input id="tc-precondition" value={form.precondition} onChange={set('precondition')} className={FIELD} placeholder="A registered user exists" />
          </div>
          <div>
            <label htmlFor="tc-steps" className="mb-1 block text-xs font-semibold text-fg-muted">Steps (one per line)</label>
            <textarea id="tc-steps" rows={4} value={form.steps} onChange={set('steps')} className={FIELD} placeholder="Open the login page, then enter a wrong password, then click Sign in" />
          </div>
          <div>
            <label htmlFor="tc-expected" className="mb-1 block text-xs font-semibold text-fg-muted">Expected result</label>
            <textarea id="tc-expected" rows={2} value={form.expected_result} onChange={set('expected_result')} className={FIELD} placeholder="An error message is shown and the user stays signed out" />
          </div>
          <div>
            <label htmlFor="tc-priority" className="mb-1 block text-xs font-semibold text-fg-muted">Priority</label>
            <select id="tc-priority" value={form.priority} onChange={set('priority')} className={FIELD}>
              {['critical', 'high', 'medium', 'low'].map((level) => <option key={level} value={level}>{level[0].toUpperCase() + level.slice(1)}</option>)}
            </select>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => { setForm(EMPTY_CASE); setIsOpen(false); }} className="rounded-full border border-line-strong bg-surface px-4 py-1.5 text-sm font-medium text-fg hover:bg-surface-2">Cancel</button>
            <button type="button" onClick={add} disabled={!isComplete} className="rounded-full bg-accent-solid px-4 py-1.5 text-sm font-semibold text-on-accent hover:bg-accent-solid-hover disabled:cursor-not-allowed disabled:opacity-60">Add to plan</button>
          </div>
        </div>
      )}
    </Card>
  );
};

export default function STPPreparationMetadata({ data, canEdit = false, newCases = [], onNewCasesChange, onEditingChange }) {
  const payload = data && typeof data === 'object'
    ? (data.stp_plan || data)
    : {};

  const summary = payload.summary || {};
  const metadata = payload.metadata || {};
  const testCases = Array.isArray(payload.test_cases) ? payload.test_cases : [];

  const title = summary.title || metadata.objective || 'System Test Plan';
  const ticketId = payload.ticket_id || metadata.ticket_id || 'N/A';
  const objective = metadata.objective || 'No objective captured.';
  const outputPath = payload.output_path || payload.artifact_path || payload.file_path || null;
  const outputFileName = useMemo(() => {
    if (!outputPath) return 'No workbook generated yet';
    const normalized = typeof outputPath === 'string'
      ? outputPath.split(/\\|\//).filter(Boolean).pop()
      : 'Workbook';
    return normalized || 'Workbook';
  }, [outputPath]);
  const workbookUrl = normalizeOutputFile(outputPath);
  // Only generated .xlsx files can be read for the pop-up; anything else keeps just the download.
  const sheetDataUrl = workbookUrl && /\.xlsx$/i.test(outputFileName)
    ? `${API_BASE_URL}/stp-preview-data/${encodeURIComponent(outputFileName)}`
    : null;
  const [previewing, setPreviewing] = useState(false);

  return (
    <div className="space-y-3 text-fg">

      <Card title="STP summary">
        <div className="space-y-4">
          <Sub label="Title" value={formatText(title)} />
          <Sub label="Objective" value={formatText(objective)} />
          <Sub label="Workbook" value={outputFileName} mono />
        </div>

        {workbookUrl && (
          <div className="mt-3 flex gap-2">
            {sheetDataUrl && (
              <button
                type="button"
                onClick={() => setPreviewing(true)}
                aria-haspopup="dialog"
                className="w-full rounded-full bg-fg px-3 py-2 text-center text-xs font-semibold text-bg hover:opacity-90"
              >
                Preview Workbook
              </button>
            )}
            <a
              href={workbookUrl}
              target="_blank"
              rel="noreferrer"
              download
              className="w-full rounded-full border border-line-strong bg-surface px-3 py-2 text-center text-xs font-semibold text-fg hover:bg-surface-2"
            >
              Download Workbook
            </a>
          </div>
        )}
        {previewing && sheetDataUrl && (
          <AttachmentPreviewModal
            attachment={{
              filename: outputFileName,
              fileType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
              fileSize: '',
              fileUrl: workbookUrl,
              sheetDataUrl,
            }}
            onClose={() => setPreviewing(false)}
          />
        )}
      </Card>

      {canEdit && onNewCasesChange && (
        <AddTestCase cases={newCases} onChange={onNewCasesChange} onEditingChange={onEditingChange} />
      )}

      <Card title="Test case overview">
        {testCases.length > 0 ? (
          <ul className="space-y-3 text-sm text-fg">
            {testCases.slice(0, 6).map((item, index) => (
              <li key={`${item.tc_no || 'tc'}-${index}`} className="border-t border-line pt-2.5 first:border-t-0 first:pt-0">
                <div className="font-semibold text-fg">{item.tc_no || `TC-${index + 1}`}{item.source === 'user' && <span className="ml-2 text-xs font-medium text-accent">Added by you</span>}</div>
                <div className="mt-1 whitespace-pre-wrap break-words">{formatText(item.description || item.expected_result || 'No description available.')}</div>
              </li>
            ))}
          </ul>
        ) : (
          <div className="text-xs text-fg-subtle">No test cases available.</div>
        )}
      </Card>

    </div>
  );
}
