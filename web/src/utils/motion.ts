import { useEffect, useState, type PointerEvent as ReactPointerEvent } from 'react';
import {
  useMotionTemplate,
  useMotionValue,
  useReducedMotion,
  type Transition,
} from 'framer-motion';

/**
 * Tuned 60fps tactile physics presets ("speed beats delight": 140ms–240ms settle).
 */
export const TACTILE_PRESS_SPRING: Transition = {
  type: 'spring',
  stiffness: 520,
  damping: 28,
  mass: 0.65,
};

export const GLIDE_PILL_SPRING: Transition = {
  type: 'spring',
  stiffness: 460,
  damping: 32,
  mass: 0.78,
};

export const ELASTIC_TOGGLE_SPRING: Transition = {
  type: 'spring',
  stiffness: 500,
  damping: 26,
  mass: 0.7,
};

export const MODAL_SPRING: Transition = {
  type: 'spring',
  stiffness: 400,
  damping: 28,
  mass: 0.82,
};

export const MODAL_GENIE_ENTER_TRANSITION: Transition = {
  type: 'spring',
  stiffness: 310,
  damping: 26,
  mass: 0.85,
};

export const MODAL_GENIE_EXIT_TRANSITION: Transition = {
  duration: 0.24,
  ease: [0.4, 0, 0.85, 1],
};

export const PUSH_BACK_SPRING: Transition = {
  type: 'spring',
  stiffness: 460,
  damping: 24,
};

export const INK_BLOOM_ENTER_TRANSITION: Transition = {
  duration: 0.3,
  ease: [0.22, 1, 0.36, 1],
};

export const INK_BLOOM_EXIT_TRANSITION: Transition = {
  duration: 0.24,
  ease: [0.4, 0, 0.2, 1],
};

export interface ModalOriginRect {
  left: number;
  top: number;
  width: number;
  height: number;
}

export function captureOriginRect(el: HTMLElement | null | undefined): ModalOriginRect | null {
  if (!el || typeof el.getBoundingClientRect !== 'function') return null;
  const r = el.getBoundingClientRect();
  if (r.width <= 0 && r.height <= 0) return null;
  return { left: r.left, top: r.top, width: r.width, height: r.height };
}

export function computeModalGenieDelta(
  originRect: ModalOriginRect | null | undefined,
  isMobileSheet = false,
): { hasOrigin: boolean; dx: number; dy: number } {
  if (!originRect || typeof window === 'undefined') {
    return { hasOrigin: false, dx: 0, dy: 0 };
  }
  const restCx = window.innerWidth / 2;
  const restCy = isMobileSheet ? window.innerHeight * 0.65 : window.innerHeight / 2;
  const triggerCx = originRect.left + originRect.width / 2;
  const triggerCy = originRect.top + originRect.height / 2;
  return {
    hasOrigin: true,
    dx: Math.round(triggerCx - restCx),
    dy: Math.round(triggerCy - restCy),
  };
}

export const ICON_NUDGE_SPRING: Transition = {
  type: 'spring',
  stiffness: 460,
  damping: 22,
  mass: 0.6,
};

export const PANEL_TRANSITION: Transition = {
  duration: 0.18,
  ease: [0.22, 1, 0.36, 1],
};

export const SHAKE_KEYFRAMES = [0, -6, 6, -4, 4, -2, 0] as const;

export const SHAKE_TRANSITION: Transition = {
  duration: 0.36,
  ease: 'easeInOut',
};

// Backwards-compatible aliases used across existing panels & modals
export const LIQUID_PILL_SPRING = GLIDE_PILL_SPRING;
export const BOUNCY_MODAL_SPRING = MODAL_SPRING;
export const PANEL_SWITCH_TRANSITION = PANEL_TRANSITION;

export const SOFT_LAYOUT_SPRING: Transition = {
  type: 'spring',
  stiffness: 340,
  damping: 30,
  mass: 0.82,
};

export const TACTILE_TAP = { scale: 0.96 } as const;
export const TACTILE_WHILE_TAP = { scale: 0.96, transition: TACTILE_PRESS_SPRING } as const;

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

/**
 * GPU-only cursor edge/surface monochrome spotlight tracker (zero React state re-renders).
 */
export function useCursorSpotlight(enabled = true) {
  const prefersReduced = useReducedMotion();
  const active = enabled && !prefersReduced;
  const mouseX = useMotionValue(-999);
  const mouseY = useMotionValue(-999);
  const spotlightOpacity = useMotionValue(0);

  const background = useMotionTemplate`radial-gradient(150px circle at ${mouseX}px ${mouseY}px, var(--cf-spotlight-color, rgba(255,255,255,0.12)), transparent 72%)`;

  const handlers = active
    ? {
        onPointerMove: (e: ReactPointerEvent<HTMLElement>) => {
          if (e.pointerType === 'touch') return;
          const rect = e.currentTarget.getBoundingClientRect();
          mouseX.set(e.clientX - rect.left);
          mouseY.set(e.clientY - rect.top);
          spotlightOpacity.set(1);
        },
        onPointerLeave: () => {
          spotlightOpacity.set(0);
        },
      }
    : {};

  return { active, background, spotlightOpacity, handlers };
}
