import React, { useEffect, useState } from 'react';

// Counts up from the moment it mounts, so mount it only while a step is running.
// aria-hidden: a ticking value would be re-announced every second; the status text
// beside it ("Running") already carries the state for assistive tech.
const ElapsedTimer = ({ className = '' }) => {
  const [seconds, setSeconds] = useState(0);

  useEffect(() => {
    const startedAt = Date.now();
    const id = setInterval(() => setSeconds(Math.floor((Date.now() - startedAt) / 1000)), 1000);
    return () => clearInterval(id);
  }, []);

  const minutes = Math.floor(seconds / 60);
  const rest = String(seconds % 60).padStart(2, '0');
  return (
    <span aria-hidden="true" className={`tabular-nums ${className}`}>
      {minutes}:{rest}
    </span>
  );
};

export default ElapsedTimer;
