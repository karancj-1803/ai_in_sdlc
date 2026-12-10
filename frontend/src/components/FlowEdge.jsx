import React from 'react';
import { BaseEdge, getSmoothStepPath } from '@xyflow/react';

// Dotted connector between two agents (the faded look the UI is built around).
//   done: green, the step before it has finished
//   live: coral, the step that needs you
// Every state animates (dashes flow toward the next agent); reduced-motion users get a still line.
//   idle: faint grey, a route that has not been taken
const STROKE = {
  done: 'var(--ok)',
  live: 'var(--accent-solid)',
  idle: 'var(--line-strong)'
};

const OPACITY = { done: 0.8, live: 0.95, idle: 0.5 };

export default function FlowEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  data
}) {
  const state = data?.state ?? 'idle';
  const [path] = getSmoothStepPath({
    sourceX,
    sourceY,
    targetX,
    targetY,
    sourcePosition,
    targetPosition,
    borderRadius: 18,
    offset: data?.offset ?? 20,
    centerY: data?.centerY
  });

  return (
    <BaseEdge
      id={id}
      path={path}
      className="flow-edge-live"
      style={{
        stroke: STROKE[state],
        strokeWidth: 2.5,
        strokeDasharray: '6 6',
        strokeLinecap: 'round',
        opacity: data?.quiet && state === 'idle' ? 0.3 : OPACITY[state],
        transition: 'stroke 500ms ease, opacity 500ms ease'
      }}
    />
  );
}
