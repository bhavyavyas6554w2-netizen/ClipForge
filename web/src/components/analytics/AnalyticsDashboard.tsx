import { useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  Cloud,
  Database,
  Download,
  Info,
  Layers,
  Plug,
  RefreshCw,
  RotateCcw,
  Terminal,
  Upload,
} from 'lucide-react';
import { FacebookBrandIcon, InstagramBrandIcon, YouTubeBrandIcon } from './PlatformIcons';
import {
  CLOUD_SNAPSHOT_MISSING_MESSAGE,
  DATE_RANGE_OPTIONS,
  GitHubSnapshotMissingError,
  createEmptyAnalyticsSnapshot,
  dispatchAnalyticsSyncWorkflow,
  fetchGitHubAnalyticsSnapshot,
  fetchProxyAnalyticsSnapshot,
  formatCompactNumber,
  formatPlatformStatusLabel,
  formatSyncModeLabel,
  validateAndParseAnalyticsSnapshot,
} from '../../utils/analyticsSnapshot';
import { loadGitHubConnection, validateGitHubConnection } from '../../utils/manualClip';
import {
  detectOpsBackend,
  dispatchAnalyticsSyncViaOps,
  type OpsBackendInfo,
} from '../../utils/opsClient';
import type {
  AnalyticsDateRange,
  AnalyticsPlatformTab,
  AnalyticsSnapshot,
  CrossPlatformClipMetric,
} from '../../types/analytics';
import type { ClipForgeConfig } from '../../types/config';
import {
  GLIDE_PILL_SPRING,
  PANEL_TRANSITION,
  SOFT_LAYOUT_SPRING,
  TACTILE_PRESS_SPRING,
  type ModalOriginRect,
} from '../../utils/motion';
import { CopyConfirmIcon, TactileButton } from '../ui/MotionPrimitives';
import { SegmentedControl } from '../ui/SegmentedControl';
import { StudioSelect } from '../ui/StudioSelect';
import { ClipDetailModal } from './ClipDetailModal';
import { CustomPlatformAnalyticsView } from './CustomPlatformAnalyticsView';
import { FacebookAnalyticsView } from './FacebookAnalyticsView';
import { InstagramAnalyticsView } from './InstagramAnalyticsView';
import { TotalAnalyticsView } from './TotalAnalyticsView';
import { YouTubeAnalyticsView } from './YouTubeAnalyticsView';

const ANALYTICS_STORAGE_PREFIX = 'clipforge_analytics_snapshot_v1';
const BUILTIN_ANALYTICS_TABS = new Set(['total', 'youtube', 'instagram', 'facebook']);

function getAnalyticsStorageKey(repo: string): string {
  const norm = repo.trim().toLowerCase().replace(/[^a-z0-9._/-]/g, '_');
  return `${ANALYTICS_STORAGE_PREFIX}:${norm || 'local'}`;
}

interface AnalyticsDashboardProps {
  config: ClipForgeConfig;
  onNotify?: (kind: 'success' | 'warning' | 'error', text: string) => void;
}

