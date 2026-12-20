import { Laptop, Moon, Sparkles, Sun } from 'lucide-react';
import { FacebookIcon, InstagramIcon, YouTubeIcon } from './PlatformIcons';

export type ThemeMode = 'system' | 'light' | 'dark';

interface FooterProps {
  themeMode: ThemeMode;
  onThemeChange: (mode: ThemeMode) => void;
}

const FOOTER_COLUMNS = [
  {
    heading: 'Pipeline',
    links: [
      { label: '0-Quota RSS Scanner', href: '#creators' },
      { label: '1h FFmpeg Chunker', href: '#walkthrough' },
      { label: 'FreeLLM + Whisper', href: '#walkthrough' },
      { label: 'BlazeFace Facecam', href: '#walkthrough' },
    ],
  },
  {
    heading: 'Destinations',
    links: [
      { label: 'YouTube Shorts', href: '#walkthrough' },
      { label: 'Instagram Reels', href: '#walkthrough' },
      { label: 'Facebook Reels', href: '#walkthrough' },
      { label: 'Google Drive 3-Split', href: '#timeline' },
    ],
  },
  {
    heading: 'Playbooks',
    links: [
      { label: 'Use GitHub Template', href: '#deploy' },
      { label: 'External Linux VPS', href: '#deploy' },
      { label: '50/50 Cclips & Pclips', href: '#walkthrough' },
      { label: '7-Day Gmail Guard', href: '#timeline' },
    ],
  },
  {
    heading: 'Analytics',
    links: [
      { label: 'YouTube Studio Mirror', href: '#walkthrough' },
      { label: 'IG Reels Insights', href: '#walkthrough' },
      { label: 'Meta Business Suite', href: '#walkthrough' },
      { label: 'Cross-Platform Total', href: '#walkthrough' },
    ],
  },
  {
    heading: 'Repository',
    links: [
      { label: 'FAQ', href: '#faq' },
      { label: 'Studio Config UI', href: '#deploy' },
      { label: '.env Secrets Hygiene', href: '#faq' },
      { label: 'GitHub Repository', href: 'https://github.com/bhavyavyas6554w2-netizen/ClipForge' },
    ],
  },
];

export function Footer({
  themeMode,
  onThemeChange,
}: FooterProps) {
  return (
    <footer className="relative overflow-hidden border-t border-[var(--cf-border)] bg-[var(--cf-bg-elevated)] pt-16">
      <div className="mx-auto max-w-6xl px-5 sm:px-8">
        {/* Top Row: Brand & Theme Toggle */}
        <div className="flex flex-col justify-between gap-6 border-b border-[var(--cf-border)] pb-10 sm:flex-row sm:items-center">
          <div>
            <div className="flex items-center gap-2.5">
              <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[var(--cf-ink)] text-[var(--cf-cta-ink)]">
                <Sparkles className="h-4 w-4" />
              </span>
              <span className="text-lg font-semibold tracking-tight text-[var(--cf-ink)]">
                ClipForge
              </span>
            </div>
            <p className="mt-2 max-w-md text-xs leading-relaxed text-[var(--cf-ink-muted)]">
              Built for creators running private automated clipping pipelines via GitHub Templates, Google Drive, faster-whisper, and Linux VPS workers.
            </p>
            <div className="mt-3 flex items-center gap-3 text-[var(--cf-ink-muted)]">
              <YouTubeIcon className="h-4 w-4 hover:text-[var(--cf-ink)] transition" />
              <InstagramIcon className="h-4 w-4 hover:text-[var(--cf-ink)] transition" />
              <FacebookIcon className="h-4 w-4 hover:text-[var(--cf-ink)] transition" />
            </div>
          </div>

          {/* Sun / System / Moon Segmented Switcher */}
          <div className="flex flex-col items-start gap-2 sm:items-end">
            <span className="text-[11px] font-medium uppercase tracking-wider text-[var(--cf-ink-muted)]">
              Surface Theme
            </span>
            <div
              role="group"
              aria-label="Theme selector"
              className="inline-flex items-center rounded-full border border-[var(--cf-border)] bg-[var(--cf-bg-card)] p-1"
            >
              {(
                [
                  { id: 'system', label: 'System', Icon: Laptop },
                  { id: 'light', label: 'Light', Icon: Sun },
                  { id: 'dark', label: 'Dark', Icon: Moon },
                ] as const
              ).map(({ id, label, Icon }) => {
                const active = themeMode === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => onThemeChange(id)}
                    aria-pressed={active}
                    className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium transition ${
                      active
                        ? 'bg-[var(--cf-ink)] text-[var(--cf-cta-ink)] shadow-sm'
                        : 'text-[var(--cf-ink-muted)] hover:text-[var(--cf-ink)]'
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    {label}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* 5-Column Sitemap */}
        <div className="grid grid-cols-2 gap-8 py-12 sm:grid-cols-3 lg:grid-cols-5">
          {FOOTER_COLUMNS.map((col) => (
            <div key={col.heading}>
              <div className="text-xs font-semibold uppercase tracking-wider text-[var(--cf-ink)]">
                {col.heading}
              </div>
              <ul className="mt-3.5 space-y-2.5">
                {col.links.map((link) => (
                  <li key={link.label}>
                    <a
                      href={link.href}
                      target={link.href.startsWith('http') ? '_blank' : undefined}
                      rel={link.href.startsWith('http') ? 'noopener noreferrer' : undefined}
                      className="text-xs text-[var(--cf-ink-soft)] transition hover:text-[var(--cf-ink)]"
                    >
                      {link.label}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        {/* Bottom Copyright Strip */}
        <div className="flex flex-col items-start justify-between gap-3 border-t border-[var(--cf-border)] py-5 text-[11px] text-[var(--cf-ink-muted)] sm:flex-row sm:items-center">
          <span>
            ClipForge Open Template Showcase · Zero credentials shipped in public source.
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--cf-border)] bg-[var(--cf-bg-card)] px-3 py-1 font-medium text-[var(--cf-ink-soft)]">
            <Sparkles className="h-3 w-3 text-amber-400" />
            Private Studio UI &amp; Analytics included in repo
          </span>
        </div>
      </div>

      {/* Signature Oversized Bottom Watermark */}
      <div
        aria-hidden="true"
        className="pointer-events-none select-none overflow-hidden text-center leading-none"
      >
        <div
          className="translate-y-[22%] text-[clamp(4.5rem,17vw,15rem)] font-bold tracking-[-0.05em]"
          style={{ color: 'var(--cf-watermark)' }}
        >
          CLIPFORGE
        </div>
      </div>
    </footer>
  );
}
