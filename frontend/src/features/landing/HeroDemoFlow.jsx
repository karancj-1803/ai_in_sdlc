import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  Inbox, FileSearch, Code, GitPullRequest, ShieldCheck, ListChecks,
  PlayCircle, CheckCircle, Check, Loader2
} from 'lucide-react';
import PauseBars from '../pipeline/PauseBars';

// A looping, silent sample run of the eight agents for the landing hero.
// Each agent runs for one second, then waits one second for approval, so the loop is 16 seconds.
// The two code branches run one after the other to keep that timing.
// `id` matches the agent's section in LandingStory, which is where a click takes you.
const AGENTS = [
  { id: 'jira_ingestion', full: 'Jira ingestion agent', role: 'Pulls the ticket out of Jira', Icon: Inbox },
  { id: 'jira_analysis', full: 'Jira analysis agent', role: 'Finds the likely cause and a fix', Icon: FileSearch },
  { id: 'code_analysis', full: 'Code analysis agent', role: 'Locates the code behind the problem', Icon: Code },
  { id: 'code_development', full: 'Code development agent', role: 'Writes a patch for you to read', Icon: GitPullRequest },
  { id: 'code_review', full: 'Code review agent', role: 'Reviews the patch like a teammate', Icon: ShieldCheck },
  { id: 'stp_preparation', full: 'STP preparation agent', role: 'Writes the system test plan', Icon: ListChecks },
  { id: 'stp_execution', full: 'STP execution agent', role: 'Runs the tests and shows the result', Icon: PlayCircle },
  { id: 'jira_closure', full: 'Jira closure agent', role: 'Wraps up the ticket once you confirm', Icon: CheckCircle }
];

const PHASES = AGENTS.length * 2; // 16 one-second phases
const PHASE_MS = 1000;
const STILL_PHASE = 5; // Code Analysis waiting for approval, shown when motion is reduced

// Centre points in each layout's own coordinate space; `edges` are [source agent, path].
// The two code branches form a lens: the patch and its review on one side, the test plan on the other.
const LAYOUTS = {
  vertical: {
    w: 320, h: 550, size: 44, max: 'none',
    // Which side each agent's tooltip opens on, so it never sits on top of a neighbouring agent.
    tips: ['top', 'right', 'right', 'left', 'left', 'right', 'right', 'bottom'],
    pos: [[160, 26], [160, 102], [160, 178], [46, 268], [46, 352], [274, 310], [160, 444], [160, 522]],
    // Straight runs with rounded corners, so the two branches split and merge on a clean rail.
    // The branches sit wide of the spine and mirror each other.
    edges: [
      [0, 'M160 48 V80'], [1, 'M160 124 V156'],
      [2, 'M160 200 V218 Q160 232 146 232 H60 Q46 232 46 246'],
      [2, 'M160 200 V218 Q160 232 174 232 H260 Q274 232 274 246 V288'],
      [3, 'M46 290 V330'],
      [4, 'M46 374 V390 Q46 404 60 404 H146 Q160 404 160 418 V422'],
      [5, 'M274 332 V390 Q274 404 260 404 H174 Q160 404 160 418 V422'],
      [6, 'M160 466 V500']
    ]
  },
  horizontal: {
    w: 390, h: 150, size: 36, max: 520,
    tips: ['top', 'top', 'top', 'top', 'top', 'top', 'top', 'top'],
    pos: [[22, 75], [72, 75], [122, 75], [192, 28], [248, 28], [220, 122], [322, 75], [370, 75]],
    edges: [
      [0, 'M40 75 H54'], [1, 'M90 75 H104'],
      [2, 'M140 75 H144 Q156 75 156 63 V40 Q156 28 168 28 H174'],
      [2, 'M140 75 H144 Q156 75 156 87 V110 Q156 122 168 122 H202'],
      [3, 'M210 28 H230'],
      [4, 'M266 28 H270 Q282 28 282 40 V63 Q282 75 294 75 H304'],
      [5, 'M238 122 H270 Q282 122 282 110 V87 Q282 75 294 75'],
      [6, 'M340 75 H352']
    ]
  }
};

const stateOf = (index, phase) => {
  const turn = Math.floor(phase / 2);
  if (index < turn) return 'ok';
  if (index > turn) return 'pending';
  return phase % 2 === 0 ? 'run' : 'wait';
};

