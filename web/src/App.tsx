import { Suspense, lazy, useEffect, useMemo, useRef, useState, type ChangeEvent, type ElementType } from 'react';
import { AnimatePresence, MotionConfig, motion } from 'framer-motion';
import {
  AlertTriangle,
  BarChart3,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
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
  LIQUID_PILL_SPRING,
  PANEL_SWITCH_TRANSITION,
  SOFT_LAYOUT_SPRING,
  TACTILE_TAP,
} from './utils/motion';

const STORAGE_KEY = 'clipforge_studio_config_v1';
const THEME_STORAGE_KEY = 'clipforge_studio_theme_v1';

const AnalyticsDashboard = lazy(() =>
  import('./components/analytics/AnalyticsDashboard').then((m) => ({
    default: m.AnalyticsDashboard,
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
  const [workspaceMode, setWorkspaceMode] = useState<'studio' | 'manual' | 'analytics'>('studio');
  const [activeSection, setActiveSection] = useState<StudioTabId>('subtitles');
  const [mobilePreviewOpen, setMobilePreviewOpen] = useState(false);
  const [toast, setToast] = useState<{
    kind: 'success' | 'warning' | 'error';
    text: string;
  } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const mobileDockRefs = useRef<Record<string, HTMLButtonElement | null>>({});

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

  const showToast = (kind: 'success' | 'warning' | 'error', text: string) => {
    setToast({ kind, text });
    window.setTimeout(() => {
      setToast((cur) => (cur?.text === text ? null : cur));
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

  const handleImportText = (rawText: string) => {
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
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Invalid JSON file.';
      showToast('error', `Import failed: ${msg}`);
    }
  };

  const handleFileChange = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      handleImportText(text);
    } finally {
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
    URL.revokeObjectURL(url);
    showToast('success', 'Exported config.json matching clipforge/config.py schema.');
  };

  const handleResetAll = () => {
    setConfig(createDefaultConfig());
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

  const mobileFacecamLabel = !config.editor.facecam.enabled
    ? 'No Facecam'
    : config.editor.facecam.layout === 'round'
      ? 'Round PiP'
      : config.editor.facecam.layout === 'square'
        ? 'Square PiP'
        : config.editor.facecam.layout.replace(/_/g, ' ');

  const renderSidebarLinks = () => (
    <div className="flex flex-col gap-1">
      {groupedNav.map((grp, groupIdx) => (
        <div key={grp.group} className="flex flex-col gap-1">
          <span
            className={`px-3.5 pb-0.5 text-[10px] font-semibold tracking-wider text-muted-foreground uppercase ${
              groupIdx === 0 ? 'pt-1' : 'pt-3'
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
                whileTap={TACTILE_TAP}
                transition={LIQUID_PILL_SPRING}
                onClick={() => handleSelectTab(item.id)}
                className={`relative inline-flex w-full cursor-pointer items-center justify-between gap-2.5 rounded-full px-3.5 py-2 text-left text-[13px] font-medium transition-colors ${
                  active
                    ? 'text-primary-foreground'
                    : 'text-[var(--cf-text-secondary)] hover:bg-accent/70 hover:text-foreground'
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="studio-rail-active-pill"
                    transition={LIQUID_PILL_SPRING}
                    aria-hidden="true"
                    style={{ boxShadow: 'var(--cf-active-glow)' }}
                    className="absolute inset-0 rounded-full bg-primary"
                  />
                )}
                <span className="relative z-10 inline-flex items-center gap-2.5 truncate">
                  <Icon className="h-[17px] w-[17px] shrink-0" />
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
                    {item.badge}
                  </span>
                )}
              </motion.button>
            );
          })}
        </div>
      ))}

      <div className="mt-3 border-t border-border pt-3">
        <div className="mb-2 flex items-center justify-between px-2.5 text-[11px]">
          <span className="inline-flex items-center gap-1.5 text-muted-foreground">
            <ShieldCheck className="h-3.5 w-3.5 text-foreground" />
            <span>Schema</span>
          </span>
          <motion.button
            type="button"
            whileTap={TACTILE_TAP}
            onClick={() => handleSelectTab('json')}
            className="cursor-pointer rounded-full border border-border bg-accent px-2 py-0.5 font-mono text-[10px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
          >
            {errorCount === 0 ? 'Valid' : `${errorCount} error${errorCount > 1 ? 's' : ''}`}
          </motion.button>
        </div>
        <motion.button
          type="button"
          whileTap={TACTILE_TAP}
          onClick={handleResetAll}
          className="inline-flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-full border border-border bg-accent/60 px-3 py-1.5 text-[11px] font-medium text-muted-foreground transition-colors hover:border-[var(--cf-outline-strong)] hover:text-foreground"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          Reset Defaults
        </motion.button>
      </div>
    </div>
  );

  return (
    <MotionConfig reducedMotion="user">
      <div
        className={`flex min-h-screen w-full flex-col gap-3.5 overflow-x-hidden bg-background px-2.5 pt-3 text-foreground sm:px-4 sm:pt-4 lg:h-screen lg:gap-5 lg:overflow-hidden lg:p-6 ${
          workspaceMode === 'studio' ? 'pb-24' : 'pb-8'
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

        {/* 1. Floating Top Glass Pill Header (Sticky on mobile, permanently fixed on desktop) */}
        <header className="cf-glass-header sticky top-3 z-40 flex w-full max-w-full shrink-0 flex-wrap items-center justify-between gap-1.5 rounded-[24px] px-2 py-1.5 sm:flex-nowrap sm:gap-3 sm:rounded-full sm:px-5 sm:py-2 lg:relative lg:top-0">
          {/* Left: Monochrome Brand Mark */}
          <div className="flex shrink-0 items-center gap-2 pl-0.5 sm:gap-2.5 sm:pl-1">
            <div className="flex h-7 w-7 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-sm sm:h-8 sm:w-8">
              <ClipForgeMonogram />
            </div>
            <span className="hidden text-[15px] font-semibold tracking-tight text-foreground sm:inline">
              ClipForge Studio
            </span>
          </div>

          {/* Center: Frosted-Glass Pill Segmented Switcher (Studio | Manual | Analytics) */}
          <nav
            aria-label="Workspace mode"
            className="cf-recessed-surface inline-flex shrink-0 items-center rounded-full p-0.5 sm:p-1"
          >
            <button
              type="button"
              id="mode-studio"
              onClick={() => setWorkspaceMode('studio')}
              className={`relative cursor-pointer rounded-full px-2 py-1 text-[10.5px] font-medium transition-colors sm:px-4 sm:py-1.5 sm:text-[13px] ${
                workspaceMode === 'studio'
                  ? 'text-primary-foreground'
                  : 'text-[var(--cf-text-secondary)] hover:text-foreground'
              }`}
            >
              {workspaceMode === 'studio' && (
                <motion.span
                  layoutId="workspace-mode-pill"
                  transition={LIQUID_PILL_SPRING}
                  style={{ boxShadow: 'var(--cf-active-glow)' }}
                  className="absolute inset-0 rounded-full bg-primary"
                />
              )}
              <span className="relative z-10">Studio</span>
            </button>
            <button
              type="button"
              id="mode-manual"
              data-testid="nav-manual"
              onClick={() => setWorkspaceMode('manual')}
              className={`relative inline-flex cursor-pointer items-center gap-1 rounded-full px-2 py-1 text-[10.5px] font-medium transition-colors sm:gap-1.5 sm:px-4 sm:py-1.5 sm:text-[13px] ${
                workspaceMode === 'manual'
                  ? 'text-primary-foreground'
                  : 'text-[var(--cf-text-secondary)] hover:text-foreground'
              }`}
            >
              {workspaceMode === 'manual' && (
                <motion.span
                  layoutId="workspace-mode-pill"
                  transition={LIQUID_PILL_SPRING}
                  style={{ boxShadow: 'var(--cf-active-glow)' }}
                  className="absolute inset-0 rounded-full bg-primary"
                />
              )}
              <Scissors className="relative z-10 hidden h-3.5 w-3.5 sm:inline" />
              <span className="relative z-10">Manual</span>
            </button>
            <button
              type="button"
              id="mode-analytics"
              data-testid="nav-analytics"
              onClick={() => setWorkspaceMode('analytics')}
              className={`relative inline-flex cursor-pointer items-center gap-1 rounded-full px-2 py-1 text-[10.5px] font-medium transition-colors sm:gap-1.5 sm:px-4 sm:py-1.5 sm:text-[13px] ${
                workspaceMode === 'analytics'
                  ? 'text-primary-foreground'
                  : 'text-[var(--cf-text-secondary)] hover:text-foreground'
              }`}
            >
              {workspaceMode === 'analytics' && (
                <motion.span
                  layoutId="workspace-mode-pill"
                  transition={LIQUID_PILL_SPRING}
                  style={{ boxShadow: 'var(--cf-active-glow)' }}
                  className="absolute inset-0 rounded-full bg-primary"
                />
              )}
              <BarChart3 className="relative z-10 hidden h-3.5 w-3.5 sm:inline" />
              <span className="relative z-10">Analytics</span>
            </button>
          </nav>

          {/* Right: Theme Toggle, Ghost Import, Primary Export */}
          <div className="flex shrink-0 items-center gap-1 sm:gap-2">
            {errorCount > 0 && (
              <motion.button
                type="button"
                whileTap={TACTILE_TAP}
                onClick={() => handleSelectTab('json')}
                title={`${errorCount} config validation issue(s)`}
                className="hidden cursor-pointer items-center gap-1 rounded-full border border-border bg-accent px-2.5 py-1.5 text-[11px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] xl:inline-flex"
              >
                <AlertTriangle className="h-3.5 w-3.5" />
                <span>
                  {errorCount} {errorCount === 1 ? 'issue' : 'issues'}
                </span>
              </motion.button>
            )}

            <motion.button
              type="button"
              data-testid="theme-toggle-btn"
              whileTap={TACTILE_TAP}
              aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
              onClick={() => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))}
              className="inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-full border border-border bg-accent text-foreground transition-colors hover:border-[var(--cf-outline-strong)] sm:h-9 sm:w-9"
            >
              {theme === 'dark' ? (
                <Sun className="h-3.5 w-3.5 sm:h-[17px] sm:w-[17px]" />
              ) : (
                <Moon className="h-3.5 w-3.5 sm:h-[17px] sm:w-[17px]" />
              )}
            </motion.button>

            <motion.button
              type="button"
              data-testid="import-config-btn"
              aria-label="Import config.json"
              whileTap={TACTILE_TAP}
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex h-7 w-7 cursor-pointer items-center justify-center gap-1.5 rounded-full border border-border/60 bg-accent/60 p-0 text-[12px] font-medium whitespace-nowrap text-foreground transition-colors hover:bg-accent sm:h-9 sm:w-auto sm:border-transparent sm:bg-transparent sm:px-3.5 sm:text-[13px] sm:text-[var(--cf-text-secondary)] sm:hover:text-foreground"
            >
              <Upload className="h-3.5 w-3.5 shrink-0" />
              <span className="hidden sm:inline">Import</span>
            </motion.button>

            <motion.button
              type="button"
              data-testid="export-config-btn"
              aria-label="Export config.json"
              whileTap={TACTILE_TAP}
              onClick={handleExport}
              style={{ boxShadow: 'var(--cf-active-glow)' }}
              className="inline-flex h-7 cursor-pointer items-center justify-center gap-1 rounded-full bg-primary px-2.5 text-[11px] font-semibold whitespace-nowrap text-primary-foreground transition-opacity hover:opacity-90 sm:h-9 sm:gap-1.5 sm:px-4 sm:text-[13px]"
            >
              <Download className="h-3 w-3 shrink-0 sm:h-3.5 sm:w-3.5" />
              <span className="hidden sm:inline">Export config.json</span>
              <span className="sm:hidden">Export</span>
            </motion.button>
          </div>
        </header>

        {/* Monochrome Toast Notification */}
        <AnimatePresence>
          {toast && (
            <motion.div
              key={toast.text}
              initial={{ opacity: 0, y: -8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={PANEL_SWITCH_TRANSITION}
              className="shrink-0"
            >
              <div
                role="status"
                data-testid="studio-toast"
                className="cf-glass-panel mx-auto flex max-w-4xl items-center justify-between gap-3 rounded-full border-[var(--cf-outline-strong)]/40 px-4 py-2 text-xs text-foreground"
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

        {/* Main Locked Workspace Area (Desktop lg+ locked h-screen; mobile scrollable page) */}
        <AnimatePresence mode="wait" initial={false}>
          {workspaceMode === 'analytics' ? (
            <motion.main
              key="workspace-analytics"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={PANEL_SWITCH_TRANSITION}
              className="cf-scroll min-h-0 flex-1 lg:overflow-y-auto lg:pr-1"
            >
              <div className="mx-auto w-full max-w-[1320px] pb-6 lg:pb-8">
                <Suspense fallback={LazyWorkspaceFallback}>
                  <AnalyticsDashboard config={config} onNotify={showToast} />
                </Suspense>
              </div>
            </motion.main>
          ) : workspaceMode === 'manual' ? (
            <motion.main
              key="workspace-manual"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={PANEL_SWITCH_TRANSITION}
              className="flex min-h-0 flex-1 flex-col lg:overflow-hidden"
            >
              <Suspense fallback={LazyWorkspaceFallback}>
                <ManualView config={config} onChange={setConfig} onNotify={showToast} />
              </Suspense>
            </motion.main>
          ) : (
            <motion.main
              key="workspace-studio"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={PANEL_SWITCH_TRANSITION}
              className={`flex min-h-0 flex-1 flex-col gap-4 lg:grid lg:items-start lg:gap-6 lg:overflow-hidden ${
                showPreviewStage
                  ? 'lg:grid-cols-[220px_minmax(0,1fr)_340px]'
                  : 'lg:grid-cols-[220px_minmax(0,1fr)]'
              }`}
            >
              {/* Mobile Sticky Frosted 9:16 Live Preview Bar + Expandable Drawer (< lg, 4 Editor Tabs) */}
              {showPreviewStage && (
                <div className="sticky top-[62px] z-30 w-full shrink-0 lg:hidden">
                  <div className="cf-glass-panel overflow-hidden rounded-[22px]">
                    <div className="flex items-center justify-between gap-2 px-3.5 py-2.5">
                      <div className="flex min-w-0 items-center gap-2.5">
                        <span className="cf-recessed-surface flex h-8 w-6 shrink-0 items-center justify-center rounded-md font-mono text-[9px] font-bold text-foreground">
                          9:16
                        </span>
                        <div className="min-w-0">
                          <div className="truncate text-xs font-semibold text-foreground">
                            {config.editor.subtitles.font} · {mobileFacecamLabel}
                          </div>
                          <div className="truncate font-mono text-[10px] text-muted-foreground tabular-nums">
                            {config.editor.target_width}×{config.editor.target_height} @{' '}
                            {config.editor.fps}fps
                          </div>
                        </div>
                      </div>

                      <motion.button
                        type="button"
                        data-testid="mobile-preview-toggle"
                        whileTap={TACTILE_TAP}
                        onClick={() => setMobilePreviewOpen((o) => !o)}
                        className={`inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors ${
                          mobilePreviewOpen
                            ? 'border-transparent bg-primary text-primary-foreground'
                            : 'border-border bg-accent text-foreground'
                        }`}
                      >
                        <Smartphone className="h-3.5 w-3.5" />
                        <span>{mobilePreviewOpen ? 'Hide Preview' : 'Preview 9:16'}</span>
                        {mobilePreviewOpen ? (
                          <ChevronUp className="h-3.5 w-3.5" />
                        ) : (
                          <ChevronDown className="h-3.5 w-3.5" />
                        )}
                      </motion.button>
                    </div>

                    <AnimatePresence initial={false}>
                      {mobilePreviewOpen && (
                        <motion.div
                          key="mobile-preview-drawer"
                          initial={{ opacity: 0, height: 0 }}
                          animate={{ opacity: 1, height: 'auto' }}
                          exit={{ opacity: 0, height: 0 }}
                          transition={SOFT_LAYOUT_SPRING}
                          className="overflow-hidden border-t border-border/60"
                        >
                          <div className="cf-scroll flex max-h-[68dvh] justify-center overflow-y-auto px-3 py-4">
                            <ShortsPreviewCanvas config={config} onChange={setConfig} />
                          </div>
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </div>
                </div>
              )}

              {/* 2. Permanently Fixed Left Floating Glass Navigation Rail (lg+) */}
              <aside
                aria-label="Studio sections"
                className="cf-glass-panel hidden shrink-0 rounded-[22px] p-2.5 lg:block"
              >
                <nav>{renderSidebarLinks()}</nav>
              </aside>

              {/* 3. Independently Scrollable Center Configuration Workspace */}
              <section className="cf-scroll min-h-0 w-full flex-1 lg:h-full lg:overflow-y-auto lg:pr-2">
                <AnimatePresence mode="wait" initial={false}>
                  <motion.div
                    key={activeSection}
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -6 }}
                    transition={PANEL_SWITCH_TRANSITION}
                    className={`w-full pb-4 lg:pb-8 ${
                      showPreviewStage ? 'mx-auto max-w-2xl' : 'mx-auto max-w-5xl'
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
                <div className="hidden w-full shrink-0 justify-center lg:flex lg:h-full">
                  <ShortsPreviewCanvas config={config} onChange={setConfig} />
                </div>
              )}
            </motion.main>
          )}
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
                      whileTap={TACTILE_TAP}
                      transition={LIQUID_PILL_SPRING}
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
                          transition={LIQUID_PILL_SPRING}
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
