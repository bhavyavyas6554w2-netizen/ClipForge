import { FACECAM_LAYOUTS, FACECAM_POSITIONS } from '../../data/presets';
import type { ClipForgeConfig, FacecamLayout } from '../../types/config';
import { FieldLabel, SliderField, StudioCard, ToggleSwitch } from '../ui/StudioControls';

interface FacecamPanelProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
}

export function FacecamPanel({ config, onChange }: FacecamPanelProps) {
  const { facecam } = config.editor;
  const isSplit =
    facecam.layout === 'top_half' ||
    facecam.layout === 'bottom_half' ||
    facecam.layout === 'left_split' ||
    facecam.layout === 'right_split';
  const hasCustomOffset = facecam.x_offset != null && facecam.y_offset != null;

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
        nextFacecam.x_offset = nextFacecam.x_offset ?? 720;
        nextFacecam.y_offset = nextFacecam.y_offset ?? 96;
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
      <StudioCard
        title="Facecam Auto-Detection & Layout"
        description="MediaPipe BlazeFace + OpenCV detector. If no static webcam is found in the source clip, no fake cam is injected."
        badge={facecam.enabled ? facecam.layout : 'disabled'}
        rightSlot={
          <ToggleSwitch
            id="facecam-enabled"
            checked={facecam.enabled}
            onChange={(enabled) => updateFacecam({ enabled })}
            label="Enable Facecam"
          />
        }
      >
        <div className={!facecam.enabled ? 'opacity-45 pointer-events-none space-y-6' : 'space-y-6'}>
          {/* All 6 Layout Modes */}
          <div>
            <FieldLabel hint="6 canonical layouts in facecam.py">Layout Mode</FieldLabel>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {FACECAM_LAYOUTS.map((mode) => {
                const selected = facecam.layout === mode.id;
                return (
                  <button
                    key={mode.id}
                    type="button"
                    data-testid={`facecam-layout-${mode.id}`}
                    onClick={() => updateFacecam({ layout: mode.id })}
                    className={`flex cursor-pointer items-start gap-3 rounded-xl border p-3 text-left transition-all ${
                      selected
                        ? 'border-primary bg-primary/10 ring-1 ring-primary/40'
                        : 'border-border bg-muted/40 hover:border-slate-500'
                    }`}
                  >
                    <LayoutDiagram layout={mode.id} active={selected} />
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-foreground">{mode.label}</div>
                      <div className="mt-0.5 font-mono text-[10px] text-primary">{mode.id}</div>
                      <p className="mt-1 text-[11px] leading-snug text-muted-foreground">
                        {mode.description}
                      </p>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Geometry Sliders */}
          <div className="grid grid-cols-1 gap-5 rounded-xl border border-border/70 bg-muted/30 p-4 md:grid-cols-2">
            <SliderField
              id="facecam-size-ratio"
              label="PiP Size Ratio (Width %)"
              value={facecam.size_ratio}
              min={0.14}
              max={0.55}
              step={0.01}
              displayValue={`${Math.round(facecam.size_ratio * 100)}% (${facecam.size_ratio.toFixed(2)})`}
              hint="Used by Round & Square PiP (clamped 0.14–0.55)."
              disabled={isSplit}
              onChange={(size_ratio) => updateFacecam({ size_ratio })}
            />

            <SliderField
              id="facecam-split-ratio"
              label="Split Pane Ratio"
              value={facecam.split_ratio}
              min={0.25}
              max={0.75}
              step={0.01}
              displayValue={`${Math.round(facecam.split_ratio * 100)}% / ${Math.round(
                (1 - facecam.split_ratio) * 100,
              )}%`}
              hint="Used by Top/Bottom Half & Left/Right Split (0.25–0.75)."
              disabled={!isSplit}
              onChange={(split_ratio) => updateFacecam({ split_ratio })}
            />

            <SliderField
              id="facecam-radius"
              label="Corner Radius"
              value={facecam.radius}
              min={0}
              max={120}
              step={2}
              unit="px"
              hint="Controls rounded corners for Square PiP layout."
              disabled={isSplit || facecam.layout === 'round'}
              onChange={(radius) => updateFacecam({ radius })}
            />

            <div>
              <FieldLabel htmlFor="facecam-position" hint="PiP anchor">
                PiP Screen Position
              </FieldLabel>
              <select
                id="facecam-position"
                disabled={isSplit || hasCustomOffset}
                value={facecam.position}
                onChange={(e) =>
                  updateFacecam({ position: e.target.value as typeof facecam.position })
                }
                className="w-full rounded-lg border border-border bg-muted px-3 py-2 text-xs text-foreground outline-none focus:border-primary disabled:opacity-45"
              >
                {FACECAM_POSITIONS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label} ({p.id})
                  </option>
                ))}
              </select>
            </div>

            <SliderField
              id="facecam-margin-x"
              label="Horizontal Margin (margin_x)"
              value={facecam.margin_x}
              min={0}
              max={200}
              step={2}
              unit="px"
              disabled={isSplit || hasCustomOffset}
              onChange={(margin_x) => updateFacecam({ margin_x })}
            />

            <SliderField
              id="facecam-margin-y"
              label="Vertical Margin (margin_y)"
              value={facecam.margin_y}
              min={0}
              max={300}
              step={4}
              unit="px"
              disabled={isSplit || hasCustomOffset}
              onChange={(margin_y) => updateFacecam({ margin_y })}
            />
          </div>

          {/* Custom XY Override + Detector Tuning */}
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <div className="space-y-4 rounded-xl border border-border/70 bg-muted/25 p-4">
              <ToggleSwitch
                id="facecam-custom-xy"
                checked={hasCustomOffset}
                onChange={toggleCustomOffsets}
                label="Custom Pixel Offset (x_offset / y_offset)"
                description="Overrides corner preset and margins on 1080×1920 canvas."
              />
              {hasCustomOffset && (
                <div className="grid grid-cols-2 gap-3 pt-1">
                  <div>
                    <FieldLabel htmlFor="facecam-x-offset">X Offset (px)</FieldLabel>
                    <input
                      id="facecam-x-offset"
                      type="number"
                      min={0}
                      max={1080}
                      value={facecam.x_offset ?? 0}
                      onChange={(e) => updateFacecam({ x_offset: Number(e.target.value) })}
                      className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-primary"
                    />
                  </div>
                  <div>
                    <FieldLabel htmlFor="facecam-y-offset">Y Offset (px)</FieldLabel>
                    <input
                      id="facecam-y-offset"
                      type="number"
                      min={0}
                      max={1920}
                      value={facecam.y_offset ?? 0}
                      onChange={(e) => updateFacecam({ y_offset: Number(e.target.value) })}
                      className="w-full rounded-lg border border-border bg-background px-2.5 py-1.5 font-mono text-xs text-foreground outline-none focus:border-primary"
                    />
                  </div>
                </div>
              )}
            </div>

            <div className="space-y-4 rounded-xl border border-border/70 bg-muted/25 p-4">
              <SliderField
                id="facecam-sample-frames"
                label="Detector Sample Frames"
                value={facecam.sample_frames}
                min={3}
                max={30}
                step={1}
                onChange={(sample_frames) => updateFacecam({ sample_frames })}
              />
              <SliderField
                id="facecam-confidence"
                label="Min Detection Confidence"
                value={facecam.min_detection_confidence}
                min={0.1}
                max={0.95}
                step={0.05}
                displayValue={facecam.min_detection_confidence.toFixed(2)}
                onChange={(min_detection_confidence) =>
                  updateFacecam({ min_detection_confidence })
                }
              />
            </div>
          </div>
        </div>
      </StudioCard>
    </div>
  );
}

