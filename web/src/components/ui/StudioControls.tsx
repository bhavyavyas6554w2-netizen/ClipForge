import type { ReactNode } from 'react';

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
      className={`studio-surface min-w-0 max-w-full overflow-hidden rounded-xl ${className}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/[0.07] px-5 py-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold tracking-tight text-foreground">{title}</h2>
            {badge && (
              <span className="rounded-md border border-white/10 bg-white/[0.06] px-2 py-0.5 font-mono text-[11px] font-medium text-zinc-100">
                {badge}
              </span>
            )}
          </div>
          {description && <p className="text-xs text-muted-foreground">{description}</p>}
        </div>
        {rightSlot && <div className="flex items-center gap-2">{rightSlot}</div>}
      </div>
      <div className="p-5">{children}</div>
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
  return (
    <div
      className={`flex items-center justify-between gap-4 ${
        disabled ? 'pointer-events-none opacity-45' : ''
      }`}
    >
      <div className="min-w-0">
        <label
          htmlFor={id}
          className={`block text-sm font-medium text-foreground ${
            disabled ? 'cursor-not-allowed' : 'cursor-pointer'
          }`}
        >
          {label}
        </label>
        {description && <p className="text-xs text-muted-foreground">{description}</p>}
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        disabled={disabled}
        onClick={() => {
          if (!disabled) onChange(!checked);
        }}
        className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors duration-200 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${
          disabled ? 'cursor-not-allowed' : 'cursor-pointer'
        } ${
          checked
            ? 'border-primary/80 bg-primary'
            : 'border-border bg-muted hover:border-slate-500/70'
        }`}
      >
        <span
          className={`inline-block h-4 w-4 rounded-full shadow-sm transition-transform duration-200 ${
            checked ? 'translate-x-6 bg-primary-foreground' : 'translate-x-1 bg-slate-300'
          }`}
        />
      </button>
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
  return (
    <div className={`space-y-2 ${disabled ? 'opacity-45 pointer-events-none' : ''}`}>
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={id} className="text-xs font-medium text-slate-200">
          {label}
        </label>
        <span className="rounded-md border border-border/80 bg-muted px-2 py-0.5 font-mono text-[11px] font-medium text-primary tabular-nums">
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
        className="studio-slider"
      />
      {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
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
      <label htmlFor={htmlFor} className="text-xs font-medium text-slate-200">
        {children}
      </label>
      {hint && <span className="text-[11px] text-muted-foreground">{hint}</span>}
    </div>
  );
}
