import { useState } from 'react';
import {
  BellRing,
  CheckCircle2,
  ChevronDown,
  Clock,
  FolderGit2,
  HardDrive,
  Server,
  ShieldCheck,
  Terminal,
} from 'lucide-react';
import {
  DAILY_AUTOMATION_TIMELINE,
  FAQ_ITEMS,
} from '../data/clipforgeLandingData';
import { GitHubIcon } from './PlatformIcons';

const TEMPLATE_STEPS = [
  'Click "Use this template" on GitHub to spawn your private repository',
  'Connect Google Drive folders (Aclips, Cclips, Pclips) & .env credentials',
  'Run ClipForge Studio locally to pick facecam modes, Cinzel/Anton fonts & filters',
  'Enable Gmail backlog alerts + 05:00 / 07:00 schedule',
];

const VPS_STEPS = [
  'Clone your private template fork onto Ubuntu / Debian Linux VPS (Python 3.12)',
  'Offload 1-hour FFmpeg chunking, faster-whisper STT & BlazeFace onto VPS CPU/GPU',
  'Mount or sync Google Drive + keep 6-per-day 10-min staggered upload systemd timers',
  'Expose private ClipForge Studio & Multi-Platform Analytics over Tailscale / SSH',
];

export function ScheduleRulerAndDeploy() {
  const [activeTickIdx, setActiveTickIdx] = useState(3);
  const [openFaqIdx, setOpenFaqIdx] = useState<number | null>(0);
  const [copiedCmd, setCopiedCmd] = useState(false);

  const milestone =
    DAILY_AUTOMATION_TIMELINE[activeTickIdx] ?? DAILY_AUTOMATION_TIMELINE[0];

  const handleCopyCommand = () => {
    const cmd = 'gh repo clone bhavyavyas6554w2-netizen/ClipForge';
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      navigator.clipboard.writeText(cmd).catch(() => {});
    }
    setCopiedCmd(true);
    window.setTimeout(() => setCopiedCmd(false), 1800);
  };

  return (
    <>
      {/* SECTION 3: Interactive 05:00–08:00 Daily Automation Ruler */}
      <section
        id="timeline"
        className="mx-auto max-w-6xl px-5 py-20 sm:px-8"
      >
        <div className="max-w-2xl">
          <div className="inline-flex items-center gap-2 rounded-full border border-[var(--cf-border)] bg-[var(--cf-bg-card)] px-3 py-1 text-[11px] font-medium uppercase tracking-widest text-[var(--cf-ink-muted)]">
            <Clock className="h-3.5 w-3.5 text-amber-400" />
            Morning Clockwork Architecture
          </div>
          <h2 className="mt-4 text-3xl font-semibold tracking-tight text-[var(--cf-ink)] sm:text-4xl">
            Every morning window runs on exact schedule.
          </h2>
          <p className="mt-3 text-sm leading-relaxed text-[var(--cf-ink-soft)] sm:text-base">
            Scrub or click any tick between 05:00 and 08:00 to inspect how ClipForge sequences ingestion, editing, 10-minute publishing cadence, and Gmail backlog health checks.
          </p>
        </div>

        {/* Interactive Ruler Surface */}
        <div className="cf-card mt-8 p-6 sm:p-8">
          <div className="flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
            <div>
              <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-400">
                {milestone.phase}
              </div>
              <div className="mt-3 flex items-baseline gap-3">
                <span className="font-mono text-3xl font-semibold text-[var(--cf-ink)] sm:text-4xl">
                  {milestone.time}
                </span>
                <span className="text-lg font-medium text-[var(--cf-ink-soft)]">
                  {milestone.title}
                </span>
              </div>
              <p className="mt-2 max-w-xl text-sm text-[var(--cf-ink-soft)]">
                {milestone.detail}
              </p>
            </div>

            <div className="shrink-0 rounded-2xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] px-4 py-3 text-xs">
              <div className="text-[11px] uppercase tracking-wider text-[var(--cf-ink-muted)]">
                Active Queue / Directory
              </div>
              <div className="mt-1 font-mono text-sm font-semibold text-[var(--cf-ink)]">
                {milestone.folder}
              </div>
            </div>
          </div>

          {/* Clickable Tick Ruler + Range Slider */}
          <div className="mt-8">
            <input
              type="range"
              min={0}
              max={DAILY_AUTOMATION_TIMELINE.length - 1}
              step={1}
              value={activeTickIdx}
              onChange={(e) => setActiveTickIdx(Number(e.target.value))}
              aria-label="Scrub ClipForge morning automation schedule"
              className="w-full cursor-pointer accent-emerald-400"
            />
            <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
              {DAILY_AUTOMATION_TIMELINE.map((step, index) => {
                const active = index === activeTickIdx;
                return (
                  <button
                    key={step.time}
                    type="button"
                    onClick={() => setActiveTickIdx(index)}
                    className={`rounded-xl border px-3 py-2 text-left transition ${
                      active
                        ? 'border-[var(--cf-ink)] bg-[var(--cf-ink)] text-[var(--cf-cta-ink)]'
                        : 'border-[var(--cf-border)] bg-[var(--cf-bg-muted)] text-[var(--cf-ink-soft)] hover:text-[var(--cf-ink)]'
                    }`}
                  >
                    <div className="font-mono text-xs font-semibold">
                      {step.time}
                    </div>
                    <div className="mt-0.5 truncate text-[11px] opacity-85">
                      {step.phase}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* 4 Automation Feature Mini-Boxes */}
          <div className="mt-8 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-2xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-4">
              <HardDrive className="h-4 w-4 text-sky-400" />
              <div className="mt-2.5 text-sm font-semibold text-[var(--cf-ink)]">
                Drive 3-Bucket Storage
              </div>
              <p className="mt-1 text-xs leading-relaxed text-[var(--cf-ink-soft)]">
                Strict separation between raw <code className="text-[var(--cf-ink)]">Aclips</code>, clean <code className="text-[var(--cf-ink)]">Cclips</code>, and stylized <code className="text-[var(--cf-ink)]">Pclips</code>.
              </p>
            </div>
            <div className="rounded-2xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-4">
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
              <div className="mt-2.5 text-sm font-semibold text-[var(--cf-ink)]">
                Zero-Quota RSS Poll
              </div>
              <p className="mt-1 text-xs leading-relaxed text-[var(--cf-ink-soft)]">
                Bypasses YouTube Data API <code className="text-[var(--cf-ink)]">search.list</code> completely to protect daily upload capacity.
              </p>
            </div>
            <div className="rounded-2xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-4">
              <BellRing className="h-4 w-4 text-amber-400" />
              <div className="mt-2.5 text-sm font-semibold text-[var(--cf-ink)]">
                7-Day Gmail Guard
              </div>
              <p className="mt-1 text-xs leading-relaxed text-[var(--cf-ink-soft)]">
                Emails your Gmail alert address whenever any clip waits 7+ days in <code className="text-[var(--cf-ink)]">Pclips/</code> without upload.
              </p>
            </div>
            <div className="rounded-2xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-4">
              <Terminal className="h-4 w-4 text-purple-400" />
              <div className="mt-2.5 text-sm font-semibold text-[var(--cf-ink)]">
                Local CLI & Web Studio
              </div>
              <p className="mt-1 text-xs leading-relaxed text-[var(--cf-ink-soft)]">
                Test single stages in isolation via <code className="text-[var(--cf-ink)]">clipforge</code> CLI or configure live in Studio.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* SECTION 4: Dual Deploy Cards (GitHub Template vs VPS Offload) */}
      <section
        id="deploy"
        className="mx-auto max-w-6xl px-5 py-20 sm:px-8"
      >
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div>
            <h2 className="text-3xl font-semibold tracking-tight text-[var(--cf-ink)] sm:text-4xl">
              Public Showcase. Private Execution.
            </h2>
            <p className="mt-2 max-w-xl text-sm text-[var(--cf-ink-soft)] sm:text-base">
              Keep this public repo clean as a template. Every user launches inside their own private fork or external VPS without exposing credentials or channel cookies.
            </p>
          </div>
          <button
            type="button"
            onClick={handleCopyCommand}
            className="cf-cta-secondary inline-flex items-center gap-2 self-start rounded-full px-4 py-2 font-mono text-xs"
          >
            <Terminal className="h-3.5 w-3.5" />
            {copiedCmd ? 'Copied clone command!' : 'Copy template clone command'}
          </button>
        </div>

        <div className="mt-8 grid grid-cols-1 gap-5 lg:grid-cols-2">
          {/* Card A: GitHub Use This Template */}
          <div className="cf-card flex flex-col justify-between p-6 sm:p-8">
            <div>
              <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-[11px] font-semibold text-emerald-400">
                <FolderGit2 className="h-3.5 w-3.5" />
                Recommended Starting Path
              </div>
              <h3 className="mt-4 text-2xl font-semibold text-[var(--cf-ink)]">
                Use GitHub Template
              </h3>
              <p className="mt-2 text-sm text-[var(--cf-ink-soft)]">
                Create your private instance of ClipForge with <code className="text-[var(--cf-ink)]">config.json</code>, Studio dashboard, and full Python pipeline ready for OAuth keys.
              </p>

              <ul className="mt-6 space-y-3">
                {TEMPLATE_STEPS.map((item) => (
                  <li key={item} className="flex items-start gap-2.5 text-sm text-[var(--cf-ink-soft)]">
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="mt-7 flex flex-wrap gap-3 border-t border-[var(--cf-border)] pt-5">
              <a
                href="https://github.com/bhavyavyas6554w2-netizen/ClipForge"
                target="_blank"
                rel="noopener noreferrer"
                className="cf-cta-primary inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-semibold"
              >
                <GitHubIcon className="h-4 w-4" />
                Open GitHub Repo
              </a>
              <button
                type="button"
                onClick={handleCopyCommand}
                className="cf-cta-secondary rounded-full px-4 py-2.5 text-sm font-medium"
              >
                Copy CLI Setup
              </button>
            </div>
          </div>

          {/* Card B: External VPS Offload */}
          <div className="cf-card flex flex-col justify-between p-6 sm:p-8">
            <div>
              <div className="inline-flex items-center gap-2 rounded-full border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] px-3 py-1 text-[11px] font-semibold text-[var(--cf-ink-soft)]">
                <Server className="h-3.5 w-3.5 text-sky-400" />
                24/7 Heavy Render & Upload
              </div>
              <h3 className="mt-4 text-2xl font-semibold text-[var(--cf-ink)]">
                Offload to Linux VPS
              </h3>
              <p className="mt-2 text-sm text-[var(--cf-ink-soft)]">
                Recommended when running continuous 1-hour FFmpeg jobs, larger Whisper weights, and reliable 07:00 staggered Shorts uploads across all 3 networks.
              </p>

              <ul className="mt-6 space-y-3">
                {VPS_STEPS.map((item) => (
                  <li key={item} className="flex items-start gap-2.5 text-sm text-[var(--cf-ink-soft)]">
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="mt-7 flex flex-wrap gap-3 border-t border-[var(--cf-border)] pt-5">
              <a
                href="https://github.com/bhavyavyas6554w2-netizen/ClipForge/releases"
                target="_blank"
                rel="noopener noreferrer"
                className="cf-cta-secondary inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-semibold"
              >
                <GitHubIcon className="h-4 w-4" />
                View GitHub Releases
              </a>
              <a
                href="#faq"
                className="inline-flex items-center px-3 py-2.5 text-sm text-[var(--cf-ink-muted)] hover:text-[var(--cf-ink)]"
              >
                Read deployment FAQ →
              </a>
            </div>
          </div>
        </div>
      </section>

      {/* SECTION 5: Interactive FAQ Accordion */}
      <section
        id="faq"
        className="mx-auto max-w-4xl px-5 py-20 sm:px-8"
      >
        <div className="text-center">
          <h2 className="text-3xl font-semibold tracking-tight text-[var(--cf-ink)] sm:text-4xl">
            Frequently asked questions
          </h2>
          <p className="mt-2 text-sm text-[var(--cf-ink-soft)] sm:text-base">
            Architecture, security boundaries, and how public template users run ClipForge privately.
          </p>
        </div>

        <div className="mt-10 space-y-3">
          {FAQ_ITEMS.map((item, idx) => {
            const isOpen = openFaqIdx === idx;
            return (
              <div
                key={item.q}
                className="cf-card overflow-hidden transition-colors"
              >
                <button
                  type="button"
                  onClick={() => setOpenFaqIdx(isOpen ? null : idx)}
                  aria-expanded={isOpen}
                  className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left"
                >
                  <span className="text-sm font-semibold text-[var(--cf-ink)] sm:text-base">
                    {item.q}
                  </span>
                  <ChevronDown
                    className={`h-4 w-4 shrink-0 text-[var(--cf-ink-muted)] transition-transform duration-200 ${
                      isOpen ? 'rotate-180 text-[var(--cf-ink)]' : ''
                    }`}
                  />
                </button>
                {isOpen && (
                  <div className="cf-dropdown-enter border-t border-[var(--cf-border)] px-5 py-4 text-sm leading-relaxed text-[var(--cf-ink-soft)]">
                    {item.a}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>
    </>
  );
}
