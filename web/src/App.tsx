import { Suspense, lazy, useEffect, useMemo, useRef, useState, type ChangeEvent, type ElementType } from 'react';
import { AnimatePresence, MotionConfig, animate, motion, useReducedMotion } from 'framer-motion';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CalendarClock,
  CheckCircle2,
  Code2,
  Download,
  GitBranch,
  Megaphone,
  Moon,
  Music,
  RotateCcw,
  Scissors,
  ShieldCheck,
  Smartphone,
  Smile,
  Sparkles,
  Subtitles,
  Sun,
  Tv,
  Upload,
  X,
} from 'lucide-react';
import { ShortsPreviewCanvas } from './components/ShortsPreviewCanvas';
import { BrandingPanel } from './components/panels/BrandingPanel';
import { CampaignsPanel } from './components/panels/CampaignsPanel';
import { ChannelsPanel } from './components/panels/ChannelsPanel';
import { FacecamPanel } from './components/panels/FacecamPanel';
import { JsonInspectorPanel } from './components/panels/JsonInspectorPanel';
import { MusicPanel } from './components/panels/MusicPanel';
import { PipelinePanel } from './components/panels/PipelinePanel';
import { SchedulePanel } from './components/panels/SchedulePanel';
import { SubtitlesPanel } from './components/panels/SubtitlesPanel';
import { createDefaultConfig } from './data/presets';
import type { ClipForgeConfig, StudioSectionId } from './types/config';
import {
  normalizeImportedConfig,
  serializeConfigForExport,
  validateConfig,
} from './utils/configSchema';
import {
  GLIDE_PILL_SPRING,
  ICON_NUDGE_SPRING,
  MODAL_GENIE_ENTER_TRANSITION,
  MODAL_GENIE_EXIT_TRANSITION,
  MODAL_SPRING,
  PANEL_TRANSITION,
  TACTILE_PRESS_SPRING,
  captureOriginRect,
  computeModalGenieDelta,
  type ModalOriginRect,
} from './utils/motion';
import { CopyConfirmIcon, RollingNumber, TactileButton } from './components/ui/MotionPrimitives';

const STORAGE_KEY = 'clipforge_studio_config_v1';
const THEME_STORAGE_KEY = 'clipforge_studio_theme_v1';

const AnalyticsDashboard = lazy(() =>
  import('./components/analytics/AnalyticsDashboard').then((m) => ({
    default: m.AnalyticsDashboard,
  })),
);
const OperationsView = lazy(() =>
  import('./components/ops/OperationsView').then((m) => ({
    default: m.OperationsView,
  })),
);
const ManualView = lazy(() =>
  import('./components/manual/ManualView').then((m) => ({
    default: m.ManualView,
  })),
);

const LazyWorkspaceFallback = (
  <div className="cf-glass-panel mx-auto flex w-full max-w-xl items-center justify-center rounded-[24px] p-10 text-xs font-medium text-muted-foreground">
    Loading workspace...
  </div>
);

type StudioTabId = Exclude<StudioSectionId, 'analytics'>;
type ThemeMode = 'dark' | 'light';

interface NavEntry {
  id: StudioTabId;
  title: string;
  group: 'Editor' | 'Automation';
  icon: ElementType;
  badge?: string;
}

const PREVIEW_TABS = new Set<StudioTabId>(['subtitles', 'facecam', 'music', 'branding']);

function loadInitialConfig(): ClipForgeConfig {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved) {
      const parsed: unknown = JSON.parse(saved);
      return normalizeImportedConfig(parsed).config;
    }
  } catch {
    // Fall back to canonical config.json defaults
  }
  return createDefaultConfig();
}

function loadInitialTheme(): ThemeMode {
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === 'light' || saved === 'dark') {
      return saved;
    }
  } catch {
    // Ignore storage read issues
  }
  return 'dark';
}

function ClipForgeMonogram() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <rect x="3" y="3" width="18" height="18" rx="5" />
      <path d="M9 8v8" />
      <path d="M15 8v8" />
      <path d="M9 12h6" />
    </svg>
  );
}

