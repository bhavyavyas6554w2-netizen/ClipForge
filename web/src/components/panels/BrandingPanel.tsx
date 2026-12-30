import { useEffect, useRef, useState, type ChangeEvent, type DragEvent } from 'react';
import { ImagePlus, Replace, Trash2 } from 'lucide-react';
import {
  CREATOR_TAG_POSITIONS,
  LOGO_SHAPES,
  WATERMARK_POSITIONS,
} from '../../data/presets';
import type {
  BrandLogoShape,
  ClipForgeConfig,
  CreatorTagPosition,
  WatermarkPosition,
} from '../../types/config';
import { resolveCreatorTagNormXY } from '../../utils/configSchema';
import { CircularSelectButton } from '../ui/CircularSelectButton';
import { ShakeContainer, TactileButton } from '../ui/MotionPrimitives';
import { StudioSelect } from '../ui/StudioSelect';
import {
  FieldLabel,
  PanelHeader,
  SliderField,
  StudioCard,
  ToggleSwitch,
} from '../ui/StudioControls';

const MAX_LOGO_TARGET_DIM = 256;
const MAX_LOGO_DATA_URL_BYTES = 150 * 1024;
const MAX_LOGO_UPLOAD_FILE_BYTES = 10 * 1024 * 1024;
const ACCEPTED_LOGO_TYPES = new Set(['image/png', 'image/webp', 'image/jpeg', 'image/jpg']);

async function hasValidImageMagicBytes(file: File): Promise<boolean> {
  if (file.size < 8) return false;
  const headerBuf = await file.slice(0, 16).arrayBuffer();
  const bytes = new Uint8Array(headerBuf);
  // PNG: 89 50 4E 47 0D 0A 1A 0A
  const isPng =
    bytes[0] === 0x89 &&
    bytes[1] === 0x50 &&
    bytes[2] === 0x4e &&
    bytes[3] === 0x47 &&
    bytes[4] === 0x0d &&
    bytes[5] === 0x0a &&
    bytes[6] === 0x1a &&
    bytes[7] === 0x0a;
  // JPEG: FF D8 FF
  const isJpeg = bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff;
  // WebP: RIFF....WEBP
  const isWebp =
    bytes.length >= 12 &&
    bytes[0] === 0x52 &&
    bytes[1] === 0x49 &&
    bytes[2] === 0x46 &&
    bytes[3] === 0x46 &&
    bytes[8] === 0x57 &&
    bytes[9] === 0x45 &&
    bytes[10] === 0x42 &&
    bytes[11] === 0x50;
  return isPng || isJpeg || isWebp;
}

async function optimizeLogoFileToPngDataUrl(file: File): Promise<string> {
  if (file.size <= 0) {
    throw new Error('Uploaded image file is empty (0 bytes).');
  }
  if (file.size > MAX_LOGO_UPLOAD_FILE_BYTES) {
    throw new Error('Image file exceeds 10 MB upload limit.');
  }
  const mime = (file.type || '').toLowerCase();
  const extOk = /\.(png|webp|jpe?g)$/i.test(file.name);
  if ((mime && !ACCEPTED_LOGO_TYPES.has(mime)) || (!mime && !extOk)) {
    throw new Error('Please upload a PNG, WebP, or JPEG image.');
  }
  if (!(await hasValidImageMagicBytes(file))) {
    throw new Error('File content is not a valid PNG, WebP, or JPEG image.');
  }

  const objectUrl = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error('Could not decode uploaded image file.'));
      el.src = objectUrl;
    });

    const srcW = img.naturalWidth || img.width;
    const srcH = img.naturalHeight || img.height;
    if (!Number.isFinite(srcW) || !Number.isFinite(srcH) || srcW <= 0 || srcH <= 0) {
      throw new Error('Uploaded image has empty (0x0) dimensions.');
    }
    const candidates = [MAX_LOGO_TARGET_DIM, 192, 128, 96];

    for (const maxDim of candidates) {
      const ratio = Math.min(1, maxDim / Math.max(srcW, srcH));
      const outW = Math.max(1, Math.round(srcW * ratio));
      const outH = Math.max(1, Math.round(srcH * ratio));
      const canvas = document.createElement('canvas');
      canvas.width = outW;
      canvas.height = outH;
      const ctx = canvas.getContext('2d');
      if (!ctx) {
        throw new Error('HTML5 Canvas 2D context is unavailable.');
      }
      ctx.clearRect(0, 0, outW, outH);
      ctx.imageSmoothingEnabled = true;
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(img, 0, 0, outW, outH);
      const dataUrl = canvas.toDataURL('image/png');
      if (dataUrl.length <= MAX_LOGO_DATA_URL_BYTES) {
        return dataUrl;
      }
    }

    throw new Error('Optimized logo still exceeds 150 KB; try a simpler or smaller image.');
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

