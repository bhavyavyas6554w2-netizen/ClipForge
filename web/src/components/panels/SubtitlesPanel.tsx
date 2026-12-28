import {
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import { motion } from 'framer-motion';
import { Check, Pipette } from 'lucide-react';
import {
  FONT_PRESETS,
  SUBTITLE_ANIMATIONS,
  SUBTITLE_FILTERS,
  SUBTITLE_POSITIONS,
  SUBTITLE_WEIGHTS,
  type FontPresetMeta,
} from '../../data/presets';
import type {
  ClipForgeConfig,
  ProfanityFilterMode,
  SubtitlePosition,
  SubtitleWeight,
} from '../../types/config';
import { TACTILE_TAP } from '../../utils/motion';
import { SegmentedControl } from '../ui/SegmentedControl';
import {
  FieldLabel,
  FrostedModal,
  PanelHeader,
  SliderField,
  StudioCard,
  ToggleSwitch,
} from '../ui/StudioControls';

interface SubtitlesPanelProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
}

const QUICK_COLOR_SWATCHES = [
  '#FFFFFF',
  '#FFE600',
  '#38BDF8',
  '#4ADE80',
  '#FB7185',
  '#F97316',
  '#A855F7',
  '#000000',
];

const FONT_CATEGORIES = [
  'All',
  'Geometric',
  'Display',
  'Condensed',
  'Comic',
  'Editorial',
  'Mono',
] as const;

function clamp(v: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, v));
}

