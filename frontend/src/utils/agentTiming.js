import { createContext } from 'react';

// When the running agent really started (server time), and once it has finished:
// { agent, ms: this attempt, totalMs: all its attempts }.
export const AgentTimingContext = createContext({ startedAt: null, finished: null });

// Running time counts completed seconds and finished time rounds up. The "finished" event reaches
// the screen a moment late, so this is what keeps the final number from dropping below the last live one.
const runningSeconds = (ms) => Math.floor(Math.max(0, ms) / 1000);
const finishedSeconds = (ms) => Math.ceil(Math.max(0, ms) / 1000);

export const timerSeconds = ({ startedAt, finished, now }) => {
  if (finished) return finishedSeconds(finished.ms);
  const start = Date.parse(startedAt || '');
  return Number.isFinite(start) ? runningSeconds(now - start) : null;
};

export const agentSeconds = (name, { savedMs, runningAgent, startedAt, finished, now }) => {
  // The finished total replaces the saved time: the saved time may or may not include this attempt yet.
  if (finished?.agent === name) return { seconds: finishedSeconds(finished.totalMs), live: false };
  const saved = savedMs == null ? NaN : Number(savedMs);
  const shown = Number.isFinite(saved) ? finishedSeconds(saved) : null;
  const start = Date.parse(startedAt || '');
  if (runningAgent === name && Number.isFinite(start)) {
    // Never below what earlier attempts already showed.
    const total = runningSeconds((saved || 0) + Math.max(0, now - start));
    return { seconds: Math.max(shown ?? 0, total), live: true };
  }
  return { seconds: shown, live: false };
};
