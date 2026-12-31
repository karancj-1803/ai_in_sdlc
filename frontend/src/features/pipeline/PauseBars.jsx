import React from 'react';

// Two plain strokes, so the "needs approval" badge has the same line weight as the check, lock and
// cross beside it. Lucide's own Pause is two hollow boxes, which turn to mush at badge size.
// Takes the same props as a Lucide icon (size, strokeWidth, className).
export default function PauseBars({ size = 24, strokeWidth = 2, className = '', ...rest }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      {...rest}
    >
      <line x1="9" y1="5" x2="9" y2="19" />
      <line x1="15" y1="5" x2="15" y2="19" />
    </svg>
  );
}
