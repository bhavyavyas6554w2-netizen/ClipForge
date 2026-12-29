import {
  useMemo,
  type ReactNode,
} from 'react';
import {
  AnimatePresence,
  motion,
  useReducedMotion,
  type HTMLMotionProps,
} from 'framer-motion';
import {
  ICON_NUDGE_SPRING,
  SHAKE_KEYFRAMES,
  SHAKE_TRANSITION,
  TACTILE_PRESS_SPRING,
  useCursorSpotlight,
} from '../../utils/motion';

/**
 * Frosted/glass surface wrapper with subtle cursor-tracking monochrome spotlight edge highlight.
 */
export function SpotlightSurface({
  children,
  className = '',
  enabled = true,
  ...rest
}: {
  children: ReactNode;
  className?: string;
  enabled?: boolean;
} & Omit<HTMLMotionProps<'div'>, 'children' | 'className'>) {
  const { active, background, spotlightOpacity, handlers } = useCursorSpotlight(enabled);

  return (
    <motion.div
      {...handlers}
      {...rest}
      className={`relative ${className}`}
    >
      {active && (
        <motion.div
          aria-hidden="true"
          style={{ background, opacity: spotlightOpacity }}
          className="pointer-events-none absolute inset-0 rounded-[inherit] transition-opacity duration-200"
        />
      )}
      {children}
    </motion.div>
  );
}

/**
 * Tactile spring button with jelly press (scale: 0.96), optional cursor spotlight, and confirmation pulse.
 */
export interface TactileButtonProps extends Omit<HTMLMotionProps<'button'>, 'children'> {
  children: ReactNode;
  spotlight?: boolean;
  confirmed?: boolean;
  tapScale?: number;
}

export function TactileButton({
  children,
  spotlight = false,
  confirmed = false,
  tapScale = 0.96,
  disabled,
  className = '',
  onPointerMove,
  onPointerLeave,
  ...rest
}: TactileButtonProps) {
  const prefersReduced = useReducedMotion();
  const { active, background, spotlightOpacity, handlers } = useCursorSpotlight(
    spotlight && !disabled,
  );

  return (
    <motion.button
      whileTap={!disabled && !prefersReduced ? { scale: tapScale } : undefined}
      transition={TACTILE_PRESS_SPRING}
      disabled={disabled}
      onPointerMove={(e) => {
        handlers.onPointerMove?.(e);
        onPointerMove?.(e);
      }}
      onPointerLeave={(e) => {
        handlers.onPointerLeave?.();
        onPointerLeave?.(e);
      }}
      className={`relative overflow-hidden ${className}`}
      {...rest}
    >
      {active && (
        <motion.span
          aria-hidden="true"
          style={{ background, opacity: spotlightOpacity }}
          className="pointer-events-none absolute inset-0 rounded-[inherit] transition-opacity duration-150"
        />
      )}
      <AnimatePresence>
        {confirmed && !prefersReduced && (
          <motion.span
            key="confirm-pulse"
            aria-hidden="true"
            initial={{ opacity: 0.45, scale: 0.85 }}
            animate={{ opacity: 0, scale: 1.15 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.42, ease: [0.22, 1, 0.36, 1] }}
            className="pointer-events-none absolute inset-0 rounded-[inherit] border border-current"
          />
        )}
      </AnimatePresence>
      <span className="relative z-10 inline-flex items-center justify-center gap-[inherit]">
        {children}
      </span>
    </motion.button>
  );
}

/**
 * SVG stroke-drawn animated checkmark icon.
 */
export function AnimatedCheckmarkIcon({ className = 'h-3.5 w-3.5' }: { className?: string }) {
  const prefersReduced = useReducedMotion();
  return (
    <motion.svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.4"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      initial={prefersReduced ? false : { scale: 0.82 }}
      animate={{ scale: 1 }}
      transition={ICON_NUDGE_SPRING}
    >
      <motion.path
        d="M5 13l4 4L19 7"
        initial={prefersReduced ? { pathLength: 1 } : { pathLength: 0 }}
        animate={{ pathLength: 1 }}
        transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
      />
    </motion.svg>
  );
}

/**
 * Smooth scale + blur icon crossfade for Copy / Export / Save confirmations.
 */
export function CopyConfirmIcon({
  confirmed,
  idleIcon,
  className = 'h-3.5 w-3.5',
}: {
  confirmed: boolean;
  idleIcon: ReactNode;
  className?: string;
}) {
  const prefersReduced = useReducedMotion();

  return (
    <span className="relative inline-flex shrink-0 items-center justify-center">
      <AnimatePresence mode="wait" initial={false}>
        {confirmed ? (
          <motion.span
            key="confirmed"
            initial={
              prefersReduced
                ? { opacity: 0 }
                : { opacity: 0, scale: 0.65, filter: 'blur(3px)' }
            }
            animate={{ opacity: 1, scale: 1, filter: 'blur(0px)' }}
            exit={
              prefersReduced
                ? { opacity: 0 }
                : { opacity: 0, scale: 0.72, filter: 'blur(2px)' }
            }
            transition={{ duration: 0.15, ease: [0.22, 1, 0.36, 1] }}
            className="inline-flex items-center justify-center"
          >
            <AnimatedCheckmarkIcon className={className} />
          </motion.span>
        ) : (
          <motion.span
            key="idle"
            initial={
              prefersReduced
                ? { opacity: 0 }
                : { opacity: 0, scale: 0.75, filter: 'blur(2px)' }
            }
            animate={{ opacity: 1, scale: 1, filter: 'blur(0px)' }}
            exit={
              prefersReduced
                ? { opacity: 0 }
                : { opacity: 0, scale: 0.72, filter: 'blur(2px)' }
            }
            transition={{ duration: 0.14, ease: [0.22, 1, 0.36, 1] }}
            className="inline-flex items-center justify-center"
          >
            {idleIcon}
          </motion.span>
        )}
      </AnimatePresence>
    </span>
  );
}

