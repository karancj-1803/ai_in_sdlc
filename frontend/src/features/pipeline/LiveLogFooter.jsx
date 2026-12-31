import React, { useState, useRef, useEffect } from 'react';
import { Terminal, ChevronUp, ChevronDown, ArrowDown } from 'lucide-react';
import CopyButton from '../../components/CopyButton';

const MIN_LOG_HEIGHT = 140;
const MAX_LOG_HEIGHT = 420;
const COLLAPSED_HEIGHT = 40;

// The expanded log floats over the canvas instead of resizing it, so opening it never
// squeezes the graph or the inspector. On wide screens it stops short of the inspector.
const LiveLogFooter = ({ logs = [], inspectorOpen = false }) => {
  const [isExpanded, setIsExpanded] = useState(false);
  const [panelHeight, setPanelHeight] = useState(210);
  const resizeStartRef = useRef(null);
  const logRef = useRef(null);
  // Follow new lines while the reader is at the bottom; stop following once they scroll up.
  const [pinned, setPinned] = useState(true);

  useEffect(() => {
    const el = logRef.current;
    if (el && pinned) el.scrollTop = el.scrollHeight;
  }, [logs.length, isExpanded, pinned]);

  const handleLogScroll = (event) => {
    const el = event.currentTarget;
    setPinned(el.scrollHeight - el.scrollTop - el.clientHeight < 24);
  };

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
    log.includes('PASSED') || log.includes('successfully') ? 'text-ok'
      : log.includes('PAUSED') || log.includes('Model busy') ? 'text-warn'
        : 'text-fg-muted';

  const latest = logs.length > 0 ? logs[logs.length - 1] : 'No events yet';

  return (
    <footer
      className="relative z-40 flex shrink-0 flex-col border-t border-line bg-surface"
      style={{ height: `${COLLAPSED_HEIGHT}px` }}
      onKeyDown={(event) => { if (event.key === 'Escape' && isExpanded) setIsExpanded(false); }}
    >
      {/* Always mounted so it can slide both ways. overflow-clip hides it behind the bar
          while closed without giving the page anything to scroll to; the padding leaves room for the shadow. */}
      <div
        inert={!isExpanded}
        className={`pointer-events-none absolute bottom-full left-0 right-0 overflow-clip pt-12 ${inspectorOpen ? 'xl:right-[25.75rem]' : ''}`}
      >
        <div
          className={`relative flex max-h-[40vh] flex-col border-t border-line bg-surface transition-[translate,visibility] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] xl:max-h-[60vh] ${isExpanded ? 'pointer-events-auto visible translate-y-0 shadow-overlay' : 'invisible translate-y-full'}`}
          style={{ height: `${panelHeight}px` }}
        >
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
          <div className="flex shrink-0 items-center justify-end border-b border-line bg-surface px-2 py-0.5">
            <CopyButton text={() => logs.join(String.fromCharCode(10))} label="log" showLabel />
          </div>
          <div
            id="run-log"
            ref={logRef}
            onScroll={handleLogScroll}
            role="log"
            aria-label="Execution log"
            tabIndex={0}
            className="min-h-0 flex-1 select-text space-y-1 overflow-y-auto bg-bg px-4 py-3 font-mono text-xs"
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
          {!pinned && (
            <button
              type="button"
              onClick={() => setPinned(true)}
              className="absolute bottom-3 right-4 inline-flex items-center gap-1.5 rounded-full bg-fg px-3 py-1.5 text-xs font-medium text-bg shadow-raised"
            >
              <ArrowDown size={13} aria-hidden="true" />
              Jump to latest
            </button>
          )}
        </div>
      </div>

      <button
        type="button"
        onClick={() => setIsExpanded((v) => !v)}
        aria-expanded={isExpanded}
        aria-controls="run-log"
        className="flex h-10 w-full shrink-0 items-center justify-between gap-4 px-4 text-left transition-colors hover:bg-surface-2 active:!transform-none"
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
    </footer>
  );
};

export default LiveLogFooter;
