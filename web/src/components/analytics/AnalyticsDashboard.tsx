import { useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import {
  Calendar,
  CheckCircle2,
  Database,
  Download,
  Layers,
  Plug,
  RefreshCw,
  RotateCcw,
  Terminal,
  Upload,
} from 'lucide-react';
import { FacebookBrandIcon, InstagramBrandIcon, YouTubeBrandIcon } from './PlatformIcons';
import {
  DATE_RANGE_OPTIONS,
  formatCompactNumber,
  generateDemoAnalyticsSnapshot,
  validateAndParseAnalyticsSnapshot,
} from '../../data/analyticsMock';
import type {
  AnalyticsDateRange,
  AnalyticsPlatformTab,
  AnalyticsSnapshot,
  CrossPlatformClipMetric,
} from '../../types/analytics';
import type { ClipForgeConfig } from '../../types/config';
import { SegmentedControl } from '../ui/SegmentedControl';
import { ClipDetailModal } from './ClipDetailModal';
import { CustomPlatformAnalyticsView } from './CustomPlatformAnalyticsView';
import { FacebookAnalyticsView } from './FacebookAnalyticsView';
import { InstagramAnalyticsView } from './InstagramAnalyticsView';
import { TotalAnalyticsView } from './TotalAnalyticsView';
import { YouTubeAnalyticsView } from './YouTubeAnalyticsView';

const ANALYTICS_STORAGE_KEY = 'clipforge_analytics_snapshot_v1';

interface AnalyticsDashboardProps {
  config: ClipForgeConfig;
  onNotify?: (kind: 'success' | 'warning' | 'error', text: string) => void;
}

export function AnalyticsDashboard({ config, onNotify }: AnalyticsDashboardProps) {
  const [platformTab, setPlatformTab] = useState<AnalyticsPlatformTab>('total');
  const [dateRange, setDateRange] = useState<AnalyticsDateRange>('28d');
  const [importedSnapshot, setImportedSnapshot] = useState<AnalyticsSnapshot | null>(() => {
    try {
      const saved = window.localStorage.getItem(ANALYTICS_STORAGE_KEY);
      if (saved) {
        return validateAndParseAnalyticsSnapshot(JSON.parse(saved));
      }
    } catch {
      // Ignore corrupt cached analytics
    }
    return null;
  });
  const [apiUrl, setApiUrl] = useState('http://127.0.0.1:8765');
  const [syncing, setSyncing] = useState(false);
  const [showCliHelp, setShowCliHelp] = useState(false);
  const [selectedClip, setSelectedClip] = useState<CrossPlatformClipMetric | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    try {
      if (importedSnapshot) {
        window.localStorage.setItem(ANALYTICS_STORAGE_KEY, JSON.stringify(importedSnapshot));
      } else {
        window.localStorage.removeItem(ANALYTICS_STORAGE_KEY);
      }
    } catch {
      // Ignore storage quota errors
    }
  }, [importedSnapshot]);

  const activeSnapshot = useMemo(() => {
    if (importedSnapshot && importedSnapshot.date_range === dateRange) {
      return importedSnapshot;
    }
    return generateDemoAnalyticsSnapshot(config, dateRange);
  }, [config, dateRange, importedSnapshot]);

  const isCustomSnapshot = Boolean(importedSnapshot && importedSnapshot.date_range === dateRange);

  const handleImportFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const parsed = validateAndParseAnalyticsSnapshot(JSON.parse(text));
      setImportedSnapshot(parsed);
      setDateRange(parsed.date_range || '28d');
      onNotify?.(
        'success',
        `Loaded ${parsed.data_mode} analytics snapshot (${parsed.date_range}, ${formatCompactNumber(
          parsed.total.kpis.views.value,
        )} total views).`,
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Invalid analytics JSON.';
      onNotify?.('error', `Analytics import failed: ${msg}`);
    } finally {
      e.target.value = '';
    }
  };

  const handleExportAnalytics = () => {
    const jsonString = JSON.stringify(activeSnapshot, null, 2) + '\n';
    const blob = new Blob([jsonString], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `clipforge_analytics_${activeSnapshot.date_range}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    onNotify?.('success', `Exported clipforge_analytics_${activeSnapshot.date_range}.json`);
  };

  const handleLiveSync = async () => {
    setSyncing(true);
    try {
      const cleanBase = apiUrl.trim().replace(/\/+$/, '');
      const resp = await fetch(`${cleanBase}/api/analytics?range=${dateRange}`);
      if (!resp.ok) {
        throw new Error(`HTTP ${resp.status}`);
      }
      const data: unknown = await resp.json();
      const parsed = validateAndParseAnalyticsSnapshot(data);
      setImportedSnapshot(parsed);
      onNotify?.(
        'success',
        `Synced analytics from local server (${parsed.data_mode}, ${parsed.date_range}).`,
      );
    } catch (err) {
      setShowCliHelp(true);
      const msg = err instanceof Error ? err.message : 'Connection refused';
      onNotify?.(
        'warning',
        `Local analytics server not reachable (${msg}). Start it with "python -m clipforge.cli analytics-serve" or import temp/analytics.json.`,
      );
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="space-y-5" data-testid="analytics-dashboard">
      <input
        ref={fileRef}
        type="file"
        accept=".json,application/json"
        aria-label="Import analytics.json"
        data-testid="import-analytics-input"
        onChange={handleImportFile}
        className="hidden"
      />

      {/* Top Analytics Control Toolbar */}
      <div className="studio-surface flex flex-col gap-3 rounded-xl p-4">
        <div className="flex flex-col justify-between gap-3 2xl:flex-row 2xl:items-center">
          {/* 4 Platform Sub-Tabs: Total, YouTube, Instagram, Facebook */}
          <div className="min-w-0">
            <SegmentedControl<AnalyticsPlatformTab>
              kind="tabs"
              size="md"
              aria-label="Analytics Platform Sections"
              value={platformTab}
              onChange={setPlatformTab}
              options={[
                {
                  value: 'total',
                  label: 'Total',
                  testId: 'analytics-tab-total',
                  icon: <Layers className="h-3.5 w-3.5 text-white" />,
                  badge: formatCompactNumber(activeSnapshot.total.kpis.views.value),
                },
                {
                  value: 'youtube',
                  label: 'YouTube',
                  testId: 'analytics-tab-youtube',
                  icon: <YouTubeBrandIcon className="h-3.5 w-3.5 text-red-500" />,
                  badge: formatCompactNumber(activeSnapshot.youtube.kpis.views.value),
                },
                {
                  value: 'instagram',
                  label: 'Instagram',
                  testId: 'analytics-tab-instagram',
                  icon: <InstagramBrandIcon className="h-3.5 w-3.5 text-pink-400" />,
                  badge: formatCompactNumber(activeSnapshot.instagram.kpis.views.value),
                },
                {
                  value: 'facebook',
                  label: 'Facebook',
                  testId: 'analytics-tab-facebook',
                  icon: <FacebookBrandIcon className="h-3.5 w-3.5 text-blue-400" />,
                  badge: formatCompactNumber(activeSnapshot.facebook.kpis.views.value),
                },
                ...(activeSnapshot.custom_platforms ?? []).map((cp) => ({
                  value: cp.id,
                  label: cp.name,
                  testId: `analytics-tab-${cp.id}`,
                  icon: (
                    <Plug
                      className="h-3.5 w-3.5"
                      style={{ color: cp.accent_color || '#38bdf8' }}
                    />
                  ),
                  badge: formatCompactNumber(cp.kpis.views.value),
                })),
              ]}
            />
          </div>

          {/* Date Range + Quick Chips + Sync Actions */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="hidden items-center gap-1 rounded-lg border border-white/[0.08] bg-black/45 p-1 sm:inline-flex">
              {(
                [
                  { id: '7d', label: '7d' },
                  { id: '28d', label: '28d' },
                  { id: 'since_published', label: 'Since published' },
                ] as const
              ).map((chip) => (
                <button
                  key={chip.id}
                  type="button"
                  onClick={() => setDateRange(chip.id)}
                  className={`cursor-pointer rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
                    dateRange === chip.id
                      ? 'bg-white text-zinc-950 font-semibold'
                      : 'text-zinc-400 hover:text-zinc-100'
                  }`}
                >
                  {chip.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-1.5 rounded-lg border border-white/[0.1] bg-white/[0.04] px-2.5 py-1.5">
              <Calendar className="h-3.5 w-3.5 text-zinc-300" />
              <select
                value={dateRange}
                onChange={(e) => setDateRange(e.target.value as AnalyticsDateRange)}
                aria-label="Analytics Date Range"
                data-testid="analytics-date-range"
                className="bg-transparent text-xs font-medium text-foreground outline-none"
              >
                {DATE_RANGE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value} className="bg-[#0d0d11] text-foreground">
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-white/[0.1] bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-zinc-200 transition-all hover:border-white/25 hover:bg-white/[0.08]"
            >
              <Upload className="h-3.5 w-3.5 text-zinc-300" />
              Import JSON
            </button>

            <button
              type="button"
              onClick={handleExportAnalytics}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-white/[0.1] bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-zinc-200 transition-all hover:border-white/25 hover:bg-white/[0.08]"
            >
              <Download className="h-3.5 w-3.5" />
              Export
            </button>

            <button
              type="button"
              onClick={handleLiveSync}
              disabled={syncing}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-white px-3 py-1.5 text-xs font-semibold text-zinc-950 shadow-sm transition-all hover:bg-zinc-200 disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
              {syncing ? 'Syncing...' : 'Sync Live API'}
            </button>

            <button
              type="button"
              onClick={() => setShowCliHelp((v) => !v)}
              aria-label="Toggle live API bridge instructions"
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-white/[0.1] bg-white/[0.04] px-2.5 py-1.5 text-xs text-muted-foreground hover:text-foreground"
            >
              <Terminal className="h-3.5 w-3.5" />
            </button>

            {isCustomSnapshot && (
              <button
                type="button"
                onClick={() => {
                  setImportedSnapshot(null);
                  onNotify?.('success', 'Switched back to Demo Telemetry generated from config.');
                }}
                className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/15 px-2.5 py-1.5 text-xs font-medium text-amber-200"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset Demo
              </button>
            )}
          </div>
        </div>

        {/* Status Strip */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2.5 text-[11px]">
          <div className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-1.5 font-medium text-slate-300">
              <Database className="h-3.5 w-3.5 text-primary" />
              Data Mode:{' '}
              <span
                className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                  activeSnapshot.data_mode === 'live_api'
                    ? 'bg-emerald-500/15 text-emerald-400'
                    : activeSnapshot.data_mode === 'hybrid'
                      ? 'bg-sky-500/15 text-sky-300'
                      : 'bg-amber-500/15 text-amber-300'
                }`}
              >
                {activeSnapshot.data_mode}
              </span>
            </span>

            {(['youtube', 'instagram', 'facebook'] as const).map((plat) => {
              const st = activeSnapshot.connected_sources[plat];
              return (
                <span key={plat} className="inline-flex items-center gap-1 text-muted-foreground">
                  <CheckCircle2
                    className={`h-3 w-3 ${st?.connected ? 'text-emerald-400' : 'text-slate-500'}`}
                  />
                  <span className="capitalize">{plat}:</span>
                  <span className="font-mono text-slate-300">
                    {st?.connected ? 'Live' : 'Demo'}
                  </span>
                </span>
              );
            })}
            {(activeSnapshot.custom_platforms ?? []).map((cp) => (
              <span key={cp.id} className="inline-flex items-center gap-1 text-muted-foreground">
                <CheckCircle2
                  className={`h-3 w-3 ${cp.connected ? 'text-emerald-400' : 'text-slate-500'}`}
                />
                <span>{cp.name}:</span>
                <span className="font-mono text-slate-300">
                  {cp.connected ? 'Live' : 'Demo'}
                </span>
              </span>
            ))}
          </div>

          <span className="font-mono text-[10px] text-muted-foreground">
            Window: {activeSnapshot.date_range} ({activeSnapshot.days}d) • Updated{' '}
            {activeSnapshot.generated_at.slice(0, 16).replace('T', ' ')} UTC
          </span>
        </div>

        {/* Collapsible Live Sync CLI Guide */}
        {showCliHelp && (
          <div className="space-y-2 rounded-xl border border-border bg-background/70 p-3.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-foreground">
                Connect Real YouTube Studio, Instagram &amp; Facebook Insights
              </span>
              <div className="flex items-center gap-2">
                <label htmlFor="analytics-api-url" className="text-[11px] text-muted-foreground">
                  Bridge URL:
                </label>
                <input
                  id="analytics-api-url"
                  type="text"
                  value={apiUrl}
                  onChange={(e) => setApiUrl(e.target.value)}
                  className="w-44 rounded-md border border-border bg-muted px-2 py-1 font-mono text-[11px] text-foreground outline-none focus:border-primary"
                />
              </div>
            </div>
            <p className="text-muted-foreground">
              Run either command from your ClipForge Python `.venv` using your `.env` credentials:
            </p>
            <div className="grid grid-cols-1 gap-2 font-mono text-[11px] md:grid-cols-2">
              <div className="rounded-lg border border-border/70 bg-card px-3 py-2 text-slate-200">
                <div className="text-[10px] text-muted-foreground"># Live local HTTP bridge for Sync Live API:</div>
                python -m clipforge.cli analytics-serve --port 8765
              </div>
              <div className="rounded-lg border border-border/70 bg-card px-3 py-2 text-slate-200">
                <div className="text-[10px] text-muted-foreground"># Export snapshot file for Import JSON:</div>
                python -m clipforge.cli analytics-sync --range {dateRange} --output temp/analytics.json
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Render Selected Platform Analytics Dashboard */}
      {platformTab === 'total' && (
        <TotalAnalyticsView
          snapshot={activeSnapshot}
          onNavigatePlatform={setPlatformTab}
          onSelectClip={setSelectedClip}
        />
      )}
      {platformTab === 'youtube' && (
        <YouTubeAnalyticsView snapshot={activeSnapshot} onSelectClip={setSelectedClip} />
      )}
      {platformTab === 'instagram' && (
        <InstagramAnalyticsView snapshot={activeSnapshot} onSelectClip={setSelectedClip} />
      )}
      {platformTab === 'facebook' && (
        <FacebookAnalyticsView snapshot={activeSnapshot} onSelectClip={setSelectedClip} />
      )}
      {(() => {
        const activeCustom = (activeSnapshot.custom_platforms ?? []).find(
          (cp) => cp.id === platformTab,
        );
        return activeCustom ? <CustomPlatformAnalyticsView platform={activeCustom} /> : null;
      })()}

      {/* Cross-Platform Clip Detail Inspector Modal */}
      <ClipDetailModal clip={selectedClip} onClose={() => setSelectedClip(null)} />
    </div>
  );
}
