import React, { useState, useRef, useEffect } from 'react';
import { Terminal, ChevronUp, ChevronDown } from 'lucide-react';

const MIN_LOG_HEIGHT = 140;
const MAX_LOG_HEIGHT = 420;

const LiveLogFooter = ({ logs = [], theme }) => {
  const [isExpanded, setIsExpanded] = useState(false);
  const [panelHeight, setPanelHeight] = useState(210);
  const resizeStartRef = useRef(null);
  const isDark = theme === 'dark';

  useEffect(() => {
    const handlePointerMove = (event) => {
      if (!resizeStartRef.current) return;

      const delta = resizeStartRef.current.startY - event.clientY;
      const nextHeight = Math.min(
        MAX_LOG_HEIGHT,
        Math.max(MIN_LOG_HEIGHT, resizeStartRef.current.startHeight + delta)
      );

      setPanelHeight(nextHeight);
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
    setIsExpanded(true);
    resizeStartRef.current = {
      startY: event.clientY,
      startHeight: panelHeight
    };
  };

  return (
    <footer
      className="border-t transition-all duration-300 ease-out flex flex-col z-20 bg-white border-slate-200 dark:bg-slate-950 dark:border-slate-800"
      style={{ height: isExpanded ? `${panelHeight}px` : '40px' }}
    >
      <div
        onMouseDown={handleResizeStart}
        className="h-2 w-full cursor-row-resize bg-transparent hover:bg-cyan-500/20 transition-colors dark:hover:bg-cyan-500/10"
        aria-label="Resize logs panel"
        title="Drag to resize live log panel"
      />

      <div
        onClick={() => setIsExpanded(!isExpanded)}
        className="h-10 px-4 flex items-center justify-between cursor-pointer hover:bg-slate-100 transition-all duration-300 ease-out dark:hover:bg-slate-900/60"
      >
        <div className="flex items-center gap-2">
          <Terminal className="w-4 h-4 text-cyan-500 dark:text-cyan-400" />
          <span className="text-xs font-semibold text-slate-700 font-mono dark:text-slate-300">Live Agent Execution Logs</span>
          <span className="text-[10px] font-mono text-slate-500 bg-slate-100 px-2 py-0.5 rounded-full border border-slate-200 dark:text-slate-500 dark:bg-slate-900 dark:border-slate-800">
            {logs.length} events
          </span>
        </div>

        <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
          <span className="text-[11px] text-slate-500 font-mono dark:text-slate-500">
            {logs.length > 0 ? logs[logs.length - 1] : 'Ready to start'}
          </span>
          {isExpanded ? <ChevronDown className="w-4 h-4" /> : <ChevronUp className="w-4 h-4" />}
        </div>
      </div>

      {isExpanded && (
        <div className="flex-1 p-3 bg-slate-50 font-mono text-[11px] text-slate-700 overflow-y-auto space-y-1 border-t border-slate-200 transition-all duration-300 ease-out dark:bg-slate-950/90 dark:text-slate-300 dark:border-slate-800/60">
          {logs.length === 0 ? (
            <div className="text-slate-500 italic dark:text-slate-600">No execution logs logged yet...</div>
          ) : (
            logs.map((log, index) => (
              <div key={index} className="leading-tight flex items-start gap-2">
                <span className="text-slate-500 font-bold select-none dark:text-slate-600">&gt;</span>
                <span className={log.includes('PASSED') || log.includes('Successfully') ? 'text-emerald-600 dark:text-emerald-400' : log.includes('PAUSED') || log.includes('Mode') ? 'text-amber-600 dark:text-amber-300' : 'text-slate-700 dark:text-slate-300'}>
                  {log}
                </span>
              </div>
            ))
          )}
        </div>
      )}
    </footer>
  );
};

export default LiveLogFooter;