const STATUS_TEXT = { pending: 'Not started', run: 'Running', wait: 'Needs your approval', ok: 'Approved' };

const NODE = {
  pending: 'border-line-strong text-fg-subtle',
  run: 'border-run bg-run-soft text-fg',
  wait: 'border-accent-solid bg-accent-soft text-fg',
  ok: 'border-ok/60 bg-ok-soft text-ok'
};

const BADGE = {
  run: { cls: 'bg-run text-surface', node: <Loader2 size="64%" strokeWidth={3} className="animate-spin" aria-hidden="true" /> },
  wait: { cls: 'bg-accent-solid text-on-accent', node: <PauseBars size="64%" strokeWidth={3} aria-hidden="true" /> },
  ok: { cls: 'bg-ok text-surface', node: <Check size="64%" strokeWidth={3.5} aria-hidden="true" /> }
};

const EDGE_STROKE = { idle: 'var(--line-strong)', done: 'var(--ok)', live: 'var(--accent-solid)' };

// Everything inside the graph is sized in container-query units (1cqw = 1% of the graph's width),
// so the whole drawing scales with whatever room the page gives it.
const cq = (layout, px) => `${(px / layout.w) * 100}cqw`;

const tipStyle = (layout, i, side) => {
  const [cx, cy] = layout.pos[i];
  const x = (cx / layout.w) * 100;
  const base = { left: `${x}%`, top: `${(cy / layout.h) * 100}%` };
  const gap = cq(layout, layout.size / 2 + 10);
  if (side === 'right') return { ...base, marginLeft: gap, transform: 'translateY(-50%)' };
  if (side === 'left') return { ...base, marginLeft: `-${gap}`, transform: 'translate(-100%, -50%)' };
  const shift = x < 28 ? '-12%' : x > 72 ? '-88%' : '-50%';
  if (side === 'bottom') return { ...base, marginTop: gap, transform: `translateX(${shift})` };
  return { ...base, marginTop: `-${gap}`, transform: `translate(${shift}, -100%)` };
};

// The tooltip for one agent. If its preferred side would run off the screen it opens on the opposite
// side instead, which for the sideways ones is the empty space inside the graph.
const Tip = ({ layout, index }) => {
  const ref = useRef(null);
  const [side, setSide] = useState(layout.tips[index]);
  useLayoutEffect(() => {
    const box = ref.current?.getBoundingClientRect();
    if (!box) return;
    if (side === 'right' && box.right > window.innerWidth - 12) setSide('left');
    else if (side === 'left' && box.left < 12) setSide('right');
  }, [side]);
  return (
    <div
      ref={ref}
      role="tooltip"
      className="pointer-events-none absolute z-20 w-max max-w-[12rem] rounded-xl border border-line-strong bg-surface px-3 py-2 text-left shadow-overlay"
      style={tipStyle(layout, index, side)}
    >
      <p className="text-xs font-semibold text-fg">{AGENTS[index].full}</p>
      <p className="mt-0.5 text-xs leading-snug text-fg-muted">{AGENTS[index].role}</p>
    </div>
  );
};

