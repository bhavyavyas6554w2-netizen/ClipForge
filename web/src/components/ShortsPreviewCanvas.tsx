import { useEffect, useMemo, useState, type CSSProperties } from 'react';
import { Eye, EyeOff, Film, Music, Pause, Play, Sparkles } from 'lucide-react';
import { FONT_PRESETS } from '../data/presets';
import type { ClipForgeConfig, SubtitleFilter } from '../types/config';

const SAMPLE_WORDS = [
  'WAIT',
  'NO',
  'WAY',
  'HE',
  'ACTUALLY',
  'CLUTCHED',
  'THAT',
  'LAST',
  'SECOND!',
];

interface ShortsPreviewCanvasProps {
  config: ClipForgeConfig;
}

export function ShortsPreviewCanvas({ config }: ShortsPreviewCanvasProps) {
  const [isPlaying, setIsPlaying] = useState(true);
  const [previewMode, setPreviewMode] = useState<'clip' | 'endcard'>('clip');
  const [showSafeZones, setShowSafeZones] = useState(true);
  const [wordTick, setWordTick] = useState(0);

  const { editor } = config;
  const { facecam, subtitles, branding, music } = editor;

  const musicBadgeText = useMemo(() => {
    if (!music.enabled) return null;
    const enabledTracks = music.tracks.filter((t) => t.enabled);
    const fixedMatch =
      enabledTracks.find((t) => t.id === music.fixed_track_id) ?? enabledTracks[0];
    const sourceLabel =
      music.selection_mode === 'auto_pool'
        ? 'Auto Pool (4–6)'
        : fixedMatch?.title || fixedMatch?.filename || 'Fixed Track';
    const volumeLabel =
      music.volume_mode === 'auto'
        ? 'Auto Duck'
        : `Manual ${Math.round(music.manual_volume * 100)}%`;
    return `${sourceLabel} • ${volumeLabel}`;
  }, [music]);

  const activeChannel =
    config.channels.find((c) => c.enabled)?.name ?? config.channels[0]?.name ?? 'IShowSpeed';

  const maxWords = Math.max(1, Math.min(8, subtitles.max_words_per_line));
  const lines = useMemo(() => {
    const grouped: string[][] = [];
    for (let i = 0; i < SAMPLE_WORDS.length; i += maxWords) {
      grouped.push(SAMPLE_WORDS.slice(i, i + maxWords));
    }
    return grouped;
  }, [maxWords]);

  useEffect(() => {
    if (!isPlaying || previewMode !== 'clip') return;
    const id = window.setInterval(() => {
      setWordTick((t) => (t + 1) % SAMPLE_WORDS.length);
    }, 520);
    return () => window.clearInterval(id);
  }, [isPlaying, previewMode]);

  // Determine which line & local word index is active
  let activeLineWords = lines[0] ?? SAMPLE_WORDS;
  let activeWordIndex = 0;
  let lineKey = 0;
  {
    let cursor = 0;
    for (let li = 0; li < lines.length; li++) {
      const len = lines[li].length;
      if (wordTick < cursor + len) {
        activeLineWords = lines[li];
        activeWordIndex = wordTick - cursor;
        lineKey = li;
        break;
      }
      cursor += len;
    }
  }

  const fontMeta = useMemo(
    () => FONT_PRESETS.find((f) => f.preset_name === subtitles.font) ?? FONT_PRESETS[0],
    [subtitles.font],
  );

  // Canvas reference width = 300px CSS for crisp scaled 9:16 preview (scale factor vs 1080px)
  const PREVIEW_W = 288;
  const scale = PREVIEW_W / Math.max(360, editor.target_width || 1080);

  // PiP facecam geometry matching clipforge/editor/facecam.py
  const isSplit =
    facecam.enabled &&
    (facecam.layout === 'top_half' ||
      facecam.layout === 'bottom_half' ||
      facecam.layout === 'left_split' ||
      facecam.layout === 'right_split');
  const isPip = facecam.enabled && (facecam.layout === 'round' || facecam.layout === 'square');

  const pipSizePct = Math.min(55, Math.max(14, facecam.size_ratio * 100));
  const pipRadiusPx =
    facecam.layout === 'round' ? 9999 : Math.max(0, Math.round(facecam.radius * scale));
  const splitPct = Math.min(75, Math.max(25, facecam.split_ratio * 100));

  const pipStyle = useMemo<CSSProperties>(() => {
    const targetW = editor.target_width || 1080;
    const targetH = editor.target_height || 1920;
    const camSize = targetW * Math.min(0.55, Math.max(0.14, facecam.size_ratio));

    let x = targetW - camSize - facecam.margin_x;
    let y = facecam.margin_y;

    if (facecam.x_offset != null && facecam.y_offset != null) {
      x = Math.max(0, Math.min(targetW - camSize, facecam.x_offset));
      y = Math.max(0, Math.min(targetH - camSize, facecam.y_offset));
    } else {
      const mx = Math.max(0, facecam.margin_x);
      const my = Math.max(0, facecam.margin_y);
      switch (facecam.position) {
        case 'top_left':
          x = mx;
          y = my;
          break;
        case 'top_center':
          x = (targetW - camSize) / 2;
          y = my;
          break;
        case 'bottom_left':
          x = mx;
          y = targetH - camSize - my;
          break;
        case 'bottom_right':
          x = targetW - camSize - mx;
          y = targetH - camSize - my;
          break;
        case 'bottom_center':
          x = (targetW - camSize) / 2;
          y = targetH - camSize - my;
          break;
        case 'center':
          x = (targetW - camSize) / 2;
          y = (targetH - camSize) / 2;
          break;
        default:
          x = targetW - camSize - mx;
          y = my;
      }
      x = Math.max(0, Math.min(targetW - camSize, x));
      y = Math.max(0, Math.min(targetH - camSize, y));
    }

    return {
      width: `${pipSizePct}%`,
      aspectRatio: '1 / 1',
      left: `${(x / targetW) * 100}%`,
      top: `${(y / targetH) * 100}%`,
      borderRadius: `${pipRadiusPx}px`,
    };
  }, [
    editor.target_width,
    editor.target_height,
    facecam.size_ratio,
    facecam.margin_x,
    facecam.margin_y,
    facecam.position,
    facecam.x_offset,
    facecam.y_offset,
    pipSizePct,
    pipRadiusPx,
  ]);

  // Watermark placement matching clipforge/editor/branding.py resolve_watermark_xy
  const { effectiveWmPos, wmFlipped } = useMemo(() => {
    let pos = branding.watermark_position;
    let flipped = false;
    if (isPip && pos !== 'none' && pos === facecam.position) {
      const flipMap: Record<string, typeof pos> = {
        top_right: 'top_left',
        top_left: 'top_right',
        bottom_right: 'bottom_left',
        bottom_left: 'bottom_right',
      };
      if (flipMap[pos]) {
        pos = flipMap[pos];
        flipped = true;
      }
    }
    return { effectiveWmPos: pos, wmFlipped: flipped };
  }, [branding.watermark_position, facecam.position, isPip]);

  const watermarkStyle = useMemo<CSSProperties>(() => {
    const mxPct = (36 / 1080) * 100;
    const myPct = (72 / 1920) * 100;
    const base: CSSProperties = { opacity: branding.watermark_opacity };
    switch (effectiveWmPos) {
      case 'top_right':
        return { ...base, top: `${myPct}%`, right: `${mxPct}%` };
      case 'bottom_left':
        return { ...base, bottom: `${myPct}%`, left: `${mxPct}%` };
      case 'bottom_right':
        return { ...base, bottom: `${myPct}%`, right: `${mxPct}%` };
      default:
        return { ...base, top: `${myPct}%`, left: `${mxPct}%` };
    }
  }, [branding.watermark_opacity, effectiveWmPos]);

  // Subtitle styling matching clipforge/editor/subtitles.py
  const fontSizePx = Math.max(11, Math.round(subtitles.size * scale));
  const numericWeight =
    subtitles.weight === 'bold' ? 700 : subtitles.weight === 'medium' ? 500 : 400;

  const needsVignette =
    subtitles.enabled &&
    (subtitles.filter === 'dark_bottom_vignette' || subtitles.filter === 'gradient_overlay');

  const subtitlePositionClass =
    subtitles.position === 'top'
      ? 'top-[9%]'
      : subtitles.position === 'center'
        ? 'top-1/2 -translate-y-1/2'
        : 'bottom-[13%]';

  const filterVisual = useMemo(
    () => getSubtitleFilterStyles(subtitles.filter, subtitles.highlight_color),
    [subtitles.filter, subtitles.highlight_color],
  );

  const animClass = useMemo(() => {
    switch (subtitles.animation) {
      case 'spring_elastic_pop_in':
        return 'anim-spring-pop';
      case 'blur_in':
        return 'anim-blur-in';
      case 'mask_slide_up':
        return 'anim-slide-up';
      case 'tracking_expand':
        return 'anim-tracking-expand';
      case 'glitch_rgb_split':
        return 'anim-glitch-jitter';
      default:
        return '';
    }
  }, [subtitles.animation]);

  const hasBoxWrapper =
    subtitles.filter === 'box' ||
    subtitles.filter === 'glassmorphism' ||
    subtitles.animation === 'moving_background_box';

  return (
    <aside className="flex flex-col items-center gap-3">
      {/* Top Preview Controls */}
      <div className="flex w-full max-w-[310px] items-center justify-between gap-2 rounded-xl border border-border/80 bg-card px-3 py-2">
        <div className="flex items-center gap-1 rounded-lg bg-muted p-0.5">
          <button
            type="button"
            onClick={() => setPreviewMode('clip')}
            className={`cursor-pointer rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors ${
              previewMode === 'clip'
                ? 'bg-accent text-foreground shadow-xs'
                : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            9:16 Clip
          </button>
          <button
            type="button"
            onClick={() => setPreviewMode('endcard')}
            className={`cursor-pointer rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors ${
              previewMode === 'endcard'
                ? 'bg-accent text-foreground shadow-xs'
                : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            End Card
          </button>
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setShowSafeZones((v) => !v)}
            title="Toggle Shorts UI safe-zone guides"
            aria-label="Toggle Shorts UI safe-zone guides"
            className={`cursor-pointer rounded-md border px-2 py-1 text-[11px] transition-colors ${
              showSafeZones
                ? 'border-primary/40 bg-primary/15 text-primary'
                : 'border-border bg-muted text-muted-foreground hover:text-foreground'
            }`}
          >
            {showSafeZones ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => setIsPlaying((p) => !p)}
            title={isPlaying ? 'Pause caption preview' : 'Play caption preview'}
            aria-label={isPlaying ? 'Pause caption preview' : 'Play caption preview'}
            className="cursor-pointer rounded-md border border-border bg-muted px-2 py-1 text-[11px] text-foreground transition-colors hover:border-primary/50"
          >
            {isPlaying ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
          </button>
        </div>
      </div>

      {/* 9:16 Phone Canvas */}
      <div
        data-testid="shorts-preview-canvas"
        className="relative aspect-[9/16] w-[288px] overflow-hidden rounded-[28px] border-2 border-slate-700/80 bg-[#0d111a] shadow-2xl shadow-black/70 ring-1 ring-white/10 select-none"
      >
        {previewMode === 'endcard' ? (
          /* End Card Preview matching clipforge/editor/branding.py create_end_card_png */
          <div className="relative flex h-full w-full flex-col items-center justify-center bg-gradient-to-b from-[#0a0e18] via-[#12192b] to-[#1a2238] px-5 text-center">
            {branding.enabled && branding.end_card_enabled ? (
              <div className="flex w-full flex-col items-center rounded-2xl border border-amber-400/70 bg-[#121828]/95 px-4 py-6 shadow-xl">
                <div className="mb-3 h-4 w-4 rotate-45 bg-amber-400 shadow-[0_0_16px_rgba(245,185,50,0.7)]" />
                <div className="text-2xl font-bold tracking-tight text-white">
                  {branding.brand_text || config.brand_name || 'ClipForge'}
                </div>
                <div className="my-2.5 h-1 w-14 rounded-full bg-amber-400" />
                <div className="text-xs font-medium text-slate-200">
                  {branding.end_card_subtitle || 'Subscribe & Follow'}
                </div>
                <div className="mt-3 text-[10px] text-slate-400">
                  Featured Creator: {activeChannel}
                </div>
                <div className="mt-4 rounded-full border border-amber-400/30 bg-amber-400/10 px-2.5 py-0.5 font-mono text-[10px] text-amber-300">
                  {branding.end_card_seconds.toFixed(1)}s outro card
                </div>
              </div>
            ) : (
              <div className="space-y-2 rounded-xl border border-dashed border-slate-700 px-4 py-6 text-xs text-slate-400">
                <Film className="mx-auto h-5 w-5 text-slate-500" />
                <p>End card disabled in Branding settings.</p>
              </div>
            )}
          </div>
        ) : (
          /* Active 9:16 Video Composition */
          <div className="relative h-full w-full overflow-hidden">
            {/* Base Layout: Split vs Full/PiP */}
            {isSplit ? (
              <div
                className={`flex h-full w-full ${
                  facecam.layout === 'top_half' || facecam.layout === 'bottom_half'
                    ? 'flex-col'
                    : 'flex-row'
                }`}
              >
                {(facecam.layout === 'top_half' || facecam.layout === 'left_split') && (
                  <>
                    <div
                      data-testid="preview-facecam-pane"
                      style={{
                        [facecam.layout === 'top_half' ? 'height' : 'width']: `${splitPct}%`,
                      }}
                      className="relative overflow-hidden border-amber-400/30 bg-[#1a2033]"
                    >
                      <SimulatedFacecam label={activeChannel} />
                    </div>
                    <div
                      data-testid="preview-gameplay-pane"
                      style={{
                        [facecam.layout === 'top_half' ? 'height' : 'width']: `${100 - splitPct}%`,
                      }}
                      className="relative overflow-hidden"
                    >
                      <SimulatedGameplay />
                    </div>
                  </>
                )}

                {(facecam.layout === 'bottom_half' || facecam.layout === 'right_split') && (
                  <>
                    <div
                      data-testid="preview-gameplay-pane"
                      style={{
                        [facecam.layout === 'bottom_half' ? 'height' : 'width']: `${
                          100 - splitPct
                        }%`,
                      }}
                      className="relative overflow-hidden"
                    >
                      <SimulatedGameplay />
                    </div>
                    <div
                      data-testid="preview-facecam-pane"
                      style={{
                        [facecam.layout === 'bottom_half' ? 'height' : 'width']: `${splitPct}%`,
                      }}
                      className="relative overflow-hidden border-amber-400/30 bg-[#1a2033]"
                    >
                      <SimulatedFacecam label={activeChannel} />
                    </div>
                  </>
                )}
              </div>
            ) : (
              /* Blurred 9:16 backdrop + 16:9 centered gameplay (round, square, or no-facecam) */
              <div className="relative flex h-full w-full items-center justify-center bg-[#0c111e]">
                <div className="absolute inset-0 scale-110 bg-gradient-to-br from-indigo-950/90 via-slate-900 to-amber-950/50 blur-xl" />
                <div className="relative z-10 aspect-video w-full overflow-hidden border-y border-white/10 shadow-2xl">
                  <SimulatedGameplay />
                </div>

                {isPip && (
                  <div
                    data-testid="preview-facecam-pip"
                    style={pipStyle}
                    className="absolute z-20 overflow-hidden border-2 border-white/90 bg-[#1a2033] shadow-xl shadow-black/60 transition-all duration-150"
                  >
                    <SimulatedFacecam label={activeChannel} compact />
                  </div>
                )}
              </div>
            )}

            {/* Dark Bottom Vignette / Gradient Overlay when selected */}
            {needsVignette && (
              <div
                data-testid="preview-vignette"
                className="pointer-events-none absolute inset-x-0 bottom-0 z-20 h-[42%] bg-gradient-to-t from-black/85 via-black/45 to-transparent"
              />
            )}

            {/* ClipForge Branding Watermark Pill */}
            {branding.enabled && effectiveWmPos !== 'none' && (
              <div
                data-testid="preview-watermark"
                style={watermarkStyle}
                className="pointer-events-none absolute z-30 flex items-center gap-1.5 rounded-full border border-amber-400/80 bg-[#0e121c]/80 px-2.5 py-1 shadow-md backdrop-blur-xs transition-all duration-150"
              >
                <span className="h-2 w-2 rotate-45 bg-amber-400" />
                <span className="text-[10px] font-bold tracking-tight text-white">
                  {branding.brand_text || config.brand_name || 'ClipForge'}
                </span>
              </div>
            )}

            {/* Live Subtitles Overlay */}
            {subtitles.enabled && (
              <div
                data-testid="preview-subtitles"
                className={`pointer-events-none absolute inset-x-3 z-30 flex justify-center text-center ${subtitlePositionClass}`}
              >
                <div
                  key={`${lineKey}-${subtitles.animation}`}
                  className={`relative inline-flex max-w-full flex-wrap items-center justify-center gap-x-1.5 gap-y-0.5 leading-tight ${animClass} ${
                    hasBoxWrapper
                      ? subtitles.filter === 'glassmorphism'
                        ? 'rounded-xl border border-white/20 bg-slate-900/55 px-3 py-1.5 backdrop-blur-md'
                        : 'rounded-lg bg-black/65 px-3 py-1.5'
                      : ''
                  }`}
                  style={{
                    fontFamily: fontMeta.cssFamily,
                    fontSize: `${fontSizePx}px`,
                    fontWeight: numericWeight,
                    textTransform:
                      subtitles.font === 'Bebas Neue' ||
                      subtitles.font === 'Anton' ||
                      subtitles.font === 'Cinzel'
                        ? 'uppercase'
                        : 'none',
                  }}
                >
                  {/* Glitch RGB split ghost layers */}
                  {(subtitles.animation === 'glitch_rgb_split' ||
                    subtitles.filter === 'chromatic_aberration') && (
                    <span
                      aria-hidden="true"
                      className="pointer-events-none absolute inset-0 flex flex-wrap items-center justify-center gap-x-1.5 opacity-60"
                      style={{
                        transform: 'translate(-2px, 0)',
                        color: '#00FFFF',
                      }}
                    >
                      {activeLineWords.map((w, i) => (
                        <span key={`c-${i}`}>{w}</span>
                      ))}
                    </span>
                  )}

                  {activeLineWords.map((word, idx) => {
                    const isWordLevel =
                      subtitles.animation === 'karaoke_color_fill' ||
                      subtitles.animation === 'active_word_pop' ||
                      subtitles.animation === 'moving_background_box';
                    const isActive = idx === activeWordIndex && isWordLevel;
                    const color = isActive
                      ? subtitles.highlight_color
                      : subtitles.filter === 'metallic_chrome'
                        ? '#EAEAEA'
                        : subtitles.primary_color;
                    const popScale =
                      isActive && subtitles.animation === 'active_word_pop'
                        ? 'scale(1.18)'
                        : 'scale(1)';

                    return (
                      <span
                        key={`${lineKey}-${idx}`}
                        className="relative inline-block transition-transform duration-150"
                        style={{
                          color,
                          transform: popScale,
                          ...filterVisual,
                        }}
                      >
                        {word}
                      </span>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Shorts Safe-Zone HUD Guides */}
            {showSafeZones && (
              <div className="pointer-events-none absolute inset-0 z-25">
                <div className="absolute right-2 bottom-20 flex flex-col items-center gap-2.5 opacity-45">
                  <div className="h-6 w-6 rounded-full border border-white/50 bg-black/40" />
                  <div className="h-6 w-6 rounded-full border border-white/50 bg-black/40" />
                  <div className="h-6 w-6 rounded-full border border-white/50 bg-black/40" />
                </div>
                <div className="absolute right-10 bottom-3 left-3 space-y-1 opacity-55">
                  <div className="text-[9px] font-semibold text-white/90">
                    @{activeChannel.replace(/\s+/g, '')} • #{config.brand_name || 'ClipForge'}
                  </div>
                  <div className="h-1.5 w-32 rounded-full bg-white/30" />
                </div>
              </div>
            )}

            {/* Active Background Music Pill Badge */}
            {musicBadgeText && (
              <div
                data-testid="preview-music-badge"
                className="pointer-events-none absolute bottom-9 left-3 z-30 inline-flex max-w-[218px] items-center gap-1.5 rounded-full border border-amber-400/45 bg-[#090d16]/85 px-2.5 py-1 text-[10px] font-medium text-amber-200 shadow-md backdrop-blur-xs"
              >
                <Music className="h-3 w-3 shrink-0 text-amber-400" />
                <span className="truncate">{musicBadgeText}</span>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Live Preview Telemetry Strip */}
      <div className="w-full max-w-[310px] space-y-1.5 rounded-xl border border-border/70 bg-card/80 px-3.5 py-2.5 text-[11px]">
        <div className="flex items-center justify-between text-muted-foreground">
          <span className="flex items-center gap-1.5">
            <Sparkles className="h-3.5 w-3.5 text-primary" />
            Canvas Output
          </span>
          <span className="font-mono text-foreground">
            {editor.target_width}×{editor.target_height} @ {editor.fps}fps
          </span>
        </div>
        <div className="flex items-center justify-between text-muted-foreground">
          <span>Active Font</span>
          <span className="font-medium text-foreground">{subtitles.font}</span>
        </div>
        <div className="flex items-center justify-between text-muted-foreground">
          <span>Facecam Mode</span>
          <span className="font-mono text-primary">
            {facecam.enabled ? facecam.layout : 'disabled'}
          </span>
        </div>
        <div className="flex items-center justify-between text-muted-foreground">
          <span>Background Music</span>
          <span className="truncate pl-2 font-mono text-amber-300">
            {musicBadgeText ?? 'disabled'}
          </span>
        </div>
        {wmFlipped && branding.enabled && (
          <div className="rounded-md border border-amber-400/30 bg-amber-400/10 px-2 py-1 text-[10px] text-amber-300">
            Watermark auto-flipped to <code>{effectiveWmPos}</code> to avoid colliding with PiP
            facecam.
          </div>
        )}
      </div>
    </aside>
  );
}

function SimulatedGameplay() {
  return (
    <div className="relative h-full w-full overflow-hidden bg-gradient-to-br from-[#172554] via-[#1e1b4b] to-[#311042]">
      {/* Horizon / arena perspective grid */}
      <div
        className="absolute inset-0 opacity-35"
        style={{
          backgroundImage:
            'linear-gradient(to right, rgba(255,255,255,0.12) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.12) 1px, transparent 1px)',
          backgroundSize: '26px 26px',
        }}
      />
      {/* Vibrant gameplay glow orbs */}
      <div className="absolute -top-6 -left-6 h-28 w-28 rounded-full bg-cyan-400/30 blur-2xl" />
      <div className="absolute right-0 bottom-0 h-32 w-32 rounded-full bg-amber-500/25 blur-2xl" />
      <svg
        viewBox="0 0 320 180"
        className="relative z-10 h-full w-full opacity-90"
        preserveAspectRatio="xMidYMid slice"
      >
        <defs>
          <linearGradient id="arenaSky" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#0f172a" />
            <stop offset="50%" stopColor="#1e293b" />
            <stop offset="100%" stopColor="#3b0764" />
          </linearGradient>
        </defs>
        <rect width="320" height="180" fill="url(#arenaSky)" opacity="0.55" />
        {/* Dynamic action arcs */}
        <path
          d="M 20 140 Q 160 28 300 120"
          fill="none"
          stroke="#38bdf8"
          strokeWidth="3"
          strokeDasharray="6 4"
        />
        <circle cx="164" cy="84" r="22" fill="#f5b932" opacity="0.22" />
        <circle cx="164" cy="84" r="9" fill="#f5b932" />
        {/* Scoreboard pill */}
        <rect x="14" y="14" width="78" height="18" rx="5" fill="#090d16" opacity="0.72" />
        <circle cx="24" cy="23" r="3.5" fill="#ef4444" />
        <text x="33" y="26.5" fill="#e2e8f0" fontSize="8.5" fontFamily="monospace" fontWeight="700">
          CLUTCH 1v4
        </text>
      </svg>
    </div>
  );
}

function SimulatedFacecam({ label, compact = false }: { label: string; compact?: boolean }) {
  return (
    <div className="relative flex h-full w-full items-center justify-center overflow-hidden bg-gradient-to-b from-[#1f2937] via-[#172030] to-[#0f172a]">
      {/* Studio RGB rim lights */}
      <div className="absolute -top-4 -left-4 h-20 w-20 rounded-full bg-purple-500/35 blur-xl" />
      <div className="absolute -right-4 -bottom-4 h-20 w-20 rounded-full bg-amber-400/30 blur-xl" />
      <svg viewBox="0 0 120 120" className="relative z-10 h-[82%] w-[82%]">
        {/* Headset + creator silhouette */}
        <path
          d="M24 114 C24 85 40 74 60 74 C80 74 96 85 96 114 Z"
          fill="#334155"
        />
        <circle cx="60" cy="48" r="21" fill="#eab38f" />
        {/* Hair / headphones */}
        <path
          d="M37 46 C37 28 83 28 83 46 C81 36 72 32 60 32 C48 32 39 36 37 46 Z"
          fill="#1e293b"
        />
        <path
          d="M36 48 A24 24 0 0 1 84 48"
          fill="none"
          stroke="#f5b932"
          strokeWidth="4"
          strokeLinecap="round"
        />
        <rect x="32" y="42" width="7" height="16" rx="3.5" fill="#f5b932" />
        <rect x="81" y="42" width="7" height="16" rx="3.5" fill="#f5b932" />
        {/* Expressive eyes & reaction mouth */}
        <circle cx="52" cy="49" r="2.2" fill="#0f172a" />
        <circle cx="68" cy="49" r="2.2" fill="#0f172a" />
        <ellipse cx="60" cy="59" rx="4.5" ry="3.5" fill="#7f1d1d" />
      </svg>
      {!compact && (
        <span className="absolute bottom-2 left-2 rounded bg-black/55 px-1.5 py-0.5 font-mono text-[9px] text-slate-200">
          CAM • {label}
        </span>
      )}
    </div>
  );
}

function getSubtitleFilterStyles(filter: SubtitleFilter, highlightColor: string): CSSProperties {
  switch (filter) {
    case 'thick_outer_stroke':
      return {
        WebkitTextStroke: '1.25px #000000',
        paintOrder: 'stroke fill',
        textShadow: '0 2px 3px rgba(0,0,0,0.95)',
      };
    case 'soft_white_glow':
      return {
        WebkitTextStroke: '0.8px #000000',
        paintOrder: 'stroke fill',
        textShadow: '0 0 10px rgba(255,255,255,0.85), 0 0 18px rgba(255,255,255,0.55)',
      };
    case 'deep_glow':
      return {
        WebkitTextStroke: '0.8px #000000',
        paintOrder: 'stroke fill',
        textShadow: `0 0 12px ${highlightColor}, 0 0 24px ${highlightColor}`,
      };
    case 'halation':
      return {
        WebkitTextStroke: '0.8px #111111',
        paintOrder: 'stroke fill',
        textShadow: '0 0 14px rgba(255,140,80,0.9), 0 0 26px rgba(255,90,40,0.6)',
      };
    case 'soft_drop_shadow':
      return {
        WebkitTextStroke: '0.6px #000000',
        paintOrder: 'stroke fill',
        textShadow: '0 3px 6px rgba(0,0,0,0.9)',
      };
    case 'hard_drop_shadow':
      return {
        WebkitTextStroke: '0.8px #000000',
        paintOrder: 'stroke fill',
        textShadow: '3px 3px 0px #000000',
      };
    case 'chromatic_aberration':
      return {
        WebkitTextStroke: '0.7px #000000',
        paintOrder: 'stroke fill',
        textShadow: '-1.5px 0 0 rgba(0,255,255,0.85), 1.5px 0 0 rgba(255,0,180,0.85)',
      };
    case '3d_extrude':
      return {
        WebkitTextStroke: '0.8px #000000',
        paintOrder: 'stroke fill',
        textShadow:
          '1px 1px 0 #1e293b, 2px 2px 0 #0f172a, 3px 3px 0 #020617, 4px 4px 4px rgba(0,0,0,0.85)',
      };
    case 'metallic_chrome':
      return {
        WebkitTextStroke: '0.9px #0f172a',
        paintOrder: 'stroke fill',
        textShadow: '0 -1px 1px rgba(255,255,255,0.75), 0 3px 3px rgba(0,0,0,0.95)',
      };
    case 'motion_blur':
      return {
        WebkitTextStroke: '0.8px #000000',
        paintOrder: 'stroke fill',
        textShadow: '-3px 0 4px rgba(255,255,255,0.45), 3px 0 4px rgba(0,0,0,0.8)',
      };
    case 'dark_bottom_vignette':
    case 'gradient_overlay':
    case 'box':
    case 'glassmorphism':
    case 'karaoke_highlight':
    default:
      return {
        WebkitTextStroke: '1px #000000',
        paintOrder: 'stroke fill',
        textShadow: '0 2px 4px rgba(0,0,0,0.9)',
      };
  }
}
