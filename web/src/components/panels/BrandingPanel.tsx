import { WATERMARK_POSITIONS } from '../../data/presets';
import type { ClipForgeConfig } from '../../types/config';
import { FieldLabel, SliderField, StudioCard, ToggleSwitch } from '../ui/StudioControls';

interface BrandingPanelProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
}

export function BrandingPanel({ config, onChange }: BrandingPanelProps) {
  const { editor } = config;
  const { branding } = editor;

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

  return (
    <div className="space-y-5">
      <StudioCard
        title="ClipForge Watermark & End Highlight Card"
        description="Generates semi-transparent corner pill watermark and optional 9:16 end card appended via FFmpeg."
        badge={branding.enabled ? branding.brand_text : 'disabled'}
        rightSlot={
          <ToggleSwitch
            id="branding-enabled"
            checked={branding.enabled}
            onChange={(enabled) => updateBranding({ enabled })}
            label="Enable Branding"
          />
        }
      >
        <div className={!branding.enabled ? 'opacity-45 pointer-events-none space-y-5' : 'space-y-5'}>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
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
                className="w-full rounded-lg border border-border bg-muted px-3 py-2 text-xs font-medium text-foreground outline-none focus:border-primary"
              />
            </div>

            <div>
              <FieldLabel htmlFor="branding-brand-text" hint="Watermark & End Card Title">
                Watermark / Card Display Text
              </FieldLabel>
              <input
                id="branding-brand-text"
                type="text"
                value={branding.brand_text}
                onChange={(e) => updateBranding({ brand_text: e.target.value })}
                className="w-full rounded-lg border border-border bg-muted px-3 py-2 text-xs font-medium text-foreground outline-none focus:border-primary"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-5 rounded-xl border border-border/70 bg-muted/25 p-4 md:grid-cols-2">
            <div>
              <FieldLabel htmlFor="branding-wm-pos" hint="Auto-flips if PiP overlaps">
                Watermark Corner Position
              </FieldLabel>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                {WATERMARK_POSITIONS.map((pos) => {
                  const selected = branding.watermark_position === pos.id;
                  return (
                    <button
                      key={pos.id}
                      type="button"
                      data-testid={`watermark-pos-${pos.id}`}
                      onClick={() => updateBranding({ watermark_position: pos.id })}
                      className={`cursor-pointer rounded-lg border px-2.5 py-2 text-xs font-medium transition-colors ${
                        selected
                          ? 'border-primary bg-primary/15 text-primary'
                          : 'border-border bg-background/60 text-slate-300 hover:border-slate-500'
                      }`}
                    >
                      {pos.label}
                    </button>
                  );
                })}
              </div>
            </div>

            <SliderField
              id="branding-wm-opacity"
              label="Watermark Opacity"
              value={branding.watermark_opacity}
              min={0.15}
              max={1.0}
              step={0.02}
              displayValue={`${Math.round(branding.watermark_opacity * 100)}% (${branding.watermark_opacity.toFixed(
                2,
              )})`}
              hint="Clamped 0.15–1.00 in branding.py."
              disabled={branding.watermark_position === 'none'}
              onChange={(watermark_opacity) => updateBranding({ watermark_opacity })}
            />
          </div>

          {/* End Card */}
          <div className="space-y-4 rounded-xl border border-border/70 bg-muted/25 p-4">
            <ToggleSwitch
              id="branding-end-card-enabled"
              checked={branding.end_card_enabled}
              onChange={(end_card_enabled) => updateBranding({ end_card_enabled })}
              label="Append 9:16 End Highlight Card"
              description="Switch the preview toggle above to 'End Card' to inspect the rendered card."
            />

            <div
              className={`grid grid-cols-1 gap-4 pt-1 md:grid-cols-2 ${
                !branding.end_card_enabled ? 'opacity-45 pointer-events-none' : ''
              }`}
            >
              <SliderField
                id="branding-end-card-seconds"
                label="End Card Duration"
                value={branding.end_card_seconds}
                min={0.5}
                max={5.0}
                step={0.1}
                displayValue={`${branding.end_card_seconds.toFixed(1)}s`}
                onChange={(end_card_seconds) => updateBranding({ end_card_seconds })}
              />

              <div>
                <FieldLabel htmlFor="branding-end-card-subtitle">End Card Call-to-Action</FieldLabel>
                <input
                  id="branding-end-card-subtitle"
                  type="text"
                  value={branding.end_card_subtitle}
                  onChange={(e) => updateBranding({ end_card_subtitle: e.target.value })}
                  className="w-full rounded-lg border border-border bg-background px-3 py-2 text-xs text-foreground outline-none focus:border-primary"
                />
              </div>
            </div>
          </div>
        </div>
      </StudioCard>

      {/* Output Render Specs */}
      <StudioCard
        title="9:16 Video Render & Encoding Parameters"
        description="FFmpeg libx264 output resolution, frame rate, quality CRF, and Stage 2 directory."
        badge={`${editor.target_width}×${editor.target_height}`}
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <FieldLabel htmlFor="editor-output-dir">Cclips Output Dir</FieldLabel>
            <input
              id="editor-output-dir"
              type="text"
              value={editor.output_dir}
              onChange={(e) => updateEditor({ output_dir: e.target.value })}
              className="w-full rounded-lg border border-border bg-muted px-3 py-2 font-mono text-xs text-foreground outline-none focus:border-primary"
            />
          </div>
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
              className="w-full rounded-lg border border-border bg-muted px-3 py-2 font-mono text-xs text-foreground outline-none focus:border-primary"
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
              className="w-full rounded-lg border border-border bg-muted px-3 py-2 font-mono text-xs text-foreground outline-none focus:border-primary"
            />
          </div>
          <div>
            <FieldLabel htmlFor="editor-fps">FPS</FieldLabel>
            <select
              id="editor-fps"
              value={editor.fps}
              onChange={(e) => updateEditor({ fps: Number(e.target.value) })}
              className="w-full rounded-lg border border-border bg-muted px-3 py-2 text-xs text-foreground outline-none focus:border-primary"
            >
              <option value={24}>24 fps (Cinematic)</option>
              <option value={30}>30 fps (Shorts Default)</option>
              <option value={60}>60 fps (High Motion)</option>
            </select>
          </div>
          <div>
            <FieldLabel htmlFor="editor-crf" hint="Lower = sharper">
              x264 CRF Quality ({editor.video_crf})
            </FieldLabel>
            <input
              id="editor-crf"
              type="range"
              min={14}
              max={32}
              value={editor.video_crf}
              onChange={(e) => updateEditor({ video_crf: Number(e.target.value) })}
              className="studio-slider mt-2"
            />
          </div>
          <div>
            <FieldLabel htmlFor="editor-preset">x264 Preset &amp; Audio</FieldLabel>
            <div className="grid grid-cols-2 gap-2">
              <select
                id="editor-preset"
                value={editor.video_preset}
                onChange={(e) => updateEditor({ video_preset: e.target.value })}
                className="rounded-lg border border-border bg-muted px-2 py-2 text-xs text-foreground outline-none focus:border-primary"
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
                className="rounded-lg border border-border bg-muted px-2 py-2 font-mono text-xs text-foreground outline-none focus:border-primary"
              >
                <option value="128k">128k</option>
                <option value="192k">192k</option>
                <option value="256k">256k</option>
              </select>
            </div>
          </div>
        </div>
      </StudioCard>
    </div>
  );
}
