/* Shell layout inspired by 21st.dev Dashboard Sidebar (https://21st.dev/arunjdass/dashboard-sidebar) */
import { useEffect, useMemo, useRef, useState, type ChangeEvent, type ElementType } from 'react';
import {
  AlertTriangle,
  BarChart3,
  CalendarClock,
  CheckCircle2,
  Download,
  FileJson,
  Flame,
  Megaphone,
  Music,
  PanelLeftClose,
  PanelLeftOpen,
  RotateCcw,
  Sliders,
  Sparkles,
  Subtitles,
  Upload,
  UserSquare2,
  Video,
} from 'lucide-react';
import { ShortsPreviewCanvas } from './components/ShortsPreviewCanvas';
import { AnalyticsDashboard } from './components/analytics/AnalyticsDashboard';
import { BrandingPanel } from './components/panels/BrandingPanel';
import { CampaignsPanel } from './components/panels/CampaignsPanel';
import { ChannelsPanel } from './components/panels/ChannelsPanel';
import { FacecamPanel } from './components/panels/FacecamPanel';
import { JsonInspectorPanel } from './components/panels/JsonInspectorPanel';
import { MusicPanel } from './components/panels/MusicPanel';
import { PipelinePanel } from './components/panels/PipelinePanel';
import { SchedulePanel } from './components/panels/SchedulePanel';
import { SubtitlesPanel } from './components/panels/SubtitlesPanel';
import { SegmentedControl } from './components/ui/SegmentedControl';
import { createDefaultConfig } from './data/presets';
import type { ClipForgeConfig, StudioSectionId } from './types/config';
import {
  normalizeImportedConfig,
  serializeConfigForExport,
  validateConfig,
} from './utils/configSchema';

const STORAGE_KEY = 'clipforge_studio_config_v1';

interface NavEntry {
  id: StudioSectionId;
  title: string;
  subtitle: string;
  group: 'Analytics' | 'Content & Visuals' | 'Automation & Output';
  icon: ElementType;
  badge?: string;
}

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

