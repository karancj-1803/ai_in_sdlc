import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ExternalLink, FileQuestion, Loader2, X } from 'lucide-react';
import { Pill } from './PanelKit';

const IMAGE_EXT = ['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp', 'avif'];
const TEXT_EXT = ['txt', 'log', 'json', 'csv', 'xml', 'md', 'yml', 'yaml', 'html', 'js', 'ts', 'py', 'java', 'sql', 'ini', 'cfg'];
const VIDEO_EXT = ['mp4', 'webm', 'mov'];
const AUDIO_EXT = ['mp3', 'wav', 'ogg', 'm4a'];
const MAX_TEXT_CHARS = 200000;

const extensionOf = (filename) => {
  const match = /\.([a-z0-9]+)$/i.exec(filename || '');
  return match ? match[1].toLowerCase() : '';
};

// Decide how to show the file from its MIME type, falling back to the extension.
// A workbook is only shown as a sheet when the caller says where to read its rows from.
const kindOf = (filename, fileType, hasSheetData, hasDocumentData) => {
  const mime = String(fileType || '').toLowerCase();
  const ext = extensionOf(filename);
  if (hasSheetData && (mime.includes('spreadsheetml') || ['xlsx', 'xlsm'].includes(ext))) return 'spreadsheet';
  if (hasDocumentData && (mime.includes('wordprocessingml') || ext === 'docx')) return 'document';
  if (mime.startsWith('image/') || IMAGE_EXT.includes(ext)) return 'image';
  if (mime === 'application/pdf' || ext === 'pdf') return 'pdf';
  if (mime.startsWith('video/') || VIDEO_EXT.includes(ext)) return 'video';
  if (mime.startsWith('audio/') || AUDIO_EXT.includes(ext)) return 'audio';
  if (mime.startsWith('text/') || mime.includes('json') || mime.includes('xml') || TEXT_EXT.includes(ext)) return 'text';
  return 'other';
};

const formatBytes = (bytes) => {
  if (!Number.isFinite(bytes)) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10240 ? 1 : 0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
};

const columnLetter = (index) => {
  let n = index + 1;
  let letters = '';
  while (n > 0) {
    const rest = (n - 1) % 26;
    letters = String.fromCharCode(65 + rest) + letters;
    n = Math.floor((n - 1) / 26);
  }
  return letters;
};

const typeLabel = (filename, fileType) => {
  const type = String(fileType || '');
  if (type.includes('spreadsheetml')) return 'Excel workbook (.xlsx)';
  if (type.includes('wordprocessingml')) return 'Word document (.docx)';
  if (type.includes('/')) return type;
  const ext = extensionOf(filename);
  return type && type !== 'file' ? type : (ext ? ext.toUpperCase() : 'File');
};

const Unsupported = ({ message }) => (
  <div className="flex flex-col items-center gap-2 px-6 py-16 text-center text-sm text-fg-muted">
    <FileQuestion size={28} aria-hidden="true" className="text-fg-subtle" />
    <p>{message}</p>
  </div>
);

function TextPreview({ url }) {
  const [state, setState] = useState({ status: 'loading', text: '', truncated: false });

  useEffect(() => {
    const controller = new AbortController();
    fetch(url, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error('bad status');
        return response.text();
      })
      .then((raw) => {
        let text = raw;
        try { text = JSON.stringify(JSON.parse(raw), null, 2); } catch { /* not JSON, show as is */ }
        setState({ status: 'ready', text: text.slice(0, MAX_TEXT_CHARS), truncated: text.length > MAX_TEXT_CHARS });
      })
      .catch((error) => {
        if (error.name !== 'AbortError') setState({ status: 'error', text: '', truncated: false });
      });
    return () => controller.abort();
  }, [url]);

  if (state.status === 'loading') {
    return <div className="flex items-center justify-center gap-2 py-16 text-sm text-fg-muted"><Loader2 size={16} className="animate-spin" aria-hidden="true" />Loading file…</div>;
  }
  if (state.status === 'error') return <Unsupported message="This file couldn't be loaded. Open it in a new tab instead." />;
  return (
    <div>
      <pre className="whitespace-pre-wrap break-words p-4 font-mono text-xs leading-relaxed text-fg">{state.text || 'This file is empty.'}</pre>
      {state.truncated && <p className="border-t border-line px-4 py-2 text-xs text-fg-subtle">Showing the first {MAX_TEXT_CHARS.toLocaleString()} characters.</p>}
    </div>
  );
}

