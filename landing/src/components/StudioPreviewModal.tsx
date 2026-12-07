import { useState } from 'react';
import { createPortal } from 'react-dom';
import {
  BarChart3,
  Check,
  Copy,
  SlidersHorizontal,
  Sparkles,
  Terminal,
  X,
} from 'lucide-react';
import { FacebookIcon, InstagramIcon, YouTubeIcon } from './PlatformIcons';

interface StudioPreviewModalProps {
  open: boolean;
  onClose: () => void;
}

type PreviewTab = 'studio' | 'analytics';

export function StudioPreviewModal({ open, onClose }: StudioPreviewModalProps) {
  const [tab, setTab] = useState<PreviewTab>('analytics');
  const [copied, setCopied] = useState(false);

  if (!open) return null;

  const setupCommands = [
    'cd web && npm install && npm run dev',
    'cd .. && .venv\\Scripts\\python.exe -m clipforge.cli serve-analytics',
  ].join('\n');

  const handleCopy = () => {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      navigator.clipboard.writeText(setupCommands).catch(() => {});
    }
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-md"
      role="dialog"
      aria-modal="true"
      aria-labelledby="studio-preview-title"
      onClick={onClose}
    >
      <div
        className="cf-card cf-dropdown-enter relative w-full max-w-3xl overflow-hidden shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[var(--cf-border)] px-6 py-4">
          <div className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[var(--cf-ink)] text-[var(--cf-cta-ink)]">
              <Sparkles className="h-4 w-4" />
            </span>
            <div>
              <h3
                id="studio-preview-title"
                className="text-sm font-semibold text-[var(--cf-ink)]"
              >
                Private ClipForge Studio & Multi-Platform Analytics
              </h3>
              <p className="text-xs text-[var(--cf-ink-muted)]">
                Included inside <code className="text-[var(--cf-ink-soft)]">web/</code> after cloning from GitHub Template
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="rounded-lg border border-[var(--cf-border)] p-1.5 text-[var(--cf-ink-muted)] hover:text-[var(--cf-ink)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Mode Switcher */}
        <div className="flex items-center gap-2 border-b border-[var(--cf-border)] bg-[var(--cf-bg-muted)] px-6 py-2.5">
          <button
            type="button"
            onClick={() => setTab('analytics')}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
              tab === 'analytics'
                ? 'bg-[var(--cf-ink)] text-[var(--cf-cta-ink)]'
                : 'text-[var(--cf-ink-soft)] hover:text-[var(--cf-ink)]'
            }`}
          >
            <BarChart3 className="h-3.5 w-3.5" />
            Analytics Rollup Preview
          </button>
          <button
            type="button"
            onClick={() => setTab('studio')}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
              tab === 'studio'
                ? 'bg-[var(--cf-ink)] text-[var(--cf-cta-ink)]'
                : 'text-[var(--cf-ink-soft)] hover:text-[var(--cf-ink)]'
            }`}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            Template Config Studio
          </button>
        </div>

        {/* Body */}
        <div className="space-y-5 p-6">
          {tab === 'analytics' ? (
            <div className="space-y-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="rounded-xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-3.5">
                  <div className="flex items-center gap-2 text-xs font-semibold text-[var(--cf-ink)]">
                    <YouTubeIcon className="h-4 w-4 text-red-500" />
                    YouTube Studio Mirror
                  </div>
                  <div className="mt-2 text-xl font-semibold text-[var(--cf-ink)]">
                    8 Sub-Tabs + Advanced
                  </div>
                  <p className="mt-1 text-[11px] text-[var(--cf-ink-muted)]">
                    Overview, Reach, Engagement, Audience, Revenue, Realtime 48h & Research.
                  </p>
                </div>
                <div className="rounded-xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-3.5">
                  <div className="flex items-center gap-2 text-xs font-semibold text-[var(--cf-ink)]">
                    <InstagramIcon className="h-4 w-4 text-pink-400" />
                    Instagram Insights
                  </div>
                  <div className="mt-2 text-xl font-semibold text-[var(--cf-ink)]">
                    Reels Skip & Saves
                  </div>
                  <p className="mt-1 text-[11px] text-[var(--cf-ink-muted)]">
                    Accounts reached, sends per view, follower split & retention curve.
                  </p>
                </div>
                <div className="rounded-xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-3.5">
                  <div className="flex items-center gap-2 text-xs font-semibold text-[var(--cf-ink)]">
                    <FacebookIcon className="h-4 w-4 text-sky-400" />
                    Meta Business Suite
                  </div>
                  <div className="mt-2 text-xl font-semibold text-[var(--cf-ink)]">
                    3s Hold & 1-Min Views
                  </div>
                  <p className="mt-1 text-[11px] text-[var(--cf-ink-muted)]">
                    Net Page follows, distribution score, average watch time & est. bonus RPM.
                  </p>
                </div>
              </div>

              <div className="rounded-xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-4 text-xs text-[var(--cf-ink-soft)]">
                <div className="font-semibold text-[var(--cf-ink)]">
                  Unified Total Rollup
                </div>
                <p className="mt-1 leading-relaxed">
                  Aggregates daily metrics from all 3 platforms into one timeline chart, compares top-performing clips by retention % and font preset, and opens interactive per-clip modals.
                </p>
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="rounded-xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-4">
                <div className="text-xs font-semibold text-[var(--cf-ink)]">
                  Visual & Audio Presets
                </div>
                <ul className="mt-2 space-y-1.5 text-xs text-[var(--cf-ink-soft)]">
                  <li>· 6 MediaPipe BlazeFace facecam layouts</li>
                  <li>· 20 ASS subtitle fonts (Cinzel, Anton, Bebas Neue…)</li>
                  <li>· 10 caption motion animations & 12 color/glow filters</li>
                  <li>· Live config.json exporter & validator</li>
                </ul>
              </div>
              <div className="rounded-xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-4">
                <div className="text-xs font-semibold text-[var(--cf-ink)]">
                  Pipeline & Secrets Hygiene
                </div>
                <ul className="mt-2 space-y-1.5 text-xs text-[var(--cf-ink-soft)]">
                  <li>· Reads keys solely from your private .env</li>
                  <li>· Configures 8 channel RSS feeds (0 API quota)</li>
                  <li>· Sets 05:00 edit / 07:00 publish & 6/day safety cap</li>
                  <li>· Wires Telegram Chat ID for 7-day queue alerts</li>
                </ul>
              </div>
            </div>
          )}

          {/* Local Launch Command Box */}
          <div className="rounded-2xl border border-[var(--cf-border)] bg-[var(--cf-bg)] p-4">
            <div className="flex items-center justify-between text-xs">
              <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--cf-ink)]">
                <Terminal className="h-3.5 w-3.5 text-emerald-400" />
                Run Full Private Dashboard in Your Forked Repo
              </span>
              <button
                type="button"
                onClick={handleCopy}
                className="inline-flex items-center gap-1 rounded-md border border-[var(--cf-border)] px-2 py-1 text-[11px] text-[var(--cf-ink-soft)] hover:text-[var(--cf-ink)]"
              >
                {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
                {copied ? 'Copied' : 'Copy'}
              </button>
            </div>
            <pre className="mt-2.5 overflow-x-auto font-mono text-xs leading-relaxed text-[var(--cf-ink-soft)]">
              {setupCommands}
            </pre>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
