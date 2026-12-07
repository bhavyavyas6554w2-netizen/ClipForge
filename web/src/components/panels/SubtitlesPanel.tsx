import { useState } from 'react';
import { Check, Sparkles } from 'lucide-react';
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
  SubtitlePosition,
  SubtitleWeight,
} from '../../types/config';
import { SegmentedControl } from '../ui/SegmentedControl';
import { FieldLabel, SliderField, StudioCard, ToggleSwitch } from '../ui/StudioControls';

interface SubtitlesPanelProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
}

const COLOR_SWATCHES = ['#FFFFFF', '#FFE600', '#38BDF8', '#4ADE80', '#FB7185', '#F97316'];

export function SubtitlesPanel({ config, onChange }: SubtitlesPanelProps) {
  const { subtitles } = config.editor;
  const [fontCategory, setFontCategory] = useState<string>('All');
  const [filterScope, setFilterScope] = useState<'all' | 'spec' | 'core'>('all');

  const updateSubtitles = (patch: Partial<typeof subtitles>) => {
    onChange((prev) => ({
      ...prev,
      editor: {
        ...prev.editor,
        subtitles: { ...prev.editor.subtitles, ...patch },
      },
    }));
  };

  const categories = ['All', 'Geometric', 'Display', 'Condensed', 'Comic', 'Editorial', 'Mono'];
  const visibleFonts: FontPresetMeta[] =
    fontCategory === 'All'
      ? FONT_PRESETS
      : FONT_PRESETS.filter((f) => f.category === fontCategory);

  const visibleFilters = SUBTITLE_FILTERS.filter((f) => {
    if (filterScope === 'spec') return f.tier === 'spec_core' || f.tier === 'spec_overlay';
    if (filterScope === 'core') return f.tier === 'spec_core' || f.tier === 'mvp_core';
    return true;
  });

  return (
    <div className="space-y-5">
      <StudioCard
        title="Word-Level Subtitles & Typography"
        description="faster-whisper word timestamps styled via libass / FFmpeg. Select from all 20 verified font presets including Cinzel."
        badge={`${subtitles.font} • ${subtitles.size}px`}
        rightSlot={
          <ToggleSwitch
            id="subtitles-enabled"
            checked={subtitles.enabled}
            onChange={(enabled) => updateSubtitles({ enabled })}
            label="Enable Subtitles"
          />
        }
      >
        <div className={!subtitles.enabled ? 'opacity-45 pointer-events-none space-y-6' : 'space-y-6'}>
          {/* 20 Font Presets Gallery */}
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <FieldLabel hint="20 presets in clipforge/editor/fonts.py">
                Font Preset ({FONT_PRESETS.length})
              </FieldLabel>
              <div className="flex flex-wrap gap-1">
                {categories.map((cat) => (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setFontCategory(cat)}
                    className={`cursor-pointer rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
                      fontCategory === cat
                        ? 'bg-primary text-primary-foreground'
                        : 'bg-muted text-muted-foreground hover:text-foreground'
                    }`}
                  >
                    {cat}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4">
              {visibleFonts.map((font) => {
                const selected = subtitles.font === font.preset_name;
                return (
                  <button
                    key={font.slug}
                    type="button"
                    data-testid={`font-preset-${font.slug}`}
                    onClick={() => updateSubtitles({ font: font.preset_name })}
                    className={`group relative flex min-w-0 cursor-pointer flex-col justify-between overflow-hidden rounded-xl border p-3 text-left transition-all ${
                      selected
                        ? 'border-primary bg-primary/12 ring-1 ring-primary/40'
                        : 'border-border/80 bg-muted/35 hover:border-slate-500'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-1">
                      <span className="rounded bg-background/80 px-1.5 py-0.5 text-[9px] font-medium text-muted-foreground">
                        {font.sampleTag}
                      </span>
                      {selected && <Check className="h-3.5 w-3.5 shrink-0 text-primary" />}
                    </div>
                    <div
                      className="my-2 truncate text-base leading-tight text-foreground"
                      style={{
                        fontFamily: font.cssFamily,
                        fontWeight: font.supportedWeights.includes(700) ? 700 : 400,
                      }}
                    >
                      CLUTCH!
                    </div>
                    <div className="truncate text-[11px] font-medium text-slate-300">
                      {font.preset_name}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Size, Position, Weight, Colors */}
          <div className="grid grid-cols-1 gap-5 rounded-xl border border-border/70 bg-muted/25 p-4 md:grid-cols-2">
            <SliderField
              id="subtitle-size"
              label="Font Size"
              value={subtitles.size}
              min={24}
              max={110}
              step={2}
              unit="px"
              onChange={(size) => updateSubtitles({ size })}
            />

            <SliderField
              id="subtitle-max-words"
              label="Max Words Per Line"
              value={subtitles.max_words_per_line}
              min={1}
              max={8}
              step={1}
              onChange={(max_words_per_line) => updateSubtitles({ max_words_per_line })}
            />

            <div className="min-w-0 space-y-1.5">
              <FieldLabel>Vertical Position</FieldLabel>
              <SegmentedControl<SubtitlePosition>
                aria-label="Subtitle Position"
                fullWidth
                value={subtitles.position}
                onChange={(position) => updateSubtitles({ position })}
                options={SUBTITLE_POSITIONS.map((p) => ({
                  value: p.id,
                  label: p.id === 'bottom' ? 'Bottom' : p.label,
                }))}
              />
            </div>

            <div className="min-w-0 space-y-1.5">
              <FieldLabel>Font Weight</FieldLabel>
              <SegmentedControl<SubtitleWeight>
                aria-label="Subtitle Weight"
                fullWidth
                value={subtitles.weight}
                onChange={(weight) => updateSubtitles({ weight })}
                options={SUBTITLE_WEIGHTS.map((w) => ({
                  value: w.id,
                  label: w.label,
                }))}
              />
            </div>

            {/* Primary Color */}
            <div className="min-w-0 space-y-2">
              <FieldLabel htmlFor="subtitle-primary-color">Primary Text Color</FieldLabel>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  id="subtitle-primary-color"
                  type="color"
                  value={subtitles.primary_color}
                  onChange={(e) =>
                    updateSubtitles({ primary_color: e.target.value.toUpperCase() })
                  }
                  className="h-9 w-11 cursor-pointer rounded-md border border-border bg-muted p-0.5"
                />
                <input
                  type="text"
                  aria-label="Primary Color Hex"
                  value={subtitles.primary_color}
                  onChange={(e) => updateSubtitles({ primary_color: e.target.value })}
                  className="w-24 rounded-lg border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-primary"
                />
                <div className="flex flex-wrap gap-1">
                  {COLOR_SWATCHES.map((hex) => (
                    <button
                      key={`p-${hex}`}
                      type="button"
                      aria-label={`Set primary color ${hex}`}
                      onClick={() => updateSubtitles({ primary_color: hex })}
                      style={{ backgroundColor: hex }}
                      className={`h-5 w-5 cursor-pointer rounded-full border ${
                        subtitles.primary_color.toUpperCase() === hex
                          ? 'border-primary ring-2 ring-primary/40'
                          : 'border-white/25'
                      }`}
                    />
                  ))}
                </div>
              </div>
            </div>

            {/* Highlight Color */}
            <div className="min-w-0 space-y-2">
              <FieldLabel htmlFor="subtitle-highlight-color">Active Highlight Color</FieldLabel>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  id="subtitle-highlight-color"
                  type="color"
                  value={subtitles.highlight_color}
                  onChange={(e) =>
                    updateSubtitles({ highlight_color: e.target.value.toUpperCase() })
                  }
                  className="h-9 w-11 cursor-pointer rounded-md border border-border bg-muted p-0.5"
                />
                <input
                  type="text"
                  aria-label="Highlight Color Hex"
                  value={subtitles.highlight_color}
                  onChange={(e) => updateSubtitles({ highlight_color: e.target.value })}
                  className="w-24 rounded-lg border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-primary"
                />
                <div className="flex flex-wrap gap-1">
                  {COLOR_SWATCHES.map((hex) => (
                    <button
                      key={`h-${hex}`}
                      type="button"
                      aria-label={`Set highlight color ${hex}`}
                      onClick={() => updateSubtitles({ highlight_color: hex })}
                      style={{ backgroundColor: hex }}
                      className={`h-5 w-5 cursor-pointer rounded-full border ${
                        subtitles.highlight_color.toUpperCase() === hex
                          ? 'border-primary ring-2 ring-primary/40'
                          : 'border-white/25'
                      }`}
                    />
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </StudioCard>

      {/* 10 Text Animations */}
      <StudioCard
        title="Text Animation Effects (10)"
        description="Word-level karaoke/pop or ASS line-entry animations."
        badge={subtitles.animation}
      >
        <div
          className={`grid grid-cols-1 gap-2.5 sm:grid-cols-2 ${
            !subtitles.enabled ? 'opacity-45 pointer-events-none' : ''
          }`}
        >
          {SUBTITLE_ANIMATIONS.map((anim) => {
            const selected = subtitles.animation === anim.id;
            return (
              <button
                key={anim.id}
                type="button"
                data-testid={`subtitle-anim-${anim.id}`}
                onClick={() => updateSubtitles({ animation: anim.id })}
                className={`flex cursor-pointer flex-col rounded-xl border p-3 text-left transition-all ${
                  selected
                    ? 'border-primary bg-primary/10 ring-1 ring-primary/40'
                    : 'border-border/80 bg-muted/35 hover:border-slate-500'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-foreground">{anim.label}</span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                      anim.wordLevel
                        ? 'bg-emerald-500/15 text-emerald-300'
                        : 'bg-sky-500/15 text-sky-300'
                    }`}
                  >
                    {anim.wordLevel ? 'Word-Level' : 'Line Entry'}
                  </span>
                </div>
                <span className="mt-0.5 font-mono text-[10px] text-primary">{anim.id}</span>
                <p className="mt-1 text-[11px] text-muted-foreground">{anim.description}</p>
              </button>
            );
          })}
        </div>
      </StudioCard>

      {/* 12 Visual Filters (+ 3 Core MVP Presets) */}
      <StudioCard
        title="Visual Filters (12 Spec + Core ASS)"
        description="Core FFmpeg/ASS styles and optional heavy overlay effects supported by OptionalOverlayFilterRenderer."
        badge={subtitles.filter}
        rightSlot={
          <div className="flex items-center gap-1 rounded-lg bg-muted p-0.5 text-[11px]">
            {(
              [
                ['all', 'All (15)'],
                ['spec', '12 Spec Filters'],
                ['core', 'Core ASS'],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setFilterScope(key)}
                className={`cursor-pointer rounded-md px-2.5 py-1 font-medium transition-colors ${
                  filterScope === key
                    ? 'bg-accent text-foreground'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        }
      >
        <div
          className={`grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3 ${
            !subtitles.enabled ? 'opacity-45 pointer-events-none' : ''
          }`}
        >
          {visibleFilters.map((filt) => {
            const selected = subtitles.filter === filt.id;
            const isOverlay = filt.tier === 'spec_overlay';
            return (
              <button
                key={filt.id}
                type="button"
                data-testid={`subtitle-filter-${filt.id}`}
                onClick={() => updateSubtitles({ filter: filt.id })}
                className={`flex cursor-pointer flex-col rounded-xl border p-3 text-left transition-all ${
                  selected
                    ? 'border-primary bg-primary/10 ring-1 ring-primary/40'
                    : 'border-border/80 bg-muted/35 hover:border-slate-500'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-foreground">{filt.label}</span>
                  <span
                    className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[9px] font-medium ${
                      isOverlay
                        ? 'bg-purple-500/15 text-purple-300'
                        : 'bg-amber-500/15 text-amber-300'
                    }`}
                  >
                    {isOverlay && <Sparkles className="h-2.5 w-2.5" />}
                    {isOverlay ? 'Overlay FX' : 'Core ASS'}
                  </span>
                </div>
                <span className="mt-0.5 font-mono text-[10px] text-primary">{filt.id}</span>
                <p className="mt-1 text-[11px] leading-snug text-muted-foreground">
                  {filt.description}
                </p>
              </button>
            );
          })}
        </div>

        <div className="mt-5 grid grid-cols-1 gap-4 border-t border-border/60 pt-4 md:grid-cols-2">
          <div>
            <FieldLabel htmlFor="subtitles-fonts-dir">Cached Fonts Directory</FieldLabel>
            <input
              id="subtitles-fonts-dir"
              type="text"
              value={subtitles.fonts_dir}
              onChange={(e) => updateSubtitles({ fonts_dir: e.target.value })}
              className="w-full rounded-lg border border-border bg-muted px-3 py-2 font-mono text-xs text-foreground outline-none focus:border-primary"
            />
          </div>
          <div>
            <FieldLabel
              htmlFor="subtitles-whisper-model"
              hint={`Default inherits moments (${config.moments.whisper_model})`}
            >
              Subtitle Whisper Model Override
            </FieldLabel>
            <select
              id="subtitles-whisper-model"
              value={subtitles.whisper_model ?? ''}
              onChange={(e) => {
                const val = e.target.value;
                onChange((prev) => {
                  const nextSub = { ...prev.editor.subtitles };
                  if (val === '') {
                    delete nextSub.whisper_model;
                  } else {
                    nextSub.whisper_model = val;
                  }
                  return { ...prev, editor: { ...prev.editor, subtitles: nextSub } };
                });
              }}
              className="w-full rounded-lg border border-border bg-muted px-3 py-2 text-xs text-foreground outline-none focus:border-primary"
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
    </div>
  );
}
