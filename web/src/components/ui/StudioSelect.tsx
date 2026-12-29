import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
} from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { Check, ChevronDown } from 'lucide-react';
import { TACTILE_PRESS_SPRING } from '../../utils/motion';

export interface StudioSelectOption<T extends string | number = string> {
  value: T;
  label: string;
  description?: string;
  disabled?: boolean;
}

export interface StudioSelectProps<T extends string | number = string> {
  id?: string;
  value: T;
  onChange: (value: T) => void;
  options: StudioSelectOption<T>[];
  placeholder?: string;
  disabled?: boolean;
  'aria-label'?: string;
  'data-testid'?: string;
  className?: string;
  menuClassName?: string;
  size?: 'sm' | 'md';
}

interface MenuPosition {
  left: number;
  width: number;
  top?: number;
  bottom?: number;
  placement: 'top' | 'bottom';
}

export function StudioSelect<T extends string | number = string>({
  id,
  value,
  onChange,
  options,
  placeholder = 'Select...',
  disabled = false,
  'aria-label': ariaLabel,
  'data-testid': dataTestId,
  className = '',
  menuClassName = '',
  size = 'md',
}: StudioSelectProps<T>) {
  const prefersReduced = useReducedMotion();
  const listboxId = useId();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  const [open, setOpen] = useState(false);
  const [menuPos, setMenuPos] = useState<MenuPosition | null>(null);
  const [highlightedIdx, setHighlightedIdx] = useState<number>(-1);

  const activeIndex = options.findIndex((o) => String(o.value) === String(value));
  const selectedOption = activeIndex >= 0 ? options[activeIndex] : undefined;

  const computePosition = useCallback((): MenuPosition | null => {
    const el = triggerRef.current;
    if (!el || typeof window === 'undefined') return null;
    const rect = el.getBoundingClientRect();
    const estimatedHeight = Math.min(264, Math.max(88, options.length * 36 + 14));
    const spaceBelow = window.innerHeight - rect.bottom - 12;
    const spaceAbove = rect.top - 12;
    const flipUp = spaceBelow < estimatedHeight && spaceAbove > spaceBelow;

    const maxMenuW = Math.max(160, window.innerWidth - 16);
    const width = Math.min(maxMenuW, Math.max(rect.width, 168));
    const left = Math.max(8, Math.min(rect.left, window.innerWidth - width - 8));

    if (flipUp) {
      return {
        left,
        width,
        bottom: Math.max(8, window.innerHeight - rect.top + 6),
        placement: 'top',
      };
    }
    return {
      left,
      width,
      top: Math.max(8, rect.bottom + 6),
      placement: 'bottom',
    };
  }, [options.length]);

  const openMenu = useCallback(() => {
    if (disabled) return;
    const pos = computePosition();
    if (!pos) return;
    setMenuPos(pos);
    setHighlightedIdx(activeIndex >= 0 ? activeIndex : 0);
    setOpen(true);
  }, [activeIndex, computePosition, disabled]);

  const closeMenu = useCallback(() => {
    setOpen(false);
  }, []);

  const commitOption = useCallback(
    (opt: StudioSelectOption<T>) => {
      if (opt.disabled) return;
      onChange(opt.value);
      setOpen(false);
      triggerRef.current?.focus({ preventScroll: true });
    },
    [onChange],
  );

  useEffect(() => {
    if (!open) return;

    const onPointerDown = (e: PointerEvent) => {
      const target = e.target as Node | null;
      if (!target) return;
      if (triggerRef.current?.contains(target) || menuRef.current?.contains(target)) {
        return;
      }
      setOpen(false);
    };

    const onScroll = (e: Event) => {
      const target = e.target as Node | null;
      if (target && menuRef.current?.contains(target)) return;
      setOpen(false);
    };

    const onResize = () => {
      setOpen(false);
    };

    window.addEventListener('pointerdown', onPointerDown, true);
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('pointerdown', onPointerDown, true);
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('resize', onResize);
    };
  }, [open]);

  const moveHighlight = (delta: number) => {
    if (options.length === 0) return;
    let next = highlightedIdx;
    for (let step = 0; step < options.length; step++) {
      next = (next + delta + options.length) % options.length;
      if (!options[next]?.disabled) {
        setHighlightedIdx(next);
        return;
      }
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLButtonElement>) => {
    if (disabled) return;
    if (!open) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        openMenu();
      }
      return;
    }

    switch (e.key) {
      case 'ArrowDown':
        e.preventDefault();
        moveHighlight(1);
        break;
      case 'ArrowUp':
        e.preventDefault();
        moveHighlight(-1);
        break;
      case 'Home': {
        e.preventDefault();
        const first = options.findIndex((o) => !o.disabled);
        if (first >= 0) setHighlightedIdx(first);
        break;
      }
      case 'End': {
        e.preventDefault();
        for (let i = options.length - 1; i >= 0; i--) {
          if (!options[i]?.disabled) {
            setHighlightedIdx(i);
            break;
          }
        }
        break;
      }
      case 'Enter':
      case ' ': {
        e.preventDefault();
        const target = options[highlightedIdx];
        if (target && !target.disabled) {
          commitOption(target);
        }
        break;
      }
      case 'Escape':
        e.preventDefault();
        closeMenu();
        break;
      case 'Tab':
        closeMenu();
        break;
    }
  };

  const sizePad = size === 'sm' ? 'px-3 py-1.5 text-xs' : 'px-4 py-2 text-xs';

  return (
    <>
      <motion.button
        ref={triggerRef}
        id={id}
        type="button"
        role="combobox"
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-controls={listboxId}
        aria-activedescendant={
          open && highlightedIdx >= 0 ? `${listboxId}-opt-${highlightedIdx}` : undefined
        }
        data-testid={dataTestId}
        disabled={disabled}
        whileTap={!disabled && !prefersReduced ? { scale: 0.985 } : undefined}
        transition={TACTILE_PRESS_SPRING}
        onClick={() => (open ? closeMenu() : openMenu())}
        onKeyDown={handleKeyDown}
        className={`inline-flex w-full cursor-pointer items-center justify-between gap-2 rounded-full border border-border bg-accent text-left font-medium text-foreground transition-colors outline-none hover:border-[var(--cf-outline-strong)] focus-visible:border-[var(--cf-outline-strong)] disabled:cursor-not-allowed disabled:opacity-50 ${sizePad} ${
          open ? 'border-[var(--cf-outline-strong)]' : ''
        } ${className}`}
      >
        <span className={`min-w-0 flex-1 truncate ${selectedOption ? '' : 'text-muted-foreground'}`}>
          {selectedOption ? selectedOption.label : placeholder}
        </span>
        <motion.span
          animate={{ rotate: open ? 180 : 0 }}
          transition={prefersReduced ? { duration: 0.01 } : TACTILE_PRESS_SPRING}
          className="inline-flex shrink-0 items-center justify-center text-muted-foreground"
        >
          <ChevronDown className="h-3.5 w-3.5" />
        </motion.span>
      </motion.button>

      {typeof document !== 'undefined' &&
        createPortal(
          <AnimatePresence>
            {open && menuPos && (
              <motion.div
                ref={menuRef}
                id={listboxId}
                role="listbox"
                aria-label={ariaLabel}
                style={{
                  position: 'fixed',
                  left: `${menuPos.left}px`,
                  width: `${menuPos.width}px`,
                  ...(menuPos.top !== undefined ? { top: `${menuPos.top}px` } : {}),
                  ...(menuPos.bottom !== undefined ? { bottom: `${menuPos.bottom}px` } : {}),
                  transformOrigin: menuPos.placement === 'top' ? 'bottom center' : 'top center',
                }}
                initial={
                  prefersReduced
                    ? { opacity: 0 }
                    : {
                        opacity: 0,
                        y: menuPos.placement === 'top' ? 6 : -6,
                        scale: 0.96,
                        filter: 'blur(4px)',
                      }
                }
                animate={
                  prefersReduced
                    ? { opacity: 1, transition: { duration: 0.1 } }
                    : {
                        opacity: 1,
                        y: 0,
                        scale: 1,
                        filter: 'blur(0px)',
                        transition: { duration: 0.18, ease: [0.22, 1, 0.36, 1] },
                      }
                }
                exit={
                  prefersReduced
                    ? { opacity: 0, transition: { duration: 0.08 } }
                    : {
                        opacity: 0,
                        y: menuPos.placement === 'top' ? 4 : -4,
                        scale: 0.97,
                        filter: 'blur(3px)',
                        transition: { duration: 0.14, ease: [0.4, 0, 1, 1] },
                      }
                }
                className={`cf-glass-modal cf-scroll z-[70] max-h-64 overflow-y-auto rounded-2xl p-1.5 shadow-2xl ${menuClassName}`}
              >
                {options.map((opt, idx) => {
                  const isSelected = String(opt.value) === String(value);
                  const isHighlighted = idx === highlightedIdx;
                  return (
                    <motion.button
                      key={String(opt.value)}
                      id={`${listboxId}-opt-${idx}`}
                      type="button"
                      role="option"
                      aria-selected={isSelected}
                      disabled={opt.disabled}
                      initial={prefersReduced ? false : { opacity: 0, y: -3 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={
                        prefersReduced
                          ? { duration: 0 }
                          : {
                              duration: 0.14,
                              delay: Math.min(idx, 8) * 0.014,
                              ease: [0.22, 1, 0.36, 1],
                            }
                      }
                      onMouseEnter={() => {
                        if (!opt.disabled) setHighlightedIdx(idx);
                      }}
                      onClick={() => commitOption(opt)}
                      className={`flex w-full cursor-pointer items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-xs transition-colors ${
                        opt.disabled ? 'cursor-not-allowed opacity-40' : ''
                      } ${
                        isSelected
                          ? 'bg-primary font-semibold text-primary-foreground'
                          : isHighlighted
                            ? 'bg-accent text-foreground'
                            : 'text-[var(--cf-text-secondary)] hover:bg-accent hover:text-foreground'
                      }`}
                    >
                      <span className="min-w-0 flex-1">
                        <span className="block truncate">{opt.label}</span>
                        {opt.description && (
                          <span
                            className={`block truncate text-[10.5px] ${
                              isSelected ? 'text-primary-foreground/75' : 'text-muted-foreground'
                            }`}
                          >
                            {opt.description}
                          </span>
                        )}
                      </span>
                      {isSelected && <Check className="h-3.5 w-3.5 shrink-0" />}
                    </motion.button>
                  );
                })}
              </motion.div>
            )}
          </AnimatePresence>,
          document.body,
        )}
    </>
  );
}
