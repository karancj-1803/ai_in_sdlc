import React, { useEffect, useRef, useState } from 'react';
import { Copy, Check } from 'lucide-react';

const writeToClipboard = async (text) => {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  // Fallback for non-secure contexts, where the async clipboard API is unavailable.
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  document.body.appendChild(area);
  area.select();
  document.execCommand('copy');
  area.remove();
};

// Icon button that copies `text` and confirms in place. `label` names what is copied.
const CopyButton = ({ text, label, shortLabel, className = '', showLabel = false }) => {
  const [copied, setCopied] = useState(false);
  const timer = useRef(null);

  useEffect(() => () => clearTimeout(timer.current), []);

  const handleCopy = async (event) => {
    event.stopPropagation();
    try {
      await writeToClipboard(typeof text === 'function' ? text() : text);
      setCopied(true);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setCopied(false), 1500);
    } catch (err) {
      console.error('Copy failed:', err);
    }
  };

  return (
    <button
      type="button"
      onClick={handleCopy}
      title={`Copy ${label}`}
      aria-label={`Copy ${label}`}
      className={`inline-flex shrink-0 items-center gap-1.5 rounded-md px-1.5 py-1 text-xs font-medium text-fg-muted transition-colors hover:bg-surface-2 hover:text-fg ${showLabel ? 'border border-line-strong px-2' : ''} ${className}`}
    >
      {copied ? <Check size={13} className="text-ok" aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
      {showLabel && <span>{copied ? 'Copied' : `Copy${shortLabel ? ` ${shortLabel}` : ''}`}</span>}
      <span role="status" className="sr-only">{copied ? `${label} copied` : ''}</span>
    </button>
  );
};

export default CopyButton;
