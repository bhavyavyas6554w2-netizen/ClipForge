import { useState } from 'react';
import {
  ArrowUpRight,
  BarChart3,
  BookOpen,
  CalendarClock,
  ChevronDown,
  Cpu,
  Flame,
  FolderGit2,
  Menu,
  Server,
  Sparkles,
  Subtitles,
  UserSquare2,
  X,
} from 'lucide-react';
import { FacebookIcon, InstagramIcon, YouTubeIcon } from './PlatformIcons';

type MenuKey = 'pipeline' | 'destinations' | 'playbooks' | 'compare' | null;

interface NavbarProps {
  onOpenStudioPreview: () => void;
  onScrollToSection: (id: string) => void;
}

export function Navbar({ onOpenStudioPreview, onScrollToSection }: NavbarProps) {
  const [openMenu, setOpenMenu] = useState<MenuKey>(null);
  const [mobileOpen, setMobileOpen] = useState(false);

  const jumpTo = (id: string) => {
    setOpenMenu(null);
    setMobileOpen(false);
    onScrollToSection(id);
  };

  return (
    <header
      className="sticky top-0 z-40 border-b backdrop-blur-xl"
      style={{
        borderColor: 'var(--cf-border)',
        backgroundColor: 'var(--cf-glass)',
      }}
      onMouseLeave={() => setOpenMenu(null)}
    >
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
        {/* Left: Brand + Mega Menu Triggers */}
        <div className="flex items-center gap-6">
          <a
            href="#top"
            className="flex items-center gap-2.5 text-sm font-extrabold tracking-tight"
          >
            <span
              className="flex h-8 w-8 items-center justify-center rounded-lg shadow-sm"
              style={{ backgroundColor: 'var(--cf-cta-bg)', color: 'var(--cf-cta-ink)' }}
            >
              <Flame className="h-4 w-4" />
            </span>
            <span>CLIPFORGE</span>
          </a>

          <nav aria-label="Primary Navigation" className="hidden items-center gap-1 md:flex">
            {(
              [
                { key: 'pipeline', label: 'Pipeline' },
                { key: 'destinations', label: 'Destinations' },
                { key: 'playbooks', label: 'Playbooks' },
                { key: 'compare', label: 'Compare' },
              ] as const
            ).map((item) => {
              const active = openMenu === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  onMouseEnter={() => setOpenMenu(item.key)}
                  onClick={() => setOpenMenu(active ? null : item.key)}
                  className="inline-flex cursor-pointer items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors"
                  style={{
                    color: active ? 'var(--cf-ink)' : 'var(--cf-ink-soft)',
                    backgroundColor: active ? 'var(--cf-bg-muted)' : 'transparent',
                  }}
                >
                  {item.label}
                  <ChevronDown
                    className={`h-3.5 w-3.5 transition-transform duration-200 ${
                      active ? 'rotate-180' : ''
                    }`}
                  />
                </button>
              );
            })}
          </nav>
        </div>

        {/* Right: Template CTA + Studio Preview */}
        <div className="hidden items-center gap-2.5 md:flex">
          <button
            type="button"
            onClick={() => jumpTo('deploy')}
            className="cf-cta-secondary inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold"
          >
            <FolderGit2 className="h-3.5 w-3.5" />
            Use Template
          </button>
          <button
            type="button"
            onClick={onOpenStudioPreview}
            data-testid="nav-studio-preview"
            className="cf-cta-primary inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-semibold"
          >
            Dashboard
            <ArrowUpRight className="h-3.5 w-3.5" />
          </button>
        </div>

        {/* Mobile Menu Button */}
        <button
          type="button"
          aria-label="Toggle Menu"
          onClick={() => setMobileOpen((v) => !v)}
          className="inline-flex cursor-pointer items-center justify-center rounded-lg border p-2 md:hidden"
          style={{ borderColor: 'var(--cf-border)', color: 'var(--cf-ink)' }}
        >
          {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
        </button>
      </div>

      {/* Interactive Mega Dropdown Panel (Desktop) */}
      {openMenu && (
        <div className="cf-dropdown-enter hidden border-t md:block" style={{ borderColor: 'var(--cf-border)', backgroundColor: 'var(--cf-bg-elevated)' }}>
          <div className="mx-auto max-w-6xl px-6 py-5">
            {openMenu === 'pipeline' && (
              <div className="grid grid-cols-12 gap-5">
                <div className="col-span-8 grid grid-cols-2 gap-3">
                  {[
                    {
                      icon: Cpu,
                      title: 'Zero-Quota 24h Scanner',
                      desc: 'Atom RSS + yt-dlp checks across 8 channels + 1-hour FFmpeg chunking.',
                      target: 'walkthrough',
                    },
                    {
                      icon: UserSquare2,
                      title: 'Auto Facecam Detection',
                      desc: 'MediaPipe BlazeFace detects static webcams across 6 vertical layouts.',
                      target: 'walkthrough',
                    },
                    {
                      icon: Subtitles,
                      title: '20 Fonts x 10 Animations',
                      desc: 'Word-level faster-whisper captions with ASS filters and Cinzel support.',
                      target: 'walkthrough',
                    },
                    {
                      icon: BarChart3,
                      title: 'Studio Analytics Rollup',
                      desc: 'Full YouTube Studio, Instagram Insights, Facebook Reels & Total view.',
                      target: 'studio-showcase',
                    },
                  ].map((card) => {
                    const Icon = card.icon;
                    return (
                      <button
                        key={card.title}
                        type="button"
                        onClick={() => {
                          if (card.target === 'studio-showcase') {
                            setOpenMenu(null);
                            onOpenStudioPreview();
                          } else {
                            jumpTo(card.target);
                          }
                        }}
                        className="cf-card flex cursor-pointer items-start gap-3 rounded-xl p-3.5 text-left"
                      >
                        <span
                          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg"
                          style={{ backgroundColor: 'var(--cf-bg-muted)' }}
                        >
                          <Icon className="h-4 w-4" />
                        </span>
                        <div>
                          <div className="text-xs font-semibold">{card.title}</div>
                          <div className="mt-0.5 text-[11px]" style={{ color: 'var(--cf-ink-soft)' }}>
                            {card.desc}
                          </div>
                        </div>
                      </button>
                    );
                  })}
                </div>
                <div className="col-span-4 flex flex-col justify-between rounded-xl border p-4" style={{ borderColor: 'var(--cf-border)', backgroundColor: 'var(--cf-bg-card)' }}>
                  <div>
                    <div className="flex items-center justify-between text-xs font-semibold">
                      <span>Daily Automation Window</span>
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-400">
                        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />
                        Active
                      </span>
                    </div>
                    <p className="mt-2 text-xs" style={{ color: 'var(--cf-ink-soft)' }}>
                      05:00 AM edit window → 07:00 AM upload cadence (every 10 min) → 6 clips/day + 50/50 Pclips/ backlog.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => jumpTo('timeline')}
                    className="cf-cta-primary mt-3 cursor-pointer rounded-lg px-3 py-2 text-xs font-semibold"
                  >
                    Inspect 05:00–08:00 Timeline →
                  </button>
                </div>
              </div>
            )}

            {openMenu === 'destinations' && (
              <div className="grid grid-cols-3 gap-4">
                {[
                  {
                    icon: YouTubeIcon,
                    title: 'YouTube Shorts',
                    badge: 'Data API v3',
                    desc: 'Resumable MediaFileUpload + full YouTube Studio Analytics mirror (Stayed vs Swiped, Retention, Reach).',
                    color: 'text-red-500',
                  },
                  {
                    icon: InstagramIcon,
                    title: 'Instagram Reels',
                    badge: 'Graph API v21.0',
                    desc: 'Automated /media -> poll -> /media_publish with Skip Rate, Sends per Reach & Saves tracking.',
                    color: 'text-pink-400',
                  },
                  {
                    icon: FacebookIcon,
                    title: 'Facebook Page Reels',
                    badge: '3-Step Reels API',
                    desc: 'Binary Page Reels publishing with 3s Views, Reactions & Non-Follower Distribution tracking.',
                    color: 'text-blue-400',
                  },
                ].map((plat) => {
                  const Icon = plat.icon;
                  return (
                    <button
                      key={plat.title}
                      type="button"
                      onClick={() => jumpTo('walkthrough')}
                      className="cf-card flex cursor-pointer flex-col justify-between rounded-xl p-4 text-left"
                    >
                      <div className="flex items-center justify-between">
                        <span className={`flex items-center gap-2 text-xs font-bold ${plat.color}`}>
                          <Icon className="h-4 w-4" />
                          {plat.title}
                        </span>
                        <span className="rounded-md px-2 py-0.5 font-mono text-[10px]" style={{ backgroundColor: 'var(--cf-bg-muted)', color: 'var(--cf-ink-soft)' }}>
                          {plat.badge}
                        </span>
                      </div>
                      <p className="mt-2.5 text-[11px]" style={{ color: 'var(--cf-ink-soft)' }}>
                        {plat.desc}
                      </p>
                    </button>
                  );
                })}
              </div>
            )}

            {openMenu === 'playbooks' && (
              <div className="grid grid-cols-3 gap-4">
                {[
                  { icon: FolderGit2, title: 'GitHub Template Guide', desc: 'Click "Use this template", isolate your private repo & configure Actions secrets.', target: 'deploy' },
                  { icon: Server, title: 'External VPS Offload', desc: 'Connect scripts/vps_runner.sh over SSH for fast Whisper + FFmpeg 9:16 renders.', target: 'deploy' },
                  { icon: BookOpen, title: '50/50 Backlog & Telegram', desc: 'How Cclips/ & Pclips/ split 3+3 daily with 7-day Telegram backlog alerts.', target: 'faq' },
                ].map((pb) => {
                  const Icon = pb.icon;
                  return (
                    <button
                      key={pb.title}
                      type="button"
                      onClick={() => jumpTo(pb.target)}
                      className="cf-card flex cursor-pointer items-start gap-3 rounded-xl p-4 text-left"
                    >
                      <Icon className="mt-0.5 h-4 w-4 shrink-0" />
                      <div>
                        <div className="text-xs font-semibold">{pb.title}</div>
                        <div className="mt-1 text-[11px]" style={{ color: 'var(--cf-ink-soft)' }}>
                          {pb.desc}
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}

            {openMenu === 'compare' && (
              <div className="grid grid-cols-2 gap-4">
                <div className="cf-card rounded-xl p-4">
                  <div className="flex items-center justify-between text-xs font-bold">
                    <span>ClipForge Open Template vs. SaaS Subscriptions</span>
                    <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-[10px] text-emerald-400">
                      100% Owned
                    </span>
                  </div>
                  <p className="mt-2 text-xs" style={{ color: 'var(--cf-ink-soft)' }}>
                    No monthly per-minute credits, no forced watermarks, and full control over your own Google Drive (`Aclips/`, `Cclips/`, `Pclips/`), Whisper models & VPS hardware.
                  </p>
                </div>
                <div className="cf-card rounded-xl p-4">
                  <div className="flex items-center justify-between text-xs font-bold">
                    <span>Built-in Companion Studio + Analytics</span>
                    <Sparkles className="h-4 w-4 text-amber-400" />
                  </div>
                  <p className="mt-2 text-xs" style={{ color: 'var(--cf-ink-soft)' }}>
                    Your private repo includes a visual 9:16 Config Customizer + cross-platform YouTube, Instagram &amp; Facebook Analytics dashboard.
                  </p>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="border-t px-4 py-4 md:hidden" style={{ borderColor: 'var(--cf-border)', backgroundColor: 'var(--cf-bg-elevated)' }}>
          <div className="flex flex-col gap-2">
            {[
              { id: 'creators', label: '8 Source Channels', icon: Sparkles },
              { id: 'walkthrough', label: '3-Stage Pipeline', icon: Cpu },
              { id: 'timeline', label: '05:00–08:00 Schedule', icon: CalendarClock },
              { id: 'deploy', label: 'Use Template & VPS', icon: FolderGit2 },
            ].map((link) => {
              const Icon = link.icon;
              return (
                <button
                  key={link.id}
                  type="button"
                  onClick={() => jumpTo(link.id)}
                  className="flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-left text-xs font-medium"
                  style={{ backgroundColor: 'var(--cf-bg-card)' }}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {link.label}
                </button>
              );
            })}
            <button
              type="button"
              onClick={() => {
                setMobileOpen(false);
                onOpenStudioPreview();
              }}
              className="cf-cta-primary mt-2 cursor-pointer rounded-lg px-4 py-2.5 text-xs font-semibold"
            >
              Open Studio Preview
            </button>
          </div>
        </div>
      )}
    </header>
  );
}