export function App() {
  const [config, setConfig] = useState<ClipForgeConfig>(loadInitialConfig);
  const [activeSection, setActiveSection] = useState<StudioSectionId>('facecam');
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [toast, setToast] = useState<{ kind: 'success' | 'warning' | 'error'; text: string } | null>(
    null,
  );
  const fileInputRef = useRef<HTMLInputElement>(null);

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
        id: 'analytics',
        title: 'Analytics & Insights',
        subtitle: 'Total Rollup + YouTube Studio, Instagram & Facebook Insights',
        group: 'Analytics',
        icon: BarChart3,
        badge: 'YT•IG•FB',
      },
      {
        id: 'channels',
        title: 'Source Channels',
        subtitle: '8 YouTube channels + 24h RSS scanner',
        group: 'Content & Visuals',
        icon: Video,
        badge: `${config.channels.filter((c) => c.enabled).length}/${config.channels.length}`,
      },
      {
        id: 'facecam',
        title: 'Facecam Layout',
        subtitle: '6 layout modes, size, radius & placement',
        group: 'Content & Visuals',
        icon: UserSquare2,
        badge: config.editor.facecam.enabled ? config.editor.facecam.layout : 'off',
      },
      {
        id: 'subtitles',
        title: 'Subtitles & FX',
        subtitle: '20 fonts, 10 animations & 12 visual filters',
        group: 'Content & Visuals',
        icon: Subtitles,
        badge: '20 fonts',
      },
      {
        id: 'music',
        title: 'Music',
        subtitle: '4–6 track pool, Auto Ducking & manual volume',
        group: 'Content & Visuals',
        icon: Music,
        badge: config.editor.music.enabled
          ? config.editor.music.volume_mode === 'auto'
            ? 'Auto'
            : `${Math.round(config.editor.music.manual_volume * 100)}%`
          : 'off',
      },
      {
        id: 'branding',
        title: 'Branding & Render',
        subtitle: 'Watermark pill, 9:16 end card & encoding',
        group: 'Content & Visuals',
        icon: Sparkles,
      },
      {
        id: 'schedule',
        title: 'Upload Schedule',
        subtitle: '5 AM edit, 7 AM uploads, cadence & platforms',
        group: 'Automation & Output',
        icon: CalendarClock,
        badge: `${config.schedule.daily_upload_cap}/day`,
      },
      {
        id: 'campaigns',
        title: 'Campaigns',
        subtitle: 'Whop & Vyro discovery, Policy Judge & submission tracker',
        group: 'Automation & Output',
        icon: Megaphone,
        badge: config.campaigns.enabled
          ? `${config.campaigns.active_campaigns.filter((c) => c.enabled).length} active`
          : 'off',
      },
      {
        id: 'pipeline',
        title: 'Pipeline & Drive',
        subtitle: 'Downloader, Whisper, FreeLLM & Drive folders',
        group: 'Automation & Output',
        icon: Sliders,
      },
      {
        id: 'json',
        title: 'config.json Output',
        subtitle: 'Strict clipforge/config.py JSON inspector',
        group: 'Automation & Output',
        icon: FileJson,
      },
    ],
    [
      config.campaigns.active_campaigns,
      config.campaigns.enabled,
      config.channels,
      config.editor.facecam.enabled,
      config.editor.facecam.layout,
      config.editor.music.enabled,
      config.editor.music.manual_volume,
      config.editor.music.volume_mode,
      config.schedule.daily_upload_cap,
    ],
  );

  const activeNav = navItems.find((n) => n.id === activeSection) ?? navItems[1];
  const issues = useMemo(() => validateConfig(config), [config]);
  const errorCount = issues.filter((i) => i.severity === 'error').length;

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

  const groupedNav = (['Analytics', 'Content & Visuals', 'Automation & Output'] as const).map(
    (group) => ({
      group,
      items: navItems.filter((item) => item.group === group),
    }),
  );

  return (
    <div className="flex min-h-screen w-full bg-background text-foreground">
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

      {/* Mobile Slide-over Drawer (< lg) */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/65 backdrop-blur-xs"
            onClick={() => setMobileMenuOpen(false)}
          />
          <aside className="relative z-10 flex h-full w-[264px] flex-col border-r border-border/80 bg-card p-3.5 shadow-2xl">
            <div className="mb-4 flex items-center justify-between gap-2 rounded-xl border border-border/70 bg-muted/50 px-3 py-2.5">
              <div className="flex min-w-0 items-center gap-2.5">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                  <Flame className="h-4 w-4" />
                </div>
                <div className="min-w-0">
                  <div className="truncate text-sm font-bold text-foreground">
                    {config.brand_name || 'ClipForge'}
                  </div>
                  <div className="text-[11px] text-muted-foreground">Pipeline Customizer</div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setMobileMenuOpen(false)}
                aria-label="Close navigation menu"
                className="cursor-pointer rounded-md p-1 text-muted-foreground hover:text-foreground"
              >
                <PanelLeftClose className="h-4 w-4" />
              </button>
            </div>
            <nav aria-label="Mobile Studio Sections" className="flex-1 space-y-5 overflow-y-auto">
              {groupedNav.map((section) => (
                <div key={`m-${section.group}`} className="space-y-1">
                  <div className="px-2.5 text-[10px] font-semibold tracking-wider text-muted-foreground uppercase">
                    {section.group}
                  </div>
                  {section.items.map((item) => {
                    const Icon = item.icon;
                    const active = activeSection === item.id;
                    return (
                      <button
                        key={`m-${item.id}`}
                        type="button"
                        onClick={() => {
                          setActiveSection(item.id);
                          setMobileMenuOpen(false);
                        }}
                        className={`flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition-colors ${
                          active
                            ? 'bg-primary/15 font-semibold text-foreground ring-1 ring-primary/35'
                            : 'text-muted-foreground hover:bg-white/5 hover:text-foreground'
                        }`}
                      >
                        <span className="flex min-w-0 items-center gap-2.5">
                          <Icon className={`h-4 w-4 shrink-0 ${active ? 'text-primary' : 'text-muted-foreground'}`} />
                          <span className="truncate">{item.title}</span>
                        </span>
                        {item.badge && (
                          <span className="shrink-0 rounded-md bg-muted px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                            {item.badge}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              ))}
            </nav>
            <div className="mt-4 space-y-2 border-t border-border/70 pt-3">
              <button
                type="button"
                onClick={() => {
                  handleResetAll();
                  setMobileMenuOpen(false);
                }}
                className="flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-lg border border-border bg-muted/50 px-3 py-2 text-xs font-medium text-muted-foreground hover:text-foreground"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset Defaults
              </button>
            </div>
          </aside>
        </div>
      )}

      {/* Left Collapsible Studio Sidebar (Desktop >= lg) */}
      <aside
        className={`hidden shrink-0 border-r border-white/[0.08] bg-[#09090d]/95 transition-all duration-200 lg:block ${
          sidebarOpen ? 'w-[264px]' : 'w-0 overflow-hidden border-r-0'
        }`}
      >
        <div className="sticky top-0 flex h-screen w-[264px] flex-col p-3.5">
          {/* Brand Header */}
          <div className="mb-5 flex items-center gap-3 rounded-xl border border-white/[0.08] bg-white/[0.03] px-3 py-2.5">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-white text-zinc-950 shadow-sm shadow-white/10">
              <Flame className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <div className="truncate text-sm font-bold tracking-tight text-foreground">
                {config.brand_name || 'ClipForge'}
              </div>
              <div className="text-[11px] text-muted-foreground">Creator Studio</div>
            </div>
          </div>

          {/* Nav Groups */}
          <nav aria-label="Studio Sections" className="flex-1 space-y-5 overflow-y-auto pr-0.5">
            {groupedNav.map((section) => (
              <div key={section.group} className="space-y-1">
                <div className="px-2.5 text-[10px] font-semibold tracking-wider text-muted-foreground uppercase">
                  {section.group}
                </div>
                {section.items.map((item) => {
                  const Icon = item.icon;
                  const active = activeSection === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      data-testid={`nav-${item.id}`}
                      onClick={() => setActiveSection(item.id)}
                      className={`flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition-all duration-150 ${
                        active
                          ? 'bg-white/[0.09] font-semibold text-white ring-1 ring-white/[0.16] shadow-sm'
                          : 'text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-100'
                      }`}
                    >
                      <span className="flex min-w-0 items-center gap-2.5">
                        <Icon
                          className={`h-4 w-4 shrink-0 transition-colors ${
                            active ? 'text-white' : 'text-zinc-400'
                          }`}
                        />
                        <span className="truncate">{item.title}</span>
                      </span>
                      {item.badge && (
                        <span className="shrink-0 rounded-md border border-white/[0.07] bg-white/[0.04] px-1.5 py-0.5 font-mono text-[10px] text-zinc-300">
                          {item.badge}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            ))}
          </nav>

          {/* Sidebar Footer */}
          <div className="mt-4 space-y-2 border-t border-border/70 pt-3">
            <div className="flex items-center justify-between rounded-lg bg-muted/45 px-3 py-2 text-[11px]">
              <span className="text-muted-foreground">Schema Parity</span>
              {errorCount === 0 ? (
                <span className="inline-flex items-center gap-1 font-medium text-emerald-400">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Valid
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 font-medium text-red-400">
                  <AlertTriangle className="h-3.5 w-3.5" />
                  {errorCount} issues
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={handleResetAll}
              className="flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-lg border border-border bg-muted/50 px-3 py-2 text-xs font-medium text-muted-foreground transition-colors hover:border-slate-500 hover:text-foreground"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset Defaults
            </button>
          </div>
        </div>
      </aside>

      {/* Main Studio Area */}
      <div className="flex min-w-0 max-w-full flex-1 flex-col overflow-x-hidden">
        {/* Top Bar */}
        <header className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.08] bg-[#08080b]/85 px-4 py-3 backdrop-blur-xl md:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen((s) => !s)}
              aria-label={sidebarOpen ? 'Collapse sidebar' : 'Expand sidebar'}
              className="hidden cursor-pointer rounded-lg border border-border bg-muted p-1.5 text-muted-foreground transition-colors hover:text-foreground lg:inline-flex"
            >
              {sidebarOpen ? (
                <PanelLeftClose className="h-4 w-4" />
              ) : (
                <PanelLeftOpen className="h-4 w-4" />
              )}
            </button>
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open navigation menu"
              className="inline-flex cursor-pointer rounded-lg border border-border bg-muted p-1.5 text-muted-foreground transition-colors hover:text-foreground lg:hidden"
            >
              <PanelLeftOpen className="h-4 w-4" />
            </button>
            <div className="min-w-0">
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <span className="hidden sm:inline">ClipForge Studio</span>
                <span className="hidden sm:inline">/</span>
                <span className="truncate font-semibold text-foreground">{activeNav.title}</span>
              </div>
              <p className="truncate text-[11px] text-muted-foreground">{activeNav.subtitle}</p>
            </div>
          </div>

          {/* Primary Import / Export Controls */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-testid="import-config-btn"
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-white/[0.1] bg-white/[0.04] px-3 py-2 text-xs font-medium text-zinc-200 transition-all hover:border-white/[0.22] hover:bg-white/[0.08]"
            >
              <Upload className="h-3.5 w-3.5 text-zinc-300" />
              Import config.json
            </button>
            <button
              type="button"
              data-testid="export-config-btn"
              onClick={handleExport}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-white px-3.5 py-2 text-xs font-semibold text-zinc-950 shadow-sm shadow-white/10 transition-all hover:bg-zinc-200"
            >
              <Download className="h-3.5 w-3.5" />
              Export config.json
            </button>
          </div>
        </header>

        {/* Compact Mobile / Quick-Switch Segmented Bar */}
        <div className="w-full min-w-0 max-w-full overflow-hidden border-b border-border/60 bg-background/80 px-4 py-2.5 md:px-6 lg:hidden">
          <SegmentedControl<StudioSectionId>
            kind="tabs"
            size="sm"
            aria-label="Quick Section Switcher"
            value={activeSection}
            onChange={setActiveSection}
            options={navItems.map((item) => ({
              value: item.id,
              label: item.title,
            }))}
          />
        </div>

        {/* Toast feedback */}
        {toast && (
          <div className="px-4 pt-4 md:px-6">
            <div
              role="status"
              data-testid="studio-toast"
              className={`flex items-center justify-between gap-2 rounded-xl border px-4 py-2.5 text-xs ${
                toast.kind === 'error'
                  ? 'border-red-500/40 bg-red-500/15 text-red-200'
                  : toast.kind === 'warning'
                    ? 'border-amber-500/40 bg-amber-500/15 text-amber-200'
                    : 'border-emerald-500/40 bg-emerald-500/15 text-emerald-200'
              }`}
            >
              <span>{toast.text}</span>
              <button
                type="button"
                onClick={() => setToast(null)}
                className="cursor-pointer text-[11px] opacity-75 hover:opacity-100"
              >
                Dismiss
              </button>
            </div>
          </div>
        )}

        {/* Workspace Content + Sticky 9:16 Live Preview */}
        <main className="mx-auto flex w-full min-w-0 max-w-[1440px] flex-1 flex-col gap-6 p-4 md:p-6 lg:flex-row lg:items-start">
          <div key={activeSection} className="cf-enter-up min-w-0 max-w-full flex-1">
            {activeSection === 'analytics' && (
              <AnalyticsDashboard config={config} onNotify={showToast} />
            )}
            {activeSection === 'channels' && (
              <ChannelsPanel config={config} onChange={setConfig} />
            )}
            {activeSection === 'facecam' && <FacecamPanel config={config} onChange={setConfig} />}
            {activeSection === 'subtitles' && (
              <SubtitlesPanel config={config} onChange={setConfig} />
            )}
            {activeSection === 'music' && <MusicPanel config={config} onChange={setConfig} />}
            {activeSection === 'branding' && (
              <BrandingPanel config={config} onChange={setConfig} />
            )}
            {activeSection === 'schedule' && (
              <SchedulePanel config={config} onChange={setConfig} />
            )}
            {activeSection === 'campaigns' && (
              <CampaignsPanel config={config} onChange={setConfig} onNotify={showToast} />
            )}
            {activeSection === 'pipeline' && (
              <PipelinePanel config={config} onChange={setConfig} />
            )}
            {activeSection === 'json' && (
              <JsonInspectorPanel
                config={config}
                onExportJson={handleExport}
                onImportText={handleImportText}
              />
            )}
          </div>

          {activeSection !== 'analytics' && (
            <div className="w-full shrink-0 lg:sticky lg:top-20 lg:w-[310px]">
              <ShortsPreviewCanvas config={config} />
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
