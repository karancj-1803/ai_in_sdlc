import React, { useMemo } from 'react';
import { Sub } from './PanelKit';
import { API_BASE_URL } from '../config';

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

export default function STPPreparationMetadata({ data }) {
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

  return (
    <div className="space-y-3 text-fg">

      <div className="rounded-xl border border-line bg-surface p-4 shadow-card">
        <div className="-mx-4 mb-3 border-b border-line px-4 pb-3 text-sm font-semibold text-fg">STP Summary</div>
        <div className="space-y-4">
          <Sub label="Title" value={formatText(title)} />
          <Sub label="Objective" value={formatText(objective)} />
          <Sub label="Workbook" value={outputFileName} mono />
        </div>

        {workbookUrl && (
          <div className="mt-3 flex gap-2">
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
      </div>

      <div className="rounded-xl border border-line bg-surface p-4 shadow-card">
        <div className="-mx-4 mb-3 border-b border-line px-4 pb-3 text-sm font-semibold text-fg">Test Case Overview</div>
        {testCases.length > 0 ? (
          <ul className="space-y-3 text-sm text-fg">
            {testCases.slice(0, 6).map((item, index) => (
              <li key={`${item.tc_no || 'tc'}-${index}`} className="border-t border-line pt-2.5 first:border-t-0 first:pt-0">
                <div className="font-semibold text-fg">{item.tc_no || `TC-${index + 1}`}</div>
                <div className="mt-1 whitespace-pre-wrap break-words">{formatText(item.description || item.expected_result || 'No description available.')}</div>
              </li>
            ))}
          </ul>
        ) : (
          <div className="text-xs text-fg-subtle">No test cases available.</div>
        )}
      </div>

    </div>
  );
}
