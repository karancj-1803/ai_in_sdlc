import React, { useState, useRef, useEffect } from 'react';
import { Terminal, ChevronUp, ChevronDown } from 'lucide-react';

const MIN_LOG_HEIGHT = 140;
const MAX_LOG_HEIGHT = 420;
const COLLAPSED_HEIGHT = 40;

const LiveLogFooter = ({ logs = [] }) => {
  const [isExpanded, setIsExpanded] = useState(false);
  const [panelHeight, setPanelHeight] = useState(210);
  const resizeStartRef = useRef(null);

  useEffect(() => {
    const handlePointerMove = (event) => {
      if (!resizeStartRef.current) return;
      const delta = resizeStartRef.current.startY - event.clientY;
      setPanelHeight(Math.min(MAX_LOG_HEIGHT, Math.max(MIN_LOG_HEIGHT, resizeStartRef.current.startHeight + delta)));
    };
    const handlePointerUp = () => {
      resizeStartRef.current = null;
    };

    window.addEventListener('mousemove', handlePointerMove);
    window.addEventListener('mouseup', handlePointerUp);
    return () => {
      window.removeEventListener('mousemove', handlePointerMove);
      window.removeEventListener('mouseup', handlePointerUp);
    };
  }, []);

  const handleResizeStart = (event) => {
    event.preventDefault();
    resizeStartRef.current = { startY: event.clientY, startHeight: panelHeight };
  };

  const handleResizeKey = (event) => {
    if (event.key === 'ArrowUp') setPanelHeight((h) => Math.min(MAX_LOG_HEIGHT, h + 24));
    if (event.key === 'ArrowDown') setPanelHeight((h) => Math.max(MIN_LOG_HEIGHT, h - 24));
  };

  const lineTone = (log) =>
    log.includes('PASSED') || log.includes('Successfully') ? 'text-ok'
      : log.includes('PAUSED') || log.includes('Mode') ? 'text-warn'
        : 'text-fg-muted';

  const latest = logs.length > 0 ? logs[logs.length - 1] : 'No events yet';

  return (
    <footer
      className="z-20 flex shrink-0 flex-col border-t border-line bg-surface"
      style={{ height: isExpanded ? `${panelHeight + COLLAPSED_HEIGHT}px` : `${COLLAPSED_HEIGHT}px` }}
    >
      {isExpanded && (
        <div
          role="separator"
          aria-orientation="horizontal"
          aria-label="Resize log panel"
          aria-valuenow={panelHeight}
          aria-valuemin={MIN_LOG_HEIGHT}
          aria-valuemax={MAX_LOG_HEIGHT}
          tabIndex={0}
          onMouseDown={handleResizeStart}
          onKeyDown={handleResizeKey}
          className="h-1.5 w-full shrink-0 cursor-row-resize bg-transparent transition-colors hover:bg-accent/20"
        />
      )}

      <button
        type="button"
        onClick={() => setIsExpanded((v) => !v)}
        aria-expanded={isExpanded}
        aria-controls="run-log"
        className="flex h-10 w-full shrink-0 items-center justify-between gap-4 px-4 text-left transition-colors hover:bg-surface-2"
      >
        <span className="flex shrink-0 items-center gap-2">
          <Terminal size={16} className="text-fg-subtle" aria-hidden="true" />
          <span className="text-sm font-medium text-fg">Run log</span>
          <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs tabular-nums text-fg-muted">{logs.length}</span>
        </span>
        <span className="flex min-w-0 items-center gap-2 text-fg-subtle">
          <span className="truncate font-mono text-xs">{latest}</span>
          {isExpanded ? <ChevronDown size={16} aria-hidden="true" /> : <ChevronUp size={16} aria-hidden="true" />}
        </span>
      </button>

      {isExpanded && (
        <div
          id="run-log"
          role="log"
          aria-label="Execution log"
          tabIndex={0}
          className="min-h-0 flex-1 select-text space-y-1 overflow-y-auto border-t border-line bg-bg px-4 py-3 font-mono text-xs"
        >
          {logs.length === 0 ? (
            <div className="text-fg-subtle">No events yet.</div>
          ) : (
            logs.map((log, index) => (
              <div key={index} className="flex items-start gap-2 leading-relaxed">
                <span className="select-none text-fg-subtle" aria-hidden="true">&gt;</span>
                <span className={`break-words ${lineTone(log)}`}>{log}</span>
              </div>
            ))
          )}
        </div>
      )}
    </footer>
  );
};

export default LiveLogFooter;
