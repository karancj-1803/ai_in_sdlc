import React, { useContext, useEffect, useState } from 'react';
import { AgentTimingContext, timerSeconds } from '../utils/agentTiming';

// Counts from the agent's real start, and holds the saved time once it finishes. Mount it only while a step is running.
// aria-hidden: a ticking value would be re-announced every second; the status text
// beside it ("Running") already carries the state for assistive tech.
const ElapsedTimer = ({ className = '' }) => {
  const { startedAt, finished } = useContext(AgentTimingContext);
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(id);
  }, []);

  const seconds = timerSeconds({ startedAt, finished, now });
  if (seconds === null) {
    return <span aria-hidden="true" className={className}>Starting…</span>;
  }
  const minutes = Math.floor(seconds / 60);
  const rest = String(seconds % 60).padStart(2, '0');
  return (
    <span aria-hidden="true" className={`tabular-nums ${className}`}>
      {minutes}:{rest}
    </span>
  );
};

export default ElapsedTimer;