export function AnalyticsDashboard({ config, onNotify }: AnalyticsDashboardProps) {
  const [ghConn, setGhConn] = useState(() => loadGitHubConnection());
  const [opsBackend, setOpsBackend] = useState<OpsBackendInfo>(() => ({
    mode: validateGitHubConnection(loadGitHubConnection()) === null ? 'client_pat' : 'disconnected',
    repo: loadGitHubConnection().repo.trim(),
    branch: loadGitHubConnection().branch.trim() || 'main',
    proxyAvailable: false,
  }));
  const connRepoKey = (opsBackend.mode === 'cloudflare_proxy' ? opsBackend.repo : ghConn.repo)
    .trim()
    .toLowerCase();
  const storageKey = useMemo(() => getAnalyticsStorageKey(connRepoKey), [connRepoKey]);

  const initialSnapshot = useMemo(() => {
    try {
      const saved = window.localStorage.getItem(getAnalyticsStorageKey(loadGitHubConnection().repo));
      if (saved) {
        return validateAndParseAnalyticsSnapshot(JSON.parse(saved));
      }
    } catch {
      try {
        window.localStorage.removeItem(getAnalyticsStorageKey(loadGitHubConnection().repo));
      } catch {
        // Ignore storage errors
      }
    }
    return null;
  }, []);

  const [platformTab, setPlatformTab] = useState<AnalyticsPlatformTab>('total');
  const [dateRange, setDateRange] = useState<AnalyticsDateRange>(
    () => initialSnapshot?.date_range ?? '28d',
  );
  const [importedSnapshot, setImportedSnapshot] = useState<AnalyticsSnapshot | null>(initialSnapshot);
  const [apiUrl, setApiUrl] = useState(() =>
    typeof window !== 'undefined' && window.location.port === '8765'
      ? window.location.origin
      : 'http://127.0.0.1:8765',
  );
  const [syncing, setSyncing] = useState(false);
  const [dispatchingCloud, setDispatchingCloud] = useState(false);
  const [cloudNotice, setCloudNotice] = useState<string | null>(null);
  const [showCliHelp, setShowCliHelp] = useState(false);
  const [selectedClip, setSelectedClip] = useState<CrossPlatformClipMetric | null>(null);
  const [selectedClipOrigin, setSelectedClipOrigin] = useState<ModalOriginRect | null>(null);
  const [exportConfirmed, setExportConfirmed] = useState(false);

  const handleSelectClip = (clip: CrossPlatformClipMetric, originRect?: ModalOriginRect | null) => {
    setSelectedClipOrigin(originRect ?? null);
    setSelectedClip(clip);
  };
  const fileRef = useRef<HTMLInputElement>(null);
  const mountedRef = useRef(true);
  const syncLockRef = useRef(false);
  const dispatchLockRef = useRef(false);
  const importLockRef = useRef(false);
  const syncSeqRef = useRef(0);
  const activeAbortRef = useRef<AbortController | null>(null);
  const exportTimerRef = useRef<number | null>(null);
  const prefersReduced = useReducedMotion();

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      activeAbortRef.current?.abort();
      if (exportTimerRef.current !== null) window.clearTimeout(exportTimerRef.current);
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void detectOpsBackend(controller.signal).then((detected) => {
      if (!mountedRef.current) return;
      setOpsBackend(detected);
    });
    return () => controller.abort();
  }, []);

  const isProxyConnected = opsBackend.mode === 'cloudflare_proxy';
  const isGitHubConnected = useMemo(
    () => isProxyConnected || validateGitHubConnection(ghConn) === null,
    [ghConn, isProxyConnected],
  );

  useEffect(() => {
    const syncRepoIdentity = () => {
      const latestConn = loadGitHubConnection();
      const currentRepo = latestConn.repo.trim().toLowerCase();
      if (currentRepo !== connRepoKey) {
        syncSeqRef.current += 1;
        activeAbortRef.current?.abort();
        setGhConn(latestConn);
        setImportedSnapshot(null);
      }
    };
    window.addEventListener('storage', syncRepoIdentity);
    window.addEventListener('focus', syncRepoIdentity);
    return () => {
      window.removeEventListener('storage', syncRepoIdentity);
      window.removeEventListener('focus', syncRepoIdentity);
    };
  }, [connRepoKey]);

  useEffect(() => {
    try {
      if (importedSnapshot) {
        window.localStorage.setItem(storageKey, JSON.stringify(importedSnapshot));
      } else {
        window.localStorage.removeItem(storageKey);
      }
    } catch {
      // Ignore storage quota errors
    }
  }, [importedSnapshot, storageKey]);

  const activeSnapshot = useMemo(() => {
    if (importedSnapshot && importedSnapshot.date_range === dateRange) {
      return importedSnapshot;
    }
    return createEmptyAnalyticsSnapshot(config, dateRange);
  }, [config, dateRange, importedSnapshot]);

  const effectivePlatformTab: AnalyticsPlatformTab = useMemo(() => {
    if (BUILTIN_ANALYTICS_TABS.has(platformTab)) return platformTab;
    const exists = (activeSnapshot.custom_platforms ?? []).some((cp) => cp.id === platformTab);
    return exists ? platformTab : 'total';
  }, [activeSnapshot.custom_platforms, platformTab]);

  const isCustomSnapshot = Boolean(importedSnapshot && importedSnapshot.date_range === dateRange);
  const hasLiveData = activeSnapshot.data_mode === 'live' || activeSnapshot.data_mode === 'partial';

  const handleImportFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || importLockRef.current) {
      e.target.value = '';
      return;
    }
    importLockRef.current = true;
    const seq = ++syncSeqRef.current;
    activeAbortRef.current?.abort();
    try {
      const text = await file.text();
      if (!mountedRef.current || seq !== syncSeqRef.current) return;
      const parsed = validateAndParseAnalyticsSnapshot(JSON.parse(text));
      setImportedSnapshot(parsed);
      setDateRange(parsed.date_range || '28d');
      onNotify?.(
        'success',
        `Loaded ${formatSyncModeLabel(parsed.data_mode)} analytics snapshot (${parsed.date_range}, ${formatCompactNumber(
          parsed.total.kpis.views.value,
        )} total views).`,
      );
    } catch (err) {
      if (!mountedRef.current || seq !== syncSeqRef.current) return;
      const msg = err instanceof Error ? err.message : 'Invalid analytics JSON.';
      onNotify?.('error', `Analytics import failed: ${msg}`);
    } finally {
      importLockRef.current = false;
      e.target.value = '';
    }
  };

  const handleExportAnalytics = () => {
    const jsonString = JSON.stringify(activeSnapshot, null, 2) + '\n';
    const blob = new Blob([jsonString], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `analytics_snapshot_${activeSnapshot.date_range}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    setExportConfirmed(true);
    if (exportTimerRef.current !== null) window.clearTimeout(exportTimerRef.current);
    exportTimerRef.current = window.setTimeout(() => {
      if (mountedRef.current) setExportConfirmed(false);
    }, 1500);
    onNotify?.('success', `Exported analytics_snapshot_${activeSnapshot.date_range}.json`);
  };

  const handleLiveSync = async () => {
    if (syncLockRef.current) return;
    syncLockRef.current = true;
    const seq = ++syncSeqRef.current;
    activeAbortRef.current?.abort();
    const controller = new AbortController();
    activeAbortRef.current = controller;

    setSyncing(true);
    setCloudNotice(null);
    const liveGhConn = loadGitHubConnection();
    const liveGhConnected = isProxyConnected || validateGitHubConnection(liveGhConn) === null;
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

      const isHttpsOrigin =
        typeof window !== 'undefined' && window.location.protocol === 'https:';
      const isLocalLoopback =
        parsedUrl.protocol === 'http:' &&
        (parsedUrl.hostname === '127.0.0.1' ||
          parsedUrl.hostname === 'localhost' ||
          parsedUrl.hostname === '[::1]');

      const syncFromGitHub = async () => {
        const ghSnapshot = isProxyConnected
          ? await fetchProxyAnalyticsSnapshot({ signal: controller.signal })
          : await fetchGitHubAnalyticsSnapshot(liveGhConn, {
              signal: controller.signal,
            });
        if (!mountedRef.current || seq !== syncSeqRef.current) return;
        setImportedSnapshot(ghSnapshot);
        setDateRange(ghSnapshot.date_range || dateRange);
        setCloudNotice(null);
        const repoLabel = isProxyConnected ? opsBackend.repo : liveGhConn.repo;
        onNotify?.(
          'success',
          `Synced ${formatSyncModeLabel(ghSnapshot.data_mode)} analytics from GitHub (${repoLabel}).`,
        );
      };

      const syncFromBridge = async () => {
        const resp = await fetch(
          `${parsedUrl.origin}${parsedUrl.pathname.replace(/\/+$/, '')}/api/analytics?range=${encodeURIComponent(dateRange)}`,
          { cache: 'no-store', signal: controller.signal },
        );
        if (!resp.ok) {
          throw new Error(`HTTP ${resp.status}`);
        }
        const data: unknown = await resp.json();
        const parsed = validateAndParseAnalyticsSnapshot(data);
        if (!mountedRef.current || seq !== syncSeqRef.current) return;
        setImportedSnapshot(parsed);
        setCloudNotice(null);
        const modeLabel = formatSyncModeLabel(parsed.data_mode);
        if (parsed.data_mode === 'not_connected') {
          onNotify?.(
            'warning',
            'Bridge reached, but no platform credentials are connected in .env yet (status: Not Connected).',
          );
        } else {
          onNotify?.(
            'success',
            `Synced ${modeLabel} analytics (${parsed.date_range}, ${formatCompactNumber(
              parsed.total.kpis.views.value,
            )} views).`,
          );
        }
      };

      // On HTTPS deployments (e.g. Cloudflare Pages/Workers), avoid mixed-content fetch to http://127.0.0.1
      // when a private GitHub repo is already connected — query CORS-enabled GitHub Contents API first.
      if (isHttpsOrigin && isLocalLoopback && liveGhConnected) {
        await syncFromGitHub();
        return;
      }

      if (isHttpsOrigin && isLocalLoopback && !liveGhConnected) {
        setShowCliHelp(true);
        throw new Error(
          'Browser blocks http://127.0.0.1 requests from HTTPS origins. Connect your private GitHub repo in the Manual tab, set an HTTPS Worker/Tunnel Bridge URL, or import analytics_snapshot.json.',
        );
      }

      let bridgeError: string | null = null;
      try {
        await syncFromBridge();
        return;
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        bridgeError = err instanceof Error ? err.message : 'Connection refused';
      }

      if (liveGhConnected) {
        await syncFromGitHub();
        return;
      }

      throw new Error(
        `Local analytics bridge not reachable (${bridgeError}) and no GitHub repository connected.`,
      );
    } catch (err) {
      if ((err instanceof DOMException && err.name === 'AbortError') || !mountedRef.current || seq !== syncSeqRef.current) {
        return;
      }
      setShowCliHelp(true);
      if (err instanceof GitHubSnapshotMissingError) {
        setCloudNotice(err.message);
        onNotify?.('warning', err.message);
        return;
      }
      const msg = err instanceof Error ? err.message : 'Sync failed';
      setCloudNotice(msg);
      onNotify?.(
        'warning',
        `${msg} Run "Trigger Cloud Sync (GitHub Actions)", start "python -m clipforge.cli analytics-serve", or import analytics_snapshot.json.`,
      );
    } finally {
      syncLockRef.current = false;
      if (mountedRef.current && seq === syncSeqRef.current) {
        setSyncing(false);
      }
    }
  };

  const handleDispatchCloudSync = async () => {
    if (dispatchLockRef.current) return;
    const liveGhConn = loadGitHubConnection();
    if (!isProxyConnected && validateGitHubConnection(liveGhConn) !== null) {
      onNotify?.('warning', 'Connect your private GitHub repo & PAT in Operations or Manual tab first.');
      return;
    }
    dispatchLockRef.current = true;
    const controller = new AbortController();
    setDispatchingCloud(true);
    try {
      if (isProxyConnected) {
        await dispatchAnalyticsSyncViaOps('cloudflare_proxy', dateRange, undefined, controller.signal);
      } else {
        await dispatchAnalyticsSyncWorkflow(liveGhConn, dateRange, { signal: controller.signal });
      }
      if (!mountedRef.current) return;
      setCloudNotice(CLOUD_SNAPSHOT_MISSING_MESSAGE);
      const repoLabel = isProxyConnected ? opsBackend.repo : liveGhConn.repo;
      onNotify?.(
        'success',
        `Dispatched analytics-sync.yml on ${repoLabel} (${dateRange}). Wait ~60s for the analytics-data branch update, then click Sync Live API.`,
      );
    } catch (err) {
      if ((err instanceof DOMException && err.name === 'AbortError') || !mountedRef.current) return;
      const msg = err instanceof Error ? err.message : 'Dispatch failed';
      onNotify?.('error', msg);
    } finally {
      dispatchLockRef.current = false;
      if (mountedRef.current) {
        setDispatchingCloud(false);
      }
    }
  };

  const updatedTimestamp = activeSnapshot.updated_at || activeSnapshot.generated_at;

  return (
    <div className="space-y-5" data-testid="analytics-dashboard">
      <input
        ref={fileRef}
        type="file"
        accept=".json,application/json"
        aria-label="Import analytics_snapshot.json"
        data-testid="import-analytics-input"
        onChange={handleImportFile}
        className="hidden"
      />

      {/* Top Analytics Control Toolbar */}
      <div className="cf-glass-panel flex flex-col gap-3.5 rounded-3xl p-4 sm:p-5">
        <div className="flex flex-col justify-between gap-3 2xl:flex-row 2xl:items-center">
          {/* Platform Sub-Tabs: Total, YouTube, Instagram, Facebook + Custom */}
          <div className="min-w-0">
            <SegmentedControl<AnalyticsPlatformTab>
              kind="tabs"
              size="md"
              aria-label="Analytics Platform Sections"
              value={effectivePlatformTab}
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
              ).map((chip) => {
                const active = dateRange === chip.id;
                return (
                  <motion.button
                    key={chip.id}
                    type="button"
                    whileTap={!prefersReduced ? { scale: 0.95 } : undefined}
                    transition={TACTILE_PRESS_SPRING}
                    onClick={() => setDateRange(chip.id)}
                    className={`relative cursor-pointer rounded-full px-2.5 py-1 text-[11px] font-medium transition-colors ${
                      active
                        ? 'font-semibold text-primary-foreground'
                        : 'text-muted-foreground hover:text-foreground'
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="analytics-range-pill"
                        transition={prefersReduced ? { duration: 0.01 } : GLIDE_PILL_SPRING}
                        aria-hidden="true"
                        className="absolute inset-0 rounded-full bg-primary shadow-sm"
                      />
                    )}
                    <span className="relative z-10">{chip.label}</span>
                  </motion.button>
                );
              })}
            </div>

            <div className="inline-flex items-center gap-1 rounded-full border border-border bg-accent py-0.5 pr-1 pl-3 transition-colors hover:border-[var(--cf-outline-strong)]">
              <Calendar className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
              <StudioSelect<AnalyticsDateRange>
                value={dateRange}
                onChange={setDateRange}
                aria-label="Analytics Date Range"
                data-testid="analytics-date-range"
                size="sm"
                className="w-auto border-0 bg-transparent px-2 py-1 hover:border-transparent"
                options={DATE_RANGE_OPTIONS.map((opt) => ({
                  value: opt.value,
                  label: opt.label,
                }))}
              />
            </div>

            <TactileButton
              type="button"
              spotlight
              onClick={() => fileRef.current?.click()}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] hover:bg-[var(--cf-surface-elevated)] sm:px-3.5"
            >
              <Upload className="h-3.5 w-3.5 text-muted-foreground" />
              Import JSON
            </TactileButton>

            <TactileButton
              type="button"
              spotlight
              confirmed={exportConfirmed}
              onClick={handleExportAnalytics}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] hover:bg-[var(--cf-surface-elevated)] sm:px-3.5"
            >
              <CopyConfirmIcon
                confirmed={exportConfirmed}
                idleIcon={<Download className="h-3.5 w-3.5 text-muted-foreground" />}
                className="h-3.5 w-3.5"
              />
              {exportConfirmed ? 'Exported!' : 'Export'}
            </TactileButton>

            <TactileButton
              type="button"
              spotlight
              onClick={handleLiveSync}
              disabled={syncing}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground shadow-sm transition-opacity hover:opacity-90 disabled:opacity-60 sm:px-4"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
              {syncing ? 'Syncing...' : 'Sync Live API'}
            </TactileButton>

            <TactileButton
              type="button"
              onClick={() => setShowCliHelp((v) => !v)}
              aria-label="Toggle live API bridge instructions"
              className={`inline-flex cursor-pointer items-center justify-center rounded-full border p-2 text-xs transition-colors ${
                showCliHelp
                  ? 'border-[var(--cf-outline-strong)] bg-primary text-primary-foreground'
                  : 'border-border bg-accent text-muted-foreground hover:border-[var(--cf-outline-strong)] hover:text-foreground'
              }`}
            >
              <Terminal className="h-3.5 w-3.5" />
            </TactileButton>

            {isCustomSnapshot && (
              <TactileButton
                type="button"
                onClick={() => {
                  syncSeqRef.current += 1;
                  activeAbortRef.current?.abort();
                  setImportedSnapshot(null);
                  onNotify?.('success', 'Cleared loaded analytics snapshot.');
                }}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-[var(--cf-outline-strong)] bg-accent px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-[var(--cf-surface-elevated)]"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Clear
              </TactileButton>
            )}
          </div>
        </div>

        {/* Honest Status Strip */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2.5 text-[11px]">
          <div className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-1.5 font-medium text-[var(--cf-text-secondary)]">
              <Database className="h-3.5 w-3.5 text-foreground" />
              Sync Status:{' '}
              <span
                data-testid="analytics-sync-status-badge"
                className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                  activeSnapshot.data_mode === 'live'
                    ? 'border-[var(--cf-outline-strong)] bg-primary text-primary-foreground'
                    : activeSnapshot.data_mode === 'partial'
                      ? 'border-[var(--cf-outline)] bg-accent text-foreground'
                      : 'border-border bg-[var(--cf-surface-elevated)] text-[var(--cf-text-secondary)]'
                }`}
              >
                {formatSyncModeLabel(activeSnapshot.data_mode)}
              </span>
            </span>

            {(['youtube', 'instagram', 'facebook'] as const).map((plat) => {
              const st = activeSnapshot.connected_sources[plat];
              const label = formatPlatformStatusLabel(st);
              const isErr = label === 'Sync Error';
              return (
                <span
                  key={plat}
                  title={st?.error || st?.note || undefined}
                  className="inline-flex items-center gap-1 text-muted-foreground"
                >
                  {isErr ? (
                    <AlertTriangle className="h-3 w-3 text-foreground" />
                  ) : (
                    <CheckCircle2
                      className={`h-3 w-3 ${st?.connected ? 'text-foreground' : 'text-muted-foreground/55'}`}
                    />
                  )}
                  <span className="capitalize">{plat}:</span>
                  <span className="font-mono font-medium text-foreground">{label}</span>
                </span>
              );
            })}
            {(activeSnapshot.custom_platforms ?? []).map((cp) => {
              const label = formatPlatformStatusLabel({
                connected: cp.connected,
                status: cp.status,
                error: cp.error,
              });
              return (
                <span
                  key={cp.id}
                  title={cp.error || undefined}
                  className="inline-flex items-center gap-1 text-muted-foreground"
                >
                  <CheckCircle2
                    className={`h-3 w-3 ${cp.connected ? 'text-foreground' : 'text-muted-foreground/55'}`}
                  />
                  <span>{cp.name}:</span>
                  <span className="font-mono font-medium text-foreground">{label}</span>
                </span>
              );
            })}
          </div>

          <span className="font-mono text-[10px] text-muted-foreground">
            Window: {activeSnapshot.date_range} ({activeSnapshot.days}d)
            {updatedTimestamp
              ? ` • Updated ${updatedTimestamp.slice(0, 16).replace('T', ' ')} UTC`
              : ' • Not synced yet'}
          </span>
        </div>

        {/* Actionable Cloud Sync Notice / Missing Snapshot Banner */}
        {cloudNotice && (
          <div
            data-testid="analytics-cloud-sync-notice"
            className="cf-recessed-surface flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[var(--cf-outline-strong)] px-3.5 py-2.5 text-xs text-foreground"
          >
            <span className="inline-flex items-center gap-2">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-foreground" />
              <span>{cloudNotice}</span>
            </span>
            {isGitHubConnected && (
              <TactileButton
                type="button"
                spotlight
                onClick={() => void handleDispatchCloudSync()}
                disabled={dispatchingCloud}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1 text-[11px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] disabled:opacity-50"
              >
                <Cloud className="h-3.5 w-3.5" />
                {dispatchingCloud ? 'Triggering...' : 'Trigger Cloud Sync (GitHub Actions)'}
              </TactileButton>
            )}
          </div>
        )}

        {/* Honest Empty / Setup Notice */}
        {!hasLiveData && (
          <div
            data-testid="analytics-empty-notice"
            className="cf-recessed-surface flex flex-wrap items-center justify-between gap-2 rounded-2xl px-3.5 py-2.5 text-xs text-[var(--cf-text-secondary)]"
          >
            <span className="inline-flex items-center gap-2">
              <Info className="h-3.5 w-3.5 shrink-0 text-foreground" />
              <span>
                No live analytics synced yet. Click <strong className="text-foreground">Sync Live API</strong> or import a real <code className="font-mono text-foreground">analytics_snapshot.json</code>.
              </span>
            </span>
          </div>
        )}

        {/* Scope / Partial Sync Notes */}
        {(activeSnapshot.notes ?? []).length > 0 && (
          <div className="cf-recessed-surface space-y-1 rounded-2xl px-3.5 py-2.5 text-[11px] text-muted-foreground">
            {(activeSnapshot.notes ?? []).map((note, idx) => (
              <div key={idx} className="flex items-start gap-2">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-foreground" />
                <span>{note}</span>
              </div>
            ))}
          </div>
        )}

        {/* Collapsible Live Sync CLI / Cloud Guide */}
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
                      Bridge / Worker URL:
                    </label>
                    <input
                      id="analytics-api-url"
                      type="text"
                      value={apiUrl}
                      onChange={(e) => setApiUrl(e.target.value)}
                      className="cf-glass-panel w-full rounded-lg px-2.5 py-1 font-mono text-[11px] text-foreground outline-none focus:border-[var(--cf-outline-strong)] sm:w-52"
                    />
                  </div>
                </div>
                <p className="text-muted-foreground">
                  Run either command from your ClipForge Python <code className="font-mono">.venv</code> using your <code className="font-mono">.env</code> credentials, or trigger your private repository&apos;s <code className="font-mono">analytics-sync.yml</code> workflow:
                </p>
                <div className="grid grid-cols-1 gap-2.5 font-mono text-[11px] md:grid-cols-2">
                  <div className="cf-glass-panel overflow-x-auto rounded-xl px-3.5 py-2.5 text-foreground">
                    <div className="mb-0.5 text-[10px] text-muted-foreground">
                      # Live local HTTP bridge for Sync Live API:
                    </div>
                    python -m clipforge.cli analytics-serve --port 8765
                  </div>
                  <div className="cf-glass-panel overflow-x-auto rounded-xl px-3.5 py-2.5 text-foreground">
                    <div className="mb-0.5 text-[10px] text-muted-foreground">
                      # Export snapshot file (+ save to Drive _clipforge_state/):
                    </div>
                    python -m clipforge.cli analytics sync --range {dateRange} --output temp/analytics_snapshot.json --save-drive
                  </div>
                </div>
                {isGitHubConnected && (
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2.5">
                    <span className="text-[11px] text-muted-foreground">
                      Connected private repo:{' '}
                      <code className="font-mono text-foreground">
                        {isProxyConnected ? opsBackend.repo : ghConn.repo}
                      </code>
                    </span>
                    <TactileButton
                      type="button"
                      spotlight
                      onClick={() => void handleDispatchCloudSync()}
                      disabled={dispatchingCloud}
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1 text-[11px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] disabled:opacity-50"
                    >
                      <Cloud className="h-3.5 w-3.5" />
                      {dispatchingCloud ? 'Triggering...' : 'Trigger Cloud Sync (GitHub Actions)'}
                    </TactileButton>
                  </div>
                )}
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {/* Render Selected Platform Analytics Dashboard */}
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={effectivePlatformTab}
          initial={prefersReduced ? { opacity: 0 } : { opacity: 0, y: 8, filter: 'blur(4px)' }}
          animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
          exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -6, filter: 'blur(3px)' }}
          transition={PANEL_TRANSITION}
        >
          {effectivePlatformTab === 'total' && (
            <TotalAnalyticsView
              snapshot={activeSnapshot}
              onNavigatePlatform={setPlatformTab}
              onSelectClip={handleSelectClip}
            />
          )}
          {effectivePlatformTab === 'youtube' && (
            <YouTubeAnalyticsView snapshot={activeSnapshot} onSelectClip={handleSelectClip} />
          )}
          {effectivePlatformTab === 'instagram' && (
            <InstagramAnalyticsView snapshot={activeSnapshot} onSelectClip={handleSelectClip} />
          )}
          {effectivePlatformTab === 'facebook' && (
            <FacebookAnalyticsView snapshot={activeSnapshot} onSelectClip={handleSelectClip} />
          )}
          {(() => {
            const activeCustom = (activeSnapshot.custom_platforms ?? []).find(
              (cp) => cp.id === effectivePlatformTab,
            );
            return activeCustom ? <CustomPlatformAnalyticsView platform={activeCustom} /> : null;
          })()}
        </motion.div>
      </AnimatePresence>

      {/* Cross-Platform Clip Detail Inspector Modal */}
      <ClipDetailModal
        clip={selectedClip}
        originRect={selectedClipOrigin}
        onClose={() => setSelectedClip(null)}
      />
    </div>
  );
}
