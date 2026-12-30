import React, { useEffect, useMemo, useState } from 'react';
import { Card, Sub } from './PanelKit';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { API_BASE_URL } from '../config';
import AttachmentPreviewModal from './AttachmentPreviewModal';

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

const DetailRow = ({ label, value }) => <Sub label={label} value={value} />;

export default function JiraIngestionMetadata({ data, onUpdateArtifact, onEditingChange }) {
  const [expandedAttachment, setExpandedAttachment] = useState(null);
  const [isEditing, setIsEditing] = useState(false);
  const [editedSummary, setEditedSummary] = useState('');
  const [editedDescription, setEditedDescription] = useState('');
  const [editedComments, setEditedComments] = useState('');

  // Tell the inspector while a draft is open so Approve can't ship the saved copy over it.
  useEffect(() => {
    onEditingChange?.(isEditing);
    return () => onEditingChange?.(false);
  }, [isEditing, onEditingChange]);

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
      <div key={`${attachment.filename}-${index}`} className="border-t border-line pt-3 first:border-t-0 first:pt-0">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="truncate text-xs font-medium text-fg">{attachment.filename}</div>
            <div className="mt-1 text-xs text-fg-subtle">
              {attachment.fileType}{attachment.fileSize ? ` • ${attachment.fileSize}` : ''}
            </div>
          </div>
          {fileUrl && (
            <button
              type="button"
              onClick={() => setExpandedAttachment({ ...attachment, fileUrl })}
              aria-haspopup="dialog"
              aria-label={`Preview ${attachment.filename}`}
              className="shrink-0 rounded-full border border-line-strong bg-surface px-3 py-1 text-xs font-medium text-fg hover:bg-surface-2"
            >
              Preview
            </button>
          )}
        </div>
      </div>
    );
  };

  const renderComment = (comment, index) => {
    if (!isPlainObject(comment)) {
      return (
        <div key={index} className="border-t border-line pt-3 text-sm text-fg first:border-t-0 first:pt-0">
          {formatText(comment)}
        </div>
      );
    }

    const author = comment.author_name || comment.author || comment.user || 'Unknown user';
    const body = comment.comment || comment.body || comment.text || 'No comment content.';

    return (
      <div key={index} className="space-y-1.5 border-t border-line pt-3 first:border-t-0 first:pt-0">
        <div className="text-xs font-semibold uppercase text-fg-subtle">{author}</div>
        <div className="text-sm text-fg whitespace-pre-wrap">{formatText(body)}</div>
      </div>
    );
  };

  return (
    <div className="space-y-3 text-fg">
      <div className={`-mx-1 flex min-h-9 items-center justify-between gap-2 px-1 py-1 `}>
        <span className="text-xs font-medium text-warn" role="status">{isEditing ? 'Unsaved edits. Save or cancel before approving.' : ''}</span>
        {!isEditing ? (
          <button
            type="button"
            onClick={() => {
              syncEditedFields();
              setIsEditing(true);
            }}
            className="rounded-full border border-line-strong bg-surface px-3 py-1 text-xs font-medium text-fg hover:bg-surface-2"
          >
            Edit ticket details
          </button>
        ) : (
          <div className="flex gap-2">
            <button
              type="button"
              onClick={handleSaveEdits}
              className="rounded-full bg-fg px-3 py-1 text-xs font-medium text-bg hover:opacity-90"
            >
              Save
            </button>
            <button
              type="button"
              onClick={() => {
                syncEditedFields();
                setIsEditing(false);
              }}
              className="rounded-full border border-line-strong bg-surface px-3 py-1 text-xs font-medium text-fg hover:bg-surface-2"
            >
              Cancel
            </button>
          </div>
        )}
      </div>

      <Card title="Details">
        <div className="grid grid-cols-2 gap-x-4 gap-y-3">
          <DetailRow label="Ticket ID" value={ticketId} />
          <DetailRow label="Priority" value={priority} />
          <DetailRow label="Status" value={status} />
          <DetailRow label="Type" value={issueType} />
          <div className="col-span-2">
            {!isEditing ? (
              <DetailRow label="Summary" value={summary} />
            ) : (
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-fg-muted">Summary</span>
                <textarea
                  value={editedSummary}
                  onChange={(event) => setEditedSummary(event.target.value)}
                  rows={3}
                  className="w-full resize-y rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-fg outline-none focus:border-accent"
                />
              </label>
            )}
          </div>
        </div>
      </Card>

      {!isEditing ? (
        <Card title="Description">
          <div className="markdown-body text-sm text-fg leading-relaxed">
            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              components={{
                p: ({ node, ...props }) => <p className="mb-2 last:mb-0" {...props} />,
                a: ({ node, ...props }) => <a className="text-accent underline underline-offset-2 hover:text-accent" target="_blank" rel="noreferrer" {...props} />,
                ul: ({ node, ...props }) => <ul className="mb-2 list-disc space-y-1 pl-5" {...props} />,
                ol: ({ node, ...props }) => <ol className="mb-2 list-decimal space-y-1 pl-5" {...props} />,
                li: ({ node, ...props }) => <li className="text-fg" {...props} />,
                strong: ({ node, ...props }) => <strong className="font-semibold text-fg" {...props} />,
                em: ({ node, ...props }) => <em className="italic text-fg" {...props} />,
                code: ({ className, children, ...props }) => {
                  const isInline = !className || !className.includes('language-');
                  if (isInline) {
                    return <code className="rounded bg-surface-2 px-1 py-0.5 text-xs text-accent" {...props}>{children}</code>;
                  }
                  return <code className={className} {...props}>{children}</code>;
                },
                pre: ({ node, ...props }) => <pre className="mb-2 overflow-x-auto rounded-md border border-line bg-surface-2 p-2 text-xs text-fg" {...props} />,
                blockquote: ({ node, ...props }) => <blockquote className="mb-2 border-l-2 border-accent/30 pl-3 text-fg-muted italic" {...props} />,
                h1: ({ node, ...props }) => <h1 className="mb-2 text-sm font-bold text-fg" {...props} />,
                h2: ({ node, ...props }) => <h2 className="mb-2 text-sm font-bold text-fg" {...props} />,
                h3: ({ node, ...props }) => <h3 className="mb-2 text-xs font-bold text-fg" {...props} />,
                hr: ({ node, ...props }) => <hr className="my-3 border-line-strong" {...props} />,
                table: ({ node, ...props }) => <table className="mb-2 w-full border-collapse text-left text-xs" {...props} />,
                th: ({ node, ...props }) => <th className="border border-line-strong bg-surface-2 px-2 py-1 font-semibold text-fg" {...props} />,
                td: ({ node, ...props }) => <td className="border border-line-strong px-2 py-1 text-fg" {...props} />,
              }}
            >
              {markdownDescription}
            </ReactMarkdown>
          </div>
        </Card>
      ) : (
        <label className="block rounded-xl border border-line bg-surface p-4 shadow-card">
          <span className="mb-1 block text-xs font-medium text-fg-muted">Description</span>
          <textarea
            value={editedDescription}
            onChange={(event) => setEditedDescription(event.target.value)}
            rows={8}
            className="w-full resize-y rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-fg outline-none focus:border-accent"
          />
        </label>
      )}

      {attachments.length > 0 && (
        <Card title="Attachments">
          <div className="space-y-2">{attachments.map(renderAttachment)}</div>
          {expandedAttachment && (
            <AttachmentPreviewModal attachment={expandedAttachment} onClose={() => setExpandedAttachment(null)} />
          )}
        </Card>
      )}

      {!isEditing ? (
        comments.length > 0 && (
          <Card title="Comments">
            <div className="space-y-2">{comments.map(renderComment)}</div>
          </Card>
        )
      ) : (
        <label className="block rounded-xl border border-line bg-surface p-4 shadow-card">
          <span className="mb-1 block text-xs font-medium text-fg-muted">Comments</span>
          <textarea
            value={editedComments}
            onChange={(event) => setEditedComments(event.target.value)}
            rows={8}
            className="w-full resize-y rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-fg outline-none focus:border-accent"
          />
        </label>
      )}
    </div>
  );
}