interface BrandingPanelProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
}

function clamp(v: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, v));
}

export function BrandingPanel({ config, onChange }: BrandingPanelProps) {
  const { editor } = config;
  const { branding, facecam } = editor;
  const logoInputRef = useRef<HTMLInputElement>(null);
  const logoBusyRef = useRef(false);
  const logoSeqRef = useRef(0);
  const mountedRef = useRef(true);
  const [logoDragActive, setLogoDragActive] = useState(false);
  const [logoError, setLogoError] = useState<string | null>(null);
  const [logoErrorShake, setLogoErrorShake] = useState(0);
  const [logoOptimizing, setLogoOptimizing] = useState(false);
  const [widthDraft, setWidthDraft] = useState<string | null>(null);
  const [heightDraft, setHeightDraft] = useState<string | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const targetW = editor.target_width || 1080;
  const targetH = editor.target_height || 1920;

  const activePreset = WATERMARK_POSITIONS.find((p) => p.id === branding.watermark_position);
  const wmXPercent =
    branding.watermark_position === 'custom'
      ? clamp(branding.watermark_x_percent ?? 14, 0, 100)
      : (activePreset?.xPercent ?? 14);
  const wmYPercent =
    branding.watermark_position === 'custom'
      ? clamp(branding.watermark_y_percent ?? 8, 0, 100)
      : (activePreset?.yPercent ?? 8);

  const wmXPixels = Math.round((wmXPercent / 100) * targetW);
  const wmYPixels = Math.round((wmYPercent / 100) * targetH);
  const isHidden = branding.watermark_position === 'none';

  const updateBranding = (patch: Partial<typeof branding>) => {
    onChange((prev) => ({
      ...prev,
      editor: {
        ...prev.editor,
        branding: { ...prev.editor.branding, ...patch },
      },
    }));
  };

  const updateFacecam = (patch: Partial<typeof facecam>) => {
    onChange((prev) => ({
      ...prev,
      editor: {
        ...prev.editor,
        facecam: { ...prev.editor.facecam, ...patch },
      },
    }));
  };

  const updateEditor = (patch: Partial<typeof editor>) => {
    onChange((prev) => ({
      ...prev,
      editor: { ...prev.editor, ...patch },
    }));
  };

  const handleSelectPosition = (pos: WatermarkPosition) => {
    if (pos === 'custom') {
      updateBranding({
        watermark_position: 'custom',
        watermark_x_percent: wmXPercent,
        watermark_y_percent: wmYPercent,
      });
      return;
    }
    const presetMeta = WATERMARK_POSITIONS.find((p) => p.id === pos);
    updateBranding({
      watermark_position: pos,
      watermark_x_percent: presetMeta?.xPercent ?? wmXPercent,
      watermark_y_percent: presetMeta?.yPercent ?? wmYPercent,
    });
  };

  const handleProcessLogoFile = async (file: File) => {
    if (logoBusyRef.current) return;
    logoBusyRef.current = true;
    const seq = ++logoSeqRef.current;
    setLogoError(null);
    setLogoOptimizing(true);
    try {
      const optimized = await optimizeLogoFileToPngDataUrl(file);
      if (!mountedRef.current || seq !== logoSeqRef.current) return;
      updateBranding({ logo_data_url: optimized });
    } catch (err) {
      if (!mountedRef.current || seq !== logoSeqRef.current) return;
      setLogoError(err instanceof Error ? err.message : 'Failed to process logo.');
      setLogoErrorShake((s) => s + 1);
    } finally {
      logoBusyRef.current = false;
      if (mountedRef.current && seq === logoSeqRef.current) {
        setLogoOptimizing(false);
      }
    }
  };

  const handleLogoFileChange = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || logoBusyRef.current) return;
    await handleProcessLogoFile(file);
  };

  const handleLogoDrop = async (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setLogoDragActive(false);
    const file = e.dataTransfer.files?.[0];
    if (!file || logoBusyRef.current) return;
    await handleProcessLogoFile(file);
  };

  const logoSizeKb = branding.logo_data_url
    ? Math.max(1, Math.round((branding.logo_data_url.length * 3) / 4 / 1024))
    : 0;
  const hasLogo = Boolean(branding.logo_data_url);
  const previewShapeClass =
    branding.logo_shape === 'circle'
      ? 'rounded-full object-cover'
      : branding.logo_shape === 'rounded'
        ? 'rounded-lg object-contain'
        : 'rounded-none object-contain';

  return (
    <div className="space-y-5">
      <PanelHeader
        title="Branding"
        description="Watermark pill, dynamic creator name tag, 9:16 outro end card, and libx264 encoding parameters."
        rightSlot={
          <ToggleSwitch
            id="branding-enabled"
            checked={branding.enabled}
            onChange={(enabled) => updateBranding({ enabled })}
            label="Enable Branding"
          />
        }
      />

      <div className={!branding.enabled ? 'pointer-events-none space-y-5 opacity-45' : 'space-y-5'}>
        {/* Card 0: Custom Brand Logo Upload */}
        <StudioCard
          title="Brand Logo Upload"
          description="Replaces the default diamond badge in the watermark pill and 2-second end card."
          badge={hasLogo ? `PNG · ~${logoSizeKb} KB` : 'Default Diamond'}
        >
          <input
            ref={logoInputRef}
            type="file"
            accept="image/png,image/webp,image/jpeg"
            aria-label="Upload brand logo image"
            data-testid="brand-logo-file-input"
            onChange={(e) => void handleLogoFileChange(e)}
            className="hidden"
          />

          <div className="space-y-5">
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setLogoDragActive(true);
              }}
              onDragLeave={() => setLogoDragActive(false)}
              onDrop={(e) => void handleLogoDrop(e)}
              className={`cf-recessed-surface flex flex-col items-start justify-between gap-4 rounded-2xl border border-dashed p-4 transition-colors sm:flex-row sm:items-center ${
                logoDragActive
                  ? 'border-[var(--cf-outline-strong)] bg-accent/90'
                  : 'border-border'
              }`}
            >
              <div className="flex min-w-0 items-center gap-3.5">
                <div className="flex h-14 w-14 shrink-0 items-center justify-center overflow-hidden rounded-xl border border-border bg-[#0A0A0A]">
                  {hasLogo ? (
                    <img
                      src={branding.logo_data_url}
                      alt="Uploaded brand logo preview"
                      data-testid="brand-logo-thumbnail"
                      className={`h-11 w-11 ${previewShapeClass}`}
                    />
                  ) : (
                    <div className="h-4 w-4 rotate-45 bg-white shadow-[0_0_10px_rgba(255,255,255,0.45)]" />
                  )}
                </div>
                <div className="min-w-0 space-y-0.5">
                  <div className="text-xs font-semibold text-foreground">
                    {logoOptimizing
                      ? 'Optimizing logo to 256×256 RGBA PNG...'
                      : hasLogo
                        ? 'Custom Brand Logo Active'
                        : 'Drop PNG / WebP / JPEG logo here'}
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    Transparent PNG recommended. Auto-downscaled to max 256×256 PNG inside{' '}
                    <code className="font-mono text-foreground">config.json</code>.
                  </p>
                </div>
              </div>

              <div className="flex shrink-0 flex-wrap items-center gap-2">
                <TactileButton
                  type="button"
                  data-testid="brand-logo-upload-btn"
                  spotlight
                  disabled={logoOptimizing}
                  onClick={() => logoInputRef.current?.click()}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground shadow-sm transition-opacity hover:opacity-90 disabled:opacity-50"
                >
                  {hasLogo ? <Replace className="h-3.5 w-3.5" /> : <ImagePlus className="h-3.5 w-3.5" />}
                  <span>{hasLogo ? 'Replace' : 'Upload Logo'}</span>
                </TactileButton>
                {hasLogo && (
                  <TactileButton
                    type="button"
                    data-testid="brand-logo-remove-btn"
                    onClick={() => {
                      logoSeqRef.current += 1;
                      logoBusyRef.current = false;
                      setLogoOptimizing(false);
                      updateBranding({ logo_data_url: '', logo_path: '' });
                      setLogoError(null);
                    }}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    <span>Remove</span>
                  </TactileButton>
                )}
              </div>
            </div>

            {logoError && (
              <ShakeContainer shakeKey={logoErrorShake}>
                <p role="alert" className="text-xs font-medium text-foreground">
                  {logoError}
                </p>
              </ShakeContainer>
            )}

            <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
              <div className="space-y-2">
                <FieldLabel hint="Mask applied in preview & FFmpeg">Logo Shape</FieldLabel>
                <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Logo Shape">
                  {LOGO_SHAPES.map((shape) => {
                    const selected = branding.logo_shape === shape.id;
                    return (
                      <CircularSelectButton
                        key={shape.id}
                        selected={selected}
                        data-testid={`logo-shape-${shape.id}`}
                        onClick={() => updateBranding({ logo_shape: shape.id as BrandLogoShape })}
                        className={`cursor-pointer rounded-full border px-3.5 py-1.5 text-xs font-medium transition-[border-color,box-shadow,color] duration-200 ${
                          selected
                            ? 'border-primary text-primary-foreground shadow-[0_0_16px_rgba(255,255,255,0.14)]'
                            : 'border-border bg-accent text-[var(--cf-text-secondary)] hover:border-[var(--cf-outline-strong)] hover:text-foreground'
                        }`}
                      >
                        {shape.label}
                      </CircularSelectButton>
                    );
                  })}
                </div>
              </div>

              <SliderField
                id="branding-logo-size"
                label="Logo Badge Size"
                value={branding.logo_size}
                min={16}
                max={56}
                step={2}
                displayValue={`${branding.logo_size}px`}
                hint="Scaled proportionally on End Card"
                onChange={(logo_size) => updateBranding({ logo_size })}
              />
            </div>

            <div className="grid grid-cols-1 gap-4 border-t border-border pt-4 sm:grid-cols-2">
              <div className="cf-recessed-surface rounded-2xl p-3.5">
                <ToggleSwitch
                  id="branding-show-logo-watermark"
                  checked={branding.show_logo_in_watermark}
                  onChange={(show_logo_in_watermark) => updateBranding({ show_logo_in_watermark })}
                  label="Show in Watermark"
                  description="Render logo beside brand name inside watermark pill."
                />
              </div>
              <div className="cf-recessed-surface rounded-2xl p-3.5">
                <ToggleSwitch
                  id="branding-show-logo-endcard"
                  checked={branding.show_logo_in_end_card}
                  onChange={(show_logo_in_end_card) => updateBranding({ show_logo_in_end_card })}
                  label="Show in End Card"
                  description="Render crisp logo above brand name on outro card."
                />
              </div>
            </div>
          </div>
        </StudioCard>

        {/* Card 1: Watermark Pill Overlay */}
        <StudioCard
          title="Watermark Pill Overlay"
          badge={branding.enabled ? branding.brand_text : 'Disabled'}
        >
          <div className="space-y-5">
            {/* Row 1: Global Brand Name + Display Text */}
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <FieldLabel htmlFor="top-brand-name" hint="Top-level brand_name">
                  Channel / Brand Name
                </FieldLabel>
                <input
                  id="top-brand-name"
                  type="text"
                  value={config.brand_name}
                  onChange={(e) => {
                    const val = e.target.value;
                    onChange((prev) => ({
                      ...prev,
                      brand_name: val,
                      editor: {
                        ...prev.editor,
                        branding: {
                          ...prev.editor.branding,
                          brand_text:
                            prev.editor.branding.brand_text === prev.brand_name
                              ? val
                              : prev.editor.branding.brand_text,
                        },
                      },
                    }));
                  }}
                  className="w-full rounded-full border border-border bg-accent px-4 py-2 text-xs font-medium text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                />
              </div>

              <div>
                <FieldLabel htmlFor="branding-brand-text" hint="Watermark & End Card Title">
                  Watermark Display Text
                </FieldLabel>
                <input
                  id="branding-brand-text"
                  type="text"
                  value={branding.brand_text}
                  onChange={(e) => updateBranding({ brand_text: e.target.value })}
                  className="w-full rounded-full border border-border bg-accent px-4 py-2 text-xs font-medium text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                />
              </div>
            </div>

            {/* Row 2: Quick Position Preset Pills */}
            <div className="space-y-2">
              <FieldLabel hint="Corner presets auto-flip around PiP facecam">
                Watermark Position Presets
              </FieldLabel>
              <div
                className="flex flex-wrap gap-2"
                role="radiogroup"
                aria-label="Watermark Position"
              >
                {WATERMARK_POSITIONS.map((pos) => {
                  const selected = branding.watermark_position === pos.id;
                  return (
                    <CircularSelectButton
                      key={pos.id}
                      selected={selected}
                      data-testid={`watermark-pos-${pos.id}`}
                      onClick={() => handleSelectPosition(pos.id)}
                      className={`cursor-pointer rounded-full border px-3.5 py-1.5 text-xs font-medium transition-[border-color,box-shadow,color] duration-200 ${
                        selected
                          ? 'border-primary text-primary-foreground shadow-[0_0_16px_rgba(255,255,255,0.14)]'
                          : 'border-border bg-accent text-[var(--cf-text-secondary)] hover:border-[var(--cf-outline-strong)] hover:text-foreground'
                      }`}
                    >
                      {pos.label}
                    </CircularSelectButton>
                  );
                })}
              </div>
            </div>

            {/* Row 3: Free X / Y Position Sliders */}
            <div
              className={`cf-recessed-surface space-y-3 rounded-2xl p-4 transition-opacity ${
                isHidden ? 'pointer-events-none opacity-45' : ''
              }`}
            >
              <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
                <SliderField
                  id="branding-wm-x"
                  label="Horizontal Position (X)"
                  value={wmXPercent}
                  min={0}
                  max={100}
                  step={0.5}
                  displayValue={`${wmXPixels}px · ${Math.round(wmXPercent)}%`}
                  disabled={isHidden}
                  onChange={(nextX) =>
                    updateBranding({
                      watermark_position: 'custom',
                      watermark_x_percent: nextX,
                      watermark_y_percent: wmYPercent,
                    })
                  }
                />

                <SliderField
                  id="branding-wm-y"
                  label="Vertical Position (Y)"
                  value={wmYPercent}
                  min={0}
                  max={100}
                  step={0.5}
                  displayValue={`${wmYPixels}px · ${Math.round(wmYPercent)}%`}
                  disabled={isHidden}
                  onChange={(nextY) =>
                    updateBranding({
                      watermark_position: 'custom',
                      watermark_x_percent: wmXPercent,
                      watermark_y_percent: nextY,
                    })
                  }
                />
              </div>
              <p className="text-[11px] text-muted-foreground">
                Drag the watermark pill directly inside the 9:16 preview or fine-tune custom coordinates here.
              </p>
            </div>

            {/* Row 4: Overall & Background Banner Opacity */}
            <div className="grid grid-cols-1 gap-5 border-t border-border pt-3 sm:grid-cols-2">
              <SliderField
                id="branding-wm-opacity"
                label="Watermark Opacity"
                value={branding.watermark_opacity}
                min={0.15}
                max={1.0}
                step={0.02}
                displayValue={`${Math.round(branding.watermark_opacity * 100)}%`}
                disabled={isHidden}
                onChange={(watermark_opacity) => updateBranding({ watermark_opacity })}
              />
              <SliderField
                id="branding-wm-bg-opacity"
                label="Banner Background Opacity"
                value={branding.watermark_bg_opacity}
                min={0.0}
                max={1.0}
                step={0.01}
                displayValue={`${Math.round(branding.watermark_bg_opacity * 100)}%`}
                disabled={isHidden}
                onChange={(watermark_bg_opacity) => updateBranding({ watermark_bg_opacity })}
              />
            </div>
          </div>
        </StudioCard>

        {/* Card 2: 9:16 Outro End Card */}
        <StudioCard
          title="9:16 Outro End Card"
          description="Switch preview to 'End Card' above the phone bezel to inspect the rendered frame."
          rightSlot={
            <ToggleSwitch
              id="branding-end-card-enabled"
              checked={branding.end_card_enabled}
              onChange={(end_card_enabled) => updateBranding({ end_card_enabled })}
              label="Enable End Card"
            />
          }
        >
          <div
            className={`grid grid-cols-1 gap-5 sm:grid-cols-2 ${
              !branding.end_card_enabled ? 'pointer-events-none opacity-45' : ''
            }`}
          >
            <div>
              <FieldLabel htmlFor="branding-end-card-subtitle">
                End Card Call-to-Action
              </FieldLabel>
              <input
                id="branding-end-card-subtitle"
                type="text"
                value={branding.end_card_subtitle}
                onChange={(e) => updateBranding({ end_card_subtitle: e.target.value })}
                className="w-full rounded-full border border-border bg-accent px-4 py-2 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>

            <SliderField
              id="branding-end-card-seconds"
              label="Outro Duration"
              value={branding.end_card_seconds}
              min={0.5}
              max={5.0}
              step={0.1}
              displayValue={`${branding.end_card_seconds.toFixed(1)}s`}
              onChange={(end_card_seconds) => updateBranding({ end_card_seconds })}
            />
          </div>
        </StudioCard>
      </div>

      {/* Card 2b: Dynamic Creator Name Tag (All 6 Facecam Layouts) */}
      <StudioCard
        title="Creator Name Tag"
        description="Displays the clean base creator name across all 6 facecam layouts (strips @ and suffixes like Gaming/Vlogs/Live)."
        rightSlot={
          <ToggleSwitch
            id="creator-tag-enabled"
            checked={facecam.creator_tag_enabled}
            onChange={(creator_tag_enabled) => updateFacecam({ creator_tag_enabled })}
            label="Show Creator Tag"
          />
        }
      >
        {(() => {
          const effTagXY = resolveCreatorTagNormXY(editor);
          const tagXPct = Math.round(effTagXY.x * 100);
          const tagYPct = Math.round(effTagXY.y * 100);
          const selectTagPos = (pos: CreatorTagPosition) => {
            const nextXY = resolveCreatorTagNormXY(editor, pos);
            updateFacecam({
              creator_tag_position: pos,
              creator_tag_x: Number(nextXY.x.toFixed(4)),
              creator_tag_y: Number(nextXY.y.toFixed(4)),
            });
          };
          return (
            <div
              className={
                !facecam.creator_tag_enabled
                  ? 'pointer-events-none space-y-4 opacity-45'
                  : 'space-y-4'
              }
            >
              {!facecam.enabled && (
                <p className="text-[11px] text-muted-foreground">
                  Facecam is currently disabled; enable Facecam to render the Creator Name Tag on clips.
                </p>
              )}
              <div className="space-y-2">
                <FieldLabel>Tag Position</FieldLabel>
                <div
                  className="flex flex-wrap gap-2"
                  role="radiogroup"
                  aria-label="Creator Tag Position"
                >
                  {CREATOR_TAG_POSITIONS.map((pos) => {
                    const selected = facecam.creator_tag_position === pos.id;
                    return (
                      <CircularSelectButton
                        key={pos.id}
                        selected={selected}
                        data-testid={`creator-tag-pos-${pos.id}`}
                        onClick={() => selectTagPos(pos.id)}
                        className={`cursor-pointer rounded-full border px-3.5 py-1.5 text-xs font-medium transition-[border-color,box-shadow,color] duration-200 ${
                          selected
                            ? 'border-primary text-primary-foreground shadow-[0_0_16px_rgba(255,255,255,0.14)]'
                            : 'border-border bg-accent text-[var(--cf-text-secondary)] hover:border-[var(--cf-outline-strong)] hover:text-foreground'
                        }`}
                      >
                        {pos.label}
                      </CircularSelectButton>
                    );
                  })}
                </div>
              </div>

              <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
                <SliderField
                  id="creator-tag-x"
                  label="Tag X Position"
                  value={tagXPct}
                  min={0}
                  max={100}
                  step={1}
                  displayValue={`${tagXPct}%`}
                  onChange={(pct) =>
                    updateFacecam({
                      creator_tag_position: 'custom',
                      creator_tag_x: Number((pct / 100).toFixed(4)),
                      creator_tag_y: Number(effTagXY.y.toFixed(4)),
                    })
                  }
                />
                <SliderField
                  id="creator-tag-y"
                  label="Tag Y Position"
                  value={tagYPct}
                  min={0}
                  max={100}
                  step={1}
                  displayValue={`${tagYPct}%`}
                  onChange={(pct) =>
                    updateFacecam({
                      creator_tag_position: 'custom',
                      creator_tag_x: Number(effTagXY.x.toFixed(4)),
                      creator_tag_y: Number((pct / 100).toFixed(4)),
                    })
                  }
                />
              </div>

              <div className="border-t border-border pt-3">
                <SliderField
                  id="creator-tag-bg-opacity"
                  label="Banner Background Opacity"
                  value={facecam.creator_tag_bg_opacity}
                  min={0.0}
                  max={1.0}
                  step={0.01}
                  displayValue={`${Math.round(facecam.creator_tag_bg_opacity * 100)}%`}
                  onChange={(creator_tag_bg_opacity) =>
                    updateFacecam({ creator_tag_bg_opacity })
                  }
                />
              </div>
            </div>
          );
        })()}
      </StudioCard>

      {/* Card 3: Output Render & Encoding Parameters */}
      <StudioCard
        title="Output Encoding"
        description="FFmpeg libx264 output resolution, frame rate, quality CRF, and Stage 2 directory."
        badge={`${editor.target_width}×${editor.target_height}`}
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <FieldLabel htmlFor="editor-width">Target Width (px)</FieldLabel>
            <input
              id="editor-width"
              type="number"
              min={64}
              max={2160}
              step={2}
              value={widthDraft ?? String(editor.target_width)}
              onChange={(e) => {
                const raw = e.target.value;
                setWidthDraft(raw);
                const parsed = Number(raw);
                if (Number.isFinite(parsed) && parsed >= 64 && parsed <= 2160) {
                  updateEditor({ target_width: Math.round(parsed) });
                }
              }}
              onBlur={() => {
                if (widthDraft !== null) {
                  const parsed = Number(widthDraft);
                  const next = Number.isFinite(parsed) ? clamp(Math.round(parsed), 64, 2160) : 1080;
                  updateEditor({ target_width: next });
                  setWidthDraft(null);
                }
              }}
              className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
            />
          </div>

          <div>
            <FieldLabel htmlFor="editor-height">Target Height (px)</FieldLabel>
            <input
              id="editor-height"
              type="number"
              min={64}
              max={3840}
              step={2}
              value={heightDraft ?? String(editor.target_height)}
              onChange={(e) => {
                const raw = e.target.value;
                setHeightDraft(raw);
                const parsed = Number(raw);
                if (Number.isFinite(parsed) && parsed >= 64 && parsed <= 3840) {
                  updateEditor({ target_height: Math.round(parsed) });
                }
              }}
              onBlur={() => {
                if (heightDraft !== null) {
                  const parsed = Number(heightDraft);
                  const next = Number.isFinite(parsed) ? clamp(Math.round(parsed), 64, 3840) : 1920;
                  updateEditor({ target_height: next });
                  setHeightDraft(null);
                }
              }}
              className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
            />
          </div>

          <div>
            <FieldLabel htmlFor="editor-fps">Frame Rate</FieldLabel>
            <StudioSelect<number>
              id="editor-fps"
              aria-label="Frame Rate"
              value={editor.fps}
              onChange={(fps) => updateEditor({ fps: Number(fps) })}
              options={[
                { value: 24, label: '24 fps (Cinematic)' },
                { value: 30, label: '30 fps (Shorts Default)' },
                { value: 60, label: '60 fps (High Motion)' },
              ]}
            />
          </div>

          <SliderField
            id="editor-crf"
            label="x264 CRF Quality"
            value={editor.video_crf}
            min={14}
            max={32}
            step={1}
            displayValue={`${editor.video_crf} crf`}
            hint="Lower = sharper output"
            onChange={(video_crf) => updateEditor({ video_crf })}
          />

          <div>
            <FieldLabel htmlFor="editor-preset">x264 Preset &amp; Audio</FieldLabel>
            <div className="grid grid-cols-2 gap-2">
              <StudioSelect
                id="editor-preset"
                aria-label="x264 Preset"
                size="sm"
                value={editor.video_preset}
                onChange={(video_preset) => updateEditor({ video_preset })}
                options={['ultrafast', 'superfast', 'veryfast', 'faster', 'fast', 'medium', 'slow'].map(
                  (p) => ({ value: p, label: p }),
                )}
              />
              <StudioSelect
                aria-label="Audio Bitrate"
                size="sm"
                value={editor.audio_bitrate}
                onChange={(audio_bitrate) => updateEditor({ audio_bitrate })}
                className="font-mono"
                options={[
                  { value: '128k', label: '128k' },
                  { value: '192k', label: '192k' },
                  { value: '256k', label: '256k' },
                ]}
              />
            </div>
          </div>

          <div>
            <FieldLabel htmlFor="editor-output-dir">Output Directory</FieldLabel>
            <input
              id="editor-output-dir"
              type="text"
              value={editor.output_dir}
              onChange={(e) => updateEditor({ output_dir: e.target.value })}
              className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
            />
          </div>
        </div>
      </StudioCard>
    </div>
  );
}
