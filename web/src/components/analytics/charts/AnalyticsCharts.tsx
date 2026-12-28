import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { animate, motion, useMotionValue, useReducedMotion } from 'framer-motion';
import { ArrowDownRight, ArrowUpRight, Minus } from 'lucide-react';
import { formatCompactNumber } from '../../../utils/analyticsSnapshot';
import { SOFT_LAYOUT_SPRING, TACTILE_TAP } from '../../../utils/motion';

function safeFinite(v: unknown, fallback = 0): number {
  return typeof v === 'number' && Number.isFinite(v) ? v : fallback;
}

export interface ChartSeries {
  id: string;
  label: string;
  color: string;
  values: number[];
  area?: boolean;
  dashed?: boolean;
}

function formatNumericMatch(
  num: number,
  decimals: number,
  hasCommas: boolean,
): string {
  if (decimals > 0) {
    if (hasCommas) {
      return num.toLocaleString('en-US', {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
      });
    }
    return num.toFixed(decimals);
  }
  const rounded = Math.round(num);
  return hasCommas ? rounded.toLocaleString('en-US') : String(rounded);
}

function AnimatedValueTicker({ valueText }: { valueText: string }) {
  const prefersReduced = useReducedMotion();
  const parsed = /^([^0-9-]*)(-?[0-9,]+(?:\.[0-9]+)?)(.*)$/.exec(valueText.trim());
  const target = parsed ? Number(parsed[2].replace(/,/g, '')) : NaN;
  const isAnimatable = !prefersReduced && parsed !== null && Number.isFinite(target);

  const initialNum = isAnimatable ? target * 0.85 : 0;
  const mv = useMotionValue(initialNum);
  const prevTargetRef = useRef<number | null>(null);
  const [rendered, setRendered] = useState(valueText);

  useEffect(() => {
    if (!isAnimatable || !parsed) {
      return;
    }

    const prefix = parsed[1];
    const numToken = parsed[2];
    const suffix = parsed[3];
    const hasCommas = numToken.includes(',');
    const decimals = numToken.includes('.') ? numToken.split('.')[1].length : 0;

    if (prevTargetRef.current === null) {
      mv.set(target * 0.82);
    }
    prevTargetRef.current = target;

    const controls = animate(mv, target, {
      duration: 0.45,
      ease: [0.22, 1, 0.36, 1],
      onUpdate: (latest) => {
        setRendered(`${prefix}${formatNumericMatch(latest, decimals, hasCommas)}${suffix}`);
      },
      onComplete: () => {
        setRendered(valueText);
      },
    });

    return () => controls.stop();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [valueText, isAnimatable, target]);

  return <>{isAnimatable ? rendered : valueText}</>;
}

export function KpiStatCard({
  title,
  valueText,
  deltaPct,
  subtitle,
  active = false,
  onClick,
  accentColor = 'var(--cf-primary)',
  icon,
  sparkValues,
  testId,
}: {
  title: string;
  valueText: string;
  deltaPct?: number;
  subtitle?: string;
  active?: boolean;
  onClick?: () => void;
  accentColor?: string;
  icon?: ReactNode;
  sparkValues?: number[];
  testId?: string;
}) {
  const isPositive = (deltaPct ?? 0) > 0;
  const isNegative = (deltaPct ?? 0) < 0;

  const sparkPath = (() => {
    if (!sparkValues || sparkValues.length < 2) return null;
    const cleanVals = sparkValues.map((v) => safeFinite(v, 0));
    const min = Math.min(...cleanVals);
    const max = Math.max(...cleanVals);
    const span = max - min || 1;
    const w = 56;
    const h = 22;
    return cleanVals
      .map((v, i) => {
        const x = (i / (cleanVals.length - 1)) * w;
        const y = h - 3 - ((v - min) / span) * (h - 6);
        return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(' ');
  })();

  const cardClassName = `cf-glass-panel group flex min-w-0 flex-col justify-between rounded-3xl p-4 sm:p-5 text-left transition-colors duration-150 ${
    onClick ? 'cursor-pointer hover:border-[var(--cf-outline-strong)]' : ''
  } ${
    active
      ? 'border-[var(--cf-outline-strong)] bg-accent/80 ring-1 ring-primary/45'
      : ''
  }`;

  const body = (
    <>
      <div className="flex items-start justify-between gap-2">
        <span className="truncate text-[11px] font-medium tracking-wide text-muted-foreground">{title}</span>
        {icon && (
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-xl border border-border bg-accent text-foreground">
            {icon}
          </span>
        )}
      </div>

      <div className="mt-2.5 flex items-end justify-between gap-2">
        <div className="min-w-0">
          <div className="truncate text-xl font-bold tracking-tight text-foreground tabular-nums">
            <AnimatedValueTicker valueText={valueText} />
          </div>
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px]">
            {deltaPct !== undefined && (
              <span
                className={`inline-flex items-center gap-0.5 rounded-full border px-2 py-0.5 font-semibold tabular-nums ${
                  isPositive
                    ? 'border-[var(--cf-outline)] bg-accent text-foreground'
                    : isNegative
                      ? 'border-border/70 bg-[var(--cf-surface-elevated)] text-[var(--cf-text-secondary)]'
                      : 'border-border/70 bg-[var(--cf-surface-recessed)] text-muted-foreground'
                }`}
              >
                {isPositive ? (
                  <ArrowUpRight className="h-3 w-3" />
                ) : isNegative ? (
                  <ArrowDownRight className="h-3 w-3" />
                ) : (
                  <Minus className="h-3 w-3" />
                )}
                {deltaPct > 0 ? `+${deltaPct}%` : `${deltaPct}%`}
              </span>
            )}
            {subtitle && <span className="truncate text-muted-foreground">{subtitle}</span>}
          </div>
        </div>

        {sparkPath && (
          <svg width="56" height="22" viewBox="0 0 56 22" className="shrink-0 opacity-85">
            <path
              d={sparkPath}
              fill="none"
              stroke={accentColor}
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        )}
      </div>
    </>
  );

  if (onClick) {
    return (
      <motion.button
        type="button"
        data-testid={testId}
        onClick={onClick}
        whileHover={{ y: -2 }}
        whileTap={TACTILE_TAP}
        transition={SOFT_LAYOUT_SPRING}
        className={cardClassName}
      >
        {body}
      </motion.button>
    );
  }

  return (
    <div data-testid={testId} className={cardClassName}>
      {body}
    </div>
  );
}

export function TimeSeriesAreaChart({
  labels,
  series,
  typicalBand,
  uploadDots,
  height = 240,
  valueFormatter = formatCompactNumber,
  typicalLabel = 'Typical performance',
}: {
  labels: string[];
  series: ChartSeries[];
  typicalBand?: { low: number[]; high: number[] };
  uploadDots?: number[];
  height?: number;
  valueFormatter?: (v: number) => string;
  typicalLabel?: string;
}) {
  const uid = useId().replace(/:/g, '');
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  const count = labels.length;
  const hasAnyValues = series.some((s) => s.values.length > 0);
  if (count === 0 || series.length === 0 || !hasAnyValues) {
    return (
      <div className="cf-recessed-surface flex h-44 items-center justify-center rounded-2xl px-4 text-center text-xs text-muted-foreground">
        No live analytics synced yet. Click Sync Live API or import a real analytics snapshot.
      </div>
    );
  }

  const width = 760;
  const padLeft = 48;
  const padRight = 16;
  const padTop = 16;
  const padBottom = 28;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const allVals = [
    ...series.flatMap((s) => s.values.map((v) => safeFinite(v, 0))),
    ...(typicalBand
      ? [
          ...typicalBand.low.map((v) => safeFinite(v, 0)),
          ...typicalBand.high.map((v) => safeFinite(v, 0)),
        ]
      : []),
  ];
  const rawMin = Math.min(0, ...allVals);
  const rawMax = Math.max(1, ...allVals);
  const padMin = rawMin < 0 ? rawMin * 1.1 : 0;
  const yMax = rawMax > 0 ? rawMax * 1.1 : Math.abs(padMin) * 0.1 || 1;
  const ySpan = Math.max(1e-6, yMax - padMin);

  const xAt = (i: number) =>
    count === 1 ? padLeft + plotW / 2 : padLeft + (i / (count - 1)) * plotW;
  const yAt = (v: number) => padTop + plotH - ((safeFinite(v, 0) - padMin) / ySpan) * plotH;

  const buildPolyline = (vals: number[]) =>
    vals.map((v, i) => `${i === 0 ? 'M' : 'L'}${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`).join(' ');

  const buildArea = (vals: number[]) => {
    const line = buildPolyline(vals);
    const baseY = yAt(0).toFixed(1);
    return `${line} L${xAt(vals.length - 1).toFixed(1)},${baseY} L${xAt(0).toFixed(1)},${baseY} Z`;
  };

  const bandPath = (() => {
    if (!typicalBand || typicalBand.low.length !== count || typicalBand.high.length !== count) {
      return null;
    }
    const topPart = typicalBand.high
      .map((v, i) => `${i === 0 ? 'M' : 'L'}${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`)
      .join(' ');
    const bottomPart = [...typicalBand.low]
      .reverse()
      .map((v, revIdx) => {
        const idx = count - 1 - revIdx;
        return `L${xAt(idx).toFixed(1)},${yAt(v).toFixed(1)}`;
      })
      .join(' ');
    return `${topPart} ${bottomPart} Z`;
  })();

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => padMin + ySpan * t);
  const xStep = count <= 8 ? 1 : count <= 30 ? 5 : count <= 95 ? 14 : 50;
  const activeIdx = hoverIdx !== null && hoverIdx >= 0 && hoverIdx < count ? hoverIdx : null;

  return (
    <div className="relative w-full select-none">
      {/* Legend */}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex flex-wrap items-center gap-4">
          {series.map((s) => (
            <div key={s.id} className="flex items-center gap-1.5 text-[var(--cf-text-secondary)]">
              <span
                className="inline-block h-2 w-3.5 rounded-xs"
                style={{
                  backgroundColor: s.dashed ? 'transparent' : s.color,
                  borderBottom: s.dashed ? `2px dashed ${s.color}` : undefined,
                }}
              />
              <span>{s.label}</span>
            </div>
          ))}
          {bandPath && (
            <div className="flex items-center gap-1.5 text-muted-foreground">
              <span className="inline-block h-2.5 w-3.5 rounded-xs border border-[var(--cf-outline)] bg-[var(--cf-surface-elevated)]" />
              <span>{typicalLabel}</span>
            </div>
          )}
        </div>
        {activeIdx !== null && (
          <span className="font-mono text-[11px] font-medium text-foreground">{labels[activeIdx]}</span>
        )}
      </div>

      <div className="relative w-full">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="h-auto w-full overflow-visible"
          onMouseLeave={() => setHoverIdx(null)}
          onMouseMove={(e) => {
            const rect = e.currentTarget.getBoundingClientRect();
            const relX = ((e.clientX - rect.left) / Math.max(1, rect.width)) * width;
            const ratio = Math.min(1, Math.max(0, (relX - padLeft) / Math.max(1, plotW)));
            setHoverIdx(Math.round(ratio * (count - 1)));
          }}
        >
          <defs>
            {series.map((s) => (
              <linearGradient key={s.id} id={`grad-${uid}-${s.id}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={s.color} stopOpacity="0.28" />
                <stop offset="100%" stopColor={s.color} stopOpacity="0.01" />
              </linearGradient>
            ))}
          </defs>

          {/* Horizontal Gridlines & Y Labels */}
          {yTicks.map((tv, idx) => {
            const y = yAt(tv);
            return (
              <g key={idx}>
                <line
                  x1={padLeft}
                  y1={y}
                  x2={width - padRight}
                  y2={y}
                  stroke="var(--cf-outline)"
                  strokeOpacity={idx === 0 ? 0.55 : 0.35}
                  strokeDasharray={idx === 0 ? undefined : '3 3'}
                  strokeWidth="1"
                />
                <text
                  x={padLeft - 8}
                  y={y + 3.5}
                  textAnchor="end"
                  className="fill-[var(--cf-muted)] font-mono text-[10px]"
                >
                  {valueFormatter(tv)}
                </text>
              </g>
            );
          })}

          {/* Typical Range Shaded Band */}
          {bandPath && (
            <path
              d={bandPath}
              fill="var(--cf-text-secondary)"
              fillOpacity="0.11"
              stroke="var(--cf-outline-strong)"
              strokeOpacity="0.28"
              strokeWidth="1"
            />
          )}

          {/* Area Fills + Lines */}
          {series.map((s) => (
            <g key={`${s.id}-${count}`}>
              {s.area && (
                <path
                  d={buildArea(s.values)}
                  fill={`url(#grad-${uid}-${s.id})`}
                  className="cf-chart-area"
                />
              )}
              <path
                d={buildPolyline(s.values)}
                fill="none"
                stroke={s.color}
                strokeWidth={s.dashed ? 1.8 : 2.3}
                strokeDasharray={s.dashed ? '5 4' : undefined}
                strokeLinecap="round"
                strokeLinejoin="round"
                className={s.dashed ? 'cf-chart-area' : 'cf-chart-line'}
              />
            </g>
          ))}

          {/* Upload Markers on X-Axis */}
          {uploadDots &&
            uploadDots.map((uploads, idx) =>
              uploads > 0 && (count <= 35 || idx % 3 === 0) ? (
                <circle
                  key={`up-${idx}`}
                  cx={xAt(idx)}
                  cy={padTop + plotH}
                  r={2.4}
                  fill="var(--cf-text-secondary)"
                  fillOpacity="0.75"
                />
              ) : null,
            )}

          {/* X-Axis Labels */}
          {labels.map((lbl, idx) => {
            const isEdge = idx === 0 || idx === count - 1;
            const tooCloseToEnd = !isEdge && count - 1 - idx < Math.max(2, Math.floor(xStep * 0.65));
            if (!isEdge && (idx % xStep !== 0 || tooCloseToEnd)) return null;
            return (
              <text
                key={`${lbl}-${idx}`}
                x={xAt(idx)}
                y={height - 6}
                textAnchor={idx === 0 ? 'start' : idx === count - 1 ? 'end' : 'middle'}
                className="fill-[var(--cf-muted)] font-mono text-[10px]"
              >
                {lbl}
              </text>
            );
          })}

          {/* Hover Crosshair & Points */}
          {activeIdx !== null && (
            <g>
              <line
                x1={xAt(activeIdx)}
                y1={padTop}
                x2={xAt(activeIdx)}
                y2={padTop + plotH}
                stroke="var(--cf-outline-strong)"
                strokeOpacity="0.8"
                strokeWidth="1"
                strokeDasharray="3 3"
              />
              {series.map((s) => (
                <circle
                  key={`pt-${s.id}`}
                  cx={xAt(activeIdx)}
                  cy={yAt(s.values[activeIdx] ?? 0)}
                  r="4"
                  fill={s.color}
                  stroke="var(--cf-surface)"
                  strokeWidth="1.5"
                />
              ))}
            </g>
          )}
        </svg>

        {/* Floating Tooltip */}
        {activeIdx !== null && (
          <div
            className="cf-glass-panel pointer-events-none absolute top-2 z-20 min-w-[172px] rounded-2xl border border-[var(--cf-outline)] p-3 text-[11px] shadow-2xl backdrop-blur-xl"
            style={{
              left: activeIdx > count * 0.62 ? undefined : `${Math.min(72, (activeIdx / Math.max(1, count - 1)) * 85 + 6)}%`,
              right: activeIdx > count * 0.62 ? `${Math.min(72, ((count - 1 - activeIdx) / Math.max(1, count - 1)) * 85 + 6)}%` : undefined,
            }}
          >
            <div className="mb-1.5 border-b border-border/70 pb-1 font-semibold text-foreground">
              {labels[activeIdx]}
            </div>
            <div className="space-y-1">
              {series.map((s) => (
                <div key={`tt-${s.id}`} className="flex items-center justify-between gap-3">
                  <span className="flex items-center gap-1.5 text-[var(--cf-text-secondary)]">
                    <span className="h-2 w-2 rounded-full" style={{ backgroundColor: s.color }} />
                    {s.label}
                  </span>
                  <span className="font-mono font-semibold text-foreground tabular-nums">
                    {valueFormatter(s.values[activeIdx] ?? 0)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export function MicroBarHistogram({
  items,
  barColor = 'var(--cf-primary)',
  height = 84,
  valueFormatter = formatCompactNumber,
}: {
  items: Array<{ label: string; value: number; secondaryValue?: number }>;
  barColor?: string;
  height?: number;
  valueFormatter?: (v: number) => string;
}) {
  const [hovered, setHovered] = useState<number | null>(null);
  if (items.length === 0) {
    return (
      <div className="cf-recessed-surface flex h-24 items-center justify-center rounded-xl px-3 text-center text-[11px] text-muted-foreground">
        No realtime histogram data available yet.
      </div>
    );
  }
  const maxVal = Math.max(
    1,
    ...items.map((i) => Math.max(safeFinite(i.value, 0), safeFinite(i.secondaryValue, 0))),
  );

  return (
    <div className="space-y-1.5">
      <div className="flex h-5 items-center justify-between text-[11px]">
        {hovered !== null && items[hovered] ? (
          <>
            <span className="font-mono text-muted-foreground">{items[hovered].label}</span>
            <span className="font-mono font-semibold text-foreground tabular-nums">
              {valueFormatter(safeFinite(items[hovered].value, 0))}
            </span>
          </>
        ) : (
          <span className="text-muted-foreground">Hover bars for hourly detail</span>
        )}
      </div>
      <div
        className="cf-recessed-surface flex items-end gap-[2px] rounded-xl px-1.5 pt-2 pb-1"
        style={{ height }}
        onMouseLeave={() => setHovered(null)}
      >
        {items.map((item, idx) => {
          const pct = Math.max(6, Math.min(100, (Math.max(0, safeFinite(item.value, 0)) / maxVal) * 100));
          const isHov = hovered === idx;
          return (
            <div
              key={`${item.label}-${idx}`}
              onMouseEnter={() => setHovered(idx)}
              className="group relative flex h-full flex-1 items-end"
            >
              <div
                className="cf-bar-rise w-full rounded-t-xs transition-all duration-150"
                style={{
                  height: `${pct}%`,
                  backgroundColor: barColor,
                  opacity: hovered === null ? 0.85 : isHov ? 1 : 0.28,
                  animationDelay: `${Math.min(360, idx * 10)}ms`,
                }}
              />
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function RetentionCurveChart({
  points,
  accentColor = 'var(--cf-primary)',
}: {
  points: Array<{ pct_progress: number; retention_pct: number; typical_low?: number; typical_high?: number }>;
  accentColor?: string;
}) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  if (points.length === 0) {
    return (
      <div className="cf-recessed-surface flex h-40 items-center justify-center rounded-2xl px-4 text-center text-xs text-muted-foreground">
        No retention curve data available. Requires YouTube Analytics retention metrics.
      </div>
    );
  }
  const width = 560;
  const height = 185;
  const padL = 40;
  const padR = 14;
  const padT = 14;
  const padB = 26;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const maxY = Math.max(105, ...points.map((p) => safeFinite(p.retention_pct, 0)));

  const xAt = (pct: number) => padL + (Math.max(0, Math.min(100, safeFinite(pct, 0))) / 100) * plotW;
  const yAt = (val: number) => padT + plotH - (Math.max(0, safeFinite(val, 0)) / maxY) * plotH;

  const linePath = points
    .map((p, i) => `${i === 0 ? 'M' : 'L'}${xAt(p.pct_progress).toFixed(1)},${yAt(p.retention_pct).toFixed(1)}`)
    .join(' ');

  const hasTypicalBand = points.every(
    (p) => typeof p.typical_low === 'number' && typeof p.typical_high === 'number',
  );
  const bandPath = hasTypicalBand
    ? [
        ...points.map(
          (p, i) =>
            `${i === 0 ? 'M' : 'L'}${xAt(p.pct_progress).toFixed(1)},${yAt(p.typical_high ?? 0).toFixed(1)}`,
        ),
        ...[...points]
          .reverse()
          .map(
            (p) =>
              `L${xAt(p.pct_progress).toFixed(1)},${yAt(p.typical_low ?? 0).toFixed(1)}`,
          ),
        'Z',
      ].join(' ')
    : null;

  const active = hoverIdx !== null ? points[hoverIdx] : null;

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between text-[11px]">
        <span className="text-muted-foreground">
          {hasTypicalBand ? 'Audience retention vs. typical Shorts range' : 'Audience retention curve'}
        </span>
        {active ? (
          <span className="font-mono font-semibold text-foreground">
            {active.pct_progress}% timeline → {active.retention_pct}% retained
          </span>
        ) : (
          <span className="font-mono text-muted-foreground">0% – 100% clip length</span>
        )}
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-auto w-full overflow-visible"
        onMouseLeave={() => setHoverIdx(null)}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          const relX = ((e.clientX - rect.left) / Math.max(1, rect.width)) * width;
          const hoverPct = Math.min(100, Math.max(0, ((relX - padL) / Math.max(1, plotW)) * 100));
          let bestIdx = 0;
          let bestDist = Infinity;
          for (let i = 0; i < points.length; i++) {
            const d = Math.abs(safeFinite(points[i].pct_progress, 0) - hoverPct);
            if (d < bestDist) {
              bestDist = d;
              bestIdx = i;
            }
          }
          setHoverIdx(bestIdx);
        }}
      >
        {[0, 25, 50, 75, 100].map((v) => (
          <g key={v}>
            <line
              x1={padL}
              y1={yAt(v)}
              x2={width - padR}
              y2={yAt(v)}
              stroke={v === 100 ? 'var(--cf-outline-strong)' : 'var(--cf-outline)'}
              strokeOpacity={v === 100 ? 0.7 : 0.4}
              strokeDasharray={v === 100 ? '4 4' : '2 3'}
            />
            <text x={padL - 6} y={yAt(v) + 3.5} textAnchor="end" className="fill-[var(--cf-muted)] font-mono text-[10px]">
              {v}%
            </text>
          </g>
        ))}

        {bandPath && <path d={bandPath} fill="var(--cf-text-secondary)" fillOpacity="0.13" />}
        <path
          d={linePath}
          fill="none"
          stroke={accentColor}
          strokeWidth="2.4"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="cf-chart-line"
        />

        {[0, 25, 50, 75, 100].map((pct) => (
          <text
            key={pct}
            x={xAt(pct)}
            y={height - 6}
            textAnchor="middle"
            className="fill-[var(--cf-muted)] font-mono text-[10px]"
          >
            {pct}%
          </text>
        ))}

        {active && (
          <g>
            <line
              x1={xAt(active.pct_progress)}
              y1={padT}
              x2={xAt(active.pct_progress)}
              y2={padT + plotH}
              stroke="var(--cf-outline-strong)"
              strokeDasharray="3 3"
            />
            <circle
              cx={xAt(active.pct_progress)}
              cy={yAt(active.retention_pct)}
              r="4.5"
              fill={accentColor}
              stroke="var(--cf-surface)"
              strokeWidth="1.5"
            />
          </g>
        )}
      </svg>
    </div>
  );
}

export function ActivityHeatmapGrid({
  matrix,
}: {
  matrix: number[][];
  color?: 'purple' | 'blue' | 'amber' | 'monochrome';
}) {
  const [cell, setCell] = useState<{ day: string; hour: number; value: number } | null>(null);
  const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  if (!matrix || matrix.length === 0) {
    return (
      <div className="cf-recessed-surface flex h-40 items-center justify-center rounded-2xl px-4 text-center text-xs text-muted-foreground">
        No active-hours heatmap data synced for this account yet.
      </div>
    );
  }

  const cellBg = (val: number) => {
    const clean = Math.max(0, Math.min(100, safeFinite(val, 0)));
    const pct = Math.max(8, Math.min(96, Math.round(clean * 0.94)));
    return `color-mix(in srgb, var(--cf-primary) ${pct}%, var(--cf-surface-elevated))`;
  };

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <span className="text-muted-foreground">
          {cell
            ? `${cell.day} at ${String(cell.hour).padStart(2, '0')}:00 — Activity score ${cell.value}/100`
            : 'Hover cells to inspect peak viewer hours (local/UTC)'}
        </span>
        <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground">
          <span>Few</span>
          {[18, 42, 68, 92].map((s) => (
            <span
              key={s}
              className="inline-block h-2.5 w-2.5 rounded-xs"
              style={{ backgroundColor: cellBg(s) }}
            />
          ))}
          <span>Many</span>
        </div>
      </div>

      <div className="overflow-x-auto pb-1">
        <div className="min-w-[420px] space-y-1">
          {days.map((dName, dIdx) => (
            <div key={dName} className="flex items-center gap-1.5">
              <span className="w-8 shrink-0 font-mono text-[10px] text-muted-foreground">{dName}</span>
              <div
                className="grid flex-1 gap-[3px]"
                style={{ gridTemplateColumns: 'repeat(24, minmax(0, 1fr))' }}
              >
                {(matrix[dIdx] ?? []).map((val, hr) => (
                  <div
                    key={hr}
                    onMouseEnter={() => setCell({ day: dName, hour: hr, value: val })}
                    onMouseLeave={() => setCell(null)}
                    className="h-4 cursor-pointer rounded-[3px] transition-transform hover:scale-110 hover:ring-1 hover:ring-[var(--cf-primary)]"
                    style={{ backgroundColor: cellBg(val) }}
                    title={`${dName} ${String(hr).padStart(2, '0')}:00 — ${val}%`}
                  />
                ))}
              </div>
            </div>
          ))}
          <div className="flex items-center gap-1.5 pt-1">
            <span className="w-8 shrink-0" />
            <div className="flex flex-1 justify-between font-mono text-[10px] text-muted-foreground">
              <span>00:00</span>
              <span>06:00</span>
              <span>12:00</span>
              <span>18:00</span>
              <span>23:00</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export function DonutBreakdownChart({
  segments,
  centerTop,
  centerBottom,
  size = 136,
}: {
  segments: Array<{ label: string; value: number; color: string; displayText?: string }>;
  centerTop: string;
  centerBottom: string;
  size?: number;
}) {
  const rawSum = segments.reduce((s, item) => s + Math.max(0, safeFinite(item.value, 0)), 0);
  const total = Math.max(0.001, rawSum);
  const strokeW = 14;
  const radius = (size - strokeW) / 2;
  const circumference = 2 * Math.PI * radius;

  const arcItems =
    rawSum <= 0
      ? []
      : segments.reduce<
    Array<{ label: string; value: number; color: string; displayText?: string; dash: number; offset: number; nextCum: number }>
  >((acc, seg) => {
    const prevCum = acc.length > 0 ? acc[acc.length - 1].nextCum : 0;
    const frac = Math.max(0, safeFinite(seg.value, 0)) / total;
    acc.push({
      ...seg,
      dash: frac * circumference,
      offset: -prevCum * circumference,
      nextCum: prevCum + frac,
    });
    return acc;
  }, []);

  return (
    <div className="flex flex-wrap items-center gap-5">
      <div className="relative shrink-0" style={{ width: size, height: size }}>
        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90">
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke="var(--cf-surface-elevated)"
            strokeWidth={strokeW}
          />
          {arcItems.map((seg) => (
            <circle
              key={seg.label}
              cx={size / 2}
              cy={size / 2}
              r={radius}
              fill="none"
              stroke={seg.color}
              strokeWidth={strokeW}
              strokeDasharray={`${seg.dash} ${circumference}`}
              strokeDashoffset={seg.offset}
              strokeLinecap="butt"
            />
          ))}
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
          <span className="text-sm font-bold text-foreground tabular-nums">{centerTop}</span>
          <span className="text-[10px] text-muted-foreground">{centerBottom}</span>
        </div>
      </div>

      <div className="min-w-[140px] flex-1 space-y-2">
        {segments.map((seg) => {
          const safeVal = Math.max(0, safeFinite(seg.value, 0));
          const pct = rawSum <= 0 ? '0.0' : ((safeVal / total) * 100).toFixed(1);
          return (
            <div key={seg.label} className="flex items-center justify-between gap-2 text-xs">
              <span className="flex min-w-0 items-center gap-2 text-[var(--cf-text-secondary)]">
                <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: seg.color }} />
                <span className="truncate">{seg.label}</span>
              </span>
              <span className="shrink-0 font-mono font-semibold text-foreground tabular-nums">
                {seg.displayText ?? `${pct}%`}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function HorizontalRatioBar({
  items,
  heightClass = 'h-3',
}: {
  items: Array<{ label: string; pct: number; color: string }>;
  heightClass?: string;
}) {
  return (
    <div className="space-y-2.5">
      <div className={`flex w-full overflow-hidden rounded-full border border-border/50 bg-[var(--cf-surface-elevated)] ${heightClass}`}>
        {items.map((item) => {
          const safePct = Math.max(0, Math.min(100, safeFinite(item.pct, 0)));
          return (
            <div
              key={item.label}
              style={{ width: `${safePct}%`, backgroundColor: item.color }}
              title={`${item.label}: ${safePct}%`}
            />
          );
        })}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
        {items.map((item) => {
          const safePct = Math.max(0, Math.min(100, safeFinite(item.pct, 0)));
          return (
            <div key={item.label} className="flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: item.color }} />
              <span className="text-[var(--cf-text-secondary)]">{item.label}</span>
              <span className="font-mono font-semibold text-foreground tabular-nums">{safePct}%</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
