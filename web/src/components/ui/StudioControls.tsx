import { useEffect, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, motion } from 'framer-motion';
import { X } from 'lucide-react';
import {
  BOUNCY_MODAL_SPRING,
  LIQUID_PILL_SPRING,
  TACTILE_TAP,
  useIsMobileSheet,
} from '../../utils/motion';

export function PanelHeader({
  title,
  description,
  rightSlot,
}: {
  title: string;
  description?: string;
  rightSlot?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4 px-1">
      <div className="min-w-0 max-w-2xl space-y-1">
        <h1 className="text-[28px] leading-[34px] font-semibold tracking-[-0.025em] text-foreground">
          {title}
        </h1>
        {description && (
          <p className="text-[14px] leading-[20px] text-muted-foreground text-pretty">
            {description}
          </p>
        )}
      </div>
      {rightSlot && <div className="flex shrink-0 items-center gap-3">{rightSlot}</div>}
    </div>
  );
}

export function StudioCard({
  title,
  description,
  badge,
  rightSlot,
  children,
  className = '',
}: {
  title: string;
  description?: string;
  badge?: string;
  rightSlot?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`cf-glass-panel min-w-0 max-w-full overflow-hidden rounded-[24px] p-4 sm:p-6 ${className}`}
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 sm:mb-5">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-[16px] leading-[22px] font-semibold tracking-[-0.01em] text-foreground">
              {title}
            </h2>
            {badge && (
              <span className="inline-flex items-center rounded-full border border-border bg-accent/80 px-2.5 py-0.5 font-mono text-[11px] font-medium tabular-nums text-foreground">
                {badge}
              </span>
            )}
          </div>
          {description && (
            <p className="text-[13px] leading-[18px] text-muted-foreground">{description}</p>
          )}
        </div>
        {rightSlot && <div className="flex max-w-full shrink-0 flex-wrap items-center gap-2">{rightSlot}</div>}
      </div>
      <div>{children}</div>
    </section>
  );
}

