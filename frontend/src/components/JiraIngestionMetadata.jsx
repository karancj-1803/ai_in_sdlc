import React, { useMemo, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { API_BASE_URL } from '../config';

const isPlainObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);

const formatFileSize = (value) => {
  if (value === null || value === undefined || value === '') return '';

  if (typeof value === 'string') {
    const trimmed = value.trim();
    if (!trimmed) return '';
    if (/^[0-9]+(\.[0-9]+)?\s*(B|KB|MB|GB)$/i.test(trimmed)) {
      return trimmed;
    }

    const parsed = Number(trimmed.replace(/[^\d.]/g, ''));
    if (Number.isFinite(parsed)) {
      value = parsed;
    } else {
      return trimmed;
    }
  }

  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return String(value);
  }

  const units = ['B', 'KB', 'MB', 'GB'];
  let size = value;
  let unitIndex = 0;

  while (size >= 1024 && unitIndex < units.length - 1) {
    size /= 1024;
    unitIndex += 1;
  }

  const precision = size >= 100 || unitIndex === 0 ? 0 : 1;
  return `${size.toFixed(precision)} ${units[unitIndex]}`;
};

const normalizeAttachment = (attachment) => {
  if (!isPlainObject(attachment)) return null;

  const filename = attachment.filename || attachment.name || attachment.title || 'Attachment';
  const contentUrl = attachment.download_url || attachment.downloadUrl || attachment.content || attachment.url || attachment.link || '';
  const fileType = attachment.file_type || attachment.mimeType || attachment.type || 'file';
  const fileSize = formatFileSize(attachment.file_size ?? attachment.size ?? '');

  return {
    filename,
    contentUrl,
    fileType,
    fileSize,
  };
};

const formatText = (value) => {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) return value.length ? value.join(', ') : '—';
  if (isPlainObject(value)) return JSON.stringify(value, null, 2);
  return String(value);
};

const DetailRow = ({ label, value }) => (
  <div className="flex flex-col gap-1 rounded-lg border border-slate-200 bg-slate-50 p-2.5 dark:border-slate-800 dark:bg-slate-950/60">
    <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">{label}</div>
    <div className="text-xs text-slate-700 break-words whitespace-pre-wrap dark:text-slate-200">{formatText(value)}</div>
  </div>
);

