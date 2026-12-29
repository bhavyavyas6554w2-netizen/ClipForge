/* Adapted from 21st.dev Segmented Control (https://21st.dev/flohoeller_5a53e102/segmented-control) */
import {
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from 'react';
import { motion, useReducedMotion } from 'framer-motion';
import {
  GLIDE_PILL_SPRING,
  ICON_NUDGE_SPRING,
  TACTILE_PRESS_SPRING,
} from '../../utils/motion';

export interface SegmentOption<T extends string = string> {
  value: T;
  label?: ReactNode;
  icon?: ReactNode;
  count?: number | string;
  badge?: ReactNode;
  disabled?: boolean;
  ariaLabel?: string;
  controls?: string;
  testId?: string;
}

export interface SegmentedControlProps<T extends string = string> {
  options: SegmentOption<T>[];
  value?: T;
  defaultValue?: T;
  onChange?: (value: T) => void;
  size?: 'sm' | 'md' | 'lg';
  variant?: 'tray' | 'underline';
  fullWidth?: boolean;
  kind?: 'radio' | 'tabs';
  disabled?: boolean;
  'aria-label'?: string;
  'aria-labelledby'?: string;
  className?: string;
}

const countText = (c: number | string | undefined) =>
  typeof c === 'number' ? (Number.isFinite(c) ? c.toLocaleString('en-US') : null) : c;

const css = `
@property --ui-seg-min { syntax: "<length>"; inherits: true; initial-value: 0px; }
@property --ui-seg-fade-l { syntax: "<length>"; inherits: false; initial-value: 0px; }
@property --ui-seg-fade-r { syntax: "<length>"; inherits: false; initial-value: 0px; }

.ui-seg {
  --ui-seg-tray: var(--cf-surface-recessed, #0A0A0A);
  --ui-seg-pill: var(--cf-primary, #FAFAFA);
  --ui-seg-line: var(--cf-glass-border, rgba(255, 255, 255, 0.1));
  --ui-seg-ink: var(--cf-on-primary, #0A0A0A);
  --ui-seg-text: var(--cf-on-surface, #FAFAFA);
  --ui-seg-soft: var(--cf-text-secondary, #A3A3A3);
  --ui-seg-count: var(--cf-surface-elevated, #262626);
  --ui-seg-accent: var(--cf-on-surface, #FAFAFA);
  --ui-seg-accent-soft: var(--cf-surface-elevated, #262626);
  --ui-seg-pill-shadow: var(--cf-active-glow, 0 0 18px rgba(255, 255, 255, 0.15));
  --ui-seg-focus: color-mix(in oklab, var(--cf-primary, #FAFAFA) 45%, transparent);
  --ui-seg-ease: cubic-bezier(0.2, 0, 0, 1);
  --ui-seg-h: 32px;
  --ui-seg-px: 14px;
  --ui-seg-fs: 12.5px;
  --ui-seg-r: 9999px;
  --ui-seg-pad: 4px;
  --ui-seg-icon: 15px;
  --ui-seg-gap: 20px;
  box-sizing: border-box;
  display: inline-flex;
  max-width: 100%;
  min-width: 0;
  vertical-align: middle;
  border-radius: var(--ui-seg-r);
  border: 1px solid var(--ui-seg-line);
  background: var(--ui-seg-tray);
  font-family: var(--font-sans, "Inter", sans-serif);
  font-size: var(--ui-seg-fs);
  line-height: 1;
  color: var(--ui-seg-soft);
  -webkit-font-smoothing: antialiased;
}
.ui-seg[data-size="sm"] { --ui-seg-h: 28px; --ui-seg-px: 11px; --ui-seg-fs: 12px; --ui-seg-r: 9999px; --ui-seg-pad: 3px; --ui-seg-icon: 14px; --ui-seg-gap: 16px; }
.ui-seg[data-size="lg"] { --ui-seg-h: 36px; --ui-seg-px: 18px; --ui-seg-fs: 13px; --ui-seg-r: 9999px; --ui-seg-pad: 4px; --ui-seg-icon: 16px; --ui-seg-gap: 24px; }
.ui-seg[data-full] { display: flex; width: 100%; }
.ui-seg[data-disabled] { opacity: 0.5; pointer-events: none; }
.ui-seg *, .ui-seg *::before, .ui-seg *::after { box-sizing: border-box; }
:where(.ui-seg) button { margin: 0; border: 0; background: none; font: inherit; color: inherit; cursor: pointer; }
:where(.ui-seg) svg { display: block; flex: none; }

.ui-seg__scroller {
  position: relative;
  flex: 1;
  min-width: 0;
  overflow-x: auto;
  overflow-y: hidden;
  padding: var(--ui-seg-pad);
  border-radius: inherit;
  overscroll-behavior-x: contain;
  scrollbar-width: none;
  -webkit-mask-image: linear-gradient(to right, transparent, #000 var(--ui-seg-fade-l), #000 calc(100% - var(--ui-seg-fade-r)), transparent);
  mask-image: linear-gradient(to right, transparent, #000 var(--ui-seg-fade-l), #000 calc(100% - var(--ui-seg-fade-r)), transparent);
  transition: --ui-seg-fade-l 200ms ease, --ui-seg-fade-r 200ms ease;
}
.ui-seg__scroller::-webkit-scrollbar { display: none; }

.ui-seg__track {
  position: relative;
  display: flex;
  width: max-content;
  min-width: 100%;
  touch-action: pan-y;
  -webkit-user-select: none;
  user-select: none;
  -webkit-tap-highlight-color: transparent;
}
.ui-seg[data-overflow] .ui-seg__track { touch-action: pan-x pan-y; }
.ui-seg[data-full] .ui-seg__track { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(var(--ui-seg-min), 1fr); }
.ui-seg[data-ready] .ui-seg__track { transition: --ui-seg-min 320ms var(--ui-seg-ease); }

.ui-seg__opt {
  position: relative;
  z-index: 1;
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  height: var(--ui-seg-h);
  padding: 0 var(--ui-seg-px);
  overflow: clip;
  border-radius: calc(var(--ui-seg-r) - var(--ui-seg-pad));
  white-space: nowrap;
  transition: color 200ms ease;
}
.ui-seg[data-ready]:not([data-full]) .ui-seg__opt { transition: color 200ms ease, width 320ms var(--ui-seg-ease); }
.ui-seg__opt[data-active] { color: var(--ui-seg-ink); }
.ui-seg__opt:disabled { opacity: 0.4; cursor: not-allowed; }
.ui-seg__opt:focus-visible { outline: 2px solid var(--ui-seg-focus); outline-offset: 0; }
@media (hover: hover) {
  .ui-seg__opt:not([data-active]):not(:disabled):hover { color: var(--ui-seg-text); }
}

.ui-seg__content { position: relative; z-index: 1; display: inline-flex; flex: none; align-items: center; gap: 6px; }
.ui-seg__icon { display: grid; place-items: center; width: var(--ui-seg-icon); height: var(--ui-seg-icon); overflow: hidden; }
.ui-seg__icon svg { width: 100%; height: 100%; }

.ui-seg__label { display: grid; justify-items: center; }
.ui-seg__text { grid-area: 1 / 1; font-weight: 500; transition: opacity 200ms ease; }
.ui-seg__text-bold { font-weight: 600; opacity: 0; }
.ui-seg__opt[data-active] .ui-seg__text { opacity: 0; }
.ui-seg__opt[data-active] .ui-seg__text-bold { opacity: 1; }

.ui-seg__count {
  display: inline-grid;
  place-items: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 9px;
  background: var(--ui-seg-count);
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--ui-seg-text);
}
.ui-seg__opt[data-active] .ui-seg__count { background: color-mix(in oklab, var(--ui-seg-ink) 14%, transparent); color: var(--ui-seg-ink); }
.ui-seg__opt[data-active] .ui-seg__badge { background: color-mix(in oklab, var(--ui-seg-ink) 14%, transparent); color: var(--ui-seg-ink); }
.ui-seg__badge {
  display: inline-flex;
  align-items: center;
  height: 18px;
  padding: 0 6px;
  border-radius: 9999px;
  background: var(--ui-seg-accent-soft);
  font-size: 11px;
  font-weight: 500;
  color: var(--ui-seg-accent);
}

.ui-seg__motion-pill {
  position: absolute;
  inset: 0;
  z-index: 0;
  border-radius: calc(var(--ui-seg-r) - var(--ui-seg-pad));
  background: var(--ui-seg-pill);
  box-shadow: var(--ui-seg-pill-shadow);
  pointer-events: none;
}

.ui-seg[data-variant="underline"] { --ui-seg-px: 2px; --ui-seg-ink: var(--cf-on-surface, #FAFAFA); border: 0; border-radius: 0; background: none; box-shadow: inset 0 -1px 0 var(--ui-seg-line); }
.ui-seg[data-variant="underline"] .ui-seg__scroller { padding: 0; }
.ui-seg[data-variant="underline"]:not([data-full]) .ui-seg__track { gap: var(--ui-seg-gap); }
.ui-seg[data-variant="underline"][data-full] { --ui-seg-px: 10px; }
.ui-seg[data-variant="underline"] .ui-seg__opt { height: calc(var(--ui-seg-h) + 6px); border-radius: 6px; }
.ui-seg[data-variant="underline"] .ui-seg__motion-pill { top: auto; bottom: 0; left: 0; right: 0; height: 2px; border-radius: 2px 2px 0 0; background: var(--ui-seg-accent); box-shadow: none; }

@media (prefers-reduced-motion: reduce) {
  .ui-seg *, .ui-seg *::before, .ui-seg *::after { animation: none !important; transition: none !important; }
}
`;

export function SegmentedControl<T extends string = string>({
  options: rawOptions,
  value,
  defaultValue,
  onChange,
  size: sizeProp = 'md',
  variant: variantProp = 'tray',
  fullWidth = false,
  kind = 'radio',
  disabled = false,
  'aria-label': ariaLabel,
  'aria-labelledby': ariaLabelledby,
  className,
}: SegmentedControlProps<T>) {
  const options = useMemo(() => {
    const seen = new Set<string>();
    return (Array.isArray(rawOptions) ? rawOptions : []).filter((o): o is SegmentOption<T> => {
      if (!o || o.value == null || seen.has(String(o.value))) return false;
      seen.add(String(o.value));
      return true;
    });
  }, [rawOptions]);

  const size = sizeProp === 'sm' || sizeProp === 'lg' ? sizeProp : 'md';
  const variant = variantProp === 'underline' ? variantProp : 'tray';
  const [inner, setInner] = useState<T | undefined>(
    () => defaultValue ?? options.find((o) => !o.disabled)?.value,
  );
  const current = value !== undefined ? value : inner;

  const pillLayoutId = useId();
  const root = useRef<HTMLDivElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const track = useRef<HTMLDivElement>(null);
  const latest = useRef(current);
  const placed = useRef<T | undefined>(undefined);
  const press = useRef<{
    id: number;
    touch: boolean;
    drag: boolean;
    x: number;
    moved: boolean;
  } | null>(null);

  useEffect(() => {
    latest.current = current;
  }, [current]);

  const buttons = () =>
    Array.from(track.current?.querySelectorAll<HTMLElement>(':scope > .ui-seg__opt') ?? []);
  const activeIndex = options.findIndex((o) => o.value === current);
  const tabbable = activeIndex >= 0 ? activeIndex : options.findIndex((o) => !o.disabled);

  const select = (v: T) => {
    const opt = options.find((o) => o.value === v);
    if (!opt || opt.disabled || disabled || v === latest.current) return;
    latest.current = v;
    if (value === undefined) setInner(v);
    onChange?.(v);
  };

  const measure = () => {
    const els = buttons();
    if (!els.length || !track.current) return;
    const cs = getComputedStyle(els[0]);
    const pad = parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight);
    const widths = els.map((b) => {
      const contentEl = b.querySelector<HTMLElement>('.ui-seg__content');
      return (contentEl ? contentEl.offsetWidth : b.offsetWidth) + pad;
    });
    if (fullWidth) {
      track.current.style.setProperty('--ui-seg-min', `${Math.max(...widths)}px`);
      els.forEach((b) => (b.style.width = ''));
    } else {
      els.forEach((b, i) => (b.style.width = `${widths[i]}px`));
    }
  };

  const fades = () => {
    const s = scroller.current;
    if (!s) return;
    const max = s.scrollWidth - s.clientWidth;
    root.current?.toggleAttribute('data-overflow', max > 1);
    s.style.setProperty('--ui-seg-fade-l', s.scrollLeft > 1 ? '20px' : '0px');
    s.style.setProperty('--ui-seg-fade-r', s.scrollLeft < max - 1 ? '20px' : '0px');
  };

  const reveal = (smooth: boolean) => {
    const s = scroller.current;
    const t = track.current;
    const btn = t?.querySelector<HTMLElement>(':scope > .ui-seg__opt[data-active]');
    if (!s || !t || !btn || s.scrollWidth <= s.clientWidth + 1) return;
    const left = t.offsetLeft + btn.offsetLeft - (s.clientWidth - btn.offsetWidth) / 2;
    s.scrollTo({ left: Math.max(0, left), behavior: smooth ? 'smooth' : 'auto' });
  };

  useLayoutEffect(() => {
    const t = track.current;
    const s = scroller.current;
    if (!t || !s) return;
    const sync = () => {
      measure();
      fades();
    };
    sync();
    const ready = requestAnimationFrame(() => root.current?.setAttribute('data-ready', ''));
    let frame = 0;
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(sync);
    });
    ro.observe(s);
    ro.observe(t);
    t.querySelectorAll('.ui-seg__opt, .ui-seg__content').forEach((el) => ro.observe(el));
    return () => {
      ro.disconnect();
      cancelAnimationFrame(frame);
      cancelAnimationFrame(ready);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [options.length, fullWidth, variant, size]);

  useLayoutEffect(() => {
    if (placed.current === current) return;
    const first = placed.current === undefined;
    placed.current = current;
    reveal(!first);
    const t = track.current;
    if (!first && t && t.contains(document.activeElement)) {
      buttons()[activeIndex]?.focus({ preventScroll: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current]);

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const enabled = options.filter((o) => !o.disabled);
    if (!enabled.length || disabled) return;
    const prevKeys = kind === 'radio' ? ['ArrowLeft', 'ArrowUp'] : ['ArrowLeft'];
    const nextKeys = kind === 'radio' ? ['ArrowRight', 'ArrowDown'] : ['ArrowRight'];
    const at = enabled.findIndex((o) => o.value === latest.current);
    let target: SegmentOption<T> | undefined;
    if (prevKeys.includes(e.key)) target = enabled[(at - 1 + enabled.length) % enabled.length];
    else if (nextKeys.includes(e.key)) target = enabled[(at + 1) % enabled.length];
    else if (e.key === 'Home') target = enabled[0];
    else if (e.key === 'End') target = enabled[enabled.length - 1];
    if (!target) return;
    e.preventDefault();
    select(target.value);
    buttons()[options.indexOf(target)]?.focus();
  };

  const optionAt = (clientX: number) => {
    let best = -1;
    let dist = Infinity;
    buttons().forEach((b, i) => {
      const r = b.getBoundingClientRect();
      const d = clientX < r.left ? r.left - clientX : clientX > r.right ? clientX - r.right : 0;
      if (d < dist) {
        dist = d;
        best = i;
      }
    });
    return options[best];
  };

  const endPress = () => {
    press.current = null;
    root.current?.removeAttribute('data-pressed');
  };

  const onPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (disabled || e.button !== 0) return;
    const opt = optionAt(e.clientX);
    if (!opt || opt.disabled) return;
    const touch = e.pointerType === 'touch';
    const drag = !touch || opt.value === latest.current;
    press.current = { id: e.pointerId, touch, drag, x: e.clientX, moved: false };
    if (drag) root.current?.setAttribute('data-pressed', '');
    if (!touch) {
      select(opt.value);
      try {
        e.currentTarget.setPointerCapture(e.pointerId);
      } catch {
        // ignore capture errors
      }
    }
  };

  const onPointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    const p = press.current;
    if (!p || p.id !== e.pointerId) return;
    if (!p.moved && Math.abs(e.clientX - p.x) < (p.touch ? 8 : 3)) return;
    p.moved = true;
    if (!p.drag) return;
    const opt = optionAt(e.clientX);
    if (opt && !opt.disabled) select(opt.value);
  };

  const onPointerUp = (e: ReactPointerEvent<HTMLDivElement>) => {
    const p = press.current;
    if (!p || p.id !== e.pointerId) return;
    if (p.touch && !p.moved) {
      const opt = optionAt(e.clientX);
      if (opt) select(opt.value);
    }
    endPress();
  };

  const isTabs = kind === 'tabs';
  const prefersReduced = useReducedMotion();

  return (
    <div
      ref={root}
      className={['ui-seg', className].filter(Boolean).join(' ')}
      data-size={size}
      data-variant={variant}
      data-full={fullWidth || undefined}
      data-disabled={disabled || undefined}
    >
      <style href="ui-segmented-control" precedence="default">
        {css}
      </style>

      <motion.div layoutScroll ref={scroller} className="ui-seg__scroller" onScroll={fades}>
        <div
          ref={track}
          className="ui-seg__track"
          role={isTabs ? 'tablist' : 'radiogroup'}
          aria-label={ariaLabel}
          aria-labelledby={ariaLabelledby}
          aria-disabled={disabled || undefined}
          aria-orientation={isTabs ? 'horizontal' : undefined}
          onKeyDown={onKeyDown}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={endPress}
          onLostPointerCapture={endPress}
        >
          {options.map((o, i) => {
            const active = i === activeIndex;
            const label = o.label ?? (o.icon ? null : String(o.value));
            const count = countText(o.count);
            return (
              <motion.button
                key={String(o.value)}
                type="button"
                className="ui-seg__opt"
                role={isTabs ? 'tab' : 'radio'}
                aria-checked={isTabs ? undefined : active}
                aria-selected={isTabs ? active : undefined}
                aria-controls={isTabs ? o.controls : undefined}
                aria-label={o.ariaLabel}
                data-testid={o.testId}
                data-active={active || undefined}
                disabled={o.disabled || disabled}
                tabIndex={i === tabbable ? 0 : -1}
                whileTap={!o.disabled && !disabled && !prefersReduced ? { scale: 0.96 } : undefined}
                whileHover={!o.disabled && !disabled && !prefersReduced ? 'hovered' : undefined}
                transition={TACTILE_PRESS_SPRING}
                onClick={() => select(o.value)}
              >
                {active && (
                  <motion.span
                    layoutId={pillLayoutId}
                    transition={prefersReduced ? { duration: 0.01 } : GLIDE_PILL_SPRING}
                    aria-hidden="true"
                    className="ui-seg__motion-pill"
                  />
                )}
                <span className="ui-seg__content">
                  {o.icon && (
                    <motion.span
                      className="ui-seg__icon"
                      variants={{
                        hovered: { scale: 1.12, y: -0.5 },
                      }}
                      transition={ICON_NUDGE_SPRING}
                    >
                      {o.icon}
                    </motion.span>
                  )}
                  {label != null && (
                    <span className="ui-seg__label" dir="auto">
                      <span className="ui-seg__text">{label}</span>
                      <span className="ui-seg__text ui-seg__text-bold" aria-hidden="true">
                        {label}
                      </span>
                    </span>
                  )}
                  {count != null && count !== '' && (
                    <span key={String(count)} className="ui-seg__count">
                      {count}
                    </span>
                  )}
                  {o.badge != null && <span className="ui-seg__badge">{o.badge}</span>}
                </span>
              </motion.button>
            );
          })}
        </div>
      </motion.div>
    </div>
  );
}