export function ToggleSwitch({
  checked,
  onChange,
  label,
  description,
  id,
  disabled = false,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  description?: string;
  id?: string;
  disabled?: boolean;
}) {
  const switchBtn = (
    <motion.button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label || 'Toggle switch'}
      disabled={disabled}
      whileTap={!disabled ? TACTILE_TAP : undefined}
      onClick={() => {
        if (!disabled) onChange(!checked);
      }}
      style={checked ? { boxShadow: 'var(--cf-active-glow)' } : undefined}
      className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full p-0.5 transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${
        disabled ? 'cursor-not-allowed' : 'cursor-pointer'
      } ${
        checked
          ? 'bg-primary'
          : 'border border-border bg-accent hover:border-[var(--cf-outline-strong)]'
      }`}
    >
      <motion.span
        animate={{ x: checked ? 20 : 0 }}
        transition={LIQUID_PILL_SPRING}
        className={`pointer-events-none inline-block h-5 w-5 rounded-full shadow-sm ${
          checked ? 'bg-primary-foreground' : 'bg-[var(--cf-text-secondary)]'
        }`}
      />
    </motion.button>
  );

  if (!label && !description) {
    return (
      <div className={disabled ? 'pointer-events-none opacity-45' : ''}>{switchBtn}</div>
    );
  }

  return (
    <div
      className={`flex items-center justify-between gap-4 ${
        disabled ? 'pointer-events-none opacity-45' : ''
      }`}
    >
      <div className="min-w-0">
        <label
          htmlFor={id}
          className={`block text-[13px] leading-[18px] font-medium text-foreground ${
            disabled ? 'cursor-not-allowed' : 'cursor-pointer'
          }`}
        >
          {label}
        </label>
        {description && (
          <p className="mt-0.5 text-[12px] leading-[16px] text-muted-foreground">{description}</p>
        )}
      </div>
      {switchBtn}
    </div>
  );
}

export function SliderField({
  id,
  label,
  value,
  min,
  max,
  step = 1,
  unit = '',
  displayValue,
  hint,
  disabled = false,
  onChange,
}: {
  id: string;
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit?: string;
  displayValue?: string;
  hint?: string;
  disabled?: boolean;
  onChange: (next: number) => void;
}) {
  const span = Math.max(0.0001, max - min);
  const pct = Math.min(100, Math.max(0, ((value - min) / span) * 100));

  return (
    <div className={`space-y-2 ${disabled ? 'pointer-events-none opacity-45' : ''}`}>
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={id} className="text-[12px] font-medium text-muted-foreground">
          {label}
        </label>
        <span className="font-mono text-[12px] font-medium text-foreground tabular-nums">
          {displayValue ?? `${value}${unit}`}
        </span>
      </div>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value))}
        style={{
          background: `linear-gradient(to right, var(--cf-primary) 0%, var(--cf-primary) ${pct}%, var(--cf-slider-track) ${pct}%, var(--cf-slider-track) 100%)`,
        }}
        className="cf-slider"
      />
      {hint && <p className="text-[11px] leading-[15px] text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function FieldLabel({
  htmlFor,
  children,
  hint,
}: {
  htmlFor?: string;
  children: ReactNode;
  hint?: string;
}) {
  return (
    <div className="mb-1.5 flex items-center justify-between gap-2">
      <label htmlFor={htmlFor} className="text-[12px] font-medium text-muted-foreground">
        {children}
      </label>
      {hint && <span className="text-[11px] text-muted-foreground/80">{hint}</span>}
    </div>
  );
}

export function FrostedModal({
  open,
  onClose,
  title,
  subtitle,
  maxWidthClass = 'max-w-[780px]',
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  maxWidthClass?: string;
  children: ReactNode;
}) {
  const isMobileSheet = useIsMobileSheet();

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (typeof document === 'undefined') return null;

  return createPortal(
    <AnimatePresence>
      {open && (
        <motion.div
          key="frosted-modal-backdrop"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.18 }}
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/65 p-0 backdrop-blur-md md:items-center md:p-5"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) onClose();
          }}
        >
          <motion.div
            key="frosted-modal-card"
            role="dialog"
            aria-modal="true"
            aria-label={title}
            initial={isMobileSheet ? { y: 64, opacity: 0 } : { scale: 0.95, y: 12, opacity: 0 }}
            animate={isMobileSheet ? { y: 0, opacity: 1 } : { scale: 1, y: 0, opacity: 1 }}
            exit={isMobileSheet ? { y: 48, opacity: 0 } : { scale: 0.96, y: 8, opacity: 0 }}
            transition={BOUNCY_MODAL_SPRING}
            onClick={(e) => e.stopPropagation()}
            className={`cf-glass-modal cf-scroll flex max-h-[88dvh] w-full flex-col gap-4 overflow-y-auto rounded-t-[28px] rounded-b-none p-5 pb-7 md:max-h-[88vh] md:gap-5 md:rounded-[28px] md:p-6 ${maxWidthClass}`}
          >
            <div
              aria-hidden="true"
              className="mx-auto -mt-1 mb-0.5 h-1 w-10 shrink-0 rounded-full bg-[var(--cf-outline-strong)] md:hidden"
            />
            <header className="flex items-start justify-between gap-4">
              <div className="min-w-0 space-y-1">
                <h2 className="text-[18px] leading-[24px] font-semibold tracking-[-0.02em] text-foreground md:text-[20px] md:leading-[26px]">
                  {title}
                </h2>
                {subtitle && (
                  <p className="text-[12.5px] leading-[18px] text-muted-foreground md:text-[13px]">
                    {subtitle}
                  </p>
                )}
              </div>
              <motion.button
                type="button"
                onClick={onClose}
                whileTap={TACTILE_TAP}
                aria-label={`Close ${title}`}
                className="inline-flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-full border border-border bg-accent text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
              >
                <X className="h-4 w-4" />
              </motion.button>
            </header>
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body,
  );
}