export default function JiraIngestionMetadata({ data, onUpdateArtifact }) {
  const [expandedAttachment, setExpandedAttachment] = useState(null);
  const [isEditing, setIsEditing] = useState(false);
  const [editedSummary, setEditedSummary] = useState('');
  const [editedDescription, setEditedDescription] = useState('');
  const [editedComments, setEditedComments] = useState('');

  const payload = useMemo(() => {
    if (!data || typeof data !== 'object') {
      return {};
    }

    return data.jira_raw_data || data.jira_data || data;
  }, [data]);

  const normalizeCommentText = (comment) => {
    if (!comment) return '';
    if (typeof comment === 'string') return comment.trim();
    if (isPlainObject(comment)) {
      return formatText(comment.comment || comment.body || comment.text || comment.message || '').trim();
    }
    return formatText(comment).trim();
  };

  const baseURL = API_BASE_URL;
  const ticketId = payload['Ticket Id'] || payload.ticket_id || payload['ticket_id'] || 'N/A';
  const priority = payload.Priority || payload.priority || 'N/A';
  const summary = payload.Summary || payload.summary || 'N/A';
  const status = payload.Status || payload.status || 'N/A';
  const issueType = payload.Type || payload.type || 'N/A';
  const description = payload.Description || payload.description || 'No description provided.';
  const markdownDescription = typeof description === 'string' ? description : JSON.stringify(description, null, 2);

  const rawAttachments = Array.isArray(payload.Attachment || payload.attachments)
    ? payload.Attachment || payload.attachments
    : [];

  const attachments = rawAttachments
    .map(normalizeAttachment)
    .filter(Boolean);

  const commentsRaw = Array.isArray(payload.Comments || payload.comments)
    ? payload.Comments || payload.comments
    : [];

  const comments = commentsRaw.filter(Boolean);

  const syncEditedFields = () => {
    const commentLines = comments
      .map((comment) => normalizeCommentText(comment))
      .filter(Boolean)
      .join('\n\n---\n\n');

    setEditedSummary(typeof summary === 'string' ? summary : formatText(summary));
    setEditedDescription(typeof description === 'string' ? description : formatText(description));
    setEditedComments(commentLines);
  };

  React.useEffect(() => {
    syncEditedFields();
  }, [summary, description, commentsRaw]);

  const handleSaveEdits = () => {
    const cleanedSummary = editedSummary.trim();
    const cleanedDescription = editedDescription.trim();

    const parseComments = (rawText) => {
      if (!rawText || !rawText.trim()) {
        return commentsRaw.length ? commentsRaw : [];
      }

      const blocks = rawText
        .split(/\n\s*---\s*\n|\n{3,}/)
        .map((entry) => entry.trim())
        .filter(Boolean);

      const originalComments = commentsRaw.filter(Boolean);

      return blocks.map((entry, index) => {
        const original = originalComments[index] || originalComments[0] || {};
        const authorName = isPlainObject(original)
          ? (original.author_name || original.author || original.user || 'Unknown user')
          : 'Unknown user';

        return {
          ...original,
          comment: entry,
          body: entry,
          text: entry,
        };
      });
    };

    const nextPayload = {
      ...payload,
      Summary: cleanedSummary || summary,
      Description: cleanedDescription || description,
      Comments: parseComments(editedComments),
    };

    onUpdateArtifact?.(nextPayload);
    setIsEditing(false);
  };

  const renderAttachment = (attachment, index) => {
    if (!attachment) return null;

    const fileUrl = attachment.contentUrl ? (
      attachment.contentUrl.startsWith('http')
        ? attachment.contentUrl
        : `${baseURL}${attachment.contentUrl.startsWith('/') ? attachment.contentUrl : `/${attachment.contentUrl}`}`
    ) : null;

    return (
      <div key={`${attachment.filename}-${index}`} className="rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="truncate text-xs font-medium text-slate-800 dark:text-slate-100">{attachment.filename}</div>
            <div className="mt-1 text-[10px] text-slate-500 dark:text-slate-400">
              {attachment.fileType}{attachment.fileSize ? ` • ${attachment.fileSize}` : ''}
            </div>
          </div>
          {fileUrl && (
            <a
              href={fileUrl}
              target="_blank"
              rel="noreferrer"
              className="shrink-0 rounded-md border border-cyan-300 bg-cyan-50 px-2 py-1 text-[10px] font-medium text-cyan-700 hover:bg-cyan-100 dark:border-cyan-800 dark:bg-cyan-950/50 dark:text-cyan-300  dark:hover:bg-cyan-800/50 transition-all"
            >
              Open
            </a>
          )}
        </div>
      </div>
    );
  };

  const renderComment = (comment, index) => {
    if (!isPlainObject(comment)) {
      return (
        <div key={index} className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700 dark:border-slate-800 dark:bg-slate-950/60 dark:text-slate-300">
          {formatText(comment)}
        </div>
      );
    }

    const author = comment.author_name || comment.author || comment.user || 'Unknown user';
    const body = comment.comment || comment.body || comment.text || 'No comment content.';

    return (
      <div key={index} className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-1.5 dark:border-slate-800 dark:bg-slate-950/60">
        <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">{author}</div>
        <div className="text-xs text-slate-700 whitespace-pre-wrap dark:text-slate-200">{formatText(body)}</div>
      </div>
    );
  };

  return (
    <div className="space-y-4 text-slate-700 dark:text-slate-200">
      <div className="flex justify-end">
        {!isEditing ? (
          <button
            type="button"
            onClick={() => {
              syncEditedFields();
              setIsEditing(true);
            }}
            className="rounded-md border border-cyan-300 bg-cyan-50 px-2 py-1 text-[10px] font-medium text-cyan-700 hover:bg-cyan-100 dark:border-cyan-800 dark:bg-cyan-950/50 dark:text-cyan-300 dark:hover:bg-cyan-800/50 transition-all"
          >
            Edit ticket details
          </button>
        ) : (
          <div className="flex gap-2">
            <button
              type="button"
              onClick={handleSaveEdits}
              className="rounded-md border border-emerald-300 bg-emerald-50 px-2 py-1 text-[10px] font-medium text-emerald-700 hover:bg-emerald-100 dark:border-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-300  dark:hover:bg-emerald-800/50 transition-all"
            >
              Save
            </button>
            <button
              type="button"
              onClick={() => {
                syncEditedFields();
                setIsEditing(false);
              }}
              className="rounded-md border border-slate-300 bg-slate-100 px-2 py-1 text-[10px] font-medium text-slate-700 hover:bg-slate-200 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-600/50 transition-all"
            >
              Cancel
            </button>
          </div>
        )}
      </div>

      <div className="grid grid-cols-2 gap-2">
        <DetailRow label="Ticket ID" value={ticketId} />
        <DetailRow label="Priority" value={priority} />
        <DetailRow label="Status" value={status} />
        <DetailRow label="Type" value={issueType} />
      </div>

      {!isEditing ? (
        <DetailRow label="Summary" value={summary} />
      ) : (
        <label className="block rounded-lg border border-slate-200 bg-slate-50 p-2.5 dark:border-slate-800 dark:bg-slate-950/60">
          <span className="mb-1 block text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">Summary</span>
          <textarea
            value={editedSummary}
            onChange={(event) => setEditedSummary(event.target.value)}
            rows={3}
            className="w-full resize-none rounded-md border border-slate-300 bg-white px-2 py-2 text-xs text-slate-700 outline-none focus:border-cyan-500 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
          />
        </label>
      )}

      {!isEditing ? (
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
          <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">Description</div>
          <div className="markdown-body text-xs text-slate-700 leading-relaxed dark:text-slate-200">
            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              components={{
                p: ({ node, ...props }) => <p className="mb-2 last:mb-0" {...props} />,
                a: ({ node, ...props }) => <a className="text-cyan-600 underline underline-offset-2 hover:text-cyan-500 dark:text-cyan-300 dark:hover:text-cyan-200" target="_blank" rel="noreferrer" {...props} />,
                ul: ({ node, ...props }) => <ul className="mb-2 list-disc space-y-1 pl-5" {...props} />,
                ol: ({ node, ...props }) => <ol className="mb-2 list-decimal space-y-1 pl-5" {...props} />,
                li: ({ node, ...props }) => <li className="text-slate-700 dark:text-slate-200" {...props} />,
                strong: ({ node, ...props }) => <strong className="font-semibold text-slate-900 dark:text-slate-100" {...props} />,
                em: ({ node, ...props }) => <em className="italic text-slate-700 dark:text-slate-200" {...props} />,
                code: ({ className, children, ...props }) => {
                  const isInline = !className || !className.includes('language-');
                  if (isInline) {
                    return <code className="rounded bg-slate-200 px-1 py-0.5 text-[11px] text-cyan-700 dark:bg-slate-800 dark:text-cyan-200" {...props}>{children}</code>;
                  }
                  return <code className={className} {...props}>{children}</code>;
                },
                pre: ({ node, ...props }) => <pre className="mb-2 overflow-x-auto rounded-md border border-slate-200 bg-slate-100 p-2 text-[11px] text-slate-800 dark:border-slate-700 dark:bg-slate-950 dark:text-cyan-100" {...props} />,
                blockquote: ({ node, ...props }) => <blockquote className="mb-2 border-l-2 border-cyan-500 pl-3 text-slate-600 italic dark:text-slate-300" {...props} />,
                h1: ({ node, ...props }) => <h1 className="mb-2 text-sm font-bold text-slate-900 dark:text-slate-100" {...props} />,
                h2: ({ node, ...props }) => <h2 className="mb-2 text-sm font-bold text-slate-900 dark:text-slate-100" {...props} />,
                h3: ({ node, ...props }) => <h3 className="mb-2 text-xs font-bold text-slate-900 dark:text-slate-100" {...props} />,
                hr: ({ node, ...props }) => <hr className="my-3 border-slate-300 dark:border-slate-700" {...props} />,
                table: ({ node, ...props }) => <table className="mb-2 w-full border-collapse text-left text-[11px]" {...props} />,
                th: ({ node, ...props }) => <th className="border border-slate-300 bg-slate-100 px-2 py-1 font-semibold text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100" {...props} />,
                td: ({ node, ...props }) => <td className="border border-slate-300 px-2 py-1 text-slate-700 dark:border-slate-700 dark:text-slate-200" {...props} />,
              }}
            >
              {markdownDescription}
            </ReactMarkdown>
          </div>
        </div>
      ) : (
        <label className="block rounded-lg border border-slate-200 bg-slate-50 p-2.5 dark:border-slate-800 dark:bg-slate-950/60">
          <span className="mb-1 block text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">Description</span>
          <textarea
            value={editedDescription}
            onChange={(event) => setEditedDescription(event.target.value)}
            rows={8}
            className="w-full resize-none rounded-md border border-slate-300 bg-white px-2 py-2 text-xs text-slate-700 outline-none focus:border-cyan-500 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
          />
        </label>
      )}

      {attachments.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60">
          <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">Attachments</div>
          <div className="space-y-2">{attachments.map(renderAttachment)}</div>
        </div>
      )}

      {!isEditing ? (
        comments.length > 0 && (
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/60 ">
            <div className="mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">Comments</div>
            <div className="space-y-2">{comments.map(renderComment)}</div>
          </div>
        )
      ) : (
        <label className="block rounded-lg border border-slate-200 bg-slate-50 p-2.5 dark:border-slate-800 dark:bg-slate-950/60">
          <span className="mb-1 block text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-500">Comments</span>
          <textarea
            value={editedComments}
            onChange={(event) => setEditedComments(event.target.value)}
            rows={8}
            className="w-full resize-none rounded-md border border-slate-300 bg-white px-2 py-2 text-xs text-slate-700 outline-none focus:border-cyan-500 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
          />
        </label>
      )}
    </div>
  );
}