const DIGIT_STACK = ['0', '1', '2', '3', '4', '5', '6', '7', '8', '9'] as const;

function RollingDigit({ digit }: { digit: number }) {
  const prefersReduced = useReducedMotion();
  return (
    <span
      aria-hidden="true"
      className="relative inline-block h-[1.2em] w-[1ch] overflow-hidden align-top leading-[1.2em]"
    >
      <motion.span
        initial={false}
        animate={{ y: `-${digit * 10}%` }}
        transition={
          prefersReduced
            ? { duration: 0 }
            : { type: 'spring', stiffness: 460, damping: 34, mass: 0.65 }
        }
        className="flex flex-col items-center will-change-transform"
      >
        {DIGIT_STACK.map((d) => (
          <span key={d} className="block h-[1.2em] leading-[1.2em]">
            {d}
          </span>
        ))}
      </motion.span>
    </span>
  );
}

/**
 * NumberFlow-style rolling digit readout using GPU-only translateY digit strips
 * and strict tabular-nums so numbers roll smoothly without layout jitter.
 */
export function RollingNumber({
  value,
  className = '',
}: {
  value: string | number;
  className?: string;
}) {
  const prefersReduced = useReducedMotion();
  const text = String(value);

  const tokens = useMemo(() => {
    const result: Array<{ key: string; isDigit: boolean; char: string; digit: number }> = [];
    // Split into numeric vs non-numeric runs, indexing digits from the right of each run
    const parts = text.match(/\d+|\D+/g) ?? [];
    parts.forEach((part, runIdx) => {
      if (/^\d+$/.test(part)) {
        const len = part.length;
        for (let i = 0; i < len; i++) {
          const posFromRight = len - 1 - i;
          result.push({
            key: `n-${runIdx}-p-${posFromRight}`,
            isDigit: true,
            char: part[i],
            digit: Number(part[i]),
          });
        }
      } else {
        result.push({
          key: `s-${runIdx}-${part}`,
          isDigit: false,
          char: part,
          digit: 0,
        });
      }
    });
    return result;
  }, [text]);

  if (prefersReduced) {
    return <span className={`tabular-nums ${className}`}>{text}</span>;
  }

  return (
    <span aria-label={text} className={`inline-flex items-baseline tabular-nums ${className}`}>
      {tokens.map((t) =>
        t.isDigit ? (
          <RollingDigit key={t.key} digit={t.digit} />
        ) : (
          <span key={t.key} aria-hidden="true" className="whitespace-pre">
            {t.char}
          </span>
        ),
      )}
    </span>
  );
}

/**
 * Horizontal shake container triggered whenever `shakeKey` increments (> 0).
 */
export function ShakeContainer({
  shakeKey,
  children,
  className = '',
}: {
  shakeKey: number;
  children: ReactNode;
  className?: string;
}) {
  const prefersReduced = useReducedMotion();

  return (
    <motion.div
      key={shakeKey > 0 ? `shake-${shakeKey}` : 'idle'}
      initial={shakeKey > 0 && !prefersReduced ? { x: 0 } : false}
      animate={shakeKey > 0 && !prefersReduced ? { x: [...SHAKE_KEYFRAMES] } : { x: 0 }}
      transition={SHAKE_TRANSITION}
      className={className}
    >
      {children}
    </motion.div>
  );
}

/**
 * Subtle staggered entrance for card stacks or control groups (only on initial mount).
 */
export function StaggerReveal({
  children,
  className = '',
  delayStep = 0.025,
}: {
  children: ReactNode;
  className?: string;
  delayStep?: number;
}) {
  const prefersReduced = useReducedMotion();
  if (prefersReduced) {
    return <div className={className}>{children}</div>;
  }
  return (
    <motion.div
      initial="hidden"
      animate="visible"
      variants={{
        hidden: {},
        visible: {
          transition: { staggerChildren: delayStep },
        },
      }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

export function StaggerItem({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  const prefersReduced = useReducedMotion();
  if (prefersReduced) {
    return <div className={className}>{children}</div>;
  }
  return (
    <motion.div
      variants={{
        hidden: { opacity: 0, y: 6 },
        visible: {
          opacity: 1,
          y: 0,
          transition: { duration: 0.18, ease: [0.22, 1, 0.36, 1] },
        },
      }}
      className={className}
    >
      {children}
    </motion.div>
  );
}