const Graph = ({ layout, phase, className, onOpen }) => {
  const [tip, setTip] = useState(null);
  return (
    <div
      className={`relative w-full ${className}`}
      style={{ maxWidth: layout.max, aspectRatio: `${layout.w} / ${layout.h}`, containerType: 'inline-size' }}
    >
      <svg viewBox={`0 0 ${layout.w} ${layout.h}`} className="absolute inset-0 h-full w-full" fill="none" aria-hidden="true">
        {layout.edges.map(([from, d], k) => {
          const s = stateOf(from, phase);
          const key = s === 'ok' ? 'done' : s === 'wait' ? 'live' : 'idle';
          return (
            <path
              key={k}
              d={d}
              className="flow-edge-live"
              stroke={EDGE_STROKE[key]}
              strokeWidth="2"
              strokeDasharray="6 6"
              strokeLinecap="round"
              strokeLinejoin="round"
              style={{ opacity: key === 'idle' ? 0.5 : 0.95, transition: 'stroke 400ms ease, opacity 400ms ease' }}
            />
          );
        })}
      </svg>

      {AGENTS.map(({ id, full, Icon }, i) => {
        const state = stateOf(i, phase);
        const badge = BADGE[state];
        const [cx, cy] = layout.pos[i];
        const half = cq(layout, layout.size / 2);
        return (
          <button
            key={id}
            type="button"
            onClick={() => onOpen(id)}
            onMouseEnter={() => setTip(i)}
            onMouseLeave={() => setTip(null)}
            onFocus={() => setTip(i)}
            onBlur={() => setTip(null)}
            aria-label={`${full}. ${STATUS_TEXT[state]}. Read how it works.`}
            className={`absolute flex cursor-pointer items-center justify-center rounded-full border-2 bg-surface shadow-raised transition-[border-color,background-color,color] duration-300 before:absolute before:-inset-2 before:content-[''] ${NODE[state]}`}
            style={{
              width: cq(layout, layout.size),
              height: cq(layout, layout.size),
              left: `${(cx / layout.w) * 100}%`,
              top: `${(cy / layout.h) * 100}%`,
              marginLeft: `-${half}`,
              marginTop: `-${half}`
            }}
          >
            <Icon
              size={layout.size * 0.47}
              strokeWidth={1.8}
              aria-hidden="true"
              style={{ width: cq(layout, layout.size * 0.47), height: cq(layout, layout.size * 0.47) }}
            />
            {badge && (
              <span
                key={state}
                aria-hidden="true"
                className={`anim-pop absolute flex items-center justify-center rounded-full ${badge.cls}`}
                style={{ width: cq(layout, 16), height: cq(layout, 16), right: cq(layout, -5), top: cq(layout, -5) }}
              >
                {badge.node}
              </span>
            )}
          </button>
        );
      })}

      {tip !== null && <Tip key={tip} layout={layout} index={tip} />}
    </div>
  );
};

const HeroDemoFlow = () => {
  const rootRef = useRef(null);
  const [calm] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [phase, setPhase] = useState(calm ? STILL_PHASE : 0);
  const [held, setHeld] = useState(false);
  const [onScreen, setOnScreen] = useState(true);
  const [tabVisible, setTabVisible] = useState(() => document.visibilityState !== 'hidden');

  // Stop ticking while the graph is scrolled away or the tab is in the background.
  useEffect(() => {
    const el = rootRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') return undefined;
    const io = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting), { threshold: 0.1 });
    io.observe(el);
    return () => io.disconnect();
  }, []);
  useEffect(() => {
    const onVis = () => setTabVisible(document.visibilityState !== 'hidden');
    document.addEventListener('visibilitychange', onVis);
    return () => document.removeEventListener('visibilitychange', onVis);
  }, []);

  // The loop holds while someone points at or focuses the graph, so the tooltip stays put.
  const running = !calm && !held && onScreen && tabVisible;
  useEffect(() => {
    if (!running) return undefined;
    const id = setInterval(() => setPhase((p) => (p + 1) % PHASES), PHASE_MS);
    return () => clearInterval(id);
  }, [running]);

  // Take the reader to that agent's description further down the page.
  const open = (id) => {
    const target = document.getElementById(`agent-${id}`);
    if (!target) return;
    // Centre a section that fits on screen, so the last one is not stranded at the top with the page
    // ending below it; a taller one starts at the top so its heading is not cut off.
    const fits = target.offsetHeight < window.innerHeight * 0.8;
    target.scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block: fits ? 'center' : 'start' });
    target.focus({ preventScroll: true });
  };

  return (
    <div ref={rootRef} className="mx-auto flex w-full max-w-[520px] flex-col items-center gap-3 md:max-w-none">
      <figure
        className="m-0 w-full"
        onMouseEnter={() => setHeld(true)}
        onMouseLeave={() => setHeld(false)}
        onFocus={() => setHeld(true)}
        onBlur={() => setHeld(false)}
      >
        <figcaption className="sr-only">
          Sample run: each of the eight agents runs, then waits for your approval before the next one starts.
          Select an agent to read how it works.
        </figcaption>
        <Graph layout={LAYOUTS.vertical} phase={phase} onOpen={open} className="hidden md:block" />
        <Graph layout={LAYOUTS.horizontal} phase={phase} onOpen={open} className="mx-auto md:hidden" />
      </figure>
    </div>
  );
};

export default HeroDemoFlow;
