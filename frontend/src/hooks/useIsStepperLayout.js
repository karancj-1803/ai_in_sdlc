import { useEffect, useState } from 'react';

// Below xl the graph shrinks to unreadable text beside the inspector, so phones, tablets and
// laptops tiled next to an editor get the vertical stepper list instead.
const STEPPER_QUERY = '(max-width: 1279px)';

export default function useIsStepperLayout() {
  const [isMobile, setIsMobile] = useState(() => window.matchMedia(STEPPER_QUERY).matches);
  useEffect(() => {
    const mq = window.matchMedia(STEPPER_QUERY);
    const onChange = (e) => setIsMobile(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  return isMobile;
}
