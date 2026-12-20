import type { ClipForgeConfig, PoTokenMode } from '../../types/config';
import {
  FieldLabel,
  PanelHeader,
  SliderField,
  StudioCard,
  ToggleSwitch,
} from '../ui/StudioControls';

interface PipelinePanelProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
}

export function PipelinePanel({ config, onChange }: PipelinePanelProps) {
  const { download, moments, drive } = config;

  const updateDownload = (patch: Partial<typeof download>) => {
    onChange((prev) => ({ ...prev, download: { ...prev.download, ...patch } }));
  };

  const updateMoments = (patch: Partial<typeof moments>) => {
    onChange((prev) => ({ ...prev, moments: { ...prev.moments, ...patch } }));
  };

  const updateDrive = (patch: Partial<typeof drive>) => {
    onChange((prev) => ({ ...prev, drive: { ...prev.drive, ...patch } }));
  };

  return (
    <div className="space-y-5">
      <PanelHeader
        title="Pipeline"
        description="librosa audio energy peaks, faster-whisper CPU transcription, FreeLLM scoring, yt-dlp chunker, and Google Drive staging."
      />

      {/* Card 1: Best-Moment Extraction & AI Scoring */}
      <StudioCard
        title="Best-Moment Extraction & AI Scoring"
        description="Hybrid librosa energy curve + faster-whisper (CPU int8) + OpenAI-compatible FreeLLMAPI ranking."
        badge={`${moments.min_clip_seconds}s–${moments.max_clip_seconds}s`}
      >
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
            <SliderField
              id="moments-min-sec"
              label="Min Clip Length"
              value={moments.min_clip_seconds}
              min={5}
              max={60}
              step={1}
              unit="s"
              onChange={(min_clip_seconds) => updateMoments({ min_clip_seconds })}
            />
            <SliderField
              id="moments-max-sec"
              label="Max Clip Length"
              value={moments.max_clip_seconds}
              min={15}
              max={120}
              step={1}
              unit="s"
              onChange={(max_clip_seconds) => updateMoments({ max_clip_seconds })}
            />
            <SliderField
              id="moments-target-sec"
              label="Target Clip Length"
              value={moments.target_clip_seconds}
              min={15}
              max={90}
              step={1}
              unit="s"
              onChange={(target_clip_seconds) => updateMoments({ target_clip_seconds })}
            />
            <SliderField
              id="moments-min-gap"
              label="Minimum Peak Gap"
              value={moments.min_gap_seconds}
              min={5}
              max={60}
              step={1}
              unit="s"
              onChange={(min_gap_seconds) => updateMoments({ min_gap_seconds })}
            />
            <SliderField
              id="moments-energy-z"
              label="Energy Threshold (Z-Score)"
              value={moments.energy_threshold_z}
              min={0.2}
              max={3.0}
              step={0.1}
              displayValue={moments.energy_threshold_z.toFixed(1)}
              onChange={(energy_threshold_z) => updateMoments({ energy_threshold_z })}
            />
            <SliderField
              id="moments-score-threshold"
              label="Min Composite Score"
              value={moments.min_score_threshold}
              min={0.1}
              max={0.95}
              step={0.05}
              displayValue={moments.min_score_threshold.toFixed(2)}
              onChange={(min_score_threshold) => updateMoments({ min_score_threshold })}
            />
          </div>

          <div className="grid grid-cols-1 gap-4 border-t border-border pt-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <FieldLabel htmlFor="moments-clips-dir">Stage 1 Clips Dir</FieldLabel>
              <input
                id="moments-clips-dir"
                type="text"
                value={moments.clips_dir}
                onChange={(e) => updateMoments({ clips_dir: e.target.value })}
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
            <div>
              <FieldLabel htmlFor="moments-whisper-model">Whisper Model</FieldLabel>
              <select
                id="moments-whisper-model"
                value={moments.whisper_model}
                onChange={(e) => updateMoments({ whisper_model: e.target.value })}
                className="w-full cursor-pointer rounded-full border border-border bg-accent px-4 py-2 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              >
                {['tiny', 'base', 'small', 'medium', 'large-v3'].map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <FieldLabel htmlFor="moments-freellm-model">FreeLLM Model</FieldLabel>
              <input
                id="moments-freellm-model"
                type="text"
                value={moments.freellm_model}
                onChange={(e) => updateMoments({ freellm_model: e.target.value })}
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
            <div>
              <FieldLabel htmlFor="moments-whisper-lang">Whisper Language (blank = auto)</FieldLabel>
              <input
                id="moments-whisper-lang"
                type="text"
                value={moments.whisper_language ?? ''}
                placeholder="auto"
                onChange={(e) =>
                  updateMoments({
                    whisper_language: e.target.value.trim() === '' ? null : e.target.value.trim(),
                  })
                }
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
            <div>
              <FieldLabel htmlFor="moments-cpu-threads">Whisper CPU Threads</FieldLabel>
              <input
                id="moments-cpu-threads"
                type="number"
                min={1}
                max={16}
                value={moments.whisper_cpu_threads}
                onChange={(e) => updateMoments({ whisper_cpu_threads: Number(e.target.value) })}
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
            <div>
              <FieldLabel htmlFor="moments-freellm-timeout">FreeLLM Timeout (s)</FieldLabel>
              <input
                id="moments-freellm-timeout"
                type="number"
                min={30}
                max={300}
                value={moments.freellm_timeout_seconds}
                onChange={(e) =>
                  updateMoments({ freellm_timeout_seconds: Number(e.target.value) })
                }
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
          </div>

          <div className="cf-recessed-surface rounded-2xl px-4 py-3">
            <ToggleSwitch
              id="moments-reencode"
              checked={moments.reencode_clips}
              onChange={(reencode_clips) => updateMoments({ reencode_clips })}
              label="Frame-Accurate Clip Re-Encode"
              description="Re-encode extracted Stage 1 Aclips/ cleanly at keyframe boundaries."
            />
          </div>

          <div className="cf-recessed-surface space-y-3 rounded-2xl p-4">
            <ToggleSwitch
              id="moments-deduplicate-clips"
              checked={moments.deduplicate_clips}
              onChange={(deduplicate_clips) => updateMoments({ deduplicate_clips })}
              label="Skip Already-Clipped Segments"
              description="Re-scanned videos won't re-select previously clipped timestamps while keeping unused segments eligible."
            />

            <div className="border-l-2 border-border pl-4">
              <div
                className={`grid grid-cols-1 gap-4 rounded-2xl border border-border bg-background/50 p-4 md:grid-cols-2 ${
                  !moments.deduplicate_clips ? 'pointer-events-none opacity-45' : ''
                }`}
              >
                <SliderField
                  id="moments-dedup-overlap"
                  label="Duplicate Overlap Threshold (%)"
                  value={Math.round(moments.dedup_overlap_ratio * 100)}
                  min={10}
                  max={100}
                  step={5}
                  unit="%"
                  disabled={!moments.deduplicate_clips}
                  hint="Skip a candidate if overlap >= this threshold for the same video_id."
                  onChange={(pct) =>
                    updateMoments({ dedup_overlap_ratio: Number((pct / 100).toFixed(2)) })
                  }
                />

                <div>
                  <FieldLabel htmlFor="moments-clip-history-file" hint="Persistent history JSON">
                    Clip History File
                  </FieldLabel>
                  <input
                    id="moments-clip-history-file"
                    type="text"
                    disabled={!moments.deduplicate_clips}
                    value={moments.clip_history_file}
                    onChange={(e) => updateMoments({ clip_history_file: e.target.value })}
                    className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)] disabled:cursor-not-allowed"
                  />
                </div>
              </div>
            </div>
          </div>
        </div>
      </StudioCard>

      {/* Card 2: yt-dlp Downloader & 1-Hour Chunker */}
      <StudioCard
        title="yt-dlp Downloader & 1-Hour Chunker"
        description="Cookie-less PO Token first strategy (bgutil + Deno), multi-client cascade, optional cookies.txt fallback, and FFmpeg chunk duration."
      >
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <FieldLabel htmlFor="dl-output-dir">Downloads Dir</FieldLabel>
              <input
                id="dl-output-dir"
                type="text"
                value={download.output_dir}
                onChange={(e) => updateDownload({ output_dir: e.target.value })}
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
            <div>
              <FieldLabel htmlFor="dl-chunks-dir">Chunks Dir</FieldLabel>
              <input
                id="dl-chunks-dir"
                type="text"
                value={download.chunks_dir}
                onChange={(e) => updateDownload({ chunks_dir: e.target.value })}
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
            <div>
              <FieldLabel htmlFor="dl-cookies-file" hint="Optional non-mutating fallback only">
                Cookies File Path
              </FieldLabel>
              <input
                id="dl-cookies-file"
                type="text"
                value={download.cookies_file}
                onChange={(e) => updateDownload({ cookies_file: e.target.value })}
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
            <div>
              <FieldLabel htmlFor="dl-chunk-secs" hint="3600 = 1 hour">
                Chunk Duration (seconds)
              </FieldLabel>
              <input
                id="dl-chunk-secs"
                type="number"
                min={60}
                max={14400}
                step={60}
                value={download.chunk_duration_seconds}
                onChange={(e) => updateDownload({ chunk_duration_seconds: Number(e.target.value) })}
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
            <div>
              <FieldLabel htmlFor="dl-pot-mode">PO Token Mode</FieldLabel>
              <select
                id="dl-pot-mode"
                value={download.po_token_mode}
                onChange={(e) => updateDownload({ po_token_mode: e.target.value as PoTokenMode })}
                className="w-full cursor-pointer rounded-full border border-border bg-accent px-4 py-2 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              >
                <option value="auto">auto (local HTTP server + Deno script fallback)</option>
                <option value="server">server (HTTP provider only)</option>
                <option value="script">script (Deno/Node per-call script)</option>
                <option value="off">off (disable PO token provider)</option>
              </select>
            </div>
            <div>
              <FieldLabel htmlFor="dl-pot-url">PO Token Server URL</FieldLabel>
              <input
                id="dl-pot-url"
                type="text"
                value={download.po_token_server_url}
                onChange={(e) => updateDownload({ po_token_server_url: e.target.value })}
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
            <div className="sm:col-span-2">
              <FieldLabel
                htmlFor="dl-player-clients"
                hint="Comma-separated YouTube client cascade (cookie-less first)"
              >
                YouTube Player Clients
              </FieldLabel>
              <input
                id="dl-player-clients"
                type="text"
                value={download.player_clients.join(', ')}
                onChange={(e) =>
                  updateDownload({
                    player_clients: e.target.value
                      .split(',')
                      .map((s) => s.trim())
                      .filter(Boolean),
                  })
                }
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-[11px] text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
            <div className="sm:col-span-2">
              <FieldLabel
                htmlFor="dl-format-spec"
                hint="Prioritizes English & AI-dubbed tracks when Scanner English-Only is enabled"
              >
                yt-dlp Format Spec
              </FieldLabel>
              <input
                id="dl-format-spec"
                type="text"
                value={download.format_spec}
                onChange={(e) => updateDownload({ format_spec: e.target.value })}
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-[11px] text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="cf-recessed-surface rounded-2xl px-4 py-3">
              <ToggleSwitch
                id="dl-use-po-token"
                checked={download.use_po_token}
                onChange={(use_po_token) => updateDownload({ use_po_token })}
                label="PO Token First (bgutil)"
                description="Mint headless YouTube PO tokens via Deno before trying cookies."
              />
            </div>
            <div className="cf-recessed-surface rounded-2xl px-4 py-3">
              <ToggleSwitch
                id="dl-cookies-fallback"
                checked={download.cookies_fallback}
                onChange={(cookies_fallback) => updateDownload({ cookies_fallback })}
                label="Optional Cookies Fallback"
                description="Try a non-mutating copy of cookies.txt only if cookie-less clients fail."
              />
            </div>
          </div>
        </div>
      </StudioCard>

      {/* Card 3: Google Drive Stage Folders & Top-K Selector */}
      <StudioCard
        title="Google Drive Stage Folders & Top-K"
        description="Stage folder names on Google Drive and cross-channel Top-K ranking count."
        badge={`Top-${drive.top_k}`}
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <FieldLabel htmlFor="drive-aclips">Stage 1 Folder</FieldLabel>
            <input
              id="drive-aclips"
              type="text"
              value={drive.aclips_folder_name}
              onChange={(e) => updateDrive({ aclips_folder_name: e.target.value })}
              className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
            />
          </div>
          <div>
            <FieldLabel htmlFor="drive-cclips">Stage 2 Folder</FieldLabel>
            <input
              id="drive-cclips"
              type="text"
              value={drive.cclips_folder_name}
              onChange={(e) => updateDrive({ cclips_folder_name: e.target.value })}
              className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
            />
          </div>
          <div>
            <FieldLabel htmlFor="drive-pclips">Backlog Folder</FieldLabel>
            <input
              id="drive-pclips"
              type="text"
              value={drive.pclips_folder_name}
              onChange={(e) => updateDrive({ pclips_folder_name: e.target.value })}
              className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
            />
          </div>
          <div>
            <FieldLabel htmlFor="drive-topk">Daily Top-K Pick</FieldLabel>
            <input
              id="drive-topk"
              type="number"
              min={1}
              max={20}
              value={drive.top_k}
              onChange={(e) => updateDrive({ top_k: Number(e.target.value) })}
              className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs tabular-nums text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
            />
          </div>
        </div>
      </StudioCard>
    </div>
  );
}
