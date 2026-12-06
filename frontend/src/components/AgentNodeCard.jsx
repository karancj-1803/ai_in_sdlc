import React, { memo } from 'react';
import { Handle, Position } from '@xyflow/react';
import {
  Inbox, FileSearch, Code, GitPullRequest,
  ShieldCheck, ListChecks, PlayCircle, CheckCircle,
  Clock, Loader2, PauseCircle, XCircle
} from 'lucide-react';

const ICON_MAP = {
  'inbox': Inbox,
  'file-search': FileSearch,
  'code': Code,
  'git-pull-request': GitPullRequest,
  'shield-check': ShieldCheck,
  'list-checks': ListChecks,
  'play-circle': PlayCircle,
  'check-circle': CheckCircle
};

const AgentNodeCard = memo(({ data, selected }) => {
  const IconComponent = ICON_MAP[data.icon] || Code;
  const status = data.status || 'PENDING';

  const getStatusBadge = () => {
    switch (status) {
      case 'COMPLETED':
        return (
          <span className="flex items-center gap-1 text-[10px] font-semibold text-emerald-600 bg-emerald-100 border border-emerald-200 px-2 py-0.5 rounded-full dark:text-emerald-400 dark:bg-emerald-950/80 dark:border-emerald-800/60">
            <CheckCircle className="w-3 h-3 text-emerald-500 dark:text-emerald-400" /> Done
          </span>
        );
      case 'RUNNING':
        return (
          <span className="flex items-center gap-1 text-[10px] font-semibold text-sky-600 bg-sky-100 border border-sky-200 px-2 py-0.5 rounded-full animate-pulse dark:text-sky-400 dark:bg-sky-950/80 dark:border-sky-800/60">
            <Loader2 className="w-3 h-3 animate-spin text-sky-500 dark:text-sky-400" /> Running
          </span>
        );
      case 'PAUSED':
        return (
          <span className="flex items-center gap-1 text-[10px] font-semibold text-amber-600 bg-amber-100 border border-amber-200 px-2 py-0.5 rounded-full animate-pulse shadow-md shadow-amber-200 dark:text-amber-300 dark:bg-amber-950/90 dark:border-amber-600/80 dark:shadow-amber-900/50">
            <PauseCircle className="w-3 h-3 text-amber-500 dark:text-amber-300" /> HITL Action
          </span>
        );
      case 'FAILED':
        return (
          <span className="flex items-center gap-1 text-[10px] font-semibold text-rose-600 bg-rose-100 border border-rose-200 px-2 py-0.5 rounded-full dark:text-rose-400 dark:bg-rose-950/80 dark:border-rose-800/60">
            <XCircle className="w-3 h-3" /> Failed
          </span>
        );
      case 'SKIPPED':
        return (
          <span className="flex items-center gap-1 text-[10px] font-semibold text-slate-500 bg-slate-200 border border-slate-300 px-2 py-0.5 rounded-full dark:text-slate-400 dark:bg-slate-800/80 dark:border-slate-700">
            Skipped
          </span>
        );
      case 'DISABLED':
        return (
          <span className="flex items-center gap-1 text-[10px] font-medium text-slate-500 bg-slate-200 border border-slate-300 px-2 py-0.5 rounded-full dark:text-slate-400 dark:bg-slate-900 dark:border-slate-800">
            <Clock className="w-3 h-3" /> Locked
          </span>
        );
      default:
        return (
          <span className="flex items-center gap-1 text-[10px] font-medium text-slate-500 bg-slate-200 border border-slate-300 px-2 py-0.5 rounded-full dark:text-slate-400 dark:bg-slate-900 dark:border-slate-800">
            <Clock className="w-3 h-3" /> Pending
          </span>
        );
    }
  };

  const getBorderColor = () => {
    if (status === 'PAUSED') return 'border-amber-500 shadow-lg shadow-amber-200/80 ring-2 ring-amber-500/30 dark:shadow-amber-900/50';
    if (status === 'FAILED') return 'border-rose-500/70 shadow-md shadow-rose-200/60 ring-2 ring-rose-500/20 dark:shadow-rose-950/40';
    if (status === 'RUNNING') return 'border-sky-400 shadow-md shadow-sky-500/10 ring-2 ring-sky-500/20';
    if (status === 'COMPLETED') return 'border-emerald-500/60 shadow-sm shadow-emerald-200 dark:shadow-emerald-950/30';
    if (status === 'DISABLED') return 'border-slate-300 bg-slate-100/70 opacity-70 dark:border-slate-700 dark:bg-slate-900/70';
    if (selected) return 'border-cyan-400 shadow-lg shadow-cyan-500/10 ring-2 ring-cyan-500/30';
    return 'border-slate-200 hover:border-slate-300 shadow-sm dark:border-slate-800 dark:hover:border-slate-700';
  };

  const sourcePosition = data.sourceHandlePosition === 'right' ? Position.Right : Position.Bottom;
  const targetPosition = data.targetHandlePosition === 'left' ? Position.Left : Position.Top;
  const sourceHandleId = data.sourceHandleId || 'source';
  const targetHandleId = data.targetHandleId || 'target';
  const secondarySourceHandleId = data.secondarySourceHandleId;
  const secondarySourceHandlePosition = data.secondarySourceHandlePosition === 'left' ? Position.Left : Position.Right;
  const secondaryTargetHandleId = data.secondaryTargetHandleId;
  const secondaryTargetHandlePosition = data.secondaryTargetHandlePosition === 'left' ? Position.Left : Position.Right;

  return (
    <div className={`relative w-72 bg-white/95 backdrop-blur-md border rounded-xl p-3.5 shadow-md transition-all duration-300 ease-out hover:-translate-y-0.5 dark:bg-slate-900/95 ${getBorderColor()}`}>
      <Handle type="target" position={targetPosition} id={targetHandleId} className="!w-3.5 !h-3.5 !bg-slate-400 !border-2 !border-white dark:!bg-slate-700 dark:!border-slate-950" />
      {secondaryTargetHandleId && (
        <Handle
          type="target"
          position={secondaryTargetHandlePosition}
          id={secondaryTargetHandleId}
          className="!w-3.5 !h-3.5 !bg-slate-400 !border-2 !border-white dark:!bg-slate-700 dark:!border-slate-950"
        />
      )}

      <div className="flex items-center justify-between gap-2 mb-2 pb-2 border-b border-slate-200/80 dark:border-slate-800/80">
        <div className="flex items-center gap-2">
          <div className="p-1.5 rounded-lg bg-slate-100 text-cyan-600 border border-slate-200 shadow-inner dark:bg-slate-800/90 dark:text-cyan-400 dark:border-slate-700/60">
            <IconComponent className="w-4 h-4" />
          </div>
          <span className="text-xs font-bold text-slate-800 tracking-wide truncate max-w-[140px] dark:text-slate-200">
            {data.label}
          </span>
        </div>
        {getStatusBadge()}
      </div>

      <div className="text-[11px] text-slate-600 leading-snug font-mono dark:text-slate-400">
        {status === 'RUNNING' ? (
          <div className="flex items-center gap-1.5 text-sky-600 dark:text-sky-300">
            <span className="inline-block h-2 w-2 rounded-full bg-sky-500 animate-pulse" />
            <span>Running now</span>
          </div>
        ) : status === 'FAILED' ? (
          <div className="text-rose-600 dark:text-rose-300">No patch produced. Click to see why.</div>
        ) : status === 'DISABLED' ? (
          <div className="text-slate-400 dark:text-slate-500">Waiting for the previous step to unlock this route</div>
        ) : (
          data.subtitle || 'Click node to inspect artifact & HITL payload'
        )}
      </div>

      <Handle type="source" position={sourcePosition} id={sourceHandleId} className="!w-3.5 !h-3.5 !bg-cyan-500 !border-2 !border-white dark:!border-slate-950" />
      {secondarySourceHandleId && (
        <Handle
          type="source"
          position={secondarySourceHandlePosition}
          id={secondarySourceHandleId}
          className="!w-3.5 !h-3.5 !bg-cyan-500 !border-2 !border-white dark:!border-slate-950"
        />
      )}
    </div>
  );
});

export default AgentNodeCard;
