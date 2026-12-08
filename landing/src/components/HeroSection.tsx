import { useEffect, useState } from 'react';
import {
  ArrowRight,
  Pause,
  Play,
  Sparkles,
  Volume2,
  VolumeX,
} from 'lucide-react';
import {
  HERO_SHOWCASE_CLIPS,
  MARQUEE_STACK_ITEMS,
} from '../data/clipforgeLandingData';
import { FacebookIcon, InstagramIcon, YouTubeIcon } from './PlatformIcons';

export function HeroSection({
  onOpenStudioPreview,
  onUseTemplate,
}: {
  onOpenStudioPreview: () => void;
  onUseTemplate: () => void;
}) {
  const [activeIdx, setActiveIdx] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [muted, setMuted] = useState(true);
  const [wordIdx, setWordIdx] = useState(0);

  useEffect(() => {
    if (!playing) return;
    const wordTimer = window.setInterval(() => {
      setWordIdx((w) => (w + 1) % 5);
    }, 620);
    return () => window.clearInterval(wordTimer);
  }, [playing]);

  useEffect(() => {
    if (!playing) return;
    const cardTimer = window.setInterval(() => {
      setActiveIdx((i) => (i + 1) % HERO_SHOWCASE_CLIPS.length);
    }, 4500);
    return () => window.clearInterval(cardTimer);
  }, [playing]);

  const activeClip = HERO_SHOWCASE_CLIPS[activeIdx];
  const prevIdx = (activeIdx + HERO_SHOWCASE_CLIPS.length - 1) % HERO_SHOWCASE_CLIPS.length;
  const nextIdx = (activeIdx + 1) % HERO_SHOWCASE_CLIPS.length;

  const platformIcon = (plat: 'youtube' | 'instagram' | 'facebook') => {
    if (plat === 'youtube') return <YouTubeIcon className="h-3.5 w-3.5 text-red-500" />;
    if (plat === 'instagram') return <InstagramIcon className="h-3.5 w-3.5 text-pink-400" />;
    return <FacebookIcon className="h-3.5 w-3.5 text-blue-400" />;
  };

  return (
    <section id="top" className="relative overflow-hidden pt-10 pb-14 sm:pt-14 sm:pb-18">
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        {/* Rearranged Split Hero: Interactive 9:16 Deck LEFT, Headline & CTAs RIGHT */}
        <div className="grid grid-cols-1 items-center gap-12 lg:grid-cols-12">
          {/* LEFT: Tilted 3-Card Vertical 9:16 Showcase Deck (from clipping.net hero) */}
          <div className="cf-rise-in order-2 flex flex-col items-center lg:order-1 lg:col-span-5">
            <div className="relative flex h-[410px] w-full max-w-[340px] items-center justify-center">
              {/* Left Tilted Background Card */}
              <button
                type="button"
                aria-label="Previous clip preview"
                onClick={() => setActiveIdx(prevIdx)}
                className="cf-card absolute left-1 z-10 h-[320px] w-[190px] -rotate-6 cursor-pointer overflow-hidden rounded-2xl opacity-65 transition-all duration-500 hover:opacity-90"
              >
                <div
                  className={`h-full w-full bg-gradient-to-br ${HERO_SHOWCASE_CLIPS[prevIdx].gradient} p-3 text-left`}
                >
                  <div className="text-[10px] font-semibold text-zinc-300">
                    {HERO_SHOWCASE_CLIPS[prevIdx].creator}
                  </div>
                </div>
              </button>

              {/* Right Tilted Background Card */}
              <button
                type="button"
                aria-label="Next clip preview"
                onClick={() => setActiveIdx(nextIdx)}
                className="cf-card absolute right-1 z-10 h-[320px] w-[190px] rotate-6 cursor-pointer overflow-hidden rounded-2xl opacity-65 transition-all duration-500 hover:opacity-90"
              >
                <div
                  className={`h-full w-full bg-gradient-to-br ${HERO_SHOWCASE_CLIPS[nextIdx].gradient} p-3 text-right`}
                >
                  <div className="text-[10px] font-semibold text-zinc-300">
                    {HERO_SHOWCASE_CLIPS[nextIdx].creator}
                  </div>
                </div>
              </button>

              {/* Center Active 9:16 Vertical Card */}
              <div
                key={activeClip.id}
                className="cf-rise-in relative z-20 flex h-[385px] w-[228px] flex-col justify-between overflow-hidden rounded-2xl border border-white/20 bg-zinc-950 p-4 text-white shadow-2xl"
              >
                <video
                  src={`${import.meta.env.BASE_URL}${activeClip.videoSrc}`}
                  autoPlay={playing}
                  loop
                  muted={muted}
                  playsInline
                  className="pointer-events-none absolute inset-0 h-full w-full object-cover"
                />
                <div
                  className={`pointer-events-none absolute inset-0 bg-gradient-to-b ${activeClip.gradient} opacity-45`}
                />

                {/* Top Facecam + Brand Watermark */}
                <div className="relative z-10 flex items-start justify-between gap-2">
                  <span className="rounded-md bg-black/60 px-2 py-0.5 font-mono text-[10px] font-semibold text-white backdrop-blur-md">
                    ClipForge
                  </span>
                  <div className="flex h-12 w-12 items-center justify-center rounded-full border-2 border-amber-400 bg-zinc-900/90 text-[10px] font-bold text-amber-300 shadow-lg">
                    CAM
                  </div>
                </div>

                {/* Middle Video Context */}
                <div className="relative z-10 my-auto space-y-2 text-center">
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-black/55 px-2.5 py-1 text-[10px] font-medium backdrop-blur-md">
                    {platformIcon(activeClip.platform)}
                    {activeClip.platformLabel}
                  </span>
                  <div className="text-xs font-bold text-white/90">{activeClip.creator}</div>
                  <div className="text-[11px] text-zinc-300">{activeClip.title}</div>
                </div>

                {/* Bottom Animated Word-Level Subtitles + Controls */}
                <div className="relative z-10 space-y-3">
                  <div className="rounded-xl bg-black/55 px-2 py-2 text-center backdrop-blur-sm">
                    <div className="flex flex-wrap items-center justify-center gap-1 text-[13px] font-extrabold tracking-wide uppercase">
                      {activeClip.captionWords.map((word, idx) => {
                        const isLit = idx === wordIdx % activeClip.captionWords.length;
                        return (
                          <span
                            key={`${word}-${idx}`}
                            className={isLit ? 'cf-word-active text-amber-300' : 'text-white'}
                          >
                            {word}
                          </span>
                        );
                      })}
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-[10px] text-zinc-300">
                    <span className="font-mono text-emerald-400">{activeClip.hookHoldLabel}</span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        aria-label={muted ? 'Unmute preview' : 'Mute preview'}
                        onClick={() => setMuted((m) => !m)}
                        className="cursor-pointer rounded-md border border-white/15 bg-black/60 p-1 hover:bg-white/10"
                      >
                        {muted ? <VolumeX className="h-3 w-3" /> : <Volume2 className="h-3 w-3" />}
                      </button>
                      <button
                        type="button"
                        aria-label={playing ? 'Pause animation' : 'Play animation'}
                        onClick={() => setPlaying((p) => !p)}
                        className="cursor-pointer rounded-md border border-white/15 bg-black/60 p-1 hover:bg-white/10"
                      >
                        {playing ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* Platform Switcher Icons Row Below Card (inspired by clipping.net) */}
            <div className="mt-4 flex items-center gap-2 rounded-xl border p-1.5" style={{ borderColor: 'var(--cf-border)', backgroundColor: 'var(--cf-bg-elevated)' }}>
              {HERO_SHOWCASE_CLIPS.map((clip, idx) => {
                const active = idx === activeIdx;
                return (
                  <button
                    key={clip.id}
                    type="button"
                    onClick={() => {
                      setActiveIdx(idx);
                      setPlaying(false);
                    }}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-[11px] font-medium transition-all"
                    style={{
                      backgroundColor: active ? 'var(--cf-bg-muted)' : 'transparent',
                      color: active ? 'var(--cf-ink)' : 'var(--cf-ink-soft)',
                      border: active ? '1px solid var(--cf-border-strong)' : '1px solid transparent',
                    }}
                  >
                    {platformIcon(clip.platform)}
                    <span>{clip.platformLabel.split(' ')[0]}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* RIGHT: Crisp Headline, Description & Dual CTAs */}
          <div className="cf-rise-in order-1 space-y-6 lg:order-2 lg:col-span-7">
            <div className="inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium" style={{ borderColor: 'var(--cf-border)', backgroundColor: 'var(--cf-bg-elevated)' }}>
              <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-400" />
              <span style={{ color: 'var(--cf-ink-soft)' }}>
                Open-Source GitHub Template • Zero-Quota RSS + VPS Ready
              </span>
            </div>

            <h1 className="text-4xl font-extrabold tracking-tight sm:text-5xl lg:text-[3.5rem] lg:leading-[1.06]">
              Automate your clips.
              <br />
              Own every feed.
            </h1>

            <p className="max-w-xl text-base leading-relaxed sm:text-lg" style={{ color: 'var(--cf-ink-soft)' }}>
              ClipForge monitors 8 top YouTube channels every 24 hours, scores peak moments with{' '}
              <span className="font-semibold" style={{ color: 'var(--cf-ink)' }}>
                faster-whisper &amp; AI
              </span>
              , frames facecams via MediaPipe, burns stylized subtitles, and auto-publishes 6 Shorts
              daily across YouTube, Instagram, and Facebook.
            </p>

            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={onUseTemplate}
                data-testid="hero-use-template"
                className="cf-cta-primary inline-flex cursor-pointer items-center gap-2 rounded-xl px-5 py-3 text-sm font-semibold shadow-sm"
              >
                Use this template
                <ArrowRight className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={onOpenStudioPreview}
                data-testid="hero-open-studio"
                className="cf-cta-secondary inline-flex cursor-pointer items-center gap-2 rounded-xl px-5 py-3 text-sm font-semibold"
              >
                <Sparkles className="h-4 w-4 text-amber-400" />
                Explore Studio &amp; Analytics
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 pt-1 text-xs" style={{ color: 'var(--cf-ink-muted)' }}>
              <span>• 05:00 AM automated edit window</span>
              <span>• 07:00 AM 10-min upload cadence</span>
              <span>• 50/50 Cclips/ &amp; Pclips/ backlog</span>
            </div>
          </div>
        </div>

        {/* Rearranged Bento 4-Stat Strip Spanning Full Container Width */}
        <div className="mt-14 grid grid-cols-2 gap-3.5 sm:grid-cols-4">
          {[
            { label: 'Monitored YouTube channels', value: 'Select Channel', sub: 'Zero search quota RSS' },
            { label: 'Subtitle font presets', value: '20 Subtitles', sub: '10 animations • 12 filters' },
            { label: 'MediaPipe auto-framing', value: 'Facecam', sub: '6 auto-detected layouts' },
            { label: 'Visual config & branding', value: 'Full Customization', sub: 'Studio UI + config.json' },
          ].map((stat) => (
            <div key={stat.label} className="cf-card rounded-xl p-4">
              <div className="text-[11px] font-medium" style={{ color: 'var(--cf-ink-muted)' }}>
                {stat.label}
              </div>
              <div className="mt-1.5 text-2xl font-extrabold tracking-tight">{stat.value}</div>
              <div className="mt-0.5 text-[11px]" style={{ color: 'var(--cf-ink-soft)' }}>
                {stat.sub}
              </div>
            </div>
          ))}
        </div>

        {/* Smooth Infinite Stack & Creators Marquee */}
        <div className="mt-10">
          <div className="mb-3 text-[11px] font-medium tracking-wider uppercase" style={{ color: 'var(--cf-ink-muted)' }}>
            Powered by local &amp; cloud creator tooling
          </div>
          <div
            className="cf-marquee-wrap relative overflow-hidden rounded-xl border py-3"
            style={{ borderColor: 'var(--cf-border)', backgroundColor: 'var(--cf-bg-elevated)' }}
          >
            <div className="cf-marquee-track flex items-center gap-8 px-4">
              {[...MARQUEE_STACK_ITEMS, ...MARQUEE_STACK_ITEMS].map((item, idx) => (
                <span
                  key={`${item}-${idx}`}
                  className="inline-flex shrink-0 items-center gap-2 font-mono text-xs font-semibold"
                  style={{ color: 'var(--cf-ink-soft)' }}
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-400/80" />
                  {item}
                </span>
              ))}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
