import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import {
  CREATOR_TAG_POSITIONS,
  FACECAM_LAYOUTS,
  FACECAM_POSITIONS,
} from '../../data/presets';
import type { ClipForgeConfig, CreatorTagPosition, FacecamLayout } from '../../types/config';
import { resolveCreatorTagNormXY } from '../../utils/configSchema';
import { GLIDE_PILL_SPRING, SOFT_LAYOUT_SPRING, TACTILE_PRESS_SPRING } from '../../utils/motion';
import { CircularSelectButton } from '../ui/CircularSelectButton';
import {
  FieldLabel,
  PanelHeader,
  SliderField,
  StudioCard,
  ToggleSwitch,
} from '../ui/StudioControls';

interface FacecamPanelProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
}

function clamp(v: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, v));
}

export function FacecamPanel({ config, onChange }: FacecamPanelProps) {
  const { editor } = config;
  const { facecam } = editor;
  const prefersReduced = useReducedMotion();

  const isSplit =
    facecam.layout === 'top_half' ||
    facecam.layout === 'bottom_half' ||
    facecam.layout === 'left_split' ||
    facecam.layout === 'right_split';
  const isRound = facecam.layout === 'round';
  const hasCustomOffset = facecam.x_offset != null && facecam.y_offset != null;

  const targetW = editor.target_width || 1080;
  const targetH = editor.target_height || 1920;
  const camSize = Math.round(targetW * clamp(facecam.size_ratio, 0.14, 0.55));
  const maxX = Math.max(0, targetW - camSize);
  const maxY = Math.max(0, targetH - camSize);
  const splitPct = Math.round(clamp(facecam.split_ratio, 0.25, 0.75) * 100);

  const updateFacecam = (patch: Partial<typeof facecam>) => {
    onChange((prev) => ({
      ...prev,
      editor: {
        ...prev.editor,
        facecam: { ...prev.editor.facecam, ...patch },
      },
    }));
  };

  const toggleCustomOffsets = (enabled: boolean) => {
    onChange((prev) => {
      const nextFacecam = { ...prev.editor.facecam };
      if (enabled) {
        const pos = nextFacecam.position;
        const defaultX = pos.includes('left')
          ? nextFacecam.margin_x
          : pos.includes('center')
            ? Math.round(maxX / 2)
            : Math.max(0, maxX - nextFacecam.margin_x);
        const defaultY = pos.startsWith('bottom')
          ? Math.max(0, maxY - nextFacecam.margin_y)
          : pos.startsWith('mid')
            ? Math.round(maxY / 2)
            : nextFacecam.margin_y;
        nextFacecam.x_offset = clamp(nextFacecam.x_offset ?? defaultX, 0, maxX);
        nextFacecam.y_offset = clamp(nextFacecam.y_offset ?? defaultY, 0, maxY);
      } else {
        delete nextFacecam.x_offset;
        delete nextFacecam.y_offset;
      }
      return {
        ...prev,
        editor: { ...prev.editor, facecam: nextFacecam },
      };
    });
  };

  return (
    <div className="space-y-5">
      <PanelHeader
        title="Facecam"
        description="Auto-detect creator camera with MediaPipe & compose 9:16 layout."
        rightSlot={
          <ToggleSwitch
            id="facecam-enabled"
            checked={facecam.enabled}
            onChange={(enabled) => updateFacecam({ enabled })}
            label="Enable Facecam"
          />
        }
      />

      <div className={!facecam.enabled ? 'pointer-events-none space-y-5 opacity-45' : 'space-y-5'}>
        {/* Card 1: 6 Canonical Layout Modes */}
        <StudioCard
          title="Webcam Layout"
          rightSlot={
            <span className="rounded-full border border-border bg-accent px-2.5 py-0.5 font-mono text-[11px] text-muted-foreground">
              {isSplit ? 'Split Canvas' : 'PiP Overlay'}
            </span>
          }
        >
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {FACECAM_LAYOUTS.map((mode) => {
              const selected = facecam.layout === mode.id;
              const modeSplit =
                mode.id === 'top_half' ||
                mode.id === 'bottom_half' ||
                mode.id === 'left_split' ||
                mode.id === 'right_split';
              return (
                <CircularSelectButton
                  key={mode.id}
                  selected={selected}
                  data-testid={`facecam-layout-${mode.id}`}
                  onClick={() => updateFacecam({ layout: mode.id })}
                  contentClassName="flex w-full flex-col items-center gap-2"
                  className={`cursor-pointer rounded-2xl border p-4 text-center transition-[border-color,box-shadow,color] duration-200 ${
                    selected
                      ? 'border-primary text-primary-foreground shadow-[0_0_20px_rgba(255,255,255,0.16)]'
                      : 'border-border bg-accent/80 text-foreground hover:border-[var(--cf-outline-strong)]'
                  }`}
                >
                  <LayoutDiagram layout={mode.id} />
                  <span className="text-xs font-semibold">{mode.label}</span>
                  <span
                    className={`rounded-full px-2 py-0.5 font-mono text-[10px] transition-colors duration-200 ${
                      selected
                        ? 'bg-primary-foreground/15 text-primary-foreground'
                        : 'border border-border bg-background text-muted-foreground'
                    }`}
                  >
                    {modeSplit ? 'Split' : 'PiP'}
                  </span>
                </CircularSelectButton>
              );
            })}
          </div>
        </StudioCard>

        {/* Card 2: Context-Aware Geometry & Placement */}
        <StudioCard
          title="Geometry & Placement"
          rightSlot={
            <span className="text-xs font-medium text-muted-foreground">
              {isSplit ? 'Split Mode' : isRound ? 'Round PiP Mode' : 'Square PiP Mode'}
            </span>
          }
        >
          <AnimatePresence initial={false} mode="wait">
            {!isSplit ? (
              <motion.div
                key="pip-controls"
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: 'auto' }}
                exit={{ opacity: 0, height: 0 }}
                transition={SOFT_LAYOUT_SPRING}
                className="overflow-hidden"
              >
                <div className="space-y-5">
                  {/* Anchor Position Presets (all 7) */}
                  <div className="space-y-2">
                    <FieldLabel>Anchor Position</FieldLabel>
                    <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Anchor Position">
                      {FACECAM_POSITIONS.map((pos) => {
                        const selected = !hasCustomOffset && facecam.position === pos.id;
                        return (
                          <CircularSelectButton
                            key={pos.id}
                            selected={selected}
                            onClick={() => {
                              onChange((prev) => {
                                const nextFacecam = {
                                  ...prev.editor.facecam,
                                  position: pos.id,
                                };
                                delete nextFacecam.x_offset;
                                delete nextFacecam.y_offset;
                                return {
                                  ...prev,
                                  editor: { ...prev.editor, facecam: nextFacecam },
                                };
                              });
                            }}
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

                  {/* PiP Size Ratio & Conditional Corner Radius (hidden when Round) */}
                  <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
                    <SliderField
                      id="facecam-size-ratio"
                      label="PiP Size Ratio"
                      value={Math.round(facecam.size_ratio * 100)}
                      min={14}
                      max={55}
                      step={1}
                      displayValue={`${Math.round(facecam.size_ratio * 100)}%`}
                      onChange={(pct) => updateFacecam({ size_ratio: Number((pct / 100).toFixed(2)) })}
                    />

                    <AnimatePresence initial={false}>
                      {!isRound && (
                        <motion.div
                          key="corner-radius"
                          initial={{ opacity: 0, height: 0 }}
                          animate={{ opacity: 1, height: 'auto' }}
                          exit={{ opacity: 0, height: 0 }}
                          transition={SOFT_LAYOUT_SPRING}
                          className="overflow-hidden"
                        >
                          <SliderField
                            id="facecam-radius"
                            label="Corner Radius"
                            value={facecam.radius}
                            min={0}
                            max={80}
                            step={2}
                            displayValue={`${facecam.radius} px`}
                            onChange={(radius) => updateFacecam({ radius })}
                          />
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </div>

                  {/* Full-Frame Margin Sliders */}
                  <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
                    <SliderField
                      id="facecam-margin-x"
                      label="Horizontal Margin"
                      value={clamp(facecam.margin_x, 0, maxX)}
                      min={0}
                      max={Math.max(40, maxX)}
                      step={2}
                      displayValue={`${clamp(facecam.margin_x, 0, maxX)} px`}
                      disabled={hasCustomOffset}
                      onChange={(margin_x) => updateFacecam({ margin_x })}
                    />

                    <SliderField
                      id="facecam-margin-y"
                      label="Vertical Margin"
                      value={clamp(facecam.margin_y, 0, maxY)}
                      min={0}
                      max={Math.max(40, maxY)}
                      step={4}
                      displayValue={`${clamp(facecam.margin_y, 0, maxY)} px`}
                      disabled={hasCustomOffset}
                      onChange={(margin_y) => updateFacecam({ margin_y })}
                    />
                  </div>

                  {/* Custom X/Y Offset Override (full 1080x1920 movement) */}
                  <div className="cf-recessed-surface space-y-4 rounded-2xl p-4">
                    <ToggleSwitch
                      id="facecam-custom-xy"
                      checked={hasCustomOffset}
                      onChange={toggleCustomOffsets}
                      label="Custom Offset (X / Y)"
                      description="Place PiP anywhere across the full 1080×1920 canvas or drag in the live preview."
                    />

                    <AnimatePresence initial={false}>
                      {hasCustomOffset && (
                        <motion.div
                          key="custom-xy-sliders"
                          initial={{ opacity: 0, height: 0 }}
                          animate={{ opacity: 1, height: 'auto' }}
                          exit={{ opacity: 0, height: 0 }}
                          transition={SOFT_LAYOUT_SPRING}
                          className="overflow-hidden"
                        >
                          <div className="grid grid-cols-1 gap-5 pt-1 sm:grid-cols-2">
                            <div className="space-y-2">
                              <div className="flex items-center justify-between gap-2">
                                <FieldLabel htmlFor="facecam-x-offset">X Position</FieldLabel>
                                <div className="inline-flex items-center rounded-full border border-border bg-accent px-2.5 py-0.5">
                                  <input
                                    id="facecam-x-offset"
                                    type="number"
                                    min={0}
                                    max={maxX}
                                    value={clamp(facecam.x_offset ?? 0, 0, maxX)}
                                    onChange={(e) =>
                                      updateFacecam({
                                        x_offset: clamp(Number(e.target.value) || 0, 0, maxX),
                                      })
                                    }
                                    className="w-12 border-0 bg-transparent p-0 text-right font-mono text-[11px] tabular-nums text-foreground focus:outline-none"
                                  />
                                  <span className="ml-0.5 font-mono text-[10px] text-muted-foreground">
                                    px
                                  </span>
                                </div>
                              </div>
                              <input
                                type="range"
                                aria-label="PiP X Offset slider"
                                min={0}
                                max={Math.max(1, maxX)}
                                step={2}
                                value={clamp(facecam.x_offset ?? 0, 0, maxX)}
                                onChange={(e) => updateFacecam({ x_offset: Number(e.target.value) })}
                                className="cf-slider w-full"
                                style={{
                                  background: `linear-gradient(to right, var(--cf-primary) ${
                                    maxX > 0 ? (clamp(facecam.x_offset ?? 0, 0, maxX) / maxX) * 100 : 0
                                  }%, var(--cf-slider-track) ${
                                    maxX > 0 ? (clamp(facecam.x_offset ?? 0, 0, maxX) / maxX) * 100 : 0
                                  }%)`,
                                }}
                              />
                            </div>

                            <div className="space-y-2">
                              <div className="flex items-center justify-between gap-2">
                                <FieldLabel htmlFor="facecam-y-offset">Y Position</FieldLabel>
                                <div className="inline-flex items-center rounded-full border border-border bg-accent px-2.5 py-0.5">
                                  <input
                                    id="facecam-y-offset"
                                    type="number"
                                    min={0}
                                    max={maxY}
                                    value={clamp(facecam.y_offset ?? 0, 0, maxY)}
                                    onChange={(e) =>
                                      updateFacecam({
                                        y_offset: clamp(Number(e.target.value) || 0, 0, maxY),
                                      })
                                    }
                                    className="w-12 border-0 bg-transparent p-0 text-right font-mono text-[11px] tabular-nums text-foreground focus:outline-none"
                                  />
                                  <span className="ml-0.5 font-mono text-[10px] text-muted-foreground">
                                    px
                                  </span>
                                </div>
                              </div>
                              <input
                                type="range"
                                aria-label="PiP Y Position slider"
                                min={0}
                                max={Math.max(1, maxY)}
                                step={4}
                                value={clamp(facecam.y_offset ?? 0, 0, maxY)}
                                onChange={(e) => updateFacecam({ y_offset: Number(e.target.value) })}
                                className="cf-slider w-full"
                                style={{
                                  background: `linear-gradient(to right, var(--cf-primary) ${
                                    maxY > 0 ? (clamp(facecam.y_offset ?? 0, 0, maxY) / maxY) * 100 : 0
                                  }%, var(--cf-slider-track) ${
                                    maxY > 0 ? (clamp(facecam.y_offset ?? 0, 0, maxY) / maxY) * 100 : 0
                                  }%)`,
                                }}
                              />
                            </div>
                          </div>
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </div>
                </div>
              </motion.div>
            ) : (
              <motion.div
                key="split-controls"
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: 'auto' }}
                exit={{ opacity: 0, height: 0 }}
                transition={SOFT_LAYOUT_SPRING}
                className="overflow-hidden"
              >
                <div className="space-y-4">
                  <SliderField
                    id="facecam-split-ratio"
                    label="Split Ratio"
                    value={splitPct}
                    min={25}
                    max={75}
                    step={1}
                    displayValue={`Facecam ${splitPct}% · Gameplay ${100 - splitPct}%`}
                    onChange={(pct) => updateFacecam({ split_ratio: Number((pct / 100).toFixed(2)) })}
                  />

                  <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                    <span className="text-xs font-medium text-muted-foreground">Quick Presets</span>
                    <div
                      className="cf-recessed-surface inline-flex items-center rounded-full p-1"
                      role="radiogroup"
                      aria-label="Split ratio presets"
                    >
                      {[
                        { pct: 35, label: '35 / 65' },
                        { pct: 50, label: '50 / 50' },
                        { pct: 65, label: '65 / 35' },
                      ].map((preset) => {
                        const active = Math.abs(splitPct - preset.pct) <= 1;
                        return (
                          <motion.button
                            key={preset.pct}
                            type="button"
                            whileTap={!prefersReduced ? { scale: 0.95 } : undefined}
                            transition={TACTILE_PRESS_SPRING}
                            onClick={() =>
                              updateFacecam({ split_ratio: Number((preset.pct / 100).toFixed(2)) })
                            }
                            className={`relative cursor-pointer rounded-full px-3 py-1 font-mono text-[11px] font-medium transition-colors ${
                              active
                                ? 'text-primary-foreground'
                                : 'text-[var(--cf-text-secondary)] hover:text-foreground'
                            }`}
                          >
                            {active && (
                              <motion.span
                                layoutId="facecam-split-preset-pill"
                                transition={prefersReduced ? { duration: 0.01 } : GLIDE_PILL_SPRING}
                                className="absolute inset-0 rounded-full bg-primary shadow-sm"
                              />
                            )}
                            <span className="relative z-10">{preset.label}</span>
                          </motion.button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </StudioCard>

        {/* Card 3: MediaPipe Detection Tuning */}
        <StudioCard title="MediaPipe Detection">
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
            <SliderField
              id="facecam-sample-frames"
              label="Sample Frames"
              value={facecam.sample_frames}
              min={3}
              max={30}
              step={1}
              displayValue={`${facecam.sample_frames} frames`}
              onChange={(sample_frames) => updateFacecam({ sample_frames })}
            />
            <SliderField
              id="facecam-confidence"
              label="Detection Confidence"
              value={facecam.min_detection_confidence}
              min={0.1}
              max={0.95}
              step={0.05}
              displayValue={facecam.min_detection_confidence.toFixed(2)}
              onChange={(min_detection_confidence) => updateFacecam({ min_detection_confidence })}
            />
          </div>
        </StudioCard>

        {/* Card 4: Creator Name Tag */}
        <StudioCard
          title="Creator Name Tag"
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
              </div>
            );
          })()}
        </StudioCard>
      </div>
    </div>
  );
}

function LayoutDiagram({ layout }: { layout: FacecamLayout }) {
  if (layout === 'round') {
    return (
      <svg
        width="26"
        height="36"
        viewBox="0 0 26 36"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        aria-hidden="true"
      >
        <rect x="1.5" y="1.5" width="23" height="33" rx="4" opacity="0.45" />
        <circle cx="17.5" cy="9" r="4.2" fill="currentColor" fillOpacity="0.28" />
      </svg>
    );
  }
  if (layout === 'square') {
    return (
      <svg
        width="26"
        height="36"
        viewBox="0 0 26 36"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        aria-hidden="true"
      >
        <rect x="1.5" y="1.5" width="23" height="33" rx="4" opacity="0.45" />
        <rect x="13.5" y="4.5" width="8.5" height="8.5" rx="2" fill="currentColor" fillOpacity="0.28" />
      </svg>
    );
  }
  if (layout === 'top_half') {
    return (
      <svg
        width="26"
        height="36"
        viewBox="0 0 26 36"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        aria-hidden="true"
      >
        <rect x="1.5" y="1.5" width="23" height="33" rx="4" opacity="0.45" />
        <rect x="2.5" y="2.5" width="21" height="15" rx="2.5" fill="currentColor" fillOpacity="0.28" />
        <line x1="2" y1="18" x2="24" y2="18" opacity="0.7" />
      </svg>
    );
  }
  if (layout === 'bottom_half') {
    return (
      <svg
        width="26"
        height="36"
        viewBox="0 0 26 36"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        aria-hidden="true"
      >
        <rect x="1.5" y="1.5" width="23" height="33" rx="4" opacity="0.45" />
        <rect x="2.5" y="18.5" width="21" height="15" rx="2.5" fill="currentColor" fillOpacity="0.28" />
        <line x1="2" y1="18" x2="24" y2="18" opacity="0.7" />
      </svg>
    );
  }
  if (layout === 'left_split') {
    return (
      <svg
        width="26"
        height="36"
        viewBox="0 0 26 36"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        aria-hidden="true"
      >
        <rect x="1.5" y="1.5" width="23" height="33" rx="4" opacity="0.45" />
        <rect x="2.5" y="2.5" width="10" height="31" rx="2.5" fill="currentColor" fillOpacity="0.28" />
        <line x1="13" y1="2" x2="13" y2="34" opacity="0.7" />
      </svg>
    );
  }
  return (
    <svg
      width="26"
      height="36"
      viewBox="0 0 26 36"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <rect x="1.5" y="1.5" width="23" height="33" rx="4" opacity="0.45" />
      <rect x="13.5" y="2.5" width="10" height="31" rx="2.5" fill="currentColor" fillOpacity="0.28" />
      <line x1="13" y1="2" x2="13" y2="34" opacity="0.7" />
    </svg>
  );
}