function normalizeHex(input: string): string | null {
  const cleaned = input.trim().replace(/^#/, '');
  if (/^[0-9a-fA-F]{6}$/.test(cleaned)) {
    return `#${cleaned.toUpperCase()}`;
  }
  if (/^[0-9a-fA-F]{3}$/.test(cleaned)) {
    return `#${cleaned
      .split('')
      .map((c) => c + c)
      .join('')
      .toUpperCase()}`;
  }
  return null;
}

function hexToRgb(hex: string): { r: number; g: number; b: number } {
  const valid = normalizeHex(hex) ?? '#FFFFFF';
  return {
    r: parseInt(valid.slice(1, 3), 16),
    g: parseInt(valid.slice(3, 5), 16),
    b: parseInt(valid.slice(5, 7), 16),
  };
}

function rgbToHex(r: number, g: number, b: number): string {
  return (
    '#' +
    [r, g, b]
      .map((n) => clamp(Math.round(n), 0, 255).toString(16).padStart(2, '0'))
      .join('')
      .toUpperCase()
  );
}

function rgbToHsv(r: number, g: number, b: number): { h: number; s: number; v: number } {
  const rn = r / 255;
  const gn = g / 255;
  const bn = b / 255;
  const max = Math.max(rn, gn, bn);
  const min = Math.min(rn, gn, bn);
  const d = max - min;
  let h = 0;
  if (d !== 0) {
    if (max === rn) h = ((gn - bn) / d) % 6;
    else if (max === gn) h = (bn - rn) / d + 2;
    else h = (rn - gn) / d + 4;
    h *= 60;
    if (h < 0) h += 360;
  }
  const s = max === 0 ? 0 : d / max;
  return { h, s, v: max };
}

function hsvToRgb(h: number, s: number, v: number): { r: number; g: number; b: number } {
  const c = v * s;
  const x = c * (1 - Math.abs(((h / 60) % 2) - 1));
  const m = v - c;
  let rp = 0;
  let gp = 0;
  let bp = 0;
  if (h < 60) [rp, gp, bp] = [c, x, 0];
  else if (h < 120) [rp, gp, bp] = [x, c, 0];
  else if (h < 180) [rp, gp, bp] = [0, c, x];
  else if (h < 240) [rp, gp, bp] = [0, x, c];
  else if (h < 300) [rp, gp, bp] = [x, 0, c];
  else [rp, gp, bp] = [c, 0, x];
  return {
    r: Math.round((rp + m) * 255),
    g: Math.round((gp + m) * 255),
    b: Math.round((bp + m) * 255),
  };
}

function pickInlineItems<T>(all: T[], isSelected: (item: T) => boolean, limit = 6): T[] {
  const head = all.slice(0, limit);
  if (head.some(isSelected)) return head;
  const active = all.find(isSelected);
  if (!active || head.length === 0) return head;
  return [...head.slice(0, limit - 1), active];
}

export function SubtitlesPanel({ config, onChange }: SubtitlesPanelProps) {
  const { subtitles } = config.editor;
  const targetW = config.editor.target_width || 1080;
  const targetH = config.editor.target_height || 1920;

  const [fontsModalOpen, setFontsModalOpen] = useState(false);
  const [animsModalOpen, setAnimsModalOpen] = useState(false);
  const [filtersModalOpen, setFiltersModalOpen] = useState(false);
  const [colorModalTarget, setColorModalTarget] = useState<'primary' | 'highlight' | null>(null);
  const [lastColorTarget, setLastColorTarget] = useState<'primary' | 'highlight'>('highlight');
  const [colorModalSession, setColorModalSession] = useState(0);

  const openColorModal = (target: 'primary' | 'highlight') => {
    setLastColorTarget(target);
    setColorModalTarget(target);
    setColorModalSession((s) => s + 1);
  };

  const [fontCategory, setFontCategory] = useState<string>('All');
  const [filterScope, setFilterScope] = useState<'all' | 'spec' | 'core'>('all');
  const [blockedWordsDraft, setBlockedWordsDraft] = useState<string | null>(null);

  const updateSubtitles = (patch: Partial<typeof subtitles>) => {
    onChange((prev) => ({
      ...prev,
      editor: {
        ...prev.editor,
        subtitles: { ...prev.editor.subtitles, ...patch },
      },
    }));
  };

  const inlineFonts = useMemo(
    () => pickInlineItems(FONT_PRESETS, (f) => f.preset_name === subtitles.font, 6),
    [subtitles.font],
  );
  const inlineAnims = useMemo(
    () => pickInlineItems(SUBTITLE_ANIMATIONS, (a) => a.id === subtitles.animation, 6),
    [subtitles.animation],
  );
  const inlineFilters = useMemo(
    () => pickInlineItems(SUBTITLE_FILTERS, (f) => f.id === subtitles.filter, 6),
    [subtitles.filter],
  );

  const modalFonts: FontPresetMeta[] =
    fontCategory === 'All'
      ? FONT_PRESETS
      : FONT_PRESETS.filter((f) => f.category === fontCategory);

  const modalFilters = SUBTITLE_FILTERS.filter((f) => {
    if (filterScope === 'spec') return f.tier === 'spec_core' || f.tier === 'spec_overlay';
    if (filterScope === 'core') return f.tier === 'spec_core' || f.tier === 'mvp_core';
    return true;
  });

  const resolvedPosition = SUBTITLE_POSITIONS.find((p) => p.id === subtitles.position);
  const xPercent =
    subtitles.position === 'custom'
      ? clamp(subtitles.x_percent ?? 50, 0, 100)
      : (resolvedPosition?.xPercent ?? 50);
  const yPercent =
    subtitles.position === 'custom'
      ? clamp(subtitles.y_percent ?? 82, 5, 95)
      : (resolvedPosition?.yPercent ?? 82);

  const handlePositionPreset = (pos: SubtitlePosition) => {
    if (pos === 'custom') {
      updateSubtitles({
        position: 'custom',
        x_percent: xPercent,
        y_percent: yPercent,
      });
      return;
    }
    const meta = SUBTITLE_POSITIONS.find((p) => p.id === pos);
    updateSubtitles({
      position: pos,
      x_percent: meta?.xPercent ?? 50,
      y_percent: meta?.yPercent ?? 82,
    });
  };

  const xPixel = Math.round((xPercent / 100) * targetW);
  const yPixel = Math.round((yPercent / 100) * targetH);

  return (
    <div className="space-y-5">
      <PanelHeader
        title="Subtitles"
        description="Word-level caption timing, typography, and visual styling."
        rightSlot={
          <ToggleSwitch
            id="subtitles-enabled"
            checked={subtitles.enabled}
            onChange={(enabled) => updateSubtitles({ enabled })}
            label="Enable Subtitles"
          />
        }
      />

      <div className={!subtitles.enabled ? 'pointer-events-none space-y-5 opacity-45' : 'space-y-5'}>
        {/* Card 1: Font Preset Gallery (6 Inline + See More 20) */}
        <StudioCard
          title="Font Preset Gallery"
          rightSlot={
            <button
              type="button"
              onClick={() => setFontsModalOpen(true)}
              className="cursor-pointer rounded-full border border-border bg-accent px-3.5 py-1 text-xs font-medium text-[var(--cf-text-secondary)] transition-colors hover:border-[var(--cf-outline-strong)] hover:text-foreground"
            >
              See More ({FONT_PRESETS.length})
            </button>
          }
        >
          <div
            className="grid grid-cols-2 gap-3 sm:grid-cols-3"
            role="radiogroup"
            aria-label="Font presets"
          >
            {inlineFonts.map((font) => {
              const selected = subtitles.font === font.preset_name;
              return (
                <button
                  key={font.slug}
                  type="button"
                  data-testid={`font-preset-${font.slug}`}
                  onClick={() => updateSubtitles({ font: font.preset_name })}
                  className={`cursor-pointer rounded-2xl border p-4 text-center transition-all active:scale-95 ${
                    selected
                      ? 'border-transparent bg-primary text-primary-foreground shadow-[0_0_20px_rgba(255,255,255,0.16)]'
                      : 'border-border bg-accent/80 text-foreground hover:border-[var(--cf-outline-strong)]'
                  }`}
                >
                  <div
                    className="truncate text-lg leading-tight font-bold tracking-tight"
                    style={{ fontFamily: font.cssFamily }}
                  >
                    CLUTCH!
                  </div>
                  <div
                    className={`mt-1.5 truncate text-[11px] font-medium ${
                      selected ? 'text-primary-foreground/80' : 'text-[var(--cf-text-secondary)]'
                    }`}
                  >
                    {font.preset_name}
                  </div>
                </button>
              );
            })}
          </div>
        </StudioCard>

        {/* Card 2: Caption Sizing, Position & Color Inks */}
        <StudioCard title="Caption Sizing & Appearance">
          <div className="space-y-5">
            {/* Font Size & Max Words */}
            <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
              <SliderField
                id="subtitle-size"
                label="Font Size"
                value={subtitles.size}
                min={24}
                max={110}
                step={2}
                displayValue={`${subtitles.size} px`}
                onChange={(size) => updateSubtitles({ size })}
              />

              <SliderField
                id="subtitle-max-words"
                label="Max Words Per Line"
                value={subtitles.max_words_per_line}
                min={1}
                max={8}
                step={1}
                displayValue={`${subtitles.max_words_per_line} ${
                  subtitles.max_words_per_line === 1 ? 'word' : 'words'
                }`}
                onChange={(max_words_per_line) => updateSubtitles({ max_words_per_line })}
              />
            </div>

            {/* Position Presets & Font Weight */}
            <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
              <div className="min-w-0 space-y-1.5">
                <FieldLabel>Caption Position</FieldLabel>
                <SegmentedControl<SubtitlePosition>
                  aria-label="Subtitle Position"
                  fullWidth
                  size="sm"
                  value={subtitles.position}
                  onChange={handlePositionPreset}
                  options={SUBTITLE_POSITIONS.map((p) => ({
                    value: p.id,
                    label: p.label,
                  }))}
                />
              </div>

              <div className="min-w-0 space-y-1.5">
                <FieldLabel>Font Weight</FieldLabel>
                <SegmentedControl<SubtitleWeight>
                  aria-label="Subtitle Weight"
                  fullWidth
                  size="sm"
                  value={subtitles.weight}
                  onChange={(weight) => updateSubtitles({ weight })}
                  options={SUBTITLE_WEIGHTS.map((w) => ({
                    value: w.id,
                    label: w.label,
                  }))}
                />
              </div>
            </div>

            {/* Free X / Y Position Sliders */}
            <div className="cf-recessed-surface space-y-4 rounded-2xl p-4">
              <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <FieldLabel htmlFor="caption-x-input">X Position</FieldLabel>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
                        {xPixel}px
                      </span>
                      <div className="inline-flex items-center rounded-full border border-border bg-accent px-2 py-0.5">
                        <input
                          id="caption-x-input"
                          type="number"
                          min={0}
                          max={100}
                          step={0.5}
                          aria-label="Caption X Percentage"
                          value={Math.round(xPercent * 10) / 10}
                          onChange={(e) => {
                            const val = clamp(Number(e.target.value) || 0, 0, 100);
                            updateSubtitles({
                              position: 'custom',
                              x_percent: val,
                              y_percent: yPercent,
                            });
                          }}
                          className="w-11 border-0 bg-transparent p-0 text-right font-mono text-[11px] tabular-nums text-foreground focus:outline-none"
                        />
                        <span className="ml-0.5 font-mono text-[10px] text-muted-foreground">%</span>
                      </div>
                    </div>
                  </div>
                  <input
                    type="range"
                    aria-label="Caption X Position slider"
                    min={0}
                    max={100}
                    step={0.5}
                    value={xPercent}
                    onChange={(e) =>
                      updateSubtitles({
                        position: 'custom',
                        x_percent: Number(e.target.value),
                        y_percent: yPercent,
                      })
                    }
                    className="cf-slider w-full"
                    style={{
                      background: `linear-gradient(to right, var(--cf-primary) ${xPercent}%, var(--cf-slider-track) ${xPercent}%)`,
                    }}
                  />
                </div>

                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <FieldLabel htmlFor="caption-y-input">Y Position</FieldLabel>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[11px] tabular-nums text-muted-foreground">
                        {yPixel}px
                      </span>
                      <div className="inline-flex items-center rounded-full border border-border bg-accent px-2 py-0.5">
                        <input
                          id="caption-y-input"
                          type="number"
                          min={5}
                          max={95}
                          step={0.5}
                          aria-label="Caption Y Percentage"
                          value={Math.round(yPercent * 10) / 10}
                          onChange={(e) => {
                            const val = clamp(Number(e.target.value) || 5, 5, 95);
                            updateSubtitles({
                              position: 'custom',
                              x_percent: xPercent,
                              y_percent: val,
                            });
                          }}
                          className="w-11 border-0 bg-transparent p-0 text-right font-mono text-[11px] tabular-nums text-foreground focus:outline-none"
                        />
                        <span className="ml-0.5 font-mono text-[10px] text-muted-foreground">%</span>
                      </div>
                    </div>
                  </div>
                  <input
                    type="range"
                    aria-label="Caption Y Position slider"
                    min={5}
                    max={95}
                    step={0.5}
                    value={yPercent}
                    onChange={(e) =>
                      updateSubtitles({
                        position: 'custom',
                        x_percent: xPercent,
                        y_percent: Number(e.target.value),
                      })
                    }
                    className="cf-slider w-full"
                    style={{
                      background: `linear-gradient(to right, var(--cf-primary) ${
                        ((yPercent - 5) / 90) * 100
                      }%, var(--cf-slider-track) ${((yPercent - 5) / 90) * 100}%)`,
                    }}
                  />
                </div>
              </div>
              <p className="text-[11px] text-muted-foreground">
                Drag subtitles directly inside the 9:16 preview to fine-tune position (snaps magnetically to X = 50%).
              </p>
            </div>

            {/* Caption Ink Swatches + Dropper Trigger */}
            <div className="grid grid-cols-1 gap-5 pt-1 sm:grid-cols-2">
              <ColorSwatchRow
                label="Primary Text Color"
                hexValue={subtitles.primary_color}
                onSelect={(hex) => updateSubtitles({ primary_color: hex })}
                onOpenCustomPicker={() => openColorModal('primary')}
              />
              <ColorSwatchRow
                label="Active Highlight Color"
                hexValue={subtitles.highlight_color}
                onSelect={(hex) => updateSubtitles({ highlight_color: hex })}
                onOpenCustomPicker={() => openColorModal('highlight')}
              />
            </div>
          </div>
        </StudioCard>

        {/* Card 3: Text Animation Effects (6 Inline + See More 10) */}
        <StudioCard
          title="Text Animation Effects"
          rightSlot={
            <button
              type="button"
              onClick={() => setAnimsModalOpen(true)}
              className="cursor-pointer rounded-full border border-border bg-accent px-3.5 py-1 text-xs font-medium text-[var(--cf-text-secondary)] transition-colors hover:border-[var(--cf-outline-strong)] hover:text-foreground"
            >
              See More ({SUBTITLE_ANIMATIONS.length})
            </button>
          }
        >
          <div
            className="grid grid-cols-2 gap-2.5 sm:grid-cols-3"
            role="radiogroup"
            aria-label="Text Animation Effects"
          >
            {inlineAnims.map((anim) => {
              const selected = subtitles.animation === anim.id;
              return (
                <button
                  key={anim.id}
                  type="button"
                  data-testid={`subtitle-anim-${anim.id}`}
                  onClick={() => updateSubtitles({ animation: anim.id })}
                  className={`cursor-pointer truncate rounded-full border px-3.5 py-2 text-xs font-medium transition-all ${
                    selected
                      ? 'border-transparent bg-primary text-primary-foreground shadow-[0_0_16px_rgba(255,255,255,0.14)]'
                      : 'border-border bg-accent text-[var(--cf-text-secondary)] hover:border-[var(--cf-outline-strong)] hover:text-foreground'
                  }`}
                >
                  {anim.label}
                </button>
              );
            })}
          </div>
        </StudioCard>

        {/* Card 4: Visual Filters (6 Inline + See More 15) */}
        <StudioCard
          title="Visual Filters"
          rightSlot={
            <button
              type="button"
              onClick={() => setFiltersModalOpen(true)}
              className="cursor-pointer rounded-full border border-border bg-accent px-3.5 py-1 text-xs font-medium text-[var(--cf-text-secondary)] transition-colors hover:border-[var(--cf-outline-strong)] hover:text-foreground"
            >
              See More ({SUBTITLE_FILTERS.length})
            </button>
          }
        >
          <div
            className="grid grid-cols-2 gap-2.5 sm:grid-cols-3"
            role="radiogroup"
            aria-label="Visual Filters"
          >
            {inlineFilters.map((filt) => {
              const selected = subtitles.filter === filt.id;
              return (
                <button
                  key={filt.id}
                  type="button"
                  data-testid={`subtitle-filter-${filt.id}`}
                  onClick={() => updateSubtitles({ filter: filt.id })}
                  className={`cursor-pointer truncate rounded-full border px-3.5 py-2 text-xs font-medium transition-all ${
                    selected
                      ? 'border-transparent bg-primary text-primary-foreground shadow-[0_0_16px_rgba(255,255,255,0.14)]'
                      : 'border-border bg-accent text-[var(--cf-text-secondary)] hover:border-[var(--cf-outline-strong)] hover:text-foreground'
                  }`}
                >
                  {filt.label}
                </button>
              );
            })}
          </div>
        </StudioCard>

        {/* Card 5: Subtitle Engine & Font Directory */}
        <StudioCard title="Subtitle Engine & Font Directory">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <FieldLabel htmlFor="subtitles-fonts-dir" hint="Auto-downloaded Google Fonts">
                Cached Fonts Directory
              </FieldLabel>
              <input
                id="subtitles-fonts-dir"
                type="text"
                value={subtitles.fonts_dir}
                onChange={(e) => updateSubtitles({ fonts_dir: e.target.value })}
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
            <div>
              <FieldLabel htmlFor="subtitles-whisper-model" hint="Leave empty to inherit">
                Whisper Model Override
              </FieldLabel>
              <select
                id="subtitles-whisper-model"
                value={subtitles.whisper_model ?? ''}
                onChange={(e) => {
                  const val = e.target.value.trim();
                  onChange((prev) => {
                    const nextSub = { ...prev.editor.subtitles };
                    if (!val) {
                      delete nextSub.whisper_model;
                    } else {
                      nextSub.whisper_model = val;
                    }
                    return { ...prev, editor: { ...prev.editor, subtitles: nextSub } };
                  });
                }}
                className="w-full cursor-pointer rounded-full border border-border bg-accent px-4 py-2 text-xs font-medium text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              >
                <option value="">Inherit from moments ({config.moments.whisper_model})</option>
                <option value="tiny">tiny (fastest CPU)</option>
                <option value="base">base (balanced)</option>
                <option value="small">small (higher accuracy)</option>
                <option value="medium">medium</option>
                <option value="large-v3">large-v3</option>
              </select>
            </div>
          </div>
        </StudioCard>

        {/* Card 6: Brand-Safe Profanity & Adult Filter */}
        <StudioCard
          title="Brand-Safe Profanity & Adult Filter"
          description="Masks or strips swears and adult/NSFW terms across burned-in captions, titles, descriptions, and hashtags (keeps karaoke timing synced)."
          rightSlot={
            <ToggleSwitch
              checked={Boolean(subtitles.profanity_filter_enabled ?? true)}
              onChange={(checked) => updateSubtitles({ profanity_filter_enabled: checked })}
              label="Filter Enabled"
            />
          }
        >
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <FieldLabel hint="Mask keeps word timestamps 100% intact">Filter Mode</FieldLabel>
              <SegmentedControl<ProfanityFilterMode>
                aria-label="Profanity filter mode"
                size="sm"
                value={(subtitles.profanity_filter_mode ?? 'mask') as ProfanityFilterMode}
                onChange={(mode) => updateSubtitles({ profanity_filter_mode: mode })}
                options={[
                  { value: 'mask', label: 'Mask with ***' },
                  { value: 'remove', label: 'Remove' },
                  { value: 'off', label: 'Off' },
                ]}
              />
            </div>
            <div>
              <FieldLabel
                htmlFor="subtitles-custom-blocked-words"
                hint="Comma-separated campaign or sponsor terms"
              >
                Custom Blocked Words
              </FieldLabel>
              <input
                id="subtitles-custom-blocked-words"
                type="text"
                maxLength={4000}
                placeholder="e.g. gamble, sponsor, leaked"
                value={blockedWordsDraft ?? (subtitles.custom_blocked_words ?? []).join(', ')}
                onChange={(e) => {
                  const raw = e.target.value;
                  setBlockedWordsDraft(raw);
                  updateSubtitles({
                    custom_blocked_words: raw
                      .split(',')
                      .map((w) => w.trim())
                      .filter(Boolean),
                  });
                }}
                onBlur={() => setBlockedWordsDraft(null)}
                className="w-full rounded-full border border-border bg-accent px-4 py-2 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
          </div>
        </StudioCard>
      </div>

      {/* Modal 1: 20 Font Preset Catalog */}
      <FrostedModal
        open={fontsModalOpen}
        onClose={() => setFontsModalOpen(false)}
        title={`Font Preset Gallery (${FONT_PRESETS.length} Verified)`}
        subtitle="Select a verified typeface from clipforge/editor/fonts.py."
        maxWidthClass="max-w-[780px]"
      >
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-1.5" role="tablist" aria-label="Font categories">
            {FONT_CATEGORIES.map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setFontCategory(cat)}
                className={`cursor-pointer rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                  fontCategory === cat
                    ? 'bg-primary text-primary-foreground'
                    : 'border border-border bg-accent text-[var(--cf-text-secondary)] hover:text-foreground'
                }`}
              >
                {cat}
              </button>
            ))}
          </div>

          <div className="cf-scroll grid max-h-[58vh] grid-cols-2 gap-3 overflow-y-auto pr-1 sm:grid-cols-3 md:grid-cols-4">
            {modalFonts.map((font) => {
              const selected = subtitles.font === font.preset_name;
              return (
                <button
                  key={font.slug}
                  type="button"
                  onClick={() => {
                    updateSubtitles({ font: font.preset_name });
                    setFontsModalOpen(false);
                  }}
                  className={`flex cursor-pointer flex-col justify-between rounded-2xl border p-3.5 text-left transition-all ${
                    selected
                      ? 'border-transparent bg-primary text-primary-foreground shadow-[0_0_20px_rgba(255,255,255,0.18)]'
                      : 'border-border bg-accent/80 text-foreground hover:border-[var(--cf-outline-strong)]'
                  }`}
                >
                  <div className="flex items-start justify-between gap-1.5">
                    <span
                      className={`truncate text-[11px] font-medium ${
                        selected ? 'text-primary-foreground/85' : 'text-[var(--cf-text-secondary)]'
                      }`}
                    >
                      {font.preset_name}
                    </span>
                    {selected && <Check className="h-3.5 w-3.5 shrink-0" />}
                  </div>
                  <div
                    className="my-2 truncate text-lg font-bold tracking-tight"
                    style={{ fontFamily: font.cssFamily }}
                  >
                    CLUTCH!
                  </div>
                  <div className="flex items-center justify-between gap-1">
                    <span
                      className={`text-[10px] ${
                        selected ? 'text-primary-foreground/75' : 'text-muted-foreground'
                      }`}
                    >
                      {font.category}
                    </span>
                    {font.preset_name === 'Cinzel' && (
                      <span
                        className={`rounded-full px-1.5 py-0.5 font-mono text-[9px] ${
                          selected ? 'bg-primary-foreground/20' : 'bg-background text-foreground'
                        }`}
                      >
                        20th
                      </span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </FrostedModal>

      {/* Modal 2: 10 Text Animations Catalog */}
      <FrostedModal
        open={animsModalOpen}
        onClose={() => setAnimsModalOpen(false)}
        title={`Text Animation Effects (${SUBTITLE_ANIMATIONS.length})`}
        subtitle="Word-level karaoke/pop and ASS line-entry animations."
        maxWidthClass="max-w-[740px]"
      >
        <div className="cf-scroll grid max-h-[60vh] grid-cols-1 gap-3 overflow-y-auto pr-1 sm:grid-cols-2">
          {SUBTITLE_ANIMATIONS.map((anim) => {
            const selected = subtitles.animation === anim.id;
            return (
              <button
                key={anim.id}
                type="button"
                onClick={() => {
                  updateSubtitles({ animation: anim.id });
                  setAnimsModalOpen(false);
                }}
                className={`flex cursor-pointer flex-col rounded-2xl border p-4 text-left transition-all ${
                  selected
                    ? 'border-transparent bg-primary text-primary-foreground shadow-[0_0_20px_rgba(255,255,255,0.18)]'
                    : 'border-border bg-accent/80 text-foreground hover:border-[var(--cf-outline-strong)]'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold">{anim.label}</span>
                  <span
                    className={`rounded-full px-2 py-0.5 font-mono text-[10px] ${
                      selected
                        ? 'bg-primary-foreground/15 text-primary-foreground'
                        : 'border border-border bg-background text-muted-foreground'
                    }`}
                  >
                    {anim.wordLevel ? 'Word-Level' : 'Line Entry'}
                  </span>
                </div>
                <span
                  className={`mt-1 font-mono text-[10px] ${
                    selected ? 'text-primary-foreground/75' : 'text-muted-foreground'
                  }`}
                >
                  {anim.id}
                </span>
                <p
                  className={`mt-1.5 text-[11px] leading-snug ${
                    selected ? 'text-primary-foreground/85' : 'text-[var(--cf-text-secondary)]'
                  }`}
                >
                  {anim.description}
                </p>
              </button>
            );
          })}
        </div>
      </FrostedModal>

      {/* Modal 3: 15 Visual Filters Catalog */}
      <FrostedModal
        open={filtersModalOpen}
        onClose={() => setFiltersModalOpen(false)}
        title={`Visual Filters (${SUBTITLE_FILTERS.length})`}
        subtitle="Core FFmpeg/ASS styles and optional heavy overlay renderer effects."
        maxWidthClass="max-w-[780px]"
      >
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                ['all', `All (${SUBTITLE_FILTERS.length})`],
                ['spec', '12 Spec Filters'],
                ['core', 'Core ASS'],
              ] as const
            ).map(([scopeKey, label]) => (
              <button
                key={scopeKey}
                type="button"
                onClick={() => setFilterScope(scopeKey)}
                className={`cursor-pointer rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                  filterScope === scopeKey
                    ? 'bg-primary text-primary-foreground'
                    : 'border border-border bg-accent text-[var(--cf-text-secondary)] hover:text-foreground'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="cf-scroll grid max-h-[58vh] grid-cols-1 gap-3 overflow-y-auto pr-1 sm:grid-cols-2 lg:grid-cols-3">
            {modalFilters.map((filt) => {
              const selected = subtitles.filter === filt.id;
              return (
                <button
                  key={filt.id}
                  type="button"
                  onClick={() => {
                    updateSubtitles({ filter: filt.id });
                    setFiltersModalOpen(false);
                  }}
                  className={`flex cursor-pointer flex-col rounded-2xl border p-3.5 text-left transition-all ${
                    selected
                      ? 'border-transparent bg-primary text-primary-foreground shadow-[0_0_20px_rgba(255,255,255,0.18)]'
                      : 'border-border bg-accent/80 text-foreground hover:border-[var(--cf-outline-strong)]'
                  }`}
                >
                  <div className="flex items-start justify-between gap-1.5">
                    <span className="text-xs font-semibold">{filt.label}</span>
                    {filt.tier === 'spec_overlay' && (
                      <span
                        className={`shrink-0 rounded-full px-1.5 py-0.5 font-mono text-[9px] ${
                          selected
                            ? 'bg-primary-foreground/15 text-primary-foreground'
                            : 'border border-border bg-background text-muted-foreground'
                        }`}
                      >
                        Overlay
                      </span>
                    )}
                  </div>
                  <span
                    className={`mt-1 font-mono text-[10px] ${
                      selected ? 'text-primary-foreground/75' : 'text-muted-foreground'
                    }`}
                  >
                    {filt.id}
                  </span>
                  <p
                    className={`mt-1.5 text-[11px] leading-snug ${
                      selected ? 'text-primary-foreground/85' : 'text-[var(--cf-text-secondary)]'
                    }`}
                  >
                    {filt.description}
                  </p>
                </button>
              );
            })}
          </div>
        </div>
      </FrostedModal>

      {/* Modal 4: Custom Caption Ink Picker Modal */}
      <CustomColorPickerModal
        open={colorModalTarget !== null}
        sessionId={colorModalSession}
        target={colorModalTarget ?? lastColorTarget}
        initialHex={
          (colorModalTarget ?? lastColorTarget) === 'primary'
            ? subtitles.primary_color
            : subtitles.highlight_color
        }
        onClose={() => setColorModalTarget(null)}
        onApply={(hex) => {
          const activeTarget = colorModalTarget ?? lastColorTarget;
          if (activeTarget === 'primary') {
            updateSubtitles({ primary_color: hex });
          } else {
            updateSubtitles({ highlight_color: hex });
          }
          setColorModalTarget(null);
        }}
      />
    </div>
  );
}

function ColorSwatchRow({
  label,
  hexValue,
  onSelect,
  onOpenCustomPicker,
}: {
  label: string;
  hexValue: string;
  onSelect: (hex: string) => void;
  onOpenCustomPicker: () => void;
}) {
  const normalized = hexValue.toUpperCase();
  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-muted-foreground">{label}</span>
        <button
          type="button"
          onClick={onOpenCustomPicker}
          className="cursor-pointer rounded-full border border-border bg-accent px-2.5 py-0.5 font-mono text-[11px] text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
        >
          {normalized}
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {QUICK_COLOR_SWATCHES.map((hex) => {
          const active = normalized === hex;
          return (
            <button
              key={`${label}-${hex}`}
              type="button"
              aria-label={`Set ${label} ${hex}`}
              onClick={() => onSelect(hex)}
              style={{ backgroundColor: hex }}
              className={`h-5 w-5 cursor-pointer rounded-full border transition-transform hover:scale-110 ${
                active
                  ? 'border-foreground ring-2 ring-foreground/45'
                  : 'border-black/25 dark:border-white/25'
              }`}
            />
          );
        })}
        <button
          type="button"
          aria-label={`Open custom picker for ${label}`}
          onClick={onOpenCustomPicker}
          style={{
            background:
              'conic-gradient(from 0deg, #ef4444, #f97316, #ffe600, #4ade80, #38bdf8, #a855f7, #fb7185, #ef4444)',
          }}
          className="flex h-6 w-6 cursor-pointer items-center justify-center rounded-full border border-white/30 transition-transform hover:scale-110"
        >
          <span className="flex h-3.5 w-3.5 items-center justify-center rounded-full bg-background/85 text-foreground">
            <Pipette className="h-2.5 w-2.5" />
          </span>
        </button>
      </div>
    </div>
  );
}

function CustomColorPickerModal({
  open,
  sessionId,
  target,
  initialHex,
  onClose,
  onApply,
}: {
  open: boolean;
  sessionId: number;
  target: 'primary' | 'highlight';
  initialHex: string;
  onClose: () => void;
  onApply: (hex: string) => void;
}) {
  return (
    <FrostedModal
      open={open}
      onClose={onClose}
      title={`Custom Caption Ink — ${
        target === 'primary' ? 'Primary Text Color' : 'Active Highlight Color'
      }`}
      maxWidthClass="max-w-[460px]"
    >
      <ColorPickerModalContent key={sessionId} initialHex={initialHex} onApply={onApply} />
    </FrostedModal>
  );
}

function ColorPickerModalContent({
  initialHex,
  onApply,
}: {
  initialHex: string;
  onApply: (hex: string) => void;
}) {
  const initRgb = hexToRgb(initialHex);
  const initHsv = rgbToHsv(initRgb.r, initRgb.g, initRgb.b);

  const [hsv, setHsv] = useState(initHsv);
  const [hexDraft, setHexDraft] = useState(normalizeHex(initialHex) ?? '#FFE600');
  const [rgbDraft, setRgbDraft] = useState(`${initRgb.r}, ${initRgb.g}, ${initRgb.b}`);
  const svSquareRef = useRef<HTMLDivElement>(null);
  const draggingSvRef = useRef(false);

  const currentRgb = hsvToRgb(hsv.h, hsv.s, hsv.v);
  const currentHex = rgbToHex(currentRgb.r, currentRgb.g, currentRgb.b);
  const pureHueRgb = hsvToRgb(hsv.h, 1, 1);
  const pureHueHex = rgbToHex(pureHueRgb.r, pureHueRgb.g, pureHueRgb.b);

  const syncFromHsv = (next: { h: number; s: number; v: number }) => {
    setHsv(next);
    const rgb = hsvToRgb(next.h, next.s, next.v);
    setHexDraft(rgbToHex(rgb.r, rgb.g, rgb.b));
    setRgbDraft(`${rgb.r}, ${rgb.g}, ${rgb.b}`);
  };

  const applyHexDirect = (raw: string) => {
    setHexDraft(raw.toUpperCase());
    const valid = normalizeHex(raw);
    if (!valid) return;
    const rgb = hexToRgb(valid);
    setHsv(rgbToHsv(rgb.r, rgb.g, rgb.b));
    setRgbDraft(`${rgb.r}, ${rgb.g}, ${rgb.b}`);
  };

  const applyRgbDirect = (raw: string) => {
    setRgbDraft(raw);
    const trimmed = raw.trim();
    if (!trimmed) return;
    const parts = trimmed
      .split(/[,\s]+/)
      .map((p) => Number(p.trim()))
      .filter((n) => Number.isFinite(n));
    if (parts.length !== 3) return;
    const r = clamp(parts[0], 0, 255);
    const g = clamp(parts[1], 0, 255);
    const b = clamp(parts[2], 0, 255);
    setHsv(rgbToHsv(r, g, b));
    setHexDraft(rgbToHex(r, g, b));
  };

  const updateSvFromPointer = (clientX: number, clientY: number) => {
    if (!svSquareRef.current) return;
    const rect = svSquareRef.current.getBoundingClientRect();
    const s = clamp((clientX - rect.left) / Math.max(1, rect.width), 0, 1);
    const v = 1 - clamp((clientY - rect.top) / Math.max(1, rect.height), 0, 1);
    syncFromHsv({ h: hsv.h, s, v });
  };

  const handleSvPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    draggingSvRef.current = true;
    e.currentTarget.setPointerCapture(e.pointerId);
    updateSvFromPointer(e.clientX, e.clientY);
  };

  const handleSvPointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!draggingSvRef.current) return;
    updateSvFromPointer(e.clientX, e.clientY);
  };

  const handleSvPointerUp = () => {
    draggingSvRef.current = false;
  };

  return (
    <div className="space-y-4">
      {/* 2D Saturation/Brightness Gradient Square + Live Preview Strip */}
      <div className="flex items-stretch gap-3">
        <div
          ref={svSquareRef}
          onPointerDown={handleSvPointerDown}
          onPointerMove={handleSvPointerMove}
          onPointerUp={handleSvPointerUp}
          onPointerCancel={handleSvPointerUp}
          role="slider"
          aria-label="Color saturation and brightness picker"
          aria-valuetext={currentHex}
          style={{ backgroundColor: pureHueHex }}
          className="relative h-52 flex-1 cursor-crosshair overflow-hidden rounded-2xl border border-white/15 touch-none select-none"
        >
          <div
            className="absolute inset-0"
            style={{ background: 'linear-gradient(to right, #ffffff, transparent)' }}
          />
          <div
            className="absolute inset-0"
            style={{ background: 'linear-gradient(to top, #000000, transparent)' }}
          />
          <div
            className="pointer-events-none absolute h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white shadow-[0_2px_6px_rgba(0,0,0,0.65)]"
            style={{
              left: `${hsv.s * 100}%`,
              top: `${(1 - hsv.v) * 100}%`,
            }}
          />
        </div>

        <div
          aria-label="Live selected color preview"
          style={{ backgroundColor: currentHex }}
          className="w-14 shrink-0 rounded-2xl border border-border shadow-inner"
        />
      </div>

      {/* Hue Spectrum Slider */}
      <input
        type="range"
        min={0}
        max={360}
        value={Math.round(hsv.h)}
        aria-label="Hue"
        onChange={(e) => syncFromHsv({ h: Number(e.target.value), s: hsv.s, v: hsv.v })}
        className="cf-hue-slider w-full cursor-pointer"
      />

      {/* HEX + RGB Synced Inputs */}
      <div className="grid grid-cols-2 gap-3">
        <label className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-muted-foreground">HEX</span>
          <input
            type="text"
            value={hexDraft}
            maxLength={7}
            aria-label="Hex color code"
            onChange={(e) => applyHexDirect(e.target.value)}
            className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground uppercase focus:border-[var(--cf-outline-strong)] focus:outline-none"
          />
        </label>
        <label className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-muted-foreground">RGB</span>
          <input
            type="text"
            value={rgbDraft}
            aria-label="RGB color code"
            onChange={(e) => applyRgbDirect(e.target.value)}
            className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs tabular-nums text-foreground focus:border-[var(--cf-outline-strong)] focus:outline-none"
          />
        </label>
      </div>

      {/* 8 Quick Color Swatches */}
      <div className="flex items-center justify-between gap-2 pt-1">
        {QUICK_COLOR_SWATCHES.map((hex) => (
          <button
            key={`modal-${hex}`}
            type="button"
            aria-label={`Preset color ${hex}`}
            onClick={() => applyHexDirect(hex)}
            style={{ backgroundColor: hex }}
            className={`h-7 w-7 cursor-pointer rounded-full border transition-transform hover:scale-110 ${
              currentHex === hex
                ? 'border-foreground ring-2 ring-foreground/45'
                : 'border-black/25 dark:border-white/25'
            }`}
          />
        ))}
      </div>

      <footer className="border-t border-border pt-3">
        <motion.button
          type="button"
          whileTap={TACTILE_TAP}
          onClick={() => onApply(currentHex)}
          className="w-full cursor-pointer rounded-full bg-primary px-6 py-2.5 text-sm font-semibold text-primary-foreground shadow-[0_0_24px_rgba(255,255,255,0.18)] transition-opacity hover:opacity-90"
        >
          Apply Color
        </motion.button>
      </footer>
    </div>
  );
}
