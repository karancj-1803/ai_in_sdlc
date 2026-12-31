import PauseBars from './PauseBars';
import ElapsedTimer from '../../components/ElapsedTimer';
import React, { useEffect, useRef } from 'react';
import {
  Inbox, FileSearch, Code, GitPullRequest,
  ShieldCheck, ListChecks, PlayCircle, CheckCircle,
  Check, Loader2, X, Minus, Lock, ChevronRight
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

const STATUS = {
  COMPLETED: { text: 'Done', Badge: Check, tile: 'border-ok/60', badge: 'bg-ok text-surface', line: 'text-ok' },
  RUNNING: { text: 'Running', Badge: Loader2, spin: true, tile: 'border-run', badge: 'bg-run text-surface', line: 'text-run' },
  PAUSED: { text: 'Needs approval', Badge: PauseBars, tile: 'border-accent-solid ring-4 ring-accent-solid/25', badge: 'bg-accent-solid text-on-accent', line: 'text-accent' },
  PAUSED_RUN: { text: 'Paused', Badge: PauseBars, tile: 'border-line-strong', badge: 'bg-surface-2 text-fg-muted', line: 'text-fg-muted' },
  FAILED: { text: 'Failed', Badge: X, tile: 'border-danger', badge: 'bg-danger text-surface', line: 'text-danger' },
  SKIPPED: { text: 'Skipped', Badge: Minus, tile: 'border-dashed border-line-strong', badge: 'bg-fg-subtle text-surface', line: 'text-fg-subtle', dim: true },
  DISABLED: { text: 'Locked', Badge: Lock, tile: 'border-dashed border-line-strong', badge: 'bg-fg-subtle text-surface', line: 'text-fg-subtle', dim: true },
  PENDING: { text: 'Pending', Badge: null, tile: 'border-line-strong', badge: '', line: 'text-fg-muted' }
};

const CONDITIONAL = new Set(['code_development', 'code_review']);

// Phone-sized view of the pipeline: the same nodes and statuses as the graph,
// as a vertical stepper. Tapping a step opens its details.
const PipelineList = ({ nodes, selectedId, onSelect }) => {
  const selectedRef = useRef(null);

  useEffect(() => {
    selectedRef.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [selectedId]);

  return (
    <ol className="dotted-ground h-full select-none overflow-y-auto px-4 py-5" aria-label="Pipeline steps">
      {nodes.map((node, index) => {
        const status = STATUS[node.data.status] ? node.data.status : 'PENDING';
        const { text, Badge, spin, tile, badge, line, dim } = STATUS[status];
        const Icon = ICON_MAP[node.data.icon] || Code;
        const isSelected = selectedId === node.id;
        const conditional = CONDITIONAL.has(node.id);
        const last = index === nodes.length - 1;

        return (
          <li key={node.id} className="relative" ref={isSelected ? selectedRef : null}>
            {!last && (
              <span className="absolute left-[27px] top-14 h-[calc(100%-3.5rem)] w-0.5 bg-line-strong" aria-hidden="true" />
            )}
            <button
              type="button"
              onClick={() => onSelect(node)}
              aria-current={isSelected ? 'step' : undefined}
              className={`relative flex w-full items-center gap-3 rounded-2xl p-1.5 pr-3 text-left transition-colors hover:bg-surface/70 ${isSelected ? 'bg-surface shadow-card' : ''} ${last ? '' : 'mb-4'}`}
            >
              <span className={`relative flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl border-2 bg-surface text-fg shadow-raised ${tile}`}>
                <Icon size={26} strokeWidth={1.6} aria-hidden="true" />
                {Badge && (
                  <span className={`absolute -right-2 -top-2 flex h-5 w-5 items-center justify-center rounded-full border-2 border-bg ${badge}`}>
                    <Badge size={11} strokeWidth={3} className={spin ? 'animate-spin' : ''} aria-hidden="true" />
                  </span>
                )}
              </span>
              <span className="min-w-0 flex-1">
                <span className={`block text-sm font-semibold leading-tight ${dim ? 'text-fg-muted' : 'text-fg'} ${status === 'SKIPPED' ? 'line-through decoration-fg-subtle' : ''}`}>{node.data.label.replace(/ Agent$/, '')}</span>
                <span className={`uppercase mt-1 block text-xs leading-none ${line}`}>{text}{status === 'RUNNING' && <> <ElapsedTimer /></>}</span>
                {conditional && <span className="mt-1 block text-xs text-fg-subtle">Only if code changes</span>}
              </span>
              <ChevronRight size={18} className="shrink-0 text-fg-subtle" aria-hidden="true" />
            </button>
          </li>
        );
      })}
    </ol>
  );
};

export default PipelineList;
