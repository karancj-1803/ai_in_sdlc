import React, { useEffect, useId, useRef, useState } from 'react';
import { Check, ChevronDown } from 'lucide-react';

// A dropdown drawn from the theme tokens. The native <select> popup ignores the app's colours,
// radius and fonts, so this one is a combobox (button) plus listbox the app fully controls.
// Keyboard: Arrow keys move, Enter or Space picks, Escape closes, Home/End jump, typing a
// letter jumps to the next option that starts with it.
export default function ThemedSelect({ label, value, options, onChange }) {
  const uid = useId();
  const labelId = `${uid}-label`;
  const listId = `${uid}-list`;
  const rootRef = useRef(null);
  const [open, setOpen] = useState(false);
  const selectedIndex = Math.max(0, options.findIndex((option) => option.value === value));
  const [active, setActive] = useState(selectedIndex);

  useEffect(() => {
    if (!open) return undefined;
    const close = (event) => { if (!rootRef.current?.contains(event.target)) setOpen(false); };
    document.addEventListener('pointerdown', close);
    return () => document.removeEventListener('pointerdown', close);
  }, [open]);

  const openList = () => { setActive(selectedIndex); setOpen(true); };
  const pick = (index) => { onChange(options[index].value); setOpen(false); };

  const handleKeyDown = (event) => {
    const last = options.length - 1;
    if (event.key === 'Escape') {
      if (open) { event.preventDefault(); event.stopPropagation(); setOpen(false); }
      return;
    }
    if (event.key === 'Tab') { setOpen(false); return; }
    if (['ArrowDown', 'ArrowUp', 'Home', 'End', 'Enter', ' '].includes(event.key)) event.preventDefault();
    if (!open) {
      if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(event.key)) openList();
      return;
    }
    if (event.key === 'ArrowDown') setActive((i) => Math.min(last, i + 1));
    else if (event.key === 'ArrowUp') setActive((i) => Math.max(0, i - 1));
    else if (event.key === 'Home') setActive(0);
    else if (event.key === 'End') setActive(last);
    else if (event.key === 'Enter' || event.key === ' ') pick(active);
    else if (event.key.length === 1) {
      const start = options.findIndex((option, i) => i > active && option.label.toLowerCase().startsWith(event.key.toLowerCase()));
      const found = start >= 0 ? start : options.findIndex((option) => option.label.toLowerCase().startsWith(event.key.toLowerCase()));
      if (found >= 0) setActive(found);
    }
  };

  const current = options[selectedIndex];

  return (
    <div ref={rootRef} className="relative">
      <span id={labelId} className="mb-1.5 block text-xs font-semibold text-fg-muted">{label}</span>
      <button
        type="button"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-labelledby={labelId}
        aria-activedescendant={open ? `${uid}-opt-${active}` : undefined}
        onClick={() => (open ? setOpen(false) : openList())}
        onKeyDown={handleKeyDown}
        className={`flex h-10 w-full items-center justify-between gap-2 rounded-lg border bg-surface px-3 text-left text-sm text-fg outline-none transition-colors ${open ? 'border-accent shadow-[0_0_0_3px_var(--accent-soft)]' : 'border-line-strong hover:border-fg-subtle focus-visible:border-accent focus-visible:shadow-[0_0_0_3px_var(--accent-soft)]'}`}
      >
        <span className="truncate">{current?.label}</span>
        <ChevronDown size={16} aria-hidden="true" className={`shrink-0 text-fg-muted transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <ul
          id={listId}
          role="listbox"
          aria-labelledby={labelId}
          className="absolute left-0 right-0 top-full z-30 mt-1.5 max-h-56 overflow-auto rounded-xl border border-line-strong bg-surface p-1 shadow-overlay"
        >
          {options.map((option, index) => (
            <li
              key={option.value}
              id={`${uid}-opt-${index}`}
              role="option"
              aria-selected={option.value === value}
              onPointerEnter={() => setActive(index)}
              onClick={() => pick(index)}
              className={`flex cursor-pointer items-center justify-between gap-2 rounded-lg px-3 py-2 text-sm text-fg ${index === active ? 'bg-surface-2' : ''}`}
            >
              <span className="truncate">{option.label}</span>
              {option.value === value && <Check size={14} aria-hidden="true" className="shrink-0 text-accent" />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
