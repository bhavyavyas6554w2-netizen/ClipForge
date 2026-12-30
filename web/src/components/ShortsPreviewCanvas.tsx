import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { Eye, EyeOff, Film, Grid3X3, Music, Pause, Play } from 'lucide-react';
import { FONT_PRESETS } from '../data/presets';
import type { ClipForgeConfig, SubtitleFilter } from '../types/config';
import {
  resolveCreatorTagNormXY,
  stripCreatorNameSuffixes,
} from '../utils/configSchema';
import { GLIDE_PILL_SPRING, TACTILE_PRESS_SPRING } from '../utils/motion';
import { RollingNumber } from './ui/MotionPrimitives';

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
  onChange?: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
  hideMusicBadge?: boolean;
  sourceLabelOverride?: string;
}

type DragTarget = 'facecam' | 'subtitles' | 'watermark' | 'creator_tag';

interface ActiveDrag {
  target: DragTarget;
  pointerId: number;
  startClientX: number;
  startClientY: number;
  origX: number;
  origY: number;
  camSize: number;
}

function clamp(val: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, val));
}

export function ShortsPreviewCanvas({
  config,
  onChange,
  hideMusicBadge = false,
  sourceLabelOverride,
}: ShortsPreviewCanvasProps) {
  const [isPlaying, setIsPlaying] = useState(true);
  const [previewMode, setPreviewMode] = useState<'clip' | 'endcard'>('clip');
  const [showSafeZones, setShowSafeZones] = useState(true);
  const [wordTick, setWordTick] = useState(0);
  const [dragState, setDragState] = useState<ActiveDrag | null>(null);
  const [isCenterSnapped, setIsCenterSnapped] = useState(false);
  const [snapPulseSeq, setSnapPulseSeq] = useState(0);
  const [canvasWidth, setCanvasWidth] = useState(273);

  const canvasRef = useRef<HTMLDivElement>(null);
  const wasSnappedRef = useRef(false);
  const modePillId = useId();
  const prefersReduced = useReducedMotion();

  useEffect(() => {
    const el = canvasRef.current;
    if (!el) return;
    const syncWidth = () => {
      const w = el.getBoundingClientRect().width;
      if (w > 24) setCanvasWidth(w);
    };
    syncWidth();
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(syncWidth);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const { editor } = config;
  const { facecam, subtitles, branding, music } = editor;

  const musicBadgeText = useMemo(() => {
    if (hideMusicBadge || !music.enabled) return null;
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
    return `${sourceLabel} · ${volumeLabel}`;
  }, [hideMusicBadge, music]);

  const primaryChannel =
    config.channels.find((c) => c.enabled) ?? config.channels[0];

  const activeChannel =
    sourceLabelOverride?.trim() ||
    primaryChannel?.name ||
    'Creator';

  const creatorBaseName = useMemo(() => {
    const raw =
      sourceLabelOverride?.trim() ||
      primaryChannel?.name?.trim() ||
      primaryChannel?.handle?.trim() ||
      'Creator';
    return stripCreatorNameSuffixes(raw) || 'Creator';
  }, [primaryChannel?.handle, primaryChannel?.name, sourceLabelOverride]);

  const maxWords = Math.max(1, Math.min(10, subtitles.max_words_per_line));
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

  // Scale fonts and radii proportionally to the live rendered 9:16 canvas width
  const scale = canvasWidth / Math.max(360, editor.target_width || 1080);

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

  const targetW = editor.target_width || 1080;
  const targetH = editor.target_height || 1920;
  const camSize = targetW * Math.min(0.55, Math.max(0.14, facecam.size_ratio));

  const pipOriginPx = useMemo(() => {
    if (facecam.x_offset != null && facecam.y_offset != null) {
      return {
        x: clamp(facecam.x_offset, 0, Math.max(0, targetW - camSize)),
        y: clamp(facecam.y_offset, 0, Math.max(0, targetH - camSize)),
      };
    }

    const mx = Math.max(0, facecam.margin_x);
    const my = Math.max(0, facecam.margin_y);
    let x = targetW - camSize - mx;
    let y = my;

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

    return {
      x: clamp(x, 0, Math.max(0, targetW - camSize)),
      y: clamp(y, 0, Math.max(0, targetH - camSize)),
    };
  }, [
    camSize,
    facecam.margin_x,
    facecam.margin_y,
    facecam.position,
    facecam.x_offset,
    facecam.y_offset,
    targetH,
    targetW,
  ]);

  const pipStyle = useMemo<CSSProperties>(
    () => ({
      width: `${pipSizePct}%`,
      aspectRatio: '1 / 1',
      left: `${(pipOriginPx.x / targetW) * 100}%`,
      top: `${(pipOriginPx.y / targetH) * 100}%`,
      borderRadius: `${pipRadiusPx}px`,
    }),
    [pipOriginPx.x, pipOriginPx.y, pipRadiusPx, pipSizePct, targetH, targetW],
  );

  // Watermark placement matching clipforge/editor/branding.py resolve_watermark_xy + custom X/Y
  const { effectiveWmPos, wmFlipped } = useMemo(() => {
    let pos = branding.watermark_position;
    let flipped = false;
    if (isPip && pos !== 'none' && pos !== 'custom' && pos === facecam.position) {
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
    if (effectiveWmPos === 'custom') {
      const xPct = clamp(branding.watermark_x_percent ?? 14, 0, 100);
      const yPct = clamp(branding.watermark_y_percent ?? 8, 0, 100);
      return {
        left: `${xPct}%`,
        top: `${yPct}%`,
        transform: 'translate(-50%, -50%)',
      };
    }

    const mxPct = (36 / 1080) * 100;
    const myPct = (72 / 1920) * 100;
    switch (effectiveWmPos) {
      case 'top_right':
        return { top: `${myPct}%`, right: `${mxPct}%` };
      case 'bottom_left':
        return { bottom: `${myPct}%`, left: `${mxPct}%` };
      case 'bottom_right':
        return { bottom: `${myPct}%`, right: `${mxPct}%` };
      default:
        return { top: `${myPct}%`, left: `${mxPct}%` };
    }
  }, [
    branding.watermark_x_percent,
    branding.watermark_y_percent,
    effectiveWmPos,
  ]);

  // Subtitle coordinates (presets + custom X/Y)
  const { subXPct, subYPct } = useMemo(() => {
    if (subtitles.position === 'custom') {
      return {
        subXPct: clamp(subtitles.x_percent ?? 50, 0, 100),
        subYPct: clamp(subtitles.y_percent ?? 82, 5, 95),
      };
    }
    if (subtitles.position === 'top') {
      return { subXPct: 50, subYPct: 12 };
    }
    if (subtitles.position === 'center') {
      return { subXPct: 50, subYPct: 50 };
    }
    return { subXPct: 50, subYPct: 82 };
  }, [subtitles.position, subtitles.x_percent, subtitles.y_percent]);

  const fontSizePx = Math.max(6, Math.round(subtitles.size * scale));
  const numericWeight =
    subtitles.weight === 'bold' ? 700 : subtitles.weight === 'medium' ? 500 : 400;

  const needsVignette =
    subtitles.enabled &&
    (subtitles.filter === 'dark_bottom_vignette' || subtitles.filter === 'gradient_overlay');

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
      case 'drop_shadow':
        return 'anim-drop-shadow';
      case 'thick_outer_stroke':
        return 'anim-thick-stroke';
      default:
        return '';
    }
  }, [subtitles.animation]);

  const hasBoxWrapper =
    subtitles.filter === 'box' ||
    subtitles.filter === 'glassmorphism' ||
    subtitles.animation === 'moving_background_box';

  const handleFacecamPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!onChange || !isPip) return;
    e.preventDefault();
    e.stopPropagation();
    e.currentTarget.setPointerCapture(e.pointerId);
    setDragState({
      target: 'facecam',
      pointerId: e.pointerId,
      startClientX: e.clientX,
      startClientY: e.clientY,
      origX: pipOriginPx.x,
      origY: pipOriginPx.y,
      camSize,
    });
  };

  const handleSubtitlesPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!onChange) return;
    e.preventDefault();
    e.stopPropagation();
    e.currentTarget.setPointerCapture(e.pointerId);
    setDragState({
      target: 'subtitles',
      pointerId: e.pointerId,
      startClientX: e.clientX,
      startClientY: e.clientY,
      origX: subXPct,
      origY: subYPct,
      camSize: 0,
    });
  };

  const creatorTagNormXY = useMemo(() => resolveCreatorTagNormXY(editor), [editor]);

  const handleCreatorTagPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!onChange || !facecam.enabled || !facecam.creator_tag_enabled) return;
    e.preventDefault();
    e.stopPropagation();
    e.currentTarget.setPointerCapture(e.pointerId);
    setDragState({
      target: 'creator_tag',
      pointerId: e.pointerId,
      startClientX: e.clientX,
      startClientY: e.clientY,
      origX: creatorTagNormXY.x * 100,
      origY: creatorTagNormXY.y * 100,
      camSize: 0,
    });
  };

  const handleWatermarkPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!onChange || !canvasRef.current) return;
    e.preventDefault();
    e.stopPropagation();
    e.currentTarget.setPointerCapture(e.pointerId);
    const canvasRect = canvasRef.current.getBoundingClientRect();
    const wmRect = e.currentTarget.getBoundingClientRect();
    const centerXPct = clamp(
      ((wmRect.left + wmRect.width / 2 - canvasRect.left) / Math.max(1, canvasRect.width)) * 100,
      5,
      95,
    );
    const centerYPct = clamp(
      ((wmRect.top + wmRect.height / 2 - canvasRect.top) / Math.max(1, canvasRect.height)) * 100,
      4,
      96,
    );
    setDragState({
      target: 'watermark',
      pointerId: e.pointerId,
      startClientX: e.clientX,
      startClientY: e.clientY,
      origX:
        branding.watermark_position === 'custom'
          ? clamp(branding.watermark_x_percent ?? centerXPct, 0, 100)
          : centerXPct,
      origY:
        branding.watermark_position === 'custom'
          ? clamp(branding.watermark_y_percent ?? centerYPct, 0, 100)
          : centerYPct,
      camSize: 0,
    });
  };

  const handleCanvasPointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!dragState || !onChange || !canvasRef.current || e.pointerId !== dragState.pointerId) {
      return;
    }
    const rect = canvasRef.current.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;

    const dxClient = e.clientX - dragState.startClientX;
    const dyClient = e.clientY - dragState.startClientY;

    if (dragState.target === 'facecam') {
      const nextX = Math.round(
        clamp(
          dragState.origX + (dxClient / rect.width) * targetW,
          0,
          Math.max(0, targetW - dragState.camSize),
        ),
      );
      const nextY = Math.round(
        clamp(
          dragState.origY + (dyClient / rect.height) * targetH,
          0,
          Math.max(0, targetH - dragState.camSize),
        ),
      );
      onChange((prev) => ({
        ...prev,
        editor: {
          ...prev.editor,
          facecam: {
            ...prev.editor.facecam,
            x_offset: nextX,
            y_offset: nextY,
          },
        },
      }));
      return;
    }

    if (dragState.target === 'subtitles') {
      const rawX = clamp(dragState.origX + (dxClient / rect.width) * 100, 4, 96);
      const rawY = clamp(dragState.origY + (dyClient / rect.height) * 100, 5, 95);
      const snapped = Math.abs(rawX - 50) <= 2.5;
      if (snapped && !wasSnappedRef.current) {
        setSnapPulseSeq((s) => s + 1);
      }
      wasSnappedRef.current = snapped;
      setIsCenterSnapped(snapped);
      const nextX = snapped ? 50 : Math.round(rawX * 10) / 10;
      const nextY = Math.round(rawY * 10) / 10;
      onChange((prev) => ({
        ...prev,
        editor: {
          ...prev.editor,
          subtitles: {
            ...prev.editor.subtitles,
            position: 'custom',
            x_percent: nextX,
            y_percent: nextY,
          },
        },
      }));
      return;
    }

    if (dragState.target === 'creator_tag') {
      const nextX = clamp(dragState.origX + (dxClient / rect.width) * 100, 6, 94) / 100;
      const nextY = clamp(dragState.origY + (dyClient / rect.height) * 100, 3, 97) / 100;
      onChange((prev) => ({
        ...prev,
        editor: {
          ...prev.editor,
          facecam: {
            ...prev.editor.facecam,
            creator_tag_position: 'custom',
            creator_tag_x: Number(nextX.toFixed(4)),
            creator_tag_y: Number(nextY.toFixed(4)),
          },
        },
      }));
      return;
    }

    if (dragState.target === 'watermark') {
      const nextX = Math.round(clamp(dragState.origX + (dxClient / rect.width) * 100, 6, 94) * 10) / 10;
      const nextY = Math.round(clamp(dragState.origY + (dyClient / rect.height) * 100, 4, 96) * 10) / 10;
      onChange((prev) => ({
        ...prev,
        editor: {
          ...prev.editor,
          branding: {
            ...prev.editor.branding,
            watermark_position: 'custom',
            watermark_x_percent: nextX,
            watermark_y_percent: nextY,
          },
        },
      }));
    }
  };

  const endDrag = () => {
    if (dragState) {
      setDragState(null);
      wasSnappedRef.current = false;
      setIsCenterSnapped(false);
    }
  };

  const scrubProgressPct = ((wordTick + 1) / SAMPLE_WORDS.length) * 100;
  const hasCustomLogo = Boolean(branding.logo_data_url);
  const logoShapeClass =
    branding.logo_shape === 'circle'
      ? 'rounded-full object-cover'
      : branding.logo_shape === 'rounded'
        ? 'rounded-[3px] object-contain'
        : 'rounded-none object-contain';
  const wmLogoPx = Math.max(10, Math.min(28, Math.round((branding.logo_size || 28) * 0.48)));
  const endCardLogoPx = Math.max(32, Math.min(72, Math.round((branding.logo_size || 28) * 1.45)));
  const simulatedSecond = Math.max(1, Math.round(((wordTick + 1) / SAMPLE_WORDS.length) * 15));
  const facecamModeLabel = !facecam.enabled
    ? 'No Facecam'
    : facecam.layout === 'round'
      ? 'Round PiP'
      : facecam.layout === 'square'
        ? 'Square PiP'
        : facecam.layout.replace(/_/g, ' ');

  return (
    <aside
      aria-label="9:16 Live Video Preview"
      data-testid="preview-column"
      className="relative flex h-full min-h-0 w-full max-w-[330px] flex-col items-center justify-between gap-1.5 py-0.5 select-none"
    >
      {/* Subtle Radial Monochrome Ambient Backlight */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 flex items-center justify-center"
      >
        <div className="h-[460px] w-72 rounded-full bg-primary/5 blur-3xl dark:bg-primary/[0.07]" />
      </div>

      {/* Top Bar Above Player: [ 9:16 Clip | End Card ] + Safe Zones Toggle */}
      <div className="relative z-10 flex w-full max-w-[300px] shrink-0 items-center justify-between gap-1.5">
        <div className="cf-glass-panel inline-flex items-center rounded-full p-0.5">
          <motion.button
            type="button"
            whileTap={!prefersReduced ? { scale: 0.96 } : undefined}
            transition={TACTILE_PRESS_SPRING}
            onClick={() => setPreviewMode('clip')}
            className={`relative cursor-pointer rounded-full px-2.5 py-1 text-[11px] font-medium transition-colors ${
              previewMode === 'clip'
                ? 'text-primary-foreground'
                : 'text-[var(--cf-text-secondary)] hover:text-foreground'
            }`}
          >
            {previewMode === 'clip' && (
              <motion.span
                layoutId={modePillId}
                transition={prefersReduced ? { duration: 0.01 } : GLIDE_PILL_SPRING}
                className="absolute inset-0 rounded-full bg-primary shadow-sm"
              />
            )}
            <span className="relative z-10">9:16 Clip</span>
          </motion.button>
          <motion.button
            type="button"
            whileTap={!prefersReduced ? { scale: 0.96 } : undefined}
            transition={TACTILE_PRESS_SPRING}
            onClick={() => setPreviewMode('endcard')}
            className={`relative cursor-pointer rounded-full px-2.5 py-1 text-[11px] font-medium transition-colors ${
              previewMode === 'endcard'
                ? 'text-primary-foreground'
                : 'text-[var(--cf-text-secondary)] hover:text-foreground'
            }`}
          >
            {previewMode === 'endcard' && (
              <motion.span
                layoutId={modePillId}
                transition={prefersReduced ? { duration: 0.01 } : GLIDE_PILL_SPRING}
                className="absolute inset-0 rounded-full bg-primary shadow-sm"
              />
            )}
            <span className="relative z-10">End Card</span>
          </motion.button>
        </div>

        <motion.button
          type="button"
          whileTap={!prefersReduced ? { scale: 0.95 } : undefined}
          transition={TACTILE_PRESS_SPRING}
          onClick={() => setShowSafeZones((s) => !s)}
          aria-label="Toggle Safe Zones"
          title="Toggle YouTube Shorts / Reels safe zone guides"
          className={`inline-flex cursor-pointer items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-medium backdrop-blur-xl transition-all ${
            showSafeZones
              ? 'border-[var(--cf-outline-strong)] bg-primary text-primary-foreground shadow-sm'
              : 'border-border bg-card/80 text-[var(--cf-text-secondary)] hover:text-foreground'
          }`}
        >
          <Grid3X3 className="h-3 w-3" />
          <span>Safe Zones</span>
          <AnimatePresence mode="wait" initial={false}>
            <motion.span
              key={showSafeZones ? 'zones-on' : 'zones-off'}
              initial={prefersReduced ? { opacity: 0 } : { opacity: 0, scale: 0.7 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={prefersReduced ? { opacity: 0 } : { opacity: 0, scale: 0.7 }}
              transition={{ duration: 0.12 }}
              className="inline-flex items-center"
            >
              {showSafeZones ? <Eye className="h-3 w-3 opacity-75" /> : <EyeOff className="h-3 w-3 opacity-75" />}
            </motion.span>
          </AnimatePresence>
        </motion.button>
      </div>

      {/* Height-Adaptive Phone Stage Wrapper (scales 9:16 frame proportionally to fit 600px–1080px height) */}
      <div
        data-testid="preview-phone-stage"
        style={{ containerType: 'size' }}
        className="relative z-10 flex min-h-0 w-full flex-1 items-center justify-center overflow-hidden"
      >
        <div
          data-testid="preview-phone-frame"
          style={{
            width: `min(316px, 100cqw, calc(100cqh * ${targetW} / ${targetH}))`,
            aspectRatio: `${targetW} / ${targetH}`,
          }}
          className="cf-glass-panel relative max-h-full max-w-full rounded-[26px] border-[var(--cf-outline-strong)]/40 p-1.5 shadow-[0_32px_80px_rgba(0,0,0,0.22)] dark:shadow-[0_36px_90px_rgba(0,0,0,0.85),inset_0_1px_0_rgba(255,255,255,0.2)]"
        >
          <div
            ref={canvasRef}
            data-testid="shorts-preview-canvas"
            onPointerMove={handleCanvasPointerMove}
            onPointerUp={endDrag}
            onPointerCancel={endDrag}
            className="relative h-full w-full overflow-hidden rounded-[20px] bg-[#0A0A0A]"
          >
          {previewMode === 'endcard' ? (
            /* Monochrome Outro End Card Preview */
            <div className="relative flex h-full w-full flex-col items-center justify-center bg-gradient-to-b from-[#0A0A0A] via-[#121212] to-[#1A1A1A] px-5 text-center">
              {branding.enabled && branding.end_card_enabled ? (
                <div className="flex w-full flex-col items-center rounded-2xl border border-white/15 bg-[#161616]/90 px-4 py-6 shadow-2xl backdrop-blur-xl">
                  {hasCustomLogo && branding.show_logo_in_end_card ? (
                    <img
                      src={branding.logo_data_url}
                      alt="Brand logo"
                      data-testid="preview-endcard-logo"
                      style={{ width: `${endCardLogoPx}px`, height: `${endCardLogoPx}px` }}
                      className={`mb-3 shrink-0 shadow-[0_0_16px_rgba(255,255,255,0.2)] ${
                        branding.logo_shape === 'circle'
                          ? 'rounded-full object-cover'
                          : branding.logo_shape === 'rounded'
                            ? 'rounded-xl object-contain'
                            : 'rounded-none object-contain'
                      }`}
                    />
                  ) : (
                    <div className="mb-3 h-4 w-4 rotate-45 bg-white shadow-[0_0_16px_rgba(255,255,255,0.45)]" />
                  )}
                  <div className="text-xl font-bold tracking-tight text-[#FAFAFA]">
                    {branding.brand_text || config.brand_name || 'ClipForge'}
                  </div>
                  <div className="my-2.5 h-0.5 w-12 rounded-full bg-white/70" />
                  <div className="text-xs font-medium text-[#D4D4D8]">
                    {branding.end_card_subtitle || 'Subscribe & Follow'}
                  </div>
                  <div className="mt-3 font-mono text-[10px] text-[#8E8E98]">
                    @{activeChannel.replace(/\s+/g, '').toLowerCase()}
                  </div>
                  <div className="mt-4 rounded-full border border-white/15 bg-white/5 px-2.5 py-0.5 font-mono text-[10px] text-[#D4D4D8]">
                    {branding.end_card_seconds.toFixed(1)}s outro card
                  </div>
                </div>
              ) : (
                <div className="space-y-2 rounded-xl border border-dashed border-white/15 px-4 py-6 text-xs text-[#8E8E98]">
                  <Film className="mx-auto h-5 w-5 text-[#8E8E98]" />
                  <p>End card disabled in Branding settings.</p>
                </div>
              )}
            </div>
          ) : (
            /* Active 9:16 Video Composition */
            <div id="preview-clip-view" className="relative h-full w-full overflow-hidden">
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
                        className="relative overflow-hidden bg-[#1a2033]"
                      >
                        <SimulatedFacecam />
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
                        className="relative overflow-hidden bg-[#1a2033]"
                      >
                        <SimulatedFacecam />
                      </div>
                    </>
                  )}
                </div>
              ) : (
                /* Full-bleed 9:16 center-cropped gameplay (round, square, or no-facecam) */
                <div className="relative h-full w-full overflow-hidden bg-[#0c111e]">
                  <div data-testid="preview-gameplay-full" className="h-full w-full">
                    <SimulatedGameplay />
                  </div>

                  {isPip && (
                    <div
                      data-testid="preview-facecam-pip"
                      onPointerDown={handleFacecamPointerDown}
                      style={{ ...pipStyle, touchAction: 'none' }}
                      title="Drag to move PiP facecam anywhere in 9:16 frame"
                      className={`absolute z-20 overflow-hidden border-2 border-white/90 bg-[#1a2033] shadow-xl shadow-black/60 touch-none select-none ${
                        onChange ? 'cursor-grab active:cursor-grabbing' : ''
                      } ${dragState?.target === 'facecam' ? 'transition-none ring-2 ring-white/80' : 'transition-all duration-150'}`}
                    >
                      <SimulatedFacecam />
                    </div>
                  )}
                </div>
              )}

              {/* Dynamic Creator Name Tag Pill (All Facecam Layouts, Draggable) */}
              {facecam.enabled && facecam.creator_tag_enabled && (() => {
                const tagBgOp = clamp(facecam.creator_tag_bg_opacity ?? 0.7, 0, 1);
                return (
                  <div
                    data-testid="preview-creator-tag"
                    onPointerDown={handleCreatorTagPointerDown}
                    style={{
                      left: `${clamp(creatorTagNormXY.x * 100, 6, 94)}%`,
                      top: `${clamp(creatorTagNormXY.y * 100, 3, 97)}%`,
                      transform: 'translate(-50%, -50%)',
                      backgroundColor: `rgba(0, 0, 0, ${tagBgOp})`,
                      borderColor: tagBgOp > 0.01 ? `rgba(255, 255, 255, ${0.25 * tagBgOp})` : 'transparent',
                      boxShadow: tagBgOp > 0.01 ? undefined : 'none',
                      backdropFilter: tagBgOp > 0.01 ? undefined : 'none',
                      textShadow: '0 1px 3px rgba(0, 0, 0, 0.85)',
                      touchAction: 'none',
                    }}
                    title="Drag to move creator tag anywhere in 9:16 frame"
                    className={`absolute z-30 inline-flex items-center rounded-full border px-2.5 py-0.5 text-[10px] font-semibold tracking-tight whitespace-nowrap text-white shadow-md backdrop-blur-md touch-none select-none ${
                      onChange
                        ? 'pointer-events-auto cursor-grab active:cursor-grabbing'
                        : 'pointer-events-none'
                    } ${
                      dragState?.target === 'creator_tag'
                        ? 'transition-none ring-1 ring-white/80'
                        : 'transition-all duration-150'
                    }`}
                  >
                    {creatorBaseName}
                  </div>
                );
              })()}

              {/* Subtle Top & Bottom Scrim inside Video for Legible Overlays */}
              <div
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 z-10 bg-gradient-to-b from-black/30 via-transparent to-black/45"
              />

              {/* Dark Bottom Vignette / Gradient Overlay */}
              {needsVignette && (
                <div
                  data-testid="preview-vignette"
                  className="pointer-events-none absolute inset-x-0 bottom-0 z-20 h-[42%] bg-gradient-to-t from-black/85 via-black/45 to-transparent"
                />
              )}

              {/* ClipForge Branding Watermark Pill (Draggable -> Custom Position) */}
              {branding.enabled && effectiveWmPos !== 'none' && (() => {
                const wmBgOp = clamp(branding.watermark_bg_opacity ?? 0.78, 0, 1);
                return (
                <div
                  data-testid="preview-watermark"
                  onPointerDown={handleWatermarkPointerDown}
                  style={{
                    ...watermarkStyle,
                    backgroundColor: `rgba(0, 0, 0, ${wmBgOp})`,
                    borderColor: wmBgOp > 0.01 ? `rgba(255, 255, 255, ${0.25 * wmBgOp})` : 'transparent',
                    boxShadow: wmBgOp > 0.01 ? undefined : 'none',
                    backdropFilter: wmBgOp > 0.01 ? undefined : 'none',
                    textShadow: '0 1px 3px rgba(0, 0, 0, 0.85)',
                    touchAction: 'none',
                  }}
                  title="Drag to reposition watermark pill"
                  className={`absolute z-30 flex items-center gap-1.5 rounded-full border px-2.5 py-1 shadow-md backdrop-blur-md touch-none select-none ${
                    onChange ? 'pointer-events-auto cursor-grab active:cursor-grabbing' : 'pointer-events-none'
                  } ${dragState?.target === 'watermark' ? 'transition-none ring-1 ring-white/80' : 'transition-all duration-150'}`}
                >
                  {hasCustomLogo && branding.show_logo_in_watermark ? (
                    <img
                      src={branding.logo_data_url}
                      alt="Brand logo"
                      data-testid="preview-watermark-logo"
                      style={{
                        width: `${wmLogoPx}px`,
                        height: `${wmLogoPx}px`,
                        opacity: branding.watermark_opacity,
                      }}
                      className={`shrink-0 ${logoShapeClass}`}
                    />
                  ) : (
                    <span
                      style={{ opacity: branding.watermark_opacity }}
                      className="h-2 w-2 rotate-45 bg-white"
                    />
                  )}
                  <span
                    style={{ opacity: branding.watermark_opacity }}
                    className="text-[10px] font-bold tracking-tight whitespace-nowrap text-white"
                  >
                    {branding.brand_text || config.brand_name || 'ClipForge'}
                  </span>
                </div>
                );
              })()}

              {/* Vertical Center-Snap Magnetic Guide Line during Subtitles Drag */}
              <AnimatePresence>
                {dragState?.target === 'subtitles' && isCenterSnapped && (
                  <motion.div
                    key={`snap-guide-${snapPulseSeq}`}
                    aria-hidden="true"
                    initial={prefersReduced ? { opacity: 1 } : { opacity: 0.35, scaleY: 0.9 }}
                    animate={{ opacity: 1, scaleY: 1 }}
                    exit={{ opacity: 0 }}
                    transition={{ duration: 0.14, ease: [0.22, 1, 0.36, 1] }}
                    className="pointer-events-none absolute inset-y-0 left-1/2 z-25 w-px -translate-x-1/2 bg-white/75 shadow-[0_0_12px_rgba(255,255,255,0.65)]"
                  />
                )}
              </AnimatePresence>

              {/* Live Subtitles Overlay (Draggable -> Custom X/Y with Center Snap) */}
              {subtitles.enabled && (
                <div
                  data-testid="preview-subtitles"
                  onPointerDown={handleSubtitlesPointerDown}
                  style={{
                    left: `${subXPct}%`,
                    top: `${subYPct}%`,
                    transform: 'translate(-50%, -50%)',
                    width: 'max-content',
                    maxWidth: '92%',
                    touchAction: 'none',
                  }}
                  title="Drag captions anywhere inside the 9:16 frame"
                  className={`absolute z-30 flex justify-center text-center touch-none select-none ${
                    onChange
                      ? 'pointer-events-auto cursor-grab active:cursor-grabbing'
                      : 'pointer-events-none'
                  }`}
                >
                  <motion.div
                    key={snapPulseSeq > 0 ? `snap-pulse-${snapPulseSeq}` : 'snap-idle'}
                    animate={
                      snapPulseSeq > 0 && isCenterSnapped && !prefersReduced
                        ? { scale: [1, 1.05, 1] }
                        : { scale: 1 }
                    }
                    transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
                  >
                  <div
                    key={`${lineKey}-${subtitles.animation}`}
                    className={`cf-caption-crisp relative inline-flex max-w-full flex-wrap items-center justify-center gap-x-1.5 gap-y-0.5 leading-tight ${animClass} ${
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
                  </motion.div>
                </div>
              )}

              {/* Shorts Safe-Zone HUD Guides */}
              {showSafeZones && (
                <div className="pointer-events-none absolute inset-0 z-25">
                  <div className="absolute inset-0 px-[5%] pt-[9.5%] pb-[16.5%]">
                    <div className="h-full w-full border border-dashed border-white/35" />
                  </div>
                  <div className="absolute right-2 bottom-[17%] flex flex-col items-center gap-2 opacity-45">
                    <div className="h-5 w-5 rounded-full border border-white/50 bg-black/40" />
                    <div className="h-5 w-5 rounded-full border border-white/50 bg-black/40" />
                    <div className="h-5 w-5 rounded-full border border-white/50 bg-black/40" />
                  </div>
                  <div className="absolute right-10 bottom-2.5 left-3 space-y-1 opacity-55">
                    <div className="text-[9px] font-semibold text-white/90">
                      @{activeChannel.replace(/\s+/g, '')} • #{config.brand_name || 'ClipForge'}
                    </div>
                    <div className="h-1.5 w-28 rounded-full bg-white/30" />
                  </div>
                </div>
              )}

              {/* Active Background Music Pill Badge */}
              {musicBadgeText && (
                <div
                  data-testid="preview-music-badge"
                  className="pointer-events-none absolute bottom-8 left-2.5 z-30 inline-flex max-w-[82%] items-center gap-1.5 rounded-full border border-white/20 bg-black/75 px-2.5 py-1 text-[10px] font-medium text-white shadow-md backdrop-blur-md"
                >
                  <Music className="h-3 w-3 shrink-0 text-white" />
                  <span className="truncate">{musicBadgeText}</span>
                </div>
              )}
            </div>
          )}
        </div>
        </div>
      </div>

      {/* Compact macOS-style Frosted Glass Playback Pill */}
      <div
        data-testid="preview-scrubber"
        className="cf-glass-panel relative z-10 flex w-full max-w-[300px] shrink-0 items-center gap-2.5 rounded-full px-2.5 py-1.5"
      >
        <motion.button
          type="button"
          whileTap={!prefersReduced ? { scale: 0.9 } : undefined}
          transition={TACTILE_PRESS_SPRING}
          onClick={() => setIsPlaying((p) => !p)}
          title={isPlaying ? 'Pause caption preview' : 'Play caption preview'}
          aria-label={isPlaying ? 'Pause caption preview' : 'Play caption preview'}
          className="flex h-7 w-7 shrink-0 cursor-pointer items-center justify-center rounded-full bg-primary text-primary-foreground transition-opacity hover:opacity-90"
        >
          <AnimatePresence mode="wait" initial={false}>
            {isPlaying ? (
              <motion.span
                key="pause"
                initial={prefersReduced ? { opacity: 0 } : { opacity: 0, scale: 0.65, filter: 'blur(2px)' }}
                animate={{ opacity: 1, scale: 1, filter: 'blur(0px)' }}
                exit={prefersReduced ? { opacity: 0 } : { opacity: 0, scale: 0.65, filter: 'blur(2px)' }}
                transition={{ duration: 0.14, ease: [0.22, 1, 0.36, 1] }}
                className="inline-flex items-center justify-center"
              >
                <Pause className="h-3.5 w-3.5" />
              </motion.span>
            ) : (
              <motion.span
                key="play"
                initial={prefersReduced ? { opacity: 0 } : { opacity: 0, scale: 0.65, filter: 'blur(2px)' }}
                animate={{ opacity: 1, scale: 1, filter: 'blur(0px)' }}
                exit={prefersReduced ? { opacity: 0 } : { opacity: 0, scale: 0.65, filter: 'blur(2px)' }}
                transition={{ duration: 0.14, ease: [0.22, 1, 0.36, 1] }}
                className="inline-flex items-center justify-center"
              >
                <Play className="h-3.5 w-3.5 translate-x-[1px]" />
              </motion.span>
            )}
          </AnimatePresence>
        </motion.button>

        <div className="flex flex-1 items-center gap-2.5">
          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-accent">
            <div
              style={{ width: `${scrubProgressPct}%` }}
              className="h-full rounded-full bg-primary transition-all duration-300"
            />
          </div>
          <span className="shrink-0 font-mono text-[11px] tabular-nums text-[var(--cf-text-secondary)]">
            <RollingNumber value={`0:${String(simulatedSecond).padStart(2, '0')}`} />
          </span>
        </div>
      </div>

      {/* Slim Monochrome Telemetry Line */}
      <p
        data-testid="preview-telemetry"
        className="relative z-10 w-full max-w-[310px] shrink-0 truncate text-center font-mono text-[10.5px] leading-[14px] tabular-nums text-muted-foreground"
      >
        {editor.target_width}×{editor.target_height} @ {editor.fps}fps · {subtitles.font} ·{' '}
        {facecamModeLabel}
      </p>

      {wmFlipped && branding.enabled && (
        <div className="cf-recessed-surface relative z-10 max-w-[300px] shrink-0 truncate rounded-full px-2.5 py-0.5 text-center text-[10px] text-[var(--cf-text-secondary)]">
          Watermark auto-flipped to <code>{effectiveWmPos}</code> to clear PiP facecam
        </div>
      )}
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
      </svg>
    </div>
  );
}

function SimulatedFacecam() {
  return (
    <div className="relative flex h-full w-full items-center justify-center overflow-hidden bg-gradient-to-b from-[#1f2937] via-[#172030] to-[#0f172a]">
      {/* Studio RGB rim lights */}
      <div className="absolute -top-4 -left-4 h-20 w-20 rounded-full bg-purple-500/35 blur-xl" />
      <div className="absolute -right-4 -bottom-4 h-20 w-20 rounded-full bg-amber-400/30 blur-xl" />
      <svg viewBox="0 0 120 120" className="relative z-10 h-[82%] w-[82%]">
        <path
          d="M24 114 C24 85 40 74 60 74 C80 74 96 85 96 114 Z"
          fill="#334155"
        />
        <circle cx="60" cy="48" r="21" fill="#eab38f" />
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
        <circle cx="52" cy="49" r="2.2" fill="#0f172a" />
        <circle cx="68" cy="49" r="2.2" fill="#0f172a" />
        <ellipse cx="60" cy="59" rx="4.5" ry="3.5" fill="#7f1d1d" />
      </svg>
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
