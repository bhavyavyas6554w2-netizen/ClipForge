import { useState } from 'react';
import {
  ArrowRight,
  Check,
  Cpu,
  FolderOpen,
  Layers,
  Rss,
  Scissors,
  Server,
  Sparkles,
  UserCheck,
  Volume2,
} from 'lucide-react';
import { SOURCE_CREATORS } from '../data/clipforgeLandingData';
import { FacebookIcon, InstagramIcon, YouTubeIcon } from './PlatformIcons';

interface CreatorsAndWalkthroughProps {
  onUseTemplate: () => void;
}

type FacecamPreset = 'Round Overlay' | 'Top Half Split' | 'Left Split';
type WalkthroughMode = 'solo' | 'vps';

const FACECAM_PRESETS: Array<{
  id: FacecamPreset;
  tag: string;
  desc: string;
  subRatio: string;
}> = [
  {
    id: 'Round Overlay',
    tag: 'Auto BlazeFace Circle',
    desc: 'Detects static webcam corner via MediaPipe and floats a circular host bubble above 9:16 gameplay.',
    subRatio: '16:9 -> 9:16 crop + circular cam',
  },
  {
    id: 'Top Half Split',
    tag: '50 / 50 Dual Stack',
    desc: 'Locks detected facecam box into top 45% frame while action gameplay fills the bottom 55%.',
    subRatio: 'Top facecam + Bottom full-bleed',
  },
  {
    id: 'Left Split',
    tag: 'Reaction Picture-in-Side',
    desc: 'Keeps ultra-wide co-op/IRL reactions side-by-side before burning 20-font ASS karaoke captions.',
    subRatio: 'Dynamic crop + lower-third captions',
  },
];

const SAMPLE_FONTS = [
  'Cinzel',
  'Anton',
  'Bebas Neue',
  'Montserrat',
  'Oswald',
  'Bangers',
];

