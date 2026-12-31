import React, { useLayoutEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { leaveGhost } from '../utils/leaveGhost';

// Every popup opens and closes through here, so they all move the same way. Give the
// panel inside the "modal-panel" class. `className` places it within the screen.
export default function Modal({ className = 'items-center justify-center bg-black/50 p-4', children, ...props }) {
  const layerRef = useRef(null);

  useLayoutEffect(() => {
    const layer = layerRef.current;
    return () => leaveGhost(layer);
  }, []);

  return createPortal(
    <div ref={layerRef} className={`modal-layer fixed inset-0 z-50 flex ${className}`} {...props}>
      {children}
    </div>,
    document.body
  );
}
