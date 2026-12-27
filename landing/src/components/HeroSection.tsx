import { useEffect, useState } from 'react';
import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Maximize2,
  Pause,
  Play,
  Sparkles,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react';
import {
  HERO_SHOWCASE_CLIPS,
  MARQUEE_STACK_ITEMS,
  type MarqueeIconKey,
} from '../data/clipforgeLandingData';
import {
  FacebookIcon,
  FreeLLMIcon,
  GitHubIcon,
  GmailIcon,
  GoogleDriveIcon,
  InstagramIcon,
  RssIcon,
  YouTubeIcon,
} from './PlatformIcons';

export function HeroSection({
  onUseTemplate,
}: {
  onUseTemplate: () => void;
}) {
  const [activeIdx, setActiveIdx] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [muted, setMuted] = useState(true);
  const [wordIdx, setWordIdx] = useState(0);
  const [deckHovered, setDeckHovered] = useState(false);
  const [hoveredCard, setHoveredCard] = useState<'prev' | 'center' | 'next' | null>(null);
  const [modalClipIdx, setModalClipIdx] = useState<number | null>(null);

  useEffect(() => {
    if (!playing || deckHovered || modalClipIdx !== null) return;
    const wordTimer = window.setInterval(() => {
      setWordIdx((w) => (w + 1) % 5);
    }, 620);
    return () => window.clearInterval(wordTimer);
  }, [playing, deckHovered, modalClipIdx]);

  useEffect(() => {
    if (!playing || deckHovered || modalClipIdx !== null) return;
    const cardTimer = window.setInterval(() => {
      setActiveIdx((i) => (i + 1) % HERO_SHOWCASE_CLIPS.length);
    }, 4500);
    return () => window.clearInterval(cardTimer);
  }, [playing, deckHovered, modalClipIdx]);

  useEffect(() => {
    if (modalClipIdx === null) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setModalClipIdx(null);
      } else if (e.key === 'ArrowLeft') {
        setModalClipIdx((idx) =>
          idx === null ? null : (idx + HERO_SHOWCASE_CLIPS.length - 1) % HERO_SHOWCASE_CLIPS.length,
        );
      } else if (e.key === 'ArrowRight') {
        setModalClipIdx((idx) =>
          idx === null ? null : (idx + 1) % HERO_SHOWCASE_CLIPS.length,
        );
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [modalClipIdx]);

  const activeClip = HERO_SHOWCASE_CLIPS[activeIdx];
  const prevIdx = (activeIdx + HERO_SHOWCASE_CLIPS.length - 1) % HERO_SHOWCASE_CLIPS.length;
  const nextIdx = (activeIdx + 1) % HERO_SHOWCASE_CLIPS.length;
  const modalClip = modalClipIdx !== null ? HERO_SHOWCASE_CLIPS[modalClipIdx] : null;

  const platformIcon = (plat: 'youtube' | 'instagram' | 'facebook') => {
    if (plat === 'youtube') return <YouTubeIcon className="h-3.5 w-3.5 text-red-500" />;
    if (plat === 'instagram') return <InstagramIcon className="h-3.5 w-3.5 text-pink-400" />;
    return <FacebookIcon className="h-3.5 w-3.5 text-blue-400" />;
  };

  const renderMarqueeIcon = (icon: MarqueeIconKey) => {
    switch (icon) {
      case 'youtube':
        return <YouTubeIcon className="h-3.5 w-3.5 shrink-0 text-red-500" />;
      case 'instagram':
        return <InstagramIcon className="h-3.5 w-3.5 shrink-0 text-pink-400" />;
      case 'facebook':
        return <FacebookIcon className="h-3.5 w-3.5 shrink-0 text-blue-400" />;
      case 'drive':
        return <GoogleDriveIcon className="h-3.5 w-3.5 shrink-0 text-emerald-400" />;
      case 'gmail':
        return <GmailIcon className="h-3.5 w-3.5 shrink-0 text-rose-400" />;
      case 'freellm':
        return <FreeLLMIcon className="h-3.5 w-3.5 shrink-0 text-amber-400" />;
      case 'rss':
        return <RssIcon className="h-3.5 w-3.5 shrink-0 text-orange-400" />;
    }
  };

  const openFullVideo = (idx: number) => {
    setActiveIdx(idx);
    setModalClipIdx(idx);
  };

  return (
    <section id="top" className="relative overflow-hidden pt-10 pb-14 sm:pt-14 sm:pb-18">
      <div className="mx-auto max-w-6xl px-4 sm:px-6">
        {/* Split Hero: Interactive 9:16 Deck LEFT, Headline & CTAs RIGHT */}
        <div className="grid grid-cols-1 items-center gap-12 lg:grid-cols-12">
          {/* LEFT: Tilted 3-Card Vertical 9:16 Showcase Deck */}
          <div className="cf-rise-in order-2 flex flex-col items-center lg:order-1 lg:col-span-5">
            <div
              onMouseEnter={() => setDeckHovered(true)}
              onMouseLeave={() => {
                setDeckHovered(false);
                setHoveredCard(null);
              }}
              className="relative flex h-[415px] w-full max-w-[360px] items-center justify-center"
            >
              {/* Left Tilted Background Video Card */}
              <button
                type="button"
                aria-label={`Play ${HERO_SHOWCASE_CLIPS[prevIdx].title}`}
                onMouseEnter={() => setHoveredCard('prev')}
                onMouseLeave={() => setHoveredCard(null)}
                onClick={() => openFullVideo(prevIdx)}
                className={`cf-card absolute left-0 h-[325px] w-[192px] cursor-pointer overflow-hidden rounded-2xl border border-white/15 bg-zinc-950 transition-all duration-300 ${
                  hoveredCard === 'prev'
                    ? 'z-30 -translate-y-2.5 scale-105 -rotate-3 opacity-100 ring-2 ring-white/40 shadow-2xl'
                    : 'z-10 -rotate-6 opacity-80 hover:opacity-100'
                }`}
              >
                <video
                  src={`${import.meta.env.BASE_URL}${HERO_SHOWCASE_CLIPS[prevIdx].videoSrc}#t=0.5`}
                  autoPlay
                  loop
                  muted
                  playsInline
                  preload="metadata"
                  className="pointer-events-none absolute inset-0 h-full w-full object-cover"
                />
                <div
                  className={`pointer-events-none absolute inset-0 bg-gradient-to-b ${HERO_SHOWCASE_CLIPS[prevIdx].gradient} opacity-55`}
                />
                <div className="relative z-10 flex h-full flex-col justify-between p-3 text-left text-white">
                  <div className="flex items-center justify-between gap-1">
                    <span className="inline-flex items-center gap-1 rounded-full bg-black/65 px-2 py-0.5 text-[9px] font-medium backdrop-blur-sm">
                      {platformIcon(HERO_SHOWCASE_CLIPS[prevIdx].platform)}
                      {HERO_SHOWCASE_CLIPS[prevIdx].creator}
                    </span>
                    <Maximize2 className="h-3 w-3 text-white/80" />
                  </div>
                  <div className="rounded-lg bg-black/55 px-2 py-1 text-[10px] font-medium text-zinc-200 backdrop-blur-sm">
                    {HERO_SHOWCASE_CLIPS[prevIdx].title}
                  </div>
                </div>
              </button>

              {/* Right Tilted Background Video Card */}
              <button
                type="button"
                aria-label={`Play ${HERO_SHOWCASE_CLIPS[nextIdx].title}`}
                onMouseEnter={() => setHoveredCard('next')}
                onMouseLeave={() => setHoveredCard(null)}
                onClick={() => openFullVideo(nextIdx)}
                className={`cf-card absolute right-0 h-[325px] w-[192px] cursor-pointer overflow-hidden rounded-2xl border border-white/15 bg-zinc-950 transition-all duration-300 ${
                  hoveredCard === 'next'
                    ? 'z-30 -translate-y-2.5 scale-105 rotate-3 opacity-100 ring-2 ring-white/40 shadow-2xl'
                    : 'z-10 rotate-6 opacity-80 hover:opacity-100'
                }`}
              >
                <video
                  src={`${import.meta.env.BASE_URL}${HERO_SHOWCASE_CLIPS[nextIdx].videoSrc}#t=0.5`}
                  autoPlay
                  loop
                  muted
                  playsInline
                  preload="metadata"
                  className="pointer-events-none absolute inset-0 h-full w-full object-cover"
                />
                <div
                  className={`pointer-events-none absolute inset-0 bg-gradient-to-b ${HERO_SHOWCASE_CLIPS[nextIdx].gradient} opacity-55`}
                />
                <div className="relative z-10 flex h-full flex-col justify-between p-3 text-right text-white">
                  <div className="flex items-center justify-between gap-1">
                    <Maximize2 className="h-3 w-3 text-white/80" />
                    <span className="inline-flex items-center gap-1 rounded-full bg-black/65 px-2 py-0.5 text-[9px] font-medium backdrop-blur-sm">
                      {platformIcon(HERO_SHOWCASE_CLIPS[nextIdx].platform)}
                      {HERO_SHOWCASE_CLIPS[nextIdx].creator}
                    </span>
                  </div>
                  <div className="rounded-lg bg-black/55 px-2 py-1 text-[10px] font-medium text-zinc-200 backdrop-blur-sm">
                    {HERO_SHOWCASE_CLIPS[nextIdx].title}
                  </div>
                </div>
              </button>

              {/* Center Active 9:16 Vertical Card */}
              <div
                key={activeClip.id}
                onMouseEnter={() => setHoveredCard('center')}
                onMouseLeave={() => setHoveredCard(null)}
                onClick={() => openFullVideo(activeIdx)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    openFullVideo(activeIdx);
                  }
                }}
                aria-label={`Open full video: ${activeClip.title}`}
                className={`cf-rise-in relative flex h-[390px] w-[230px] cursor-pointer flex-col justify-between overflow-hidden rounded-2xl border bg-zinc-950 p-4 text-white shadow-2xl transition-all duration-300 ${
                  hoveredCard === 'center'
                    ? 'z-30 -translate-y-2 scale-[1.04] border-white/45 ring-2 ring-white/25'
                    : hoveredCard === 'prev' || hoveredCard === 'next'
                      ? 'z-20 border-white/20 opacity-95'
                      : 'z-20 border-white/20'
                }`}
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
                  <div className="text-xs font-bold text-white/95">{activeClip.creator}</div>
                  <div className="text-[11px] text-zinc-200">{activeClip.title}</div>
                  {deckHovered && (
                    <div className="inline-flex items-center gap-1 rounded-full bg-white/90 px-2.5 py-0.5 text-[10px] font-semibold text-zinc-950 shadow">
                      <Play className="h-2.5 w-2.5 fill-current" />
                      Click for full video
                    </div>
                  )}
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
                    <span className="font-mono text-emerald-400">{activeClip.capabilityLabel}</span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        aria-label={muted ? 'Unmute preview' : 'Mute preview'}
                        onClick={(e) => {
                          e.stopPropagation();
                          setMuted((m) => !m);
                        }}
                        className="cursor-pointer rounded-md border border-white/15 bg-black/60 p-1 hover:bg-white/10"
                      >
                        {muted ? <VolumeX className="h-3 w-3" /> : <Volume2 className="h-3 w-3" />}
                      </button>
                      <button
                        type="button"
                        aria-label={playing ? 'Pause animation' : 'Play animation'}
                        onClick={(e) => {
                          e.stopPropagation();
                          setPlaying((p) => !p);
                        }}
                        className="cursor-pointer rounded-md border border-white/15 bg-black/60 p-1 hover:bg-white/10"
                      >
                        {playing ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* Platform Switcher Icons Row Below Card */}
            <div
              className="mt-4 flex items-center gap-2 rounded-xl border p-1.5"
              style={{ borderColor: 'var(--cf-border)', backgroundColor: 'var(--cf-bg-elevated)' }}
            >
              {HERO_SHOWCASE_CLIPS.map((clip, idx) => {
                const active = idx === activeIdx;
                return (
                  <button
                    key={clip.id}
                    type="button"
                    onClick={() => {
                      setActiveIdx(idx);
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

          {/* RIGHT: Crisp Headline, Description & Primary CTA + Highlight Text */}
          <div className="cf-rise-in order-1 space-y-6 lg:order-2 lg:col-span-7">
            <div
              className="inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium"
              style={{ borderColor: 'var(--cf-border)', backgroundColor: 'var(--cf-bg-elevated)' }}
            >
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
              ClipForge monitors your configured YouTube channels every 24 hours, scores peak moments with{' '}
              <span className="font-semibold" style={{ color: 'var(--cf-ink)' }}>
                faster-whisper &amp; AI
              </span>
              , frames facecams via MediaPipe, burns stylized subtitles, and auto-publishes 6 Shorts
              daily across YouTube, Instagram, and Facebook.
            </p>

            <div className="flex flex-wrap items-center gap-3.5">
              <button
                type="button"
                onClick={onUseTemplate}
                data-testid="hero-use-template"
                className="cf-cta-primary inline-flex cursor-pointer items-center gap-2 rounded-xl px-5 py-3 text-sm font-semibold shadow-sm"
              >
                <GitHubIcon className="h-4 w-4" />
                Use this template
                <ArrowRight className="h-4 w-4" />
              </button>

              <span className="inline-flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs font-semibold text-emerald-400">
                <Sparkles className="h-3.5 w-3.5" />
                Includes local 9:16 Studio UI &amp; Multi-Platform Analytics
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 pt-1 text-xs" style={{ color: 'var(--cf-ink-muted)' }}>
              <span>• 05:00 AM automated edit window</span>
              <span>• 07:00 AM 10-min upload cadence</span>
              <span>• 50/50 Cclips/ &amp; Pclips/ backlog</span>
            </div>
          </div>
        </div>

        {/* Bento 4-Stat Strip */}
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

        {/* Smooth Infinite API Marquee with Brand Logos */}
        <div className="mt-10">
          <div className="mb-3 text-[11px] font-medium tracking-wider uppercase" style={{ color: 'var(--cf-ink-muted)' }}>
            Connected Creator &amp; Publishing APIs
          </div>
          <div
            className="cf-marquee-wrap relative overflow-hidden rounded-xl border py-3"
            style={{ borderColor: 'var(--cf-border)', backgroundColor: 'var(--cf-bg-elevated)' }}
          >
            <div className="cf-marquee-track flex items-center gap-8 px-4">
              {[...MARQUEE_STACK_ITEMS, ...MARQUEE_STACK_ITEMS].map((item, idx) => (
                <span
                  key={`${item.label}-${idx}`}
                  className="inline-flex shrink-0 items-center gap-2 font-mono text-xs font-semibold"
                  style={{ color: 'var(--cf-ink-soft)' }}
                >
                  {renderMarqueeIcon(item.icon)}
                  {item.label}
                </span>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Big-Screen Lightbox Video Player (keeps surrounding page visible) */}
      {modalClip && modalClipIdx !== null && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Full video player: ${modalClip.title}`}
          onClick={() => setModalClipIdx(null)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-md sm:p-8"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="cf-dropdown-enter relative flex w-full max-w-[440px] flex-col items-center gap-3 rounded-3xl border border-white/15 bg-zinc-950/95 p-4 shadow-2xl"
          >
            <div className="flex w-full items-center justify-between gap-2 px-1">
              <div className="flex min-w-0 items-center gap-2">
                {platformIcon(modalClip.platform)}
                <div className="min-w-0">
                  <div className="truncate text-xs font-semibold text-white">
                    {modalClip.title}
                  </div>
                  <div className="text-[11px] text-zinc-400">
                    {modalClip.creator} · {modalClip.platformLabel}
                  </div>
                </div>
              </div>
              <button
                type="button"
                aria-label="Close full video"
                onClick={() => setModalClipIdx(null)}
                className="flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-full border border-white/15 bg-white/10 text-white hover:bg-white/20"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="relative flex aspect-[9/16] max-h-[75vh] w-full items-center justify-center overflow-hidden rounded-2xl bg-black">
              <video
                key={modalClip.id}
                src={`${import.meta.env.BASE_URL}${modalClip.videoSrc}`}
                autoPlay
                controls
                playsInline
                className="h-full w-full object-contain"
              />
            </div>

            <div className="flex w-full items-center justify-between px-1 text-xs text-zinc-300">
              <button
                type="button"
                onClick={() =>
                  setModalClipIdx(
                    (modalClipIdx + HERO_SHOWCASE_CLIPS.length - 1) % HERO_SHOWCASE_CLIPS.length,
                  )
                }
                className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-white/15 bg-white/5 px-3 py-1.5 hover:bg-white/15"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Prev
              </button>
              <span className="font-mono text-[11px] text-zinc-400">
                {modalClipIdx + 1} / {HERO_SHOWCASE_CLIPS.length}
              </span>
              <button
                type="button"
                onClick={() =>
                  setModalClipIdx((modalClipIdx + 1) % HERO_SHOWCASE_CLIPS.length)
                }
                className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-white/15 bg-white/5 px-3 py-1.5 hover:bg-white/15"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
