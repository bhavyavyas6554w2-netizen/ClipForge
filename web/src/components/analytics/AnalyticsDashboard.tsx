import { useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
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
import { PANEL_SWITCH_TRANSITION, SOFT_LAYOUT_SPRING, TACTILE_TAP } from '../../utils/motion';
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
      let parsedUrl: URL;
      try {
        parsedUrl = new URL(cleanBase);
      } catch {
        throw new Error('Bridge URL must be a valid http(s) URL (e.g. http://127.0.0.1:8765).');
      }
      if (parsedUrl.protocol !== 'http:' && parsedUrl.protocol !== 'https:') {
        throw new Error('Only http:// or https:// Bridge URLs are allowed.');
      }
      if (parsedUrl.username || parsedUrl.password) {
        throw new Error('Bridge URL must not include embedded credentials.');
      }
      const resp = await fetch(
        `${parsedUrl.origin}${parsedUrl.pathname.replace(/\/+$/, '')}/api/analytics?range=${encodeURIComponent(dateRange)}`,
      );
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
      <div className="cf-glass-panel flex flex-col gap-3.5 rounded-3xl p-4 sm:p-5">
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
                  icon: <Layers className="h-3.5 w-3.5 text-current" />,
                  badge: formatCompactNumber(activeSnapshot.total.kpis.views.value),
                },
                {
                  value: 'youtube',
                  label: 'YouTube',
                  testId: 'analytics-tab-youtube',
                  icon: <YouTubeBrandIcon className="h-3.5 w-3.5 text-current" />,
                  badge: formatCompactNumber(activeSnapshot.youtube.kpis.views.value),
                },
                {
                  value: 'instagram',
                  label: 'Instagram',
                  testId: 'analytics-tab-instagram',
                  icon: <InstagramBrandIcon className="h-3.5 w-3.5 text-current" />,
                  badge: formatCompactNumber(activeSnapshot.instagram.kpis.views.value),
                },
                {
                  value: 'facebook',
                  label: 'Facebook',
                  testId: 'analytics-tab-facebook',
                  icon: <FacebookBrandIcon className="h-3.5 w-3.5 text-current" />,
                  badge: formatCompactNumber(activeSnapshot.facebook.kpis.views.value),
                },
                ...(activeSnapshot.custom_platforms ?? []).map((cp) => ({
                  value: cp.id,
                  label: cp.name,
                  testId: `analytics-tab-${cp.id}`,
                  icon: <Plug className="h-3.5 w-3.5 text-current" />,
                  badge: formatCompactNumber(cp.kpis.views.value),
                })),
              ]}
            />
          </div>

          {/* Date Range + Quick Chips + Sync Actions */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="cf-recessed-surface hidden items-center gap-1 rounded-full p-1 sm:inline-flex">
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
                  className={`cursor-pointer rounded-full px-2.5 py-1 text-[11px] font-medium transition-all ${
                    dateRange === chip.id
                      ? 'bg-primary font-semibold text-primary-foreground shadow-sm'
                      : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  {chip.label}
                </button>
              ))}
            </div>

            <div className="inline-flex items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1.5 transition-colors hover:border-[var(--cf-outline-strong)]">
              <Calendar className="h-3.5 w-3.5 text-muted-foreground" />
              <select
                value={dateRange}
                onChange={(e) => setDateRange(e.target.value as AnalyticsDateRange)}
                aria-label="Analytics Date Range"
                data-testid="analytics-date-range"
                className="cursor-pointer bg-transparent text-xs font-medium text-foreground outline-none"
              >
                {DATE_RANGE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value} className="bg-card text-foreground">
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <motion.button
              type="button"
              whileTap={TACTILE_TAP}
              onClick={() => fileRef.current?.click()}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] hover:bg-[var(--cf-surface-elevated)] sm:px-3.5"
            >
              <Upload className="h-3.5 w-3.5 text-muted-foreground" />
              Import JSON
            </motion.button>

            <motion.button
              type="button"
              whileTap={TACTILE_TAP}
              onClick={handleExportAnalytics}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] hover:bg-[var(--cf-surface-elevated)] sm:px-3.5"
            >
              <Download className="h-3.5 w-3.5 text-muted-foreground" />
              Export
            </motion.button>

            <motion.button
              type="button"
              whileTap={TACTILE_TAP}
              onClick={handleLiveSync}
              disabled={syncing}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground shadow-sm transition-opacity hover:opacity-90 disabled:opacity-60 sm:px-4"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
              {syncing ? 'Syncing...' : 'Sync Live API'}
            </motion.button>

            <motion.button
              type="button"
              whileTap={TACTILE_TAP}
              onClick={() => setShowCliHelp((v) => !v)}
              aria-label="Toggle live API bridge instructions"
              className={`inline-flex cursor-pointer items-center justify-center rounded-full border p-2 text-xs transition-colors ${
                showCliHelp
                  ? 'border-[var(--cf-outline-strong)] bg-primary text-primary-foreground'
                  : 'border-border bg-accent text-muted-foreground hover:border-[var(--cf-outline-strong)] hover:text-foreground'
              }`}
            >
              <Terminal className="h-3.5 w-3.5" />
            </motion.button>

            {isCustomSnapshot && (
              <motion.button
                type="button"
                whileTap={TACTILE_TAP}
                onClick={() => {
                  setImportedSnapshot(null);
                  onNotify?.('success', 'Switched back to Demo Telemetry generated from config.');
                }}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-[var(--cf-outline-strong)] bg-accent px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-[var(--cf-surface-elevated)]"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset Demo
              </motion.button>
            )}
          </div>
        </div>

        {/* Status Strip */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2.5 text-[11px]">
          <div className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-1.5 font-medium text-[var(--cf-text-secondary)]">
              <Database className="h-3.5 w-3.5 text-foreground" />
              Data Mode:{' '}
              <span
                className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                  activeSnapshot.data_mode === 'live_api'
                    ? 'border-[var(--cf-outline-strong)] bg-primary text-primary-foreground'
                    : activeSnapshot.data_mode === 'hybrid'
                      ? 'border-[var(--cf-outline)] bg-accent text-foreground'
                      : 'border-border bg-[var(--cf-surface-elevated)] text-[var(--cf-text-secondary)]'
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
                    className={`h-3 w-3 ${st?.connected ? 'text-foreground' : 'text-muted-foreground/55'}`}
                  />
                  <span className="capitalize">{plat}:</span>
                  <span className="font-mono font-medium text-foreground">
                    {st?.connected ? 'Live' : 'Demo'}
                  </span>
                </span>
              );
            })}
            {(activeSnapshot.custom_platforms ?? []).map((cp) => (
              <span key={cp.id} className="inline-flex items-center gap-1 text-muted-foreground">
                <CheckCircle2
                  className={`h-3 w-3 ${cp.connected ? 'text-foreground' : 'text-muted-foreground/55'}`}
                />
                <span>{cp.name}:</span>
                <span className="font-mono font-medium text-foreground">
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
        <AnimatePresence initial={false}>
          {showCliHelp && (
            <motion.div
              key="cli-help"
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: 'auto' }}
              exit={{ opacity: 0, height: 0 }}
              transition={SOFT_LAYOUT_SPRING}
              className="overflow-hidden"
            >
              <div className="cf-recessed-surface space-y-2.5 rounded-2xl p-4 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-foreground">
                    Connect Real YouTube Studio, Instagram &amp; Facebook Insights
                  </span>
                  <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
                    <label htmlFor="analytics-api-url" className="text-[11px] text-muted-foreground">
                      Bridge URL:
                    </label>
                    <input
                      id="analytics-api-url"
                      type="text"
                      value={apiUrl}
                      onChange={(e) => setApiUrl(e.target.value)}
                      className="cf-glass-panel w-full rounded-lg px-2.5 py-1 font-mono text-[11px] text-foreground outline-none focus:border-[var(--cf-outline-strong)] sm:w-44"
                    />
                  </div>
                </div>
                <p className="text-muted-foreground">
                  Run either command from your ClipForge Python `.venv` using your `.env` credentials:
                </p>
                <div className="grid grid-cols-1 gap-2.5 font-mono text-[11px] md:grid-cols-2">
                  <div className="cf-glass-panel overflow-x-auto rounded-xl px-3.5 py-2.5 text-foreground">
                    <div className="mb-0.5 text-[10px] text-muted-foreground"># Live local HTTP bridge for Sync Live API:</div>
                    python -m clipforge.cli analytics-serve --port 8765
                  </div>
                  <div className="cf-glass-panel overflow-x-auto rounded-xl px-3.5 py-2.5 text-foreground">
                    <div className="mb-0.5 text-[10px] text-muted-foreground"># Export snapshot file for Import JSON:</div>
                    python -m clipforge.cli analytics-sync --range {dateRange} --output temp/analytics.json
                  </div>
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {/* Render Selected Platform Analytics Dashboard */}
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={platformTab}
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -6 }}
          transition={PANEL_SWITCH_TRANSITION}
        >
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
        </motion.div>
      </AnimatePresence>

      {/* Cross-Platform Clip Detail Inspector Modal */}
      <ClipDetailModal clip={selectedClip} onClose={() => setSelectedClip(null)} />
    </div>
  );
}
