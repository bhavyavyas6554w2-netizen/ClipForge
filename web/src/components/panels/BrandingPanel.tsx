import { WATERMARK_POSITIONS } from '../../data/presets';
import type { ClipForgeConfig, WatermarkPosition } from '../../types/config';
import {
  FieldLabel,
  PanelHeader,
  SliderField,
  StudioCard,
  ToggleSwitch,
} from '../ui/StudioControls';

interface BrandingPanelProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
}

function clamp(v: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, v));
}

export function BrandingPanel({ config, onChange }: BrandingPanelProps) {
  const { editor } = config;
  const { branding } = editor;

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

  return (
    <div className="space-y-5">
      <PanelHeader
        title="Branding"
        description="Watermark pill overlay, 9:16 outro end card, and libx264 encoding parameters."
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
                    <button
                      key={pos.id}
                      type="button"
                      data-testid={`watermark-pos-${pos.id}`}
                      onClick={() => handleSelectPosition(pos.id)}
                      className={`cursor-pointer rounded-full border px-3.5 py-1.5 text-xs font-medium transition-all ${
                        selected
                          ? 'border-transparent bg-primary text-primary-foreground shadow-[0_0_16px_rgba(255,255,255,0.14)]'
                          : 'border-border bg-accent text-[var(--cf-text-secondary)] hover:border-[var(--cf-outline-strong)] hover:text-foreground'
                      }`}
                    >
                      {pos.label}
                    </button>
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

            {/* Row 4: Opacity */}
            <div className="border-t border-border pt-3">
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
              min={360}
              max={2160}
              step={2}
              value={editor.target_width}
              onChange={(e) => updateEditor({ target_width: Number(e.target.value) })}
              className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
            />
          </div>

          <div>
            <FieldLabel htmlFor="editor-height">Target Height (px)</FieldLabel>
            <input
              id="editor-height"
              type="number"
              min={640}
              max={3840}
              step={2}
              value={editor.target_height}
              onChange={(e) => updateEditor({ target_height: Number(e.target.value) })}
              className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
            />
          </div>

          <div>
            <FieldLabel htmlFor="editor-fps">Frame Rate</FieldLabel>
            <select
              id="editor-fps"
              value={editor.fps}
              onChange={(e) => updateEditor({ fps: Number(e.target.value) })}
              className="w-full cursor-pointer rounded-full border border-border bg-accent px-4 py-2 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
            >
              <option value={24}>24 fps (Cinematic)</option>
              <option value={30}>30 fps (Shorts Default)</option>
              <option value={60}>60 fps (High Motion)</option>
            </select>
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
              <select
                id="editor-preset"
                value={editor.video_preset}
                onChange={(e) => updateEditor({ video_preset: e.target.value })}
                className="cursor-pointer rounded-full border border-border bg-accent px-3 py-2 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              >
                {['ultrafast', 'superfast', 'veryfast', 'faster', 'fast', 'medium', 'slow'].map(
                  (p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ),
                )}
              </select>
              <select
                aria-label="Audio Bitrate"
                value={editor.audio_bitrate}
                onChange={(e) => updateEditor({ audio_bitrate: e.target.value })}
                className="cursor-pointer rounded-full border border-border bg-accent px-3 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              >
                <option value="128k">128k</option>
                <option value="192k">192k</option>
                <option value="256k">256k</option>
              </select>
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
