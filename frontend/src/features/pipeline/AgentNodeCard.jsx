import PauseBars from './PauseBars';
import React, { memo } from 'react';
import { Handle, Position } from '@xyflow/react';
import ElapsedTimer from '../../components/ElapsedTimer';
import {
  Inbox, FileSearch, Code, GitPullRequest,
  ShieldCheck, ListChecks, PlayCircle, CheckCircle,
  Check, Loader2, X, Minus, Lock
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

// One table drives the tile border, the corner badge and the status line.
// Coral is reserved for the one thing that needs a person: approval.
const SIDE = { left: Position.Left, right: Position.Right };

const STATUS = {
  COMPLETED: { text: 'Done', Badge: Check, tile: 'border-ok/60', badge: 'bg-ok text-surface', line: 'text-ok' },
  RUNNING: { text: 'Running', Badge: Loader2, spin: true, tile: 'border-run anim-ring-run', badge: 'bg-run text-surface', line: 'text-run' },
  PAUSED: { text: 'Needs approval', Badge: PauseBars, tile: 'border-accent-solid anim-ring-wait', badge: 'bg-accent-solid text-on-accent', line: 'text-accent' },
  PAUSED_RUN: { text: 'Paused', Badge: PauseBars, tile: 'border-line-strong', badge: 'bg-surface-2 text-fg-muted', line: 'text-fg-muted' },
  FAILED: { text: 'Failed', Badge: X, tile: 'border-danger', badge: 'bg-danger text-surface', line: 'text-danger' },
  SKIPPED: { text: 'Skipped', Badge: Minus, tile: 'border-dashed border-line-strong', badge: 'bg-fg-subtle text-surface', line: 'text-fg-subtle', dim: true },
  DISABLED: { text: 'Locked', Badge: Lock, tile: 'border-dashed border-line-strong', badge: 'bg-fg-subtle text-surface', line: 'text-fg-subtle', dim: true },
  PENDING: { text: 'Pending', Badge: null, tile: 'border-line-strong', badge: '', line: 'text-fg-muted' }
};

const ORDER = { inbox: 0, 'file-search': 1, code: 2, 'git-pull-request': 3, 'list-checks': 3, 'shield-check': 4, 'play-circle': 5, 'check-circle': 6 };

const AgentNodeCard = memo(({ data }) => {
  const IconComponent = ICON_MAP[data.icon] || Code;
  const status = STATUS[data.status] ? data.status : 'PENDING';
  const { text, Badge, spin, tile, badge, line, dim } = STATUS[status];
  const title = data.label.replace(/ Agent$/, '');
  const handleClass = '!h-2.5 !w-2.5 !border-2 !border-surface !bg-line-strong';

  return (
    <div
      aria-label={`${data.label}: ${text}`}
      title={data.subtitle}
      style={{ '--i': ORDER[data.icon] ?? 0 }}
      className={`anim-node relative flex w-64 items-center gap-3 rounded-2xl border-2 bg-surface p-2.5 ${Badge ? 'pr-12' : 'pr-4'} text-fg shadow-raised transition-[border-color,box-shadow] duration-200 hover:shadow-overlay ${tile}`}
    >
      <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-surface-2">
        <IconComponent size={22} strokeWidth={1.7} aria-hidden="true" />
      </span>

      <div className="min-w-0">
        <div className={`truncate text-sm font-semibold leading-tight ${dim ? 'text-fg-muted' : 'text-fg'} ${status === 'SKIPPED' ? 'line-through decoration-fg-subtle' : ''}`}>{title}</div>
        <div className={`uppercase mt-1 text-xs leading-none ${line}`}>{text}{status === 'RUNNING' && <> <ElapsedTimer /></>}</div>
      </div>

      {Badge && (
        <span key={status} className={`anim-pop absolute inset-y-0 right-3 my-auto flex h-5 w-5 items-center justify-center rounded-full ${badge}`}>
          <Badge size={11} strokeWidth={3} className={spin ? 'animate-spin' : ''} aria-hidden="true" />
        </span>
      )}

      <Handle type="target" position={Position.Top} id={data.targetHandleId || 'target'} className={handleClass} />
      <Handle type="source" position={Position.Bottom} id={data.sourceHandleId || 'source'} className={handleClass} />
      {data.secondarySourceHandleId && (
        <Handle type="source" position={SIDE[data.secondarySourceHandlePosition] ?? Position.Right} id={data.secondarySourceHandleId} className={handleClass} />
      )}
      {data.secondaryTargetHandleId && (
        <Handle type="target" position={SIDE[data.secondaryTargetHandlePosition] ?? Position.Right} id={data.secondaryTargetHandleId} className={handleClass} />
      )}
    </div>
  );
});

export default AgentNodeCard;
