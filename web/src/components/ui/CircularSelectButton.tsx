import {
  useState,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
} from 'react';
import {
  AnimatePresence,
  motion,
  useReducedMotion,
  type HTMLMotionProps,
} from 'framer-motion';
import {
  INK_BLOOM_ENTER_TRANSITION,
  INK_BLOOM_EXIT_TRANSITION,
  PUSH_BACK_SPRING,
} from '../../utils/motion';

export interface CircularSelectButtonProps
  extends Omit<HTMLMotionProps<'button'>, 'children' | 'onClick'> {
  selected: boolean;
  onClick?: (e: ReactMouseEvent<HTMLButtonElement>) => void;
  children: ReactNode;
  fillClassName?: string;
  contentClassName?: string;
}

/**
 * Selectable option button/card with:
 * 1) Physical push-back press (`scale: 0.93, y: 1.5`) + spring settle
 * 2) Circular ink-bloom expansion from the exact click coordinates on select
 * 3) Circular shrink-out back to center on deselect
 */
export function CircularSelectButton({
  selected,
  onClick,
  children,
  className = '',
  fillClassName = 'bg-primary',
  contentClassName = '',
  disabled = false,
  ...rest
}: CircularSelectButtonProps) {
  const prefersReduced = useReducedMotion();
  const [bloomOrigin, setBloomOrigin] = useState<{ ox: number; oy: number }>({
    ox: 50,
    oy: 50,
  });

  const handleClick = (e: ReactMouseEvent<HTMLButtonElement>) => {
    if (disabled) return;
    let ox = 50;
    let oy = 50;
    if (e.detail !== 0 && (e.clientX !== 0 || e.clientY !== 0)) {
      const rect = e.currentTarget.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        ox = Math.min(100, Math.max(0, Math.round(((e.clientX - rect.left) / rect.width) * 100)));
        oy = Math.min(100, Math.max(0, Math.round(((e.clientY - rect.top) / rect.height) * 100)));
      }
    }
    setBloomOrigin({ ox, oy });
    onClick?.(e);
  };

  return (
    <motion.button
      type="button"
      disabled={disabled}
      whileTap={!disabled && !prefersReduced ? { scale: 0.93, y: 1.5 } : undefined}
      transition={PUSH_BACK_SPRING}
      onClick={handleClick}
      className={`relative overflow-hidden ${className}`}
      {...rest}
    >
      <AnimatePresence initial={false}>
        {selected && (
          <motion.span
            key="ink-bloom"
            aria-hidden="true"
            initial={
              prefersReduced
                ? { opacity: 0 }
                : {
                    clipPath: `circle(0% at ${bloomOrigin.ox}% ${bloomOrigin.oy}%)`,
                    opacity: 1,
                  }
            }
            animate={
              prefersReduced
                ? { opacity: 1, transition: { duration: 0.12 } }
                : {
                    clipPath: `circle(150% at ${bloomOrigin.ox}% ${bloomOrigin.oy}%)`,
                    opacity: 1,
                    transition: INK_BLOOM_ENTER_TRANSITION,
                  }
            }
            exit={
              prefersReduced
                ? { opacity: 0, transition: { duration: 0.12 } }
                : {
                    clipPath: 'circle(0% at 50% 50%)',
                    opacity: 0.85,
                    transition: INK_BLOOM_EXIT_TRANSITION,
                  }
            }
            className={`pointer-events-none absolute inset-0 rounded-[inherit] ${fillClassName}`}
          />
        )}
      </AnimatePresence>
      <span className={`relative z-10 transition-colors duration-200 ${contentClassName}`}>
        {children}
      </span>
    </motion.button>
  );
}