// The workbook as a read-only grid: column letters and row numbers like a spreadsheet,
// merged cells kept, and one tab per sheet along the bottom.
function SheetPreview({ url, onLoaded }) {
  const [state, setState] = useState({ status: 'loading', data: null });
  const [active, setActive] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetch(url, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error('bad status');
        return response.json();
      })
      .then((data) => {
        setState({ status: 'ready', data });
        onLoaded?.(data.size_bytes);
      })
      .catch((error) => {
        if (error.name !== 'AbortError') setState({ status: 'error', data: null });
      });
    return () => controller.abort();
  }, [url, onLoaded]);

  if (state.status === 'loading') {
    return <div className="flex items-center justify-center gap-2 py-16 text-sm text-fg-muted"><Loader2 size={16} className="animate-spin" aria-hidden="true" />Loading workbook…</div>;
  }
  if (state.status === 'error' || !state.data.sheets.length) {
    return <Unsupported message="This workbook couldn't be read. Download it to open it in Excel." />;
  }

  const sheet = state.data.sheets[Math.min(active, state.data.sheets.length - 1)];
  const columns = Math.max(0, ...sheet.rows.map((row) => row.length));
  const spans = new Map();
  const covered = new Set();
  sheet.merges.forEach((merge) => {
    spans.set(`${merge.row}:${merge.col}`, merge);
    for (let r = 0; r < merge.rowspan; r += 1) {
      for (let c = 0; c < merge.colspan; c += 1) {
        if (r || c) covered.add(`${merge.row + r}:${merge.col + c}`);
      }
    }
  });

  return (
    <div className="flex max-h-[70vh] min-h-[14rem] flex-col">
      <div className="min-h-0 flex-1 overflow-auto">
        {sheet.rows.length === 0 ? (
          <Unsupported message="This sheet is empty." />
        ) : (
          <table className="min-w-full border-collapse text-xs text-fg">
            <thead>
              <tr>
                <th className="sticky left-0 top-0 z-20 w-10 border border-line bg-surface-2" />
                {Array.from({ length: columns }, (_, c) => (
                  <th key={c} className="sticky top-0 z-10 border border-line bg-surface-2 px-2 py-1 font-medium text-fg-subtle">{columnLetter(c)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sheet.rows.map((row, r) => (
                <tr key={r}>
                  <th className="sticky left-0 z-10 border border-line bg-surface-2 px-2 py-1 text-right font-normal text-fg-subtle">{r + 1}</th>
                  {Array.from({ length: columns }, (_, c) => {
                    if (covered.has(`${r}:${c}`)) return null;
                    const merge = spans.get(`${r}:${c}`);
                    return (
                      <td
                        key={c}
                        rowSpan={merge?.rowspan}
                        colSpan={merge?.colspan}
                        className="min-w-[6rem] max-w-[24rem] whitespace-pre-wrap break-words border border-line bg-surface px-2 py-1 align-top"
                      >
                        {row[c]}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <div role="tablist" aria-label="Sheets" className="flex shrink-0 items-center gap-1 overflow-x-auto border-t border-line bg-surface px-3 py-2">
        {state.data.sheets.map((item, index) => (
          <button
            key={item.name}
            type="button"
            role="tab"
            aria-selected={item === sheet}
            onClick={() => setActive(index)}
            className={`whitespace-nowrap rounded-md px-3 py-1 text-xs font-medium transition-colors ${item === sheet ? 'bg-fg text-bg' : 'text-fg-muted hover:bg-surface-2 hover:text-fg'}`}
          >
            {item.name}
          </button>
        ))}
        {sheet.truncated && <span className="ml-auto shrink-0 pl-3 text-xs text-fg-subtle">Large sheet: showing the first rows and columns only.</span>}
      </div>
    </div>
  );
}

// A written report: headings, paragraphs, tables and screenshots in the order they appear in the file.
// Screenshots load one by one as they scroll into view.
function DocumentPreview({ url, onLoaded }) {
  const [state, setState] = useState({ status: 'loading', data: null });

  useEffect(() => {
    const controller = new AbortController();
    fetch(url, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error('bad status');
        return response.json();
      })
      .then((data) => {
        setState({ status: 'ready', data });
        onLoaded?.(data.size_bytes);
      })
      .catch((error) => {
        if (error.name !== 'AbortError') setState({ status: 'error', data: null });
      });
    return () => controller.abort();
  }, [url, onLoaded]);

  if (state.status === 'loading') {
    return <div className="flex items-center justify-center gap-2 py-16 text-sm text-fg-muted"><Loader2 size={16} className="animate-spin" aria-hidden="true" />Loading report…</div>;
  }
  if (state.status === 'error' || !state.data.blocks.length) {
    return <Unsupported message="This report couldn't be read. Download it to open it in Word." />;
  }

  const imageBase = url.replace(/\/preview$/, '/image/');

  return (
    <div className="mx-auto max-w-3xl space-y-3 bg-surface p-6 sm:p-8">
      {state.data.blocks.map((block, index) => {
        if (block.type === 'heading') {
          if (block.level === 0) return <h3 key={index} className="pb-2 text-center text-2xl font-semibold text-fg">{block.text}</h3>;
          if (block.level === 1) return <h4 key={index} className="border-b border-line pb-1.5 pt-6 text-lg font-semibold text-fg">{block.text}</h4>;
          return <h5 key={index} className="pt-3 text-sm font-semibold text-fg">{block.text}</h5>;
        }
        if (block.type === 'paragraph') {
          return (
            <p
              key={index}
              className={`whitespace-pre-wrap break-words ${block.center ? 'text-center' : ''} ${block.italic ? 'text-xs italic text-fg-subtle' : 'text-sm text-fg'}`}
            >
              {block.text}
            </p>
          );
        }
        if (block.type === 'table') {
          return (
            <div key={index} className="overflow-x-auto">
              <table className="w-full border-collapse text-sm text-fg">
                <tbody>
                  {block.rows.map((row, r) => (
                    <tr key={r}>
                      {row.map((cell, c) => (
                        <td
                          key={c}
                          className={`border border-line px-2.5 py-1.5 align-top whitespace-pre-wrap break-words ${cell.bold ? 'bg-surface-2 font-semibold' : ''}`}
                        >
                          {cell.tone ? <Pill tone={cell.tone}>{cell.text}</Pill> : cell.text}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }
        if (block.type === 'image') {
          return (
            <img
              key={index}
              src={`${imageBase}${block.index}`}
              alt={`Screenshot ${block.index + 1}`}
              loading="lazy"
              className="mx-auto max-h-[60vh] max-w-full rounded-lg border border-line"
            />
          );
        }
        return null;
      })}
    </div>
  );
}

function Content({ kind, url, filename, sheetDataUrl, documentDataUrl, onSheetLoaded }) {
  const [imageFailed, setImageFailed] = useState(false);

  if (kind === 'image') {
    if (imageFailed) return <Unsupported message="This image couldn't be loaded." />;
    return (
      <div className="flex justify-center p-4">
        <img src={url} alt={filename} onError={() => setImageFailed(true)} className="max-h-[70vh] max-w-full rounded-lg object-contain" />
      </div>
    );
  }
  if (kind === 'pdf') return <iframe src={url} title={filename} className="h-[70vh] w-full border-0 bg-surface" />;
  if (kind === 'video') return <div className="flex justify-center p-4"><video src={url} controls className="max-h-[70vh] max-w-full rounded-lg" /></div>;
  if (kind === 'audio') return <div className="p-6"><audio src={url} controls className="w-full" /></div>;
  if (kind === 'text') return <TextPreview url={url} />;
  if (kind === 'spreadsheet') return <SheetPreview url={sheetDataUrl} onLoaded={onSheetLoaded} />;
  if (kind === 'document') return <DocumentPreview url={documentDataUrl} onLoaded={onSheetLoaded} />;
  return <Unsupported message="This file type can't be previewed here. Open it in a new tab to view or download it." />;
}

// A modal for one attachment: name, type and size up top, the file itself below.
// Esc, the X button and a click on the backdrop all close it, and focus returns to what opened it.
export default function AttachmentPreviewModal({ attachment, onClose }) {
  const closeRef = useRef(null);
  const [sheetBytes, setSheetBytes] = useState(null);
  const { filename, fileType, fileSize, fileUrl, sheetDataUrl, documentDataUrl } = attachment;
  const kind = kindOf(filename, fileType, Boolean(sheetDataUrl), Boolean(documentDataUrl));
  // Workbooks learn their size when the sheets load; other files arrive with one.
  const sizeText = fileSize || (sheetBytes != null ? formatBytes(sheetBytes) : '');

  useEffect(() => {
    const opener = document.activeElement;
    closeRef.current?.focus();
    return () => { if (opener instanceof HTMLElement) opener.focus(); };
  }, []);

  const handleKeyDown = (event) => {
    if (event.key !== 'Escape') return;
    // The inspector behind this closes on Esc too; claim the key so only the modal closes.
    event.preventDefault();
    event.stopPropagation();
    onClose();
  };

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      onKeyDown={handleKeyDown}
      onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="attachment-title"
        className={`flex max-h-[90vh] w-full flex-col overflow-hidden rounded-2xl border border-line bg-surface shadow-overlay ${kind === 'spreadsheet' ? 'max-w-6xl' : 'max-w-4xl'}`}
      >
        <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
          <div className="min-w-0">
            <h2 id="attachment-title" className="truncate text-base font-semibold text-fg">{filename}</h2>
            <p className="mt-1 text-xs text-fg-subtle">
              {typeLabel(filename, fileType)}{sizeText ? ` • ${sizeText}` : ''}
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-1">
            <a
              href={fileUrl}
              target="_blank"
              rel="noreferrer"
              aria-label="Open in a new tab"
              title="Open in a new tab"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-fg-muted transition-colors hover:bg-surface-2 hover:text-fg"
            >
              <ExternalLink size={16} aria-hidden="true" />
            </a>
            <button
              ref={closeRef}
              type="button"
              onClick={onClose}
              aria-label="Close preview"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-fg-muted transition-colors hover:bg-surface-2 hover:text-fg"
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="min-h-0 flex-1 overflow-auto bg-surface-2">
          <Content kind={kind} url={fileUrl} filename={filename} sheetDataUrl={sheetDataUrl} documentDataUrl={documentDataUrl} onSheetLoaded={setSheetBytes} />
        </div>
      </div>
    </div>,
    document.body
  );
}
