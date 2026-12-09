import React, { useMemo } from 'react';
import { API_BASE_URL } from '../config';

const formatText = (value) => {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) return value.length ? value.join(', ') : '—';
  if (typeof value === 'object') return JSON.stringify(value, null, 2);
  return String(value);
};

const DetailRow = ({ label, value }) => (
  <div className="flex flex-col gap-1 rounded-lg border border-slate-200 bg-slate-50 p-2.5 dark:border-slate-800 dark:bg-slate-950/60">
    <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">{label}</div>
    <div className="text-xs break-words whitespace-pre-wrap text-slate-700 dark:text-slate-200">{formatText(value)}</div>
  </div>
);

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
    <div className="space-y-4 text-slate-700 dark:text-slate-200">

      <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
        <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">STP Summary</div>
        <div className="space-y-2 text-xs text-slate-700 dark:text-slate-200">
          <div><span className="font-semibold text-slate-900 dark:text-slate-100">Title:</span> {formatText(title)}</div>
          <div><span className="font-semibold text-slate-900 dark:text-slate-100">Objective:</span> {formatText(objective)}</div>
          <div className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white p-2 dark:border-slate-700 dark:bg-slate-900/60">
            <span className="font-semibold text-slate-900 dark:text-slate-100">Workbook:</span>
            <span className="truncate text-right text-[11px] text-slate-600 dark:text-slate-300">{outputFileName}</span>
          </div>
        </div>

        {workbookUrl && (
          <div className="mt-3 flex gap-2">
            <a
              href={workbookUrl}
              target="_blank"
              rel="noreferrer"
              download
              className="w-full rounded-lg border border-cyan-300 bg-cyan-50 px-2.5 py-2 text-center text-[11px] font-semibold text-cyan-700 hover:bg-cyan-100 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-300 dark:hover:bg-cyan-900/60"
            >
              Download Workbook
            </a>
          </div>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
        <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">Test Case Overview</div>
        {testCases.length > 0 ? (
          <ul className="space-y-2 text-xs text-slate-700 dark:text-slate-200">
            {testCases.slice(0, 6).map((item, index) => (
              <li key={`${item.tc_no || 'tc'}-${index}`} className="rounded-lg border border-slate-200 bg-white p-2 dark:border-slate-700 dark:bg-slate-900/60">
                <div className="font-semibold text-slate-900 dark:text-slate-100">{item.tc_no || `TC-${index + 1}`}</div>
                <div className="mt-1 whitespace-pre-wrap break-words">{formatText(item.description || item.expected_result || 'No description available.')}</div>
              </li>
            ))}
          </ul>
        ) : (
          <div className="text-xs text-slate-500 dark:text-slate-400">No test cases available.</div>
        )}
      </div>

    </div>
  );
}
