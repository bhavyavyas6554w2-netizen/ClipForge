import { useEffect, useState } from 'react';
import type { Transition } from 'framer-motion';

export const LIQUID_PILL_SPRING: Transition = {
  type: 'spring',
  stiffness: 440,
  damping: 32,
  mass: 0.8,
};

export const BOUNCY_MODAL_SPRING: Transition = {
  type: 'spring',
  stiffness: 360,
  damping: 26,
  mass: 0.9,
};

export const SOFT_LAYOUT_SPRING: Transition = {
  type: 'spring',
  stiffness: 320,
  damping: 30,
  mass: 0.85,
};

export const TACTILE_TAP = { scale: 0.97 } as const;

export const PANEL_SWITCH_TRANSITION: Transition = {
  duration: 0.16,
  ease: [0.22, 1, 0.36, 1],
};

export function useIsMobileSheet(): boolean {
  const [isMobile, setIsMobile] = useState<boolean>(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return false;
    }
    return window.matchMedia('(max-width: 767px)').matches;
  });

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(max-width: 767px)');
    const onChange = () => setIsMobile(mq.matches);
    onChange();
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  return isMobile;
}
