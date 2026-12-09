import React from 'react';

// One visual language for every agent panel in the inspector:
// a light-shadow card per group of content, headed by a titled header row with a hairline under it.
// Inside a card, rows are separated by hairlines, never by more boxes.

export const Stack = ({ children, className = '' }) => (
  <div className={`space-y-3 ${className}`}>{children}</div>
);

export const Card = ({ title, action = null, children, className = '' }) => (
  <section className={`rounded-xl border border-line bg-surface p-4 shadow-card ${className}`}>
    {(title || action) && (
      <div className="-mx-4 mb-3 flex items-center justify-between gap-3 border-b border-line px-4 pb-3">
        {title && <h4 className="text-sm font-semibold text-fg">{title}</h4>}
        {action}
      </div>
    )}
    {children}
  </section>
);

// A label above a value, for use inside a FieldGrid or a Card.
export const Field = ({ label, children, mono = false, className = '' }) => (
  <div className={`min-w-0 ${className}`}>
    <dt className="text-xs font-semibold text-fg-muted">{label}</dt>
    <dd className={`mt-1 break-words whitespace-pre-wrap text-sm leading-snug text-fg ${mono ? 'font-mono' : ''}`}>
      {children}
    </dd>
  </div>
);

export const FieldGrid = ({ children, cols = 2 }) => (
  <dl className={`grid gap-x-4 gap-y-3 ${cols === 1 ? 'grid-cols-1' : cols === 3 ? 'grid-cols-3' : cols === 4 ? 'grid-cols-4' : 'grid-cols-2'}`}>
    {children}
  </dl>
);

// Prose block (descriptions, reasons, summaries).
export const Prose = ({ children }) => (
  <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-fg">{children}</p>
);

export const BulletList = ({ items }) => (
  <ul className="space-y-2 text-sm text-fg">
    {items.map((item, index) => (
      <li key={index} className="flex gap-2.5 break-words whitespace-pre-wrap leading-relaxed">
        <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-line-strong" aria-hidden="true" />
        <span>{item}</span>
      </li>
    ))}
  </ul>
);

// Rows inside a card, separated by hairlines.
export const Rows = ({ children }) => <div className="divide-y divide-line">{children}</div>;
export const Row = ({ children, className = '' }) => (
  <div className={`py-3 first:pt-0 last:pb-0 ${className}`}>{children}</div>
);

const TONES = {
  ok: 'bg-ok-soft text-ok',
  warn: 'bg-warn-soft text-warn',
  danger: 'bg-danger-soft text-danger',
  run: 'bg-run-soft text-run',
  neutral: 'bg-surface-2 text-fg-muted'
};

export const Pill = ({ tone = 'neutral', children }) => (
  <span className={`uppercase inline-flex items-center rounded-full px-2 py-0.5 text-xs font-semibold ${TONES[tone] ?? TONES.neutral}`}>
    {children}
  </span>
);

export const Empty = ({ children = '—' }) => <p className="text-sm text-fg-subtle">{children}</p>;

const toItems = (value) => {
  if (Array.isArray(value)) return value.filter((v) => v !== null && v !== undefined && v !== '').map((v) => (typeof v === 'object' ? JSON.stringify(v, null, 2) : String(v)));
  return null;
};

// Turns machine enums (NEEDS_CODE_CHANGE, jira_closure) into readable text. Only a single
// token made of letters, digits and underscores is touched; prose is left alone.
export const humanize = (value) => {
  if (typeof value !== 'string' || !/^[A-Za-z][A-Za-z0-9]*(_[A-Za-z0-9]+)+$/.test(value)) return value;
  const words = value.toLowerCase().split('_').join(' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
};

// Subheading + content. The one way every panel shows a labelled value:
// a list becomes bullets and every body gets a quiet rule on the left so it reads
// as the content of its subheading.
export const Sub = ({ label, value, children, mono = false }) => {
  const items = toItems(value);
  const text = items ? null : (value === null || value === undefined || value === '' ? '—' : (typeof value === 'object' ? JSON.stringify(value, null, 2) : humanize(String(value))));
  // The quiet left rule marks prose and lists as the body of a heading. A short single
  // value (an id, a status) reads fine without it, and the rule would just look like a glitch.
  const isBody = Boolean(items) || Boolean(children) || (text !== null && (text.length > 48 || text.indexOf(String.fromCharCode(10)) !== -1));
  return (
    <div className="min-w-0">
      <div className="text-xs font-semibold text-fg-muted">{label}</div>
      <div className={`mt-1.5 ${isBody ? 'border-l-2 border-line pl-3' : ''}`}>
        {children ?? (items
          ? (items.length ? <BulletList items={items} /> : <Empty />)
          : <p className={`whitespace-pre-wrap break-words text-sm leading-relaxed text-fg ${mono ? 'font-mono' : ''}`}>{text}</p>)}
      </div>
    </div>
  );
};