export function CreatorsAndWalkthrough({
  onUseTemplate,
}: CreatorsAndWalkthroughProps) {
  const [selectedCreatorIdx, setSelectedCreatorIdx] = useState(0);
  const [facecamPreset, setFacecamPreset] = useState<FacecamPreset>('Round Overlay');
  const [activeFont, setActiveFont] = useState('Cinzel');
  const [walkthroughMode, setWalkthroughMode] = useState<WalkthroughMode>('solo');

  const activeCreator = SOURCE_CREATORS[selectedCreatorIdx] ?? SOURCE_CREATORS[0];
  const activePresetMeta =
    FACECAM_PRESETS.find((item) => item.id === facecamPreset) ?? FACECAM_PRESETS[0];

  return (
    <>
      {/* SECTION 1 (Moved above walkthrough to vary section rhythm): 8-Channel Source Mosaic */}
      <section
        id="creators"
        className="mx-auto max-w-6xl px-5 py-20 sm:px-8"
      >
        <div className="flex flex-col justify-between gap-6 md:flex-row md:items-end">
          <div className="max-w-2xl">
            <div className="inline-flex items-center gap-2 rounded-full border border-[var(--cf-border)] bg-[var(--cf-bg-card)] px-3 py-1 text-[11px] font-medium uppercase tracking-widest text-[var(--cf-ink-muted)]">
              <Rss className="h-3.5 w-3.5 text-emerald-400" />
              Zero-Quota RSS Channel Matrix
            </div>
            <h2 className="mt-4 text-3xl font-semibold tracking-tight text-[var(--cf-ink)] sm:text-4xl">
              {SOURCE_CREATORS.length} top creators tracked with 0 YouTube Data API quota burnt.
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-[var(--cf-ink-soft)] sm:text-base">
              ClipForge polls XML RSS feeds and runs lightweight <code className="text-[var(--cf-ink)]">yt-dlp</code> metadata checks for uploads and ended livestreams from the past 24 hours—saving 100% of your OAuth API quota for publishing.
            </p>
          </div>

          <div className="cf-card flex items-center gap-3 px-4 py-3 text-xs">
            {activeCreator.imageSrc ? (
              <img
                src={`${import.meta.env.BASE_URL}${activeCreator.imageSrc}`}
                alt={activeCreator.name}
                className="h-10 w-10 shrink-0 rounded-xl border border-[var(--cf-border-strong)] object-cover object-top"
              />
            ) : (
              <div
                aria-hidden="true"
                className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[var(--cf-border-strong)] bg-gradient-to-br ${activeCreator.accent} font-mono text-xs font-bold text-[var(--cf-ink)]`}
              >
                {activeCreator.initials}
              </div>
            )}
            <div className="min-w-0">
              <div className="truncate font-semibold text-[var(--cf-ink)]">
                {activeCreator.name}{' '}
                <span className="font-normal text-[var(--cf-ink-muted)]">
                  ({activeCreator.handle})
                </span>
              </div>
              <div className="mt-0.5 flex items-center gap-2 text-[11px] text-[var(--cf-ink-muted)]">
                <span className="font-mono">{activeCreator.channelId.slice(0, 12)}…</span>
                <span>·</span>
                <span className="text-emerald-400">Peak {activeCreator.avgScore}</span>
              </div>
            </div>
          </div>
        </div>

        {/* Clipping.net-style 2-row continuous horizontal creator portrait wall */}
        <div className="cf-creators-wall cf-creators-mask mt-8 space-y-3.5 overflow-hidden py-1">
          {[0, 1].map((rowIdx) => {
            const rowCreators =
              rowIdx === 0
                ? SOURCE_CREATORS
                : [...SOURCE_CREATORS.slice(4), ...SOURCE_CREATORS.slice(0, 4)];
            const loopCreators = [...rowCreators, ...rowCreators];
            return (
              <div
                key={rowIdx}
                className={
                  rowIdx === 0
                    ? 'cf-creators-track-a gap-3.5'
                    : 'cf-creators-track-b gap-3.5'
                }
              >
                {loopCreators.map((creator, copyIndex) => {
                  const origIdx = SOURCE_CREATORS.findIndex(
                    (c) => c.channelId === creator.channelId,
                  );
                  const selected = origIdx === selectedCreatorIdx;
                  return (
                    <button
                      key={`${rowIdx}-${creator.channelId}-${copyIndex}`}
                      type="button"
                      onMouseEnter={() => setSelectedCreatorIdx(origIdx)}
                      onFocus={() => setSelectedCreatorIdx(origIdx)}
                      onClick={() => setSelectedCreatorIdx(origIdx)}
                      className={`group relative h-40 w-40 shrink-0 cursor-pointer overflow-hidden rounded-2xl border bg-zinc-950 text-left transition-all duration-300 sm:h-44 sm:w-44 ${
                        selected
                          ? 'border-white/50 ring-2 ring-white/25 -translate-y-1 shadow-xl'
                          : 'border-[var(--cf-border)] hover:border-[var(--cf-border-strong)] hover:-translate-y-0.5'
                      }`}
                    >
                      {creator.imageSrc ? (
                        <img
                          src={`${import.meta.env.BASE_URL}${creator.imageSrc}`}
                          alt={creator.name}
                          loading="lazy"
                          className={`h-full w-full object-cover object-top transition-transform duration-500 ${
                            selected ? 'scale-105' : 'group-hover:scale-105'
                          }`}
                        />
                      ) : (
                        <div
                          className={`flex h-full w-full items-center justify-center bg-gradient-to-br ${creator.accent} transition-transform duration-500 ${
                            selected ? 'scale-105' : 'group-hover:scale-105'
                          }`}
                        >
                          <span className="font-mono text-3xl font-bold tracking-tight text-white/90">
                            {creator.initials}
                          </span>
                        </div>
                      )}
                      <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/85 via-black/20 to-transparent" />

                      <div className="absolute top-2.5 right-2.5 rounded-md border border-white/15 bg-black/60 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-white/90 backdrop-blur-sm">
                        #{origIdx + 1}
                      </div>

                      <div className="absolute inset-x-0 bottom-0 p-3 text-white">
                        <div className="truncate text-xs font-bold leading-tight">
                          {creator.name}
                        </div>
                        <div className="mt-0.5 flex items-center justify-between gap-1 text-[10px]">
                          <span className="truncate text-zinc-300">{creator.handle}</span>
                          <span className="shrink-0 font-mono font-semibold text-emerald-400">
                            {creator.avgScore}
                          </span>
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            );
          })}
        </div>
      </section>

      {/* SECTION 2 (Flipped Left/Right vs reference): Cards on LEFT, Sticky Mode Switcher on RIGHT */}
      <section
        id="walkthrough"
        className="mx-auto max-w-6xl px-5 py-20 sm:px-8"
      >
        <div className="grid grid-cols-1 gap-10 lg:grid-cols-12 lg:items-start">
          {/* LEFT COLUMN: 3 Interactive Pipeline Stage Cards */}
          <div className="order-2 space-y-6 lg:order-1 lg:col-span-7">
            {/* Stage 01 Card */}
            <div className="cf-card p-6 sm:p-7">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-2 rounded-full border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] px-3 py-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--cf-ink-soft)]">
                  <Volume2 className="h-3.5 w-3.5 text-sky-400" />
                  Stage 01 · Hybrid Highlight Scoring
                </span>
                <span className="font-mono text-xs text-[var(--cf-ink-muted)]">
                  Aclips/ · 1h chunks
                </span>
              </div>

              <h3 className="mt-4 text-xl font-semibold text-[var(--cf-ink)]">
                Audio spikes + faster-whisper hooks ranked automatically
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-[var(--cf-ink-soft)]">
                Long VODs download via <code className="text-[var(--cf-ink)]">yt-dlp</code>, split cleanly at 60-minute boundaries without stream drops, and pair librosa RMS bursts with word-level transcripts scored by your OpenAI-compatible FreeLLM endpoint.
              </p>

              {/* Visual Timeline Waveform Mock */}
              <div className="mt-5 rounded-2xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-4">
                <div className="flex items-center justify-between text-[11px] text-[var(--cf-ink-muted)]">
                  <span>chunk_02_01h00m.mp4</span>
                  <span className="text-emerald-400 font-medium">3 hooks ≥ 8.8 / 10 selected</span>
                </div>
                <div className="mt-3 flex h-12 items-end gap-1">
                  {[24, 38, 19, 86, 94, 62, 30, 44, 21, 91, 98, 70, 34, 28, 82, 88, 40, 26].map(
                    (h, i) => {
                      const peak = h >= 80;
                      return (
                        <div
                          key={i}
                          className={`flex-1 rounded-sm transition-all duration-300 ${
                            peak ? 'bg-emerald-400' : 'bg-[var(--cf-border-strong)]'
                          }`}
                          style={{ height: `${h}%` }}
                        />
                      );
                    },
                  )}
                </div>
                <div className="mt-2.5 flex flex-wrap gap-2 text-[11px]">
                  <span className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-emerald-400">
                    14:18–14:56 · 9.6 score
                  </span>
                  <span className="rounded-md border border-[var(--cf-border)] bg-[var(--cf-bg-card)] px-2 py-0.5 text-[var(--cf-ink-soft)]">
                    32:04–32:49 · 9.2 score
                  </span>
                  <span className="rounded-md border border-[var(--cf-border)] bg-[var(--cf-bg-card)] px-2 py-0.5 text-[var(--cf-ink-soft)]">
                    51:10–51:44 · 8.9 score
                  </span>
                </div>
              </div>
            </div>

            {/* Stage 02 Card */}
            <div className="cf-card p-6 sm:p-7">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-2 rounded-full border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] px-3 py-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--cf-ink-soft)]">
                  <Scissors className="h-3.5 w-3.5 text-amber-400" />
                  Stage 02 · Interactive Facecam & 20-Font ASS Engine
                </span>
                <span className="font-mono text-xs text-[var(--cf-ink-muted)]">
                  50% Cclips · 50% Pclips
                </span>
              </div>

              <h3 className="mt-4 text-xl font-semibold text-[var(--cf-ink)]">
                Click to preview BlazeFace layout + Cinzel karaoke styling
              </h3>

              {/* Interactive Facecam Layout Selector */}
              <div className="mt-4 grid grid-cols-3 gap-2">
                {FACECAM_PRESETS.map((preset) => {
                  const active = preset.id === facecamPreset;
                  return (
                    <button
                      key={preset.id}
                      type="button"
                      onClick={() => setFacecamPreset(preset.id)}
                      className={`rounded-xl border px-3 py-2 text-left text-xs transition ${
                        active
                          ? 'border-[var(--cf-ink)] bg-[var(--cf-ink)] text-[var(--cf-cta-ink)] font-semibold'
                          : 'border-[var(--cf-border)] bg-[var(--cf-bg-muted)] text-[var(--cf-ink-soft)] hover:text-[var(--cf-ink)]'
                      }`}
                    >
                      {preset.id}
                    </button>
                  );
                })}
              </div>

              <div className="mt-4 rounded-2xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-4">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="font-semibold text-[var(--cf-ink)]">
                    {activePresetMeta.tag}
                  </span>
                  <span className="font-mono text-[11px] text-[var(--cf-ink-muted)]">
                    {activePresetMeta.subRatio}
                  </span>
                </div>
                <p className="mt-1.5 text-xs text-[var(--cf-ink-soft)]">
                  {activePresetMeta.desc}
                </p>

                {/* Font pills */}
                <div className="mt-4 flex flex-wrap items-center gap-1.5">
                  <span className="mr-1 text-[11px] text-[var(--cf-ink-muted)]">
                    Font (1 of 20):
                  </span>
                  {SAMPLE_FONTS.map((font) => (
                    <button
                      key={font}
                      type="button"
                      onClick={() => setActiveFont(font)}
                      className={`rounded-lg border px-2 py-0.5 text-[11px] transition ${
                        activeFont === font
                          ? 'border-amber-400/50 bg-amber-400/15 text-amber-300 font-semibold'
                          : 'border-[var(--cf-border)] bg-[var(--cf-bg-card)] text-[var(--cf-ink-muted)] hover:text-[var(--cf-ink)]'
                      }`}
                    >
                      {font}
                    </button>
                  ))}
                </div>

                <div className="mt-3 flex items-center justify-between rounded-xl border border-[var(--cf-border)] bg-[var(--cf-bg-card)] px-3.5 py-2.5 text-xs">
                  <span className="text-[var(--cf-ink-soft)]">
                    ASS Render: <strong className="text-[var(--cf-ink)]">{activeFont}</strong> + Karaoke Glow
                  </span>
                  <span className="rounded-md bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-400">
                    Drive Split Ready
                  </span>
                </div>
              </div>
            </div>

            {/* Stage 03 Card */}
            <div className="cf-card p-6 sm:p-7">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-2 rounded-full border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] px-3 py-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--cf-ink-soft)]">
                  <FolderOpen className="h-3.5 w-3.5 text-emerald-400" />
                  Stage 03 · Cross-Platform Upload & Analytics
                </span>
                <span className="font-mono text-xs text-[var(--cf-ink-muted)]">
                  Every 10 min · 6/day max
                </span>
              </div>

              <h3 className="mt-4 text-xl font-semibold text-[var(--cf-ink)]">
                Auto-publish at 07:00 + inspect YouTube, IG & FB telemetry
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-[var(--cf-ink-soft)]">
                Scheduled runners publish cleanly via YouTube Data API, Meta Graph Reels, and Facebook Pages, send Gmail alerts if processed backlog dips below 7 days, and stream full retention + reach curves into ClipForge Studio.
              </p>

              <div className="mt-4 grid grid-cols-3 gap-2.5">
                <div className="rounded-xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-3">
                  <div className="flex items-center gap-1.5 text-xs font-medium text-[var(--cf-ink)]">
                    <YouTubeIcon className="h-4 w-4 text-red-500" />
                    YouTube
                  </div>
                  <div className="mt-1.5 text-lg font-semibold text-[var(--cf-ink)]">8 Tabs</div>
                  <div className="text-[11px] text-[var(--cf-ink-muted)]">Studio parity + Advanced</div>
                </div>
                <div className="rounded-xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-3">
                  <div className="flex items-center gap-1.5 text-xs font-medium text-[var(--cf-ink)]">
                    <InstagramIcon className="h-4 w-4 text-pink-400" />
                    Instagram
                  </div>
                  <div className="mt-1.5 text-lg font-semibold text-[var(--cf-ink)]">Reels UI</div>
                  <div className="text-[11px] text-[var(--cf-ink-muted)]">Skip rate & shares</div>
                </div>
                <div className="rounded-xl border border-[var(--cf-border)] bg-[var(--cf-bg-muted)] p-3">
                  <div className="flex items-center gap-1.5 text-xs font-medium text-[var(--cf-ink)]">
                    <FacebookIcon className="h-4 w-4 text-sky-400" />
                    Facebook
                  </div>
                  <div className="mt-1.5 text-lg font-semibold text-[var(--cf-ink)]">3s Hold</div>
                  <div className="text-[11px] text-[var(--cf-ink-muted)]">1-min & RPM curves</div>
                </div>
              </div>
            </div>
          </div>

          {/* RIGHT COLUMN (Sticky): Operating Mode Toggle + Headline + Checklist */}
          <div className="order-1 lg:sticky lg:top-24 lg:order-2 lg:col-span-5">
            <div className="inline-flex rounded-full border border-[var(--cf-border)] bg-[var(--cf-bg-card)] p-1 text-xs">
              <button
                type="button"
                onClick={() => setWalkthroughMode('solo')}
                className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 font-medium transition ${
                  walkthroughMode === 'solo'
                    ? 'bg-[var(--cf-ink)] text-[var(--cf-cta-ink)]'
                    : 'text-[var(--cf-ink-muted)] hover:text-[var(--cf-ink)]'
                }`}
              >
                <UserCheck className="h-3.5 w-3.5" />
                Solo Creator
              </button>
              <button
                type="button"
                onClick={() => setWalkthroughMode('vps')}
                className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 font-medium transition ${
                  walkthroughMode === 'vps'
                    ? 'bg-[var(--cf-ink)] text-[var(--cf-cta-ink)]'
                    : 'text-[var(--cf-ink-muted)] hover:text-[var(--cf-ink)]'
                }`}
              >
                <Server className="h-3.5 w-3.5" />
                VPS + Multi-Account
              </button>
            </div>

            <h2 className="mt-5 text-3xl font-semibold tracking-tight text-[var(--cf-ink)] sm:text-4xl">
              From template fork to 6 daily Shorts on autopilot.
            </h2>

            <p className="mt-4 text-sm leading-relaxed text-[var(--cf-ink-soft)] sm:text-base">
              {walkthroughMode === 'solo'
                ? 'Click "Use this template" on GitHub, copy secrets into your private .env, tune fonts and facecam presets inside ClipForge Studio, and let cron handle the rest.'
                : 'Offload FFmpeg NVENC/CPU rendering, faster-whisper large/medium models, and 24/7 upload daemons to an external Linux VPS via systemd or Docker—keeping your GitHub repo clean.'}
            </p>

            <div className="cf-card mt-6 space-y-3 p-5">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[var(--cf-ink-muted)]">
                <Layers className="h-3.5 w-3.5" />
                {walkthroughMode === 'solo'
                  ? 'Solo Creator Template Defaults'
                  : 'VPS Production Offload Stack'}
              </div>
              {(walkthroughMode === 'solo'
                ? [
                    'Private repo owns config.json, Drive folders & Gmail alert address',
                    'Companion Studio UI edits 20 fonts, 10 caption motions & 12 filters',
                    '50/50 split between clean (Cclips) and styled (Pclips) queues',
                    '7-day queue starvation check emails Gmail automatically',
                  ]
                : [
                    'Runs heavier faster-whisper + BlazeFace batches at 05:00 daily',
                    'Syncs directly with shared Google Drive Aclips / Cclips / Pclips',
                    'Publishes across YouTube, Instagram Reels & Facebook every 10 min',
                    'Streams unified analytics rollups into localhost / dashboard',
                  ]
              ).map((point) => (
                <div key={point} className="flex items-start gap-2.5 text-sm text-[var(--cf-ink-soft)]">
                  <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-emerald-500/15 text-emerald-400">
                    <Check className="h-3 w-3" />
                  </span>
                  <span>{point}</span>
                </div>
              ))}
            </div>

            <div className="mt-6 flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={onUseTemplate}
                className="cf-cta-primary inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-semibold"
              >
                <Sparkles className="h-4 w-4" />
                Start From Template
                <ArrowRight className="h-4 w-4" />
              </button>
              <span className="inline-flex items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-4 py-2 text-xs font-semibold text-emerald-400">
                <Sparkles className="h-3.5 w-3.5" />
                Includes Studio &amp; Multi-Platform Analytics
              </span>
            </div>

            <div className="mt-4 flex items-center gap-2 text-xs text-[var(--cf-ink-muted)]">
              <Cpu className="h-3.5 w-3.5" />
              Python 3.12 · FFmpeg · faster-whisper · MediaPipe · React 19
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