export function App() {
  const [config, setConfig] = useState<ClipForgeConfig>(loadInitialConfig);
  const [theme, setTheme] = useState<ThemeMode>(loadInitialTheme);
  const [workspaceMode, setWorkspaceMode] = useState<'studio' | 'ops' | 'manual' | 'analytics'>(
    'studio',
  );
  const [activeSection, setActiveSection] = useState<StudioTabId>('subtitles');
  const [mobilePreviewOpen, setMobilePreviewOpen] = useState(false);
  const [mobilePreviewOrigin, setMobilePreviewOrigin] = useState<ModalOriginRect | null>(null);
  const [manualPreviewLabel, setManualPreviewLabel] = useState<string>('Manual Clip');
  const [exportConfirmed, setExportConfirmed] = useState(false);
  const [resetConfirmed, setResetConfirmed] = useState(false);
  const [toast, setToast] = useState<{
    kind: 'success' | 'warning' | 'error';
    text: string;
  } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const mobileDockRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const schemaPulseRef = useRef<HTMLSpanElement>(null);
  const mountedRef = useRef(true);
  const importLockRef = useRef(false);
  const importGenRef = useRef(0);
  const toastTimerRef = useRef<number | null>(null);
  const exportTimerRef = useRef<number | null>(null);
  const resetTimerRef = useRef<number | null>(null);
  const didMountSchemaRef = useRef(false);
  const prefersReduced = useReducedMotion();

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current);
      if (exportTimerRef.current !== null) window.clearTimeout(exportTimerRef.current);
      if (resetTimerRef.current !== null) window.clearTimeout(resetTimerRef.current);
    };
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle('dark', theme === 'dark');
    root.setAttribute('data-theme', theme);
    root.style.colorScheme = theme;
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // Ignore storage write issues
    }
  }, [theme]);

  useEffect(() => {
    try {
      const serialized = JSON.stringify(serializeConfigForExport(config));
      window.localStorage.setItem(STORAGE_KEY, serialized);
    } catch {
      // Ignore storage quota issues
    }
  }, [config]);

  useEffect(() => {
    if (!mobilePreviewOpen) return;
    const prevHtmlOverflow = document.documentElement.style.overflow;
    const prevBodyOverflow = document.body.style.overflow;
    document.documentElement.style.overflow = 'hidden';
    document.body.style.overflow = 'hidden';
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMobilePreviewOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.documentElement.style.overflow = prevHtmlOverflow;
      document.body.style.overflow = prevBodyOverflow;
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [mobilePreviewOpen]);

  const showToast = (kind: 'success' | 'warning' | 'error', text: string) => {
    setToast({ kind, text });
    if (toastTimerRef.current !== null) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => {
      if (mountedRef.current) {
        setToast((cur) => (cur?.text === text ? null : cur));
      }
    }, 4500);
  };

  const navItems: NavEntry[] = useMemo(
    () => [
      {
        id: 'subtitles',
        title: 'Subtitles',
        group: 'Editor',
        icon: Subtitles,
      },
      {
        id: 'facecam',
        title: 'Facecam',
        group: 'Editor',
        icon: Smile,
      },
      {
        id: 'music',
        title: 'Music',
        group: 'Editor',
        icon: Music,
      },
      {
        id: 'branding',
        title: 'Branding',
        group: 'Editor',
        icon: Sparkles,
      },
      {
        id: 'campaigns',
        title: 'Campaigns',
        group: 'Automation',
        icon: Megaphone,
        badge: config.campaigns.enabled
          ? `${config.campaigns.active_campaigns.filter((c) => c.enabled).length}`
          : undefined,
      },
      {
        id: 'channels',
        title: 'Channels',
        group: 'Automation',
        icon: Tv,
        badge: `${config.channels.filter((c) => c.enabled).length}/${config.channels.length}`,
      },
      {
        id: 'pipeline',
        title: 'Pipeline',
        group: 'Automation',
        icon: GitBranch,
      },
      {
        id: 'schedule',
        title: 'Schedule',
        group: 'Automation',
        icon: CalendarClock,
      },
      {
        id: 'json',
        title: 'JSON',
        group: 'Automation',
        icon: Code2,
      },
    ],
    [config.campaigns.active_campaigns, config.campaigns.enabled, config.channels],
  );

  const groupedNav = useMemo(
    () =>
      (['Editor', 'Automation'] as const).map((group) => ({
        group,
        items: navItems.filter((item) => item.group === group),
      })),
    [navItems],
  );

  const issues = useMemo(() => validateConfig(config), [config]);
  const errorCount = issues.filter((i) => i.severity === 'error').length;
  const showPreviewStage = workspaceMode === 'studio' && PREVIEW_TABS.has(activeSection);
  const showMobilePreviewBtn = workspaceMode === 'studio' || workspaceMode === 'manual';

  useEffect(() => {
    if (!didMountSchemaRef.current) {
      didMountSchemaRef.current = true;
      return;
    }
    if (errorCount === 0 && !prefersReduced && schemaPulseRef.current) {
      const controls = animate(
        schemaPulseRef.current,
        { opacity: [0.55, 0], scale: [0.92, 1.25] },
        { duration: 0.38, ease: [0.22, 1, 0.36, 1] },
      );
      return () => controls.stop();
    }
  }, [config, errorCount, prefersReduced]);

  const handleImportText = (rawText: string): boolean => {
    importGenRef.current += 1;
    try {
      const parsed: unknown = JSON.parse(rawText);
      const { config: imported, warnings } = normalizeImportedConfig(parsed);
      setConfig(imported);
      if (warnings.length > 0) {
        showToast('warning', `Imported config.json with warning: ${warnings[0]}`);
      } else {
        showToast(
          'success',
          `Imported config.json (${imported.channels.length} channels, font "${imported.editor.subtitles.font}").`,
        );
      }
      return true;
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Invalid JSON file.';
      showToast('error', `Import failed: ${msg}`);
      return false;
    }
  };

  const handleFileChange = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || importLockRef.current) {
      e.target.value = '';
      return;
    }
    importLockRef.current = true;
    const myGen = ++importGenRef.current;
    try {
      const text = await file.text();
      if (!mountedRef.current || myGen !== importGenRef.current) return;
      handleImportText(text);
    } catch (err) {
      if (!mountedRef.current || myGen !== importGenRef.current) return;
      const msg = err instanceof Error ? err.message : 'Could not read selected file.';
      showToast('error', `Import failed: ${msg}`);
    } finally {
      importLockRef.current = false;
      e.target.value = '';
    }
  };

  const handleExport = () => {
    const payload = serializeConfigForExport(config);
    const jsonString = JSON.stringify(payload, null, 2) + '\n';
    const blob = new Blob([jsonString], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'config.json';
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    setExportConfirmed(true);
    if (exportTimerRef.current !== null) window.clearTimeout(exportTimerRef.current);
    exportTimerRef.current = window.setTimeout(() => {
      if (mountedRef.current) setExportConfirmed(false);
    }, 1500);
    showToast('success', 'Exported config.json matching clipforge/config.py schema.');
  };

  const handleResetAll = () => {
    importGenRef.current += 1;
    setConfig(createDefaultConfig());
    setResetConfirmed(true);
    if (resetTimerRef.current !== null) window.clearTimeout(resetTimerRef.current);
    resetTimerRef.current = window.setTimeout(() => {
      if (mountedRef.current) setResetConfirmed(false);
    }, 1400);
    showToast('success', 'Reset all settings to ClipForge defaults.');
  };

  const handleSelectTab = (tabId: StudioTabId) => {
    setWorkspaceMode('studio');
    setActiveSection(tabId);
    const dockBtn = mobileDockRefs.current[tabId];
    if (dockBtn && typeof dockBtn.scrollIntoView === 'function') {
      dockBtn.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
    }
  };

  const renderSidebarLinks = () => (
    <div className="flex h-full min-h-0 flex-col justify-between">
      <div className="cf-scroll min-h-0 flex-1 overflow-y-auto pr-0.5">
        <div className="flex flex-col gap-0.5">
          {groupedNav.map((grp, groupIdx) => (
            <div key={grp.group} className="flex flex-col gap-0.5">
              <span
                className={`px-3 pb-0.5 text-[10px] font-semibold tracking-wider text-muted-foreground uppercase ${
                  groupIdx === 0 ? 'pt-0.5' : 'pt-2'
                }`}
              >
                {grp.group}
              </span>
              {grp.items.map((item) => {
                const Icon = item.icon;
                const active = workspaceMode === 'studio' && activeSection === item.id;
                return (
                  <motion.button
                    key={item.id}
                    type="button"
                    data-testid={`nav-${item.id}`}
                    whileTap={!prefersReduced ? { scale: 0.96 } : undefined}
                    whileHover={!prefersReduced ? 'hovered' : undefined}
                    transition={TACTILE_PRESS_SPRING}
                    onClick={() => handleSelectTab(item.id)}
                    className={`relative inline-flex w-full cursor-pointer items-center justify-between gap-2 rounded-full px-3 py-1.5 text-left text-[12.5px] font-medium transition-colors ${
                      active
                        ? 'text-primary-foreground'
                        : 'text-[var(--cf-text-secondary)] hover:bg-accent/70 hover:text-foreground'
                    }`}
                  >
                    {active && (
                      <motion.span
                        layoutId="studio-rail-active-pill"
                        transition={prefersReduced ? { duration: 0.01 } : GLIDE_PILL_SPRING}
                        aria-hidden="true"
                        style={{ boxShadow: 'var(--cf-active-glow)' }}
                        className="absolute inset-0 rounded-full bg-primary"
                      />
                    )}
                    <span className="relative z-10 inline-flex items-center gap-2 truncate">
                      <motion.span
                        variants={{ hovered: { scale: 1.15, rotate: -5 } }}
                        transition={ICON_NUDGE_SPRING}
                        className="inline-flex shrink-0 items-center justify-center"
                      >
                        <Icon className="h-[15px] w-[15px] shrink-0" />
                      </motion.span>
                      <span className="truncate">{item.title}</span>
                    </span>
                    {item.badge && (
                      <span
                        className={`relative z-10 rounded-full px-1.5 py-0.5 font-mono text-[10px] tabular-nums ${
                          active
                            ? 'bg-primary-foreground/15 text-primary-foreground'
                            : 'bg-accent text-muted-foreground'
                        }`}
                      >
                        <RollingNumber value={item.badge} />
                      </span>
                    )}
                  </motion.button>
                );
              })}
            </div>
          ))}
        </div>
      </div>

      <div className="mt-2 shrink-0 border-t border-border pt-2">
        <div className="mb-1.5 flex items-center justify-between px-2 text-[11px]">
          <span className="inline-flex items-center gap-1.5 text-muted-foreground">
            <ShieldCheck className="h-3.5 w-3.5 text-foreground" />
            <span>Schema</span>
          </span>
          <motion.button
            type="button"
            whileTap={!prefersReduced ? { scale: 0.96 } : undefined}
            transition={TACTILE_PRESS_SPRING}
            onClick={() => handleSelectTab('json')}
            className="relative cursor-pointer rounded-full border border-border bg-accent px-2 py-0.5 font-mono text-[10px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
          >
            <span
              ref={schemaPulseRef}
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 rounded-full border border-foreground/70 opacity-0"
            />
            <span className="relative z-10">
              {errorCount === 0 ? 'Valid' : `${errorCount} error${errorCount > 1 ? 's' : ''}`}
            </span>
          </motion.button>
        </div>
        <TactileButton
          type="button"
          data-testid="reset-defaults-btn"
          spotlight
          confirmed={resetConfirmed}
          onClick={handleResetAll}
          className="inline-flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-full border border-border bg-accent/60 px-3 py-1.5 text-[11px] font-medium text-muted-foreground transition-colors hover:border-[var(--cf-outline-strong)] hover:text-foreground"
        >
          <CopyConfirmIcon
            confirmed={resetConfirmed}
            idleIcon={<RotateCcw className="h-3.5 w-3.5" />}
            className="h-3.5 w-3.5"
          />
          <span>{resetConfirmed ? 'Reset Done' : 'Reset Defaults'}</span>
        </TactileButton>
      </div>
    </div>
  );

  return (
    <MotionConfig reducedMotion="user">
      <div
        className={`flex min-h-dvh w-full flex-col gap-3 overflow-x-clip bg-background px-2 pt-0 text-foreground sm:px-4 lg:h-dvh lg:gap-0 lg:overflow-hidden lg:p-0 ${
          workspaceMode === 'studio' ? 'pb-24 lg:pb-0' : 'pb-8 lg:pb-0'
        }`}
      >
        {/* Hidden file input for Import config.json */}
        <input
          ref={fileInputRef}
          type="file"
          accept=".json,application/json"
          aria-label="Import config.json file"
          data-testid="import-config-input"
          onChange={handleFileChange}
          className="hidden"
        />

        {/* 1. Top Glass Header (Sticky top-0 on mobile, flush full-bleed compact bar on desktop) */}
        <header className="cf-glass-header sticky top-0 z-40 -mx-2 flex w-[calc(100%+1rem)] shrink-0 rounded-b-[20px] border-x-0 border-t-0 px-2 py-1.5 sm:-mx-4 sm:w-[calc(100%+2rem)] sm:px-4 sm:py-2 lg:relative lg:top-0 lg:mx-0 lg:w-full lg:rounded-none lg:border-b lg:border-border lg:px-4 lg:py-1.5">
          <div className="mx-auto flex w-full max-w-[1680px] flex-nowrap items-center justify-between gap-1 sm:gap-3">
            {/* Left: Monochrome Brand Mark */}
            <div className="flex shrink-0 items-center gap-1.5 sm:gap-2.5">
              <div className="flex h-6 w-6 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-sm sm:h-8 sm:w-8">
                <ClipForgeMonogram />
              </div>
              <span className="hidden text-[14px] font-semibold tracking-tight text-foreground sm:inline">
                ClipForge Studio
              </span>
            </div>

            {/* Center: Frosted-Glass Pill Segmented Switcher (Studio | Manual | Analytics) */}
            <nav
              aria-label="Workspace mode"
              className="cf-recessed-surface inline-flex shrink-0 items-center rounded-full p-0.5 sm:p-1 lg:p-0.5"
            >
              <motion.button
                type="button"
                id="mode-studio"
                whileTap={!prefersReduced ? { scale: 0.96 } : undefined}
                transition={TACTILE_PRESS_SPRING}
                onClick={() => setWorkspaceMode('studio')}
                className={`relative cursor-pointer rounded-full px-1.5 py-1 text-[10px] font-medium transition-colors sm:px-4 sm:py-1.5 sm:text-[13px] lg:px-3.5 lg:py-1 lg:text-[12.5px] ${
                  workspaceMode === 'studio'
                    ? 'text-primary-foreground'
                    : 'text-[var(--cf-text-secondary)] hover:text-foreground'
                }`}
              >
                {workspaceMode === 'studio' && (
                  <motion.span
                    layoutId="workspace-mode-pill"
                    transition={prefersReduced ? { duration: 0.01 } : GLIDE_PILL_SPRING}
                    style={{ boxShadow: 'var(--cf-active-glow)' }}
                    className="absolute inset-0 rounded-full bg-primary"
                  />
                )}
                <span className="relative z-10">Studio</span>
              </motion.button>
              <motion.button
                type="button"
                id="mode-ops"
                data-testid="nav-ops"
                whileTap={!prefersReduced ? { scale: 0.96 } : undefined}
                whileHover={!prefersReduced ? 'hovered' : undefined}
                transition={TACTILE_PRESS_SPRING}
                onClick={() => {
                  setMobilePreviewOpen(false);
                  setWorkspaceMode('ops');
                }}
                className={`relative inline-flex cursor-pointer items-center gap-1 rounded-full px-1.5 py-1 text-[10px] font-medium transition-colors sm:gap-1.5 sm:px-4 sm:py-1.5 sm:text-[13px] lg:px-3.5 lg:py-1 lg:text-[12.5px] ${
                  workspaceMode === 'ops'
                    ? 'text-primary-foreground'
                    : 'text-[var(--cf-text-secondary)] hover:text-foreground'
                }`}
              >
                {workspaceMode === 'ops' && (
                  <motion.span
                    layoutId="workspace-mode-pill"
                    transition={prefersReduced ? { duration: 0.01 } : GLIDE_PILL_SPRING}
                    style={{ boxShadow: 'var(--cf-active-glow)' }}
                    className="absolute inset-0 rounded-full bg-primary"
                  />
                )}
                <motion.span
                  variants={{ hovered: { scale: 1.12 } }}
                  transition={ICON_NUDGE_SPRING}
                  className="relative z-10 hidden sm:inline-flex"
                >
                  <Activity className="h-3.5 w-3.5" />
                </motion.span>
                <span className="relative z-10 sm:hidden">Ops</span>
                <span className="relative z-10 hidden sm:inline">Operations</span>
              </motion.button>
              <motion.button
                type="button"
                id="mode-manual"
                data-testid="nav-manual"
                whileTap={!prefersReduced ? { scale: 0.96 } : undefined}
                whileHover={!prefersReduced ? 'hovered' : undefined}
                transition={TACTILE_PRESS_SPRING}
                onClick={() => setWorkspaceMode('manual')}
                className={`relative inline-flex cursor-pointer items-center gap-1 rounded-full px-1.5 py-1 text-[10px] font-medium transition-colors sm:gap-1.5 sm:px-4 sm:py-1.5 sm:text-[13px] lg:px-3.5 lg:py-1 lg:text-[12.5px] ${
                  workspaceMode === 'manual'
                    ? 'text-primary-foreground'
                    : 'text-[var(--cf-text-secondary)] hover:text-foreground'
                }`}
              >
                {workspaceMode === 'manual' && (
                  <motion.span
                    layoutId="workspace-mode-pill"
                    transition={prefersReduced ? { duration: 0.01 } : GLIDE_PILL_SPRING}
                    style={{ boxShadow: 'var(--cf-active-glow)' }}
                    className="absolute inset-0 rounded-full bg-primary"
                  />
                )}
                <motion.span
                  variants={{ hovered: { rotate: -10, scale: 1.12 } }}
                  transition={ICON_NUDGE_SPRING}
                  className="relative z-10 hidden sm:inline-flex"
                >
                  <Scissors className="h-3.5 w-3.5" />
                </motion.span>
                <span className="relative z-10">Manual</span>
              </motion.button>
              <motion.button
                type="button"
                id="mode-analytics"
                data-testid="nav-analytics"
                whileTap={!prefersReduced ? { scale: 0.96 } : undefined}
                whileHover={!prefersReduced ? 'hovered' : undefined}
                transition={TACTILE_PRESS_SPRING}
                onClick={() => {
                  setMobilePreviewOpen(false);
                  setWorkspaceMode('analytics');
                }}
                className={`relative inline-flex cursor-pointer items-center gap-1 rounded-full px-1.5 py-1 text-[10px] font-medium transition-colors sm:gap-1.5 sm:px-4 sm:py-1.5 sm:text-[13px] lg:px-3.5 lg:py-1 lg:text-[12.5px] ${
                  workspaceMode === 'analytics'
                    ? 'text-primary-foreground'
                    : 'text-[var(--cf-text-secondary)] hover:text-foreground'
                }`}
              >
                {workspaceMode === 'analytics' && (
                  <motion.span
                    layoutId="workspace-mode-pill"
                    transition={prefersReduced ? { duration: 0.01 } : GLIDE_PILL_SPRING}
                    style={{ boxShadow: 'var(--cf-active-glow)' }}
                    className="absolute inset-0 rounded-full bg-primary"
                  />
                )}
                <motion.span
                  variants={{ hovered: { y: -1, scale: 1.12 } }}
                  transition={ICON_NUDGE_SPRING}
                  className="relative z-10 hidden sm:inline-flex"
                >
                  <BarChart3 className="h-3.5 w-3.5" />
                </motion.span>
                <span className="relative z-10">Analytics</span>
              </motion.button>
            </nav>

            {/* Right: Mobile Preview Button (< lg), Theme Toggle, Ghost Import, Primary Export */}
            <div className="flex shrink-0 items-center gap-1 sm:gap-2">
              {showMobilePreviewBtn && (
                <TactileButton
                  type="button"
                  data-testid="mobile-header-preview-btn"
                  spotlight
                  onClick={(e) => {
                    setMobilePreviewOrigin(captureOriginRect(e.currentTarget));
                    setMobilePreviewOpen(true);
                  }}
                  aria-label="Open 9:16 live preview"
                  className="inline-flex h-7 cursor-pointer items-center justify-center gap-1 rounded-full border border-[var(--cf-outline-strong)] bg-accent px-2 text-[10.5px] font-semibold whitespace-nowrap text-foreground transition-colors hover:bg-primary hover:text-primary-foreground sm:h-8 sm:px-3 sm:text-xs lg:hidden"
                >
                  <Smartphone className="h-3 w-3 shrink-0 sm:h-3.5 sm:w-3.5" />
                  <span>Preview</span>
                </TactileButton>
              )}

              {errorCount > 0 && (
                <TactileButton
                  type="button"
                  onClick={() => handleSelectTab('json')}
                  title={`${errorCount} config validation issue(s)`}
                  className="hidden cursor-pointer items-center gap-1 rounded-full border border-border bg-accent px-2.5 py-1 text-[11px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] xl:inline-flex"
                >
                  <AlertTriangle className="h-3.5 w-3.5" />
                  <span>
                    {errorCount} {errorCount === 1 ? 'issue' : 'issues'}
                  </span>
                </TactileButton>
              )}

              <motion.button
                type="button"
                data-testid="theme-toggle-btn"
                whileTap={!prefersReduced ? { scale: 0.92 } : undefined}
                transition={TACTILE_PRESS_SPRING}
                aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
                onClick={() => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))}
                className="inline-flex h-7 w-7 cursor-pointer items-center justify-center overflow-hidden rounded-full border border-border bg-accent text-foreground transition-colors hover:border-[var(--cf-outline-strong)] sm:h-8 sm:w-8"
              >
                <AnimatePresence mode="wait" initial={false}>
                  {theme === 'dark' ? (
                    <motion.span
                      key="sun"
                      initial={prefersReduced ? { opacity: 0 } : { opacity: 0, rotate: -45, scale: 0.6 }}
                      animate={{ opacity: 1, rotate: 0, scale: 1 }}
                      exit={prefersReduced ? { opacity: 0 } : { opacity: 0, rotate: 45, scale: 0.6 }}
                      transition={TACTILE_PRESS_SPRING}
                      className="inline-flex items-center justify-center"
                    >
                      <Sun className="h-3.5 w-3.5 sm:h-4 sm:w-4" />
                    </motion.span>
                  ) : (
                    <motion.span
                      key="moon"
                      initial={prefersReduced ? { opacity: 0 } : { opacity: 0, rotate: -45, scale: 0.6 }}
                      animate={{ opacity: 1, rotate: 0, scale: 1 }}
                      exit={prefersReduced ? { opacity: 0 } : { opacity: 0, rotate: 45, scale: 0.6 }}
                      transition={TACTILE_PRESS_SPRING}
                      className="inline-flex items-center justify-center"
                    >
                      <Moon className="h-3.5 w-3.5 sm:h-4 sm:w-4" />
                    </motion.span>
                  )}
                </AnimatePresence>
              </motion.button>

              <TactileButton
                type="button"
                data-testid="import-config-btn"
                aria-label="Import config.json"
                spotlight
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex h-7 w-7 cursor-pointer items-center justify-center gap-1.5 rounded-full border border-border/60 bg-accent/60 p-0 text-[12px] font-medium whitespace-nowrap text-foreground transition-colors hover:bg-accent sm:h-8 sm:w-auto sm:border-transparent sm:bg-transparent sm:px-3 sm:text-[12.5px] sm:text-[var(--cf-text-secondary)] sm:hover:text-foreground"
              >
                <Upload className="h-3.5 w-3.5 shrink-0" />
                <span className="hidden sm:inline">Import</span>
              </TactileButton>

              <TactileButton
                type="button"
                data-testid="export-config-btn"
                aria-label="Export config.json"
                spotlight
                confirmed={exportConfirmed}
                onClick={handleExport}
                style={{ boxShadow: 'var(--cf-active-glow)' }}
                className="inline-flex h-7 w-7 cursor-pointer items-center justify-center gap-1 rounded-full bg-primary p-0 text-[10.5px] font-semibold whitespace-nowrap text-primary-foreground transition-opacity hover:opacity-90 sm:h-8 sm:w-auto sm:gap-1.5 sm:px-3.5 sm:text-[12.5px]"
              >
                <CopyConfirmIcon
                  confirmed={exportConfirmed}
                  idleIcon={<Download className="h-3.5 w-3.5 shrink-0" />}
                  className="h-3.5 w-3.5 shrink-0"
                />
                <span className="hidden sm:inline">
                  {exportConfirmed ? 'Exported!' : 'Export config.json'}
                </span>
              </TactileButton>
            </div>
          </div>
        </header>

        {/* Monochrome Toast Notification */}
        <AnimatePresence>
          {toast && (
            <motion.div
              key={toast.text}
              initial={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -8, filter: 'blur(4px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -8, filter: 'blur(3px)' }}
              transition={PANEL_TRANSITION}
              className="pointer-events-none shrink-0 lg:fixed lg:inset-x-4 lg:top-13 lg:z-50"
            >
              <div
                role="status"
                data-testid="studio-toast"
                className="cf-glass-panel pointer-events-auto mx-auto flex max-w-4xl items-center justify-between gap-3 rounded-full border-[var(--cf-outline-strong)]/40 px-4 py-2 text-xs text-foreground"
              >
                <span className="inline-flex items-center gap-2">
                  {toast.kind === 'error' || toast.kind === 'warning' ? (
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-foreground" />
                  ) : (
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-foreground" />
                  )}
                  <span>{toast.text}</span>
                </span>
                <button
                  type="button"
                  onClick={() => setToast(null)}
                  className="cursor-pointer rounded-full px-2 py-0.5 text-[11px] font-medium text-muted-foreground hover:bg-accent hover:text-foreground"
                >
                  Dismiss
                </button>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Main Locked Workspace Area (Desktop lg+ full-bleed 100dvh; mobile scrollable page) */}
        <AnimatePresence mode="wait" initial={false}>
          {workspaceMode === 'ops' ? (
            <motion.main
              key="workspace-ops"
              initial={prefersReduced ? { opacity: 0 } : { opacity: 0, y: 8, filter: 'blur(4px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -6, filter: 'blur(3px)' }}
              transition={PANEL_TRANSITION}
              className="cf-scroll min-h-0 w-full flex-1 lg:overflow-y-auto"
            >
              <div className="mx-auto w-full max-w-[1680px] pb-6 lg:px-4 lg:py-3">
                <Suspense fallback={LazyWorkspaceFallback}>
                  <OperationsView onNotify={showToast} onNavigateMode={setWorkspaceMode} />
                </Suspense>
              </div>
            </motion.main>
          ) : workspaceMode === 'analytics' ? (
            <motion.main
              key="workspace-analytics"
              initial={prefersReduced ? { opacity: 0 } : { opacity: 0, y: 8, filter: 'blur(4px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -6, filter: 'blur(3px)' }}
              transition={PANEL_TRANSITION}
              className="cf-scroll min-h-0 w-full flex-1 lg:overflow-y-auto"
            >
              <div className="mx-auto w-full max-w-[1680px] pb-6 lg:px-4 lg:py-3">
                <Suspense fallback={LazyWorkspaceFallback}>
                  <AnalyticsDashboard config={config} onNotify={showToast} />
                </Suspense>
              </div>
            </motion.main>
          ) : workspaceMode === 'manual' ? (
            <motion.main
              key="workspace-manual"
              initial={prefersReduced ? { opacity: 0 } : { opacity: 0, y: 8, filter: 'blur(4px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -6, filter: 'blur(3px)' }}
              transition={PANEL_TRANSITION}
              className="flex min-h-0 w-full flex-1 flex-col lg:overflow-hidden"
            >
              <Suspense fallback={LazyWorkspaceFallback}>
                <ManualView
                  config={config}
                  onChange={setConfig}
                  onNotify={showToast}
                  onPreviewLabelChange={setManualPreviewLabel}
                />
              </Suspense>
            </motion.main>
          ) : (
            <motion.main
              key="workspace-studio"
              initial={prefersReduced ? { opacity: 0 } : { opacity: 0, y: 8, filter: 'blur(4px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -6, filter: 'blur(3px)' }}
              transition={PANEL_TRANSITION}
              className={`mx-auto flex min-h-0 w-full max-w-[1680px] flex-1 flex-col gap-4 lg:grid lg:items-stretch lg:gap-4 lg:overflow-hidden lg:px-3 lg:pt-2 lg:pb-1 ${
                showPreviewStage
                  ? 'lg:grid-cols-[204px_minmax(0,1fr)_330px] xl:grid-cols-[216px_minmax(0,1fr)_348px]'
                  : 'lg:grid-cols-[204px_minmax(0,1fr)] xl:grid-cols-[216px_minmax(0,1fr)]'
              }`}
            >
              {/* 2. Permanently Fixed Left Floating Glass Navigation Rail (lg+) */}
              <aside
                aria-label="Studio sections"
                className="cf-glass-panel hidden min-h-0 shrink-0 rounded-[22px] p-2.5 lg:flex lg:h-full lg:flex-col"
              >
                <nav className="flex min-h-0 flex-1 flex-col">{renderSidebarLinks()}</nav>
              </aside>

              {/* 3. Independently Scrollable Center Configuration Workspace */}
              <section className="cf-scroll min-h-0 w-full flex-1 lg:h-full lg:overflow-y-auto lg:pr-1.5">
                <AnimatePresence mode="wait" initial={false}>
                  <motion.div
                    key={activeSection}
                    initial={prefersReduced ? { opacity: 0 } : { opacity: 0, y: 8, filter: 'blur(4px)' }}
                    animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
                    exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -6, filter: 'blur(3px)' }}
                    transition={PANEL_TRANSITION}
                    className={`w-full pb-4 lg:pb-6 ${
                      showPreviewStage ? 'mx-auto max-w-3xl' : 'mx-auto max-w-5xl'
                    }`}
                  >
                    {activeSection === 'subtitles' && (
                      <SubtitlesPanel config={config} onChange={setConfig} />
                    )}
                    {activeSection === 'facecam' && (
                      <FacecamPanel config={config} onChange={setConfig} />
                    )}
                    {activeSection === 'music' && <MusicPanel config={config} onChange={setConfig} />}
                    {activeSection === 'branding' && (
                      <BrandingPanel config={config} onChange={setConfig} />
                    )}
                    {activeSection === 'campaigns' && (
                      <CampaignsPanel config={config} onChange={setConfig} onNotify={showToast} />
                    )}
                    {activeSection === 'channels' && (
                      <ChannelsPanel config={config} onChange={setConfig} />
                    )}
                    {activeSection === 'pipeline' && (
                      <PipelinePanel config={config} onChange={setConfig} />
                    )}
                    {activeSection === 'schedule' && (
                      <SchedulePanel config={config} onChange={setConfig} />
                    )}
                    {activeSection === 'json' && (
                      <JsonInspectorPanel
                        config={config}
                        onExportJson={handleExport}
                        onImportText={handleImportText}
                      />
                    )}
                  </motion.div>
                </AnimatePresence>
              </section>

              {/* 4. Permanently Fixed Right 9:16 Live Preview Stage (Desktop lg+, Editor tabs only) */}
              {showPreviewStage && (
                <div className="hidden min-h-0 w-full shrink-0 justify-center lg:flex lg:h-full">
                  <ShortsPreviewCanvas config={config} onChange={setConfig} />
                </div>
              )}
            </motion.main>
          )}
        </AnimatePresence>

        {/* Mobile 9:16 Preview Modal Overlay (< lg, Studio & Manual views, preserves scroll position) */}
        <AnimatePresence>
          {mobilePreviewOpen && showMobilePreviewBtn && (() => {
            const genie = computeModalGenieDelta(mobilePreviewOrigin, false);
            return (
              <motion.div
                key="mobile-preview-modal-backdrop"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1, transition: { duration: 0.22 } }}
                exit={{ opacity: 0, transition: { duration: 0.24 } }}
                onMouseDown={(e) => {
                  if (e.target === e.currentTarget) setMobilePreviewOpen(false);
                }}
                className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-3 backdrop-blur-md lg:hidden"
              >
                <motion.div
                  role="dialog"
                  aria-modal="true"
                  aria-label="Live 9:16 Preview"
                  data-testid="mobile-preview-modal"
                  style={{ transformOrigin: 'center center' }}
                  initial={
                    prefersReduced
                      ? { opacity: 0 }
                      : genie.hasOrigin
                        ? {
                            x: genie.dx,
                            y: genie.dy,
                            scaleX: 0.12,
                            scaleY: 0.08,
                            opacity: 0,
                            filter: 'blur(6px)',
                          }
                        : { opacity: 0, scale: 0.88 }
                  }
                  animate={
                    prefersReduced
                      ? { opacity: 1, transition: { duration: 0.12 } }
                      : genie.hasOrigin
                        ? {
                            x: 0,
                            y: 0,
                            scaleX: 1,
                            scaleY: 1,
                            opacity: 1,
                            filter: 'blur(0px)',
                            transition: MODAL_GENIE_ENTER_TRANSITION,
                          }
                        : { opacity: 1, scale: 1, transition: MODAL_SPRING }
                  }
                  exit={
                    prefersReduced
                      ? { opacity: 0, transition: { duration: 0.12 } }
                      : genie.hasOrigin
                        ? {
                            x: genie.dx,
                            y: genie.dy,
                            scaleX: 0.08,
                            scaleY: 0.05,
                            opacity: 0,
                            filter: 'blur(4px)',
                            transition: MODAL_GENIE_EXIT_TRANSITION,
                          }
                        : { opacity: 0, scale: 0.88, transition: { duration: 0.18 } }
                  }
                  onClick={(e) => e.stopPropagation()}
                  className="cf-glass-modal flex h-[min(90dvh,720px)] w-full max-w-[366px] flex-col overflow-hidden rounded-[26px] p-3"
                >
                  <div className="flex shrink-0 items-center justify-between gap-2 border-b border-border/60 pb-2">
                    <div className="flex min-w-0 items-center gap-2">
                      <span className="truncate text-sm font-semibold text-foreground">
                        Live 9:16 Preview
                      </span>
                      {workspaceMode === 'manual' && (
                        <span className="shrink-0 rounded-full border border-border bg-accent px-2 py-0.5 font-mono text-[10px] font-medium text-muted-foreground">
                          No Music
                        </span>
                      )}
                    </div>
                    <motion.button
                      type="button"
                      data-testid="mobile-preview-close-btn"
                      whileTap={!prefersReduced ? { scale: 0.94 } : undefined}
                      transition={TACTILE_PRESS_SPRING}
                      onClick={() => setMobilePreviewOpen(false)}
                      aria-label="Close preview"
                      className="inline-flex h-8 cursor-pointer items-center gap-1 rounded-full border border-border bg-accent px-2.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                    >
                      <X className="h-3.5 w-3.5" />
                      <span>Close</span>
                    </motion.button>
                  </div>

                  <div className="flex min-h-0 flex-1 items-center justify-center overflow-hidden pt-2">
                    <ShortsPreviewCanvas
                      config={config}
                      onChange={setConfig}
                      hideMusicBadge={workspaceMode === 'manual'}
                      sourceLabelOverride={
                        workspaceMode === 'manual' ? manualPreviewLabel : undefined
                      }
                    />
                  </div>
                </motion.div>
              </motion.div>
            );
          })()}
        </AnimatePresence>

        {/* Apple-style Floating Frosted-Glass Bottom Dock (< lg, Studio mode) */}
        {workspaceMode === 'studio' && (
          <nav
            aria-label="Mobile Studio Navigation"
            data-testid="mobile-bottom-dock"
            className="fixed inset-x-3 bottom-3 z-40 lg:hidden"
          >
            <div className="cf-glass-header rounded-full p-1.5 shadow-2xl">
              <motion.div
                layoutScroll
                className="cf-no-scrollbar flex items-center gap-1 overflow-x-auto px-0.5"
              >
                {navItems.map((item) => {
                  const Icon = item.icon;
                  const active = activeSection === item.id;
                  return (
                    <motion.button
                      key={item.id}
                      ref={(el) => {
                        mobileDockRefs.current[item.id] = el;
                      }}
                      type="button"
                      data-testid={`mobile-nav-${item.id}`}
                      whileTap={!prefersReduced ? { scale: 0.95 } : undefined}
                      transition={TACTILE_PRESS_SPRING}
                      onClick={() => handleSelectTab(item.id)}
                      className={`relative inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-full px-3.5 py-2 text-xs font-medium whitespace-nowrap transition-colors ${
                        active
                          ? 'text-primary-foreground'
                          : 'text-[var(--cf-text-secondary)] hover:text-foreground'
                      }`}
                    >
                      {active && (
                        <motion.span
                          layoutId="mobile-dock-active-pill"
                          transition={prefersReduced ? { duration: 0.01 } : GLIDE_PILL_SPRING}
                          aria-hidden="true"
                          style={{ boxShadow: 'var(--cf-active-glow)' }}
                          className="absolute inset-0 rounded-full bg-primary"
                        />
                      )}
                      <Icon className="relative z-10 h-3.5 w-3.5 shrink-0" />
                      <span className="relative z-10">{item.title}</span>
                    </motion.button>
                  );
                })}
              </motion.div>
            </div>
          </nav>
        )}
      </div>
    </MotionConfig>
  );
}

export default App;