function LayoutDiagram({ layout, active }: { layout: FacecamLayout; active: boolean }) {
  const accent = active ? 'bg-primary text-primary-foreground' : 'bg-slate-600/80';
  const frame = 'relative h-14 w-9 shrink-0 overflow-hidden rounded-md border border-border bg-background';

  if (layout === 'round') {
    return (
      <div className={frame}>
        <div className={`absolute top-1.5 right-1.5 h-3.5 w-3.5 rounded-full ${accent}`} />
      </div>
    );
  }
  if (layout === 'square') {
    return (
      <div className={frame}>
        <div className={`absolute top-1.5 right-1.5 h-3.5 w-3.5 rounded-xs ${accent}`} />
      </div>
    );
  }
  if (layout === 'top_half') {
    return (
      <div className={`${frame} flex flex-col`}>
        <div className={`h-1/2 w-full ${accent}`} />
      </div>
    );
  }
  if (layout === 'bottom_half') {
    return (
      <div className={`${frame} flex flex-col justify-end`}>
        <div className={`h-1/2 w-full ${accent}`} />
      </div>
    );
  }
  if (layout === 'left_split') {
    return (
      <div className={`${frame} flex`}>
        <div className={`h-full w-1/2 ${accent}`} />
      </div>
    );
  }
  return (
    <div className={`${frame} flex justify-end`}>
      <div className={`h-full w-1/2 ${accent}`} />
    </div>
  );
}
