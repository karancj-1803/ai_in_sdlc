import React from 'react';
import { Check, Loader2, Lock, Minus } from 'lucide-react';
import PauseBars from './PauseBars';

// What a node's border, badge and dashed line mean. Collapsed by default so it never
// competes with the graph, but it is one click away for someone who has not seen it.
const ITEMS = [
  { Icon: PauseBars, badge: 'bg-accent-solid text-on-accent', label: 'Needs approval', note: 'A person must review it' },
  { Icon: Loader2, badge: 'bg-run text-surface', label: 'Running', note: 'The agent is working' },
  { Icon: Check, badge: 'bg-ok text-surface', label: 'Done', note: 'Approved and finished' },
  { Icon: Lock, badge: 'bg-fg-subtle text-surface', label: 'Locked', note: 'Waiting on an earlier step' },
  { Icon: Minus, badge: 'bg-fg-subtle text-surface', label: 'Skipped', note: 'Not needed for this ticket' }
];

const Legend = () => (
  <details className="group absolute left-3 top-3 z-10 w-60 rounded-xl border border-line bg-surface shadow-card">
    <summary className="flex cursor-pointer list-none items-center justify-between gap-2 rounded-xl px-3 py-2 text-xs font-semibold text-fg-muted hover:bg-surface-2 hover:text-fg [&::-webkit-details-marker]:hidden">
      What the node states mean
      <span aria-hidden="true" className="transition-transform group-open:rotate-90">&rsaquo;</span>
    </summary>
    <ul className="space-y-2.5 border-t border-line px-3 py-3 text-xs">
      {ITEMS.map(({ Icon, badge, label, note }) => (
        <li key={label} className="flex items-start gap-2.5">
          <span className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full ${badge}`} aria-hidden="true">
            <Icon size={9} strokeWidth={3} />
          </span>
          <span><span className="font-semibold text-fg">{label}.</span> <span className="text-fg-muted">{note}</span></span>
        </li>
      ))}
      <li className="flex items-start gap-2.5 border-t border-line pt-2.5">
        <span className="mt-1.5 h-0 w-4 shrink-0 border-t-2 border-dashed border-line-strong" aria-hidden="true" />
        <span className="text-fg-muted">Dashed line: only runs when code analysis finds a code change.</span>
      </li>
    </ul>
  </details>
);

export default Legend;
