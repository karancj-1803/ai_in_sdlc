import React, { useState } from 'react';
import { Card, Field, FieldGrid, Pill, Rows, Row, Stack, Empty } from '../../../components/PanelKit';
import { API_BASE_URL } from '../../../config';
import AttachmentPreviewModal from '../../../components/AttachmentPreviewModal';

const RESULT_TONE = {
  PASS: ['ok', 'Pass'],
  PASSED: ['ok', 'Pass'],
  FAIL: ['danger', 'Fail'],
  FAILED: ['danger', 'Fail'],
  ERROR: ['warn', 'Error'],
  ERRORED: ['warn', 'Error'],
  SKIP: ['neutral', 'Skipped'],
  SKIPPED: ['neutral', 'Skipped']
};

const toNumber = (value) => (Number.isFinite(Number(value)) ? Number(value) : 0);

const formatDuration = (ms) => {
  const value = toNumber(ms);
  if (!value) return '—';
  return value < 1000 ? `${value} ms` : `${(value / 1000).toFixed(1)} s`;
};

const REPORT_FILE = 'Test_Execution_Report.docx';

// The agent saves the report at <artifacts>/<ticket>/run_<timestamp>/Test_Execution_Report.docx and
// reports that full path. The backend finds the file by ticket and run folder, never by a path.
const reportRoute = (reportPath) => {
  const parts = String(reportPath || '').split(/[\\/]/).filter(Boolean);
  const [ticket, run, file] = parts.slice(-3);
  if (!ticket || file !== REPORT_FILE || !/^run_\d{8}_\d{6}$/.test(run || '')) return null;
  return `${API_BASE_URL}/stp-execution-report/${encodeURIComponent(ticket)}/${run}`;
};

export default function STPExecutionMetadata({ data }) {
  const report = data && typeof data === 'object' ? data : {};
  const [previewing, setPreviewing] = useState(false);
  const reportBase = reportRoute(report.report_path);
  const total = toNumber(report.total_tests);
  const passed = toNumber(report.passed_tests);
  const failed = toNumber(report.failed_tests);
  const errored = toNumber(report.errored_tests);
  const skipped = toNumber(report.skipped_tests);
  const results = Array.isArray(report.test_results) ? report.test_results : [];
  const errorCounts = new Map();
  (Array.isArray(report.errors) ? report.errors : []).filter(Boolean).forEach((message) => {
    const text = String(message);
    errorCounts.set(text, (errorCounts.get(text) ?? 0) + 1);
  });
  const errors = [...errorCounts.entries()];
  const status = String(report.overall_status ?? 'PENDING').replace(/_/g, ' ');
  const allPassed = total > 0 && passed === total;
  const tone = allPassed ? 'ok' : (failed + errored > 0 || /FAIL/i.test(status) ? 'danger' : 'neutral');

  return (
    <Stack>
      <Card title="Execution summary">
        <div className="mb-4 flex items-center justify-between gap-3">
          <p className="text-sm text-fg">{passed} of {total} test scenarios passed</p>
          <Pill tone={tone}>{status}</Pill>
        </div>
        <FieldGrid cols={4}>
          <Field label="Passed">{passed}</Field>
          <Field label="Failed">{failed}</Field>
          <Field label="Errored">{errored}</Field>
          <Field label="Skipped">{skipped}</Field>
        </FieldGrid>
      </Card>

      <Card title="Run details">
        <FieldGrid>
          <Field label="Suite">{report.suite_name || '—'}</Field>
          <Field label="Duration">{formatDuration(report.execution_duration_ms)}</Field>
          <Field label="Target" mono className="col-span-2">{report.base_url || '—'}</Field>
        </FieldGrid>
      </Card>

      {reportBase && (
        <Card title="Execution report">
          <p className="break-all font-mono text-xs text-fg-muted">{REPORT_FILE}</p>
          <div className="mt-3 flex gap-2">
            <button
              type="button"
              onClick={() => setPreviewing(true)}
              aria-haspopup="dialog"
              className="w-full rounded-full bg-fg px-3 py-2 text-center text-xs font-semibold text-bg hover:opacity-90"
            >
              Preview Report
            </button>
            <a
              href={`${reportBase}/download`}
              download
              className="w-full rounded-full border border-line-strong bg-surface px-3 py-2 text-center text-xs font-semibold text-fg hover:bg-surface-2"
            >
              Download Report
            </a>
          </div>
          {previewing && (
            <AttachmentPreviewModal
              attachment={{
                filename: REPORT_FILE,
                fileType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                fileSize: '',
                fileUrl: `${reportBase}/download`,
                documentDataUrl: `${reportBase}/preview`,
              }}
              onClose={() => setPreviewing(false)}
            />
          )}
        </Card>
      )}

      {errors.length > 0 && (
        <Card title="Errors">
          <div role="alert" className="space-y-1.5 text-sm text-danger">
            {errors.map(([message, count]) => (
              <p key={message} className="break-words whitespace-pre-wrap">
                {message}{count > 1 && <span className="uppercase ml-2 text-xs font-semibold">×{count}</span>}
              </p>
            ))}
          </div>
        </Card>
      )}

      <Card title="Test results">
        {results.length === 0 ? (
          <Empty>No test results were recorded.</Empty>
        ) : (
          <Rows>
            {results.map((test, index) => {
              const [rowTone, label] = RESULT_TONE[String(test.status ?? '').toUpperCase()] ?? ['neutral', String(test.status ?? 'Unknown')];
              const detail = test.error || test.error_message || test.message || test.failure_reason;
              return (
                <Row key={test.id ?? index}>
                  <div className="flex items-center justify-between gap-3">
                    <span className="uppercase text-xs text-fg-subtle">{test.id ?? `Test ${index + 1}`}</span>
                    <Pill tone={rowTone}>{label}</Pill>
                  </div>
                  <p className="mt-1.5 break-words text-sm leading-snug text-fg">{test.title ?? test.name ?? '—'}</p>
                  {detail && <p className="mt-1 break-words text-xs leading-relaxed text-fg-muted">{String(detail)}</p>}
                </Row>
              );
            })}
          </Rows>
        )}
      </Card>
    </Stack>
  );
}
