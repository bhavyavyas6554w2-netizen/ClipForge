import {
  AVAILABLE_FONT_NAMES,
  FONT_PRESETS,
  createDefaultConfig,
} from '../data/presets';
import type {
  ChannelConfig,
  ClipForgeConfig,
  FacecamLayout,
  FacecamPosition,
  SocialPlatform,
  SubtitleAnimation,
  SubtitleFilter,
  SubtitlePosition,
  SubtitleWeight,
  WatermarkPosition,
  YouTubePrivacyStatus,
} from '../types/config';

const LAYOUT_ALIASES: Record<string, FacecamLayout> = {
  round: 'round',
  circle: 'round',
  square: 'square',
  rounded_square: 'square',
  top_half: 'top_half',
  half_top: 'top_half',
  half_video_half_facecam_top: 'top_half',
  bottom_half: 'bottom_half',
  half_bottom: 'bottom_half',
  half_reversed: 'bottom_half',
  left_split: 'left_split',
  split_left: 'left_split',
  left_right: 'left_split',
  left_right_split: 'left_split',
  right_split: 'right_split',
  split_right: 'right_split',
  left_right_reversed: 'right_split',
  right_left_split: 'right_split',
};

const FACECAM_POSITION_SET = new Set<FacecamPosition>([
  'top_left',
  'top_center',
  'top_right',
  'center',
  'bottom_left',
  'bottom_center',
  'bottom_right',
]);

const SUBTITLE_POSITION_SET = new Set<SubtitlePosition>(['top', 'center', 'bottom']);

const ANIMATION_ALIASES: Record<string, SubtitleAnimation> = {
  karaoke_color_fill: 'karaoke_color_fill',
  karaoke: 'karaoke_color_fill',
  karaoke_highlight: 'karaoke_color_fill',
  moving_background_box: 'moving_background_box',
  moving_box: 'moving_background_box',
  box: 'moving_background_box',
  active_word_pop: 'active_word_pop',
  scale_up: 'active_word_pop',
  active_word_pop_scale_up: 'active_word_pop',
  spring_elastic_pop_in: 'spring_elastic_pop_in',
  spring: 'spring_elastic_pop_in',
  elastic_pop_in: 'spring_elastic_pop_in',
  blur_in: 'blur_in',
  mask_slide_up: 'mask_slide_up',
  slide_up: 'mask_slide_up',
  drop_shadow: 'drop_shadow',
  thick_outer_stroke: 'thick_outer_stroke',
  stroke: 'thick_outer_stroke',
  glitch_rgb_split: 'glitch_rgb_split',
  glitch: 'glitch_rgb_split',
  rgb_split: 'glitch_rgb_split',
  tracking_expand: 'tracking_expand',
};

const FILTER_ALIASES: Record<string, SubtitleFilter> = {
  thick_outer_stroke: 'thick_outer_stroke',
  stroke: 'thick_outer_stroke',
  soft_white_glow: 'soft_white_glow',
  glow: 'soft_white_glow',
  deep_glow: 'deep_glow',
  soft_drop_shadow: 'soft_drop_shadow',
  shadow: 'soft_drop_shadow',
  hard_drop_shadow: 'hard_drop_shadow',
  dark_bottom_vignette: 'dark_bottom_vignette',
  vignette: 'dark_bottom_vignette',
  box: 'box',
  moving_box: 'box',
  karaoke_highlight: 'karaoke_highlight',
  gradient_overlay: 'gradient_overlay',
  halation: 'halation',
  glassmorphism: 'glassmorphism',
  metallic_chrome: 'metallic_chrome',
  chrome: 'metallic_chrome',
  chromatic_aberration: 'chromatic_aberration',
  '3d_extrude': '3d_extrude',
  bevel_emboss: '3d_extrude',
  motion_blur: 'motion_blur',
};

const WATERMARK_POSITIONS = new Set<WatermarkPosition>([
  'top_left',
  'top_right',
  'bottom_left',
  'bottom_right',
  'none',
]);

const PLATFORM_SET = new Set<SocialPlatform>(['youtube', 'instagram', 'facebook']);

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function asBool(value: unknown, fallback: boolean): boolean {
  return typeof value === 'boolean' ? value : fallback;
}

function asInt(value: unknown, fallback: number): number {
  if (typeof value === 'number' && Number.isFinite(value)) return Math.round(value);
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return Math.round(parsed);
  }
  return fallback;
}

function asFloat(value: unknown, fallback: number): number {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return fallback;
}

function asStr(value: unknown, fallback: string): string {
  return typeof value === 'string' && value.trim() !== '' ? value : fallback;
}

function asStrAllowEmpty(value: unknown, fallback: string): string {
  return typeof value === 'string' ? value : fallback;
}

function normalizeSlug(raw: string): string {
  return raw
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');
}

export function normalizeHexColor(raw: unknown, fallback: string): string {
  if (typeof raw !== 'string') return fallback;
  const cleaned = raw.trim().replace(/^#/, '');
  if (/^[0-9a-fA-F]{6}$/.test(cleaned)) {
    return `#${cleaned.toUpperCase()}`;
  }
  return fallback;
}

export function normalizeFacecamLayout(raw: unknown): FacecamLayout {
  if (typeof raw === 'string') {
    const key = normalizeSlug(raw);
    if (key in LAYOUT_ALIASES) return LAYOUT_ALIASES[key];
  }
  return 'round';
}

export function normalizeFacecamPosition(raw: unknown): FacecamPosition {
  if (typeof raw === 'string') {
    const key = normalizeSlug(raw) as FacecamPosition;
    if (FACECAM_POSITION_SET.has(key)) return key;
  }
  return 'top_right';
}

export function normalizeSubtitleFont(raw: unknown): string {
  if (typeof raw === 'string' && raw.trim() !== '') {
    const needle = raw.trim().toLowerCase();
    const slugNeedle = normalizeSlug(raw);
    const match = FONT_PRESETS.find(
      (f) => f.preset_name.toLowerCase() === needle || f.slug === slugNeedle,
    );
    if (match) return match.preset_name;
  }
  return 'Montserrat Captions';
}

export function normalizeSubtitleWeight(raw: unknown): SubtitleWeight {
  if (typeof raw === 'string') {
    const k = raw.trim().toLowerCase();
    if (k === 'regular' || k === 'normal' || k === '400') return 'regular';
    if (k === 'medium' || k === '500') return 'medium';
    if (k === 'bold' || k === 'semibold' || k === 'extrabold' || k === '700') return 'bold';
  }
  return 'bold';
}

export function normalizeSubtitlePosition(raw: unknown): SubtitlePosition {
  if (typeof raw === 'string') {
    const k = normalizeSlug(raw) as SubtitlePosition;
    if (SUBTITLE_POSITION_SET.has(k)) return k;
  }
  return 'bottom';
}

export function normalizeSubtitleAnimation(raw: unknown): SubtitleAnimation {
  if (typeof raw === 'string') {
    const k = normalizeSlug(raw);
    if (k in ANIMATION_ALIASES) return ANIMATION_ALIASES[k];
  }
  return 'karaoke_color_fill';
}

export function normalizeSubtitleFilter(raw: unknown): SubtitleFilter {
  if (typeof raw === 'string') {
    const k = normalizeSlug(raw);
    if (k in FILTER_ALIASES) return FILTER_ALIASES[k];
  }
  return 'thick_outer_stroke';
}

export function normalizeWatermarkPosition(raw: unknown): WatermarkPosition {
  if (typeof raw === 'string') {
    const k = normalizeSlug(raw);
    if (k === 'off' || k === 'disabled') return 'none';
    if (WATERMARK_POSITIONS.has(k as WatermarkPosition)) return k as WatermarkPosition;
  }
  return 'top_left';
}

export function normalizePlatforms(raw: unknown): SocialPlatform[] {
  if (!Array.isArray(raw)) return ['youtube', 'instagram', 'facebook'];
  const out: SocialPlatform[] = [];
  for (const item of raw) {
    if (typeof item !== 'string') continue;
    const k = item.trim().toLowerCase() as SocialPlatform;
    if (PLATFORM_SET.has(k) && !out.includes(k)) {
      out.push(k);
    }
  }
  return out;
}

export function normalizePrivacyStatus(raw: unknown): YouTubePrivacyStatus {
  if (typeof raw === 'string') {
    const k = raw.trim().toLowerCase();
    if (k === 'public' || k === 'unlisted' || k === 'private') return k;
  }
  return 'public';
}

export interface ImportResult {
  config: ClipForgeConfig;
  warnings: string[];
}

export function normalizeImportedConfig(rawInput: unknown): ImportResult {
  if (!rawInput || typeof rawInput !== 'object' || Array.isArray(rawInput)) {
    throw new Error('Root config.json must be a JSON object.');
  }
  const data = rawInput as Record<string, unknown>;
  const defaults = createDefaultConfig();
  const warnings: string[] = [];

  const brand_name = asStr(data.brand_name, defaults.brand_name);

  let channels: ChannelConfig[] = defaults.channels;
  if (Array.isArray(data.channels)) {
    channels = data.channels
      .filter((ch): ch is Record<string, unknown> => Boolean(ch && typeof ch === 'object'))
      .map((ch, idx) => {
        const name = asStr(ch.name, `Channel ${idx + 1}`);
        const channel_id = asStr(ch.channel_id, '');
        if (!channel_id) {
          warnings.push(`Channel "${name}" is missing channel_id.`);
        }
        return {
          name,
          channel_id,
          handle: typeof ch.handle === 'string' && ch.handle.trim() !== '' ? ch.handle.trim() : null,
          enabled: asBool(ch.enabled, true),
        };
      });
  }

  const scannerRaw = asRecord(data.scanner);
  const dlRaw = asRecord(data.download);
  const momentsRaw = asRecord(data.moments);
  const driveRaw = asRecord(data.drive);
  const editorRaw = asRecord(data.editor);
  const facecamRaw = asRecord(editorRaw.facecam);
  const subtitlesRaw = asRecord(editorRaw.subtitles);
  const brandingRaw = asRecord(editorRaw.branding);
  const scheduleRaw = asRecord(data.schedule);
  const uploaderRaw = asRecord(data.uploader);

  const rawWhisperLang = momentsRaw.whisper_language;
  const whisperLang =
    typeof rawWhisperLang === 'string' && rawWhisperLang.trim() !== ''
      ? rawWhisperLang.trim()
      : null;

  const hasCustomX = facecamRaw.x_offset !== undefined && facecamRaw.x_offset !== null;
  const hasCustomY = facecamRaw.y_offset !== undefined && facecamRaw.y_offset !== null;

  const normalized: ClipForgeConfig = {
    brand_name,
    channels,
    scanner: {
      lookback_hours: Math.max(1, asInt(scannerRaw.lookback_hours, defaults.scanner.lookback_hours)),
      max_rss_entries: Math.max(1, asInt(scannerRaw.max_rss_entries, defaults.scanner.max_rss_entries)),
      request_timeout_seconds: Math.max(
        1,
        asInt(scannerRaw.request_timeout_seconds, defaults.scanner.request_timeout_seconds),
      ),
      include_shorts: asBool(scannerRaw.include_shorts, defaults.scanner.include_shorts),
      english_only: asBool(scannerRaw.english_only, defaults.scanner.english_only),
      allow_unknown_language: asBool(
        scannerRaw.allow_unknown_language,
        defaults.scanner.allow_unknown_language,
      ),
    },
    download: {
      output_dir: asStr(dlRaw.output_dir, defaults.download.output_dir),
      chunks_dir: asStr(dlRaw.chunks_dir, defaults.download.chunks_dir),
      format_spec: asStr(dlRaw.format_spec, defaults.download.format_spec),
      format_sort: Array.isArray(dlRaw.format_sort)
        ? dlRaw.format_sort.map(String)
        : defaults.download.format_sort,
      js_runtimes: Array.isArray(dlRaw.js_runtimes)
        ? dlRaw.js_runtimes.map(String)
        : defaults.download.js_runtimes,
      merge_output_format: asStr(dlRaw.merge_output_format, defaults.download.merge_output_format),
      cookies_file: asStrAllowEmpty(dlRaw.cookies_file, defaults.download.cookies_file),
      chunk_duration_seconds: Math.max(
        60,
        asInt(dlRaw.chunk_duration_seconds, defaults.download.chunk_duration_seconds),
      ),
    },
    moments: {
      clips_dir: asStr(momentsRaw.clips_dir, defaults.moments.clips_dir),
      min_clip_seconds: asFloat(momentsRaw.min_clip_seconds, defaults.moments.min_clip_seconds),
      max_clip_seconds: asFloat(momentsRaw.max_clip_seconds, defaults.moments.max_clip_seconds),
      target_clip_seconds: asFloat(momentsRaw.target_clip_seconds, defaults.moments.target_clip_seconds),
      min_gap_seconds: asFloat(momentsRaw.min_gap_seconds, defaults.moments.min_gap_seconds),
      energy_threshold_z: asFloat(momentsRaw.energy_threshold_z, defaults.moments.energy_threshold_z),
      min_score_threshold: asFloat(momentsRaw.min_score_threshold, defaults.moments.min_score_threshold),
      whisper_model: asStr(momentsRaw.whisper_model, defaults.moments.whisper_model),
      whisper_device: asStr(momentsRaw.whisper_device, defaults.moments.whisper_device),
      whisper_compute_type: asStr(
        momentsRaw.whisper_compute_type,
        defaults.moments.whisper_compute_type,
      ),
      whisper_cpu_threads: Math.max(
        1,
        asInt(momentsRaw.whisper_cpu_threads, defaults.moments.whisper_cpu_threads),
      ),
      whisper_language: whisperLang,
      freellm_model: asStr(momentsRaw.freellm_model, defaults.moments.freellm_model),
      freellm_timeout_seconds: Math.max(
        10,
        asInt(momentsRaw.freellm_timeout_seconds, defaults.moments.freellm_timeout_seconds),
      ),
      reencode_clips: asBool(momentsRaw.reencode_clips, defaults.moments.reencode_clips),
      deduplicate_clips: asBool(
        momentsRaw.deduplicate_clips,
        defaults.moments.deduplicate_clips,
      ),
      dedup_overlap_ratio: Math.min(
        1.0,
        Math.max(
          0.1,
          asFloat(momentsRaw.dedup_overlap_ratio, defaults.moments.dedup_overlap_ratio),
        ),
      ),
      clip_history_file: asStr(
        momentsRaw.clip_history_file,
        defaults.moments.clip_history_file,
      ),
    },
    drive: {
      aclips_folder_name: asStr(driveRaw.aclips_folder_name, defaults.drive.aclips_folder_name),
      cclips_folder_name: asStr(driveRaw.cclips_folder_name, defaults.drive.cclips_folder_name),
      pclips_folder_name: asStr(driveRaw.pclips_folder_name, defaults.drive.pclips_folder_name),
      top_k: Math.max(1, asInt(driveRaw.top_k, defaults.drive.top_k)),
    },
    editor: {
      output_dir: asStr(editorRaw.output_dir, defaults.editor.output_dir),
      target_width: asInt(editorRaw.target_width, defaults.editor.target_width),
      target_height: asInt(editorRaw.target_height, defaults.editor.target_height),
      fps: asInt(editorRaw.fps, defaults.editor.fps),
      video_crf: asInt(editorRaw.video_crf, defaults.editor.video_crf),
      video_preset: asStr(editorRaw.video_preset, defaults.editor.video_preset),
      audio_bitrate: asStr(editorRaw.audio_bitrate, defaults.editor.audio_bitrate),
      facecam: {
        enabled: asBool(facecamRaw.enabled, defaults.editor.facecam.enabled),
        layout: normalizeFacecamLayout(facecamRaw.layout ?? defaults.editor.facecam.layout),
        radius: Math.max(0, asInt(facecamRaw.radius, defaults.editor.facecam.radius)),
        size_ratio: Math.min(
          0.55,
          Math.max(0.14, asFloat(facecamRaw.size_ratio, defaults.editor.facecam.size_ratio)),
        ),
        split_ratio: Math.min(
          0.75,
          Math.max(0.25, asFloat(facecamRaw.split_ratio, defaults.editor.facecam.split_ratio)),
        ),
        position: normalizeFacecamPosition(
          facecamRaw.position ?? defaults.editor.facecam.position,
        ),
        margin_x: Math.max(0, asInt(facecamRaw.margin_x, defaults.editor.facecam.margin_x)),
        margin_y: Math.max(0, asInt(facecamRaw.margin_y, defaults.editor.facecam.margin_y)),
        ...(hasCustomX ? { x_offset: asInt(facecamRaw.x_offset, 0) } : {}),
        ...(hasCustomY ? { y_offset: asInt(facecamRaw.y_offset, 0) } : {}),
        sample_frames: Math.max(
          3,
          asInt(facecamRaw.sample_frames, defaults.editor.facecam.sample_frames),
        ),
        min_detection_confidence: Math.min(
          0.99,
          Math.max(
            0.1,
            asFloat(
              facecamRaw.min_detection_confidence,
              defaults.editor.facecam.min_detection_confidence,
            ),
          ),
        ),
        ...(typeof facecamRaw.model_path === 'string' && facecamRaw.model_path.trim() !== ''
          ? { model_path: facecamRaw.model_path.trim() }
          : {}),
      },
      subtitles: {
        enabled: asBool(subtitlesRaw.enabled, defaults.editor.subtitles.enabled),
        font: normalizeSubtitleFont(subtitlesRaw.font ?? defaults.editor.subtitles.font),
        available_fonts: [...AVAILABLE_FONT_NAMES],
        size: Math.max(24, asInt(subtitlesRaw.size, defaults.editor.subtitles.size)),
        position: normalizeSubtitlePosition(
          subtitlesRaw.position ?? defaults.editor.subtitles.position,
        ),
        weight: normalizeSubtitleWeight(subtitlesRaw.weight ?? defaults.editor.subtitles.weight),
        animation: normalizeSubtitleAnimation(
          subtitlesRaw.animation ?? defaults.editor.subtitles.animation,
        ),
        filter: normalizeSubtitleFilter(subtitlesRaw.filter ?? defaults.editor.subtitles.filter),
        fonts_dir: asStr(subtitlesRaw.fonts_dir, defaults.editor.subtitles.fonts_dir),
        max_words_per_line: Math.max(
          1,
          asInt(subtitlesRaw.max_words_per_line, defaults.editor.subtitles.max_words_per_line),
        ),
        primary_color: normalizeHexColor(
          subtitlesRaw.primary_color,
          defaults.editor.subtitles.primary_color,
        ),
        highlight_color: normalizeHexColor(
          subtitlesRaw.highlight_color,
          defaults.editor.subtitles.highlight_color,
        ),
        ...(typeof subtitlesRaw.whisper_model === 'string' &&
        subtitlesRaw.whisper_model.trim() !== ''
          ? { whisper_model: subtitlesRaw.whisper_model.trim() }
          : {}),
      },
      branding: {
        enabled: asBool(brandingRaw.enabled, defaults.editor.branding.enabled),
        brand_text: asStr(brandingRaw.brand_text, brand_name),
        watermark_position: normalizeWatermarkPosition(
          brandingRaw.watermark_position ?? defaults.editor.branding.watermark_position,
        ),
        watermark_opacity: Math.min(
          1.0,
          Math.max(
            0.15,
            asFloat(brandingRaw.watermark_opacity, defaults.editor.branding.watermark_opacity),
          ),
        ),
        end_card_enabled: asBool(
          brandingRaw.end_card_enabled,
          defaults.editor.branding.end_card_enabled,
        ),
        end_card_seconds: Math.max(
          0,
          asFloat(brandingRaw.end_card_seconds, defaults.editor.branding.end_card_seconds),
        ),
        end_card_subtitle: asStr(
          brandingRaw.end_card_subtitle,
          defaults.editor.branding.end_card_subtitle,
        ),
      },
    },
    schedule: {
      edit_start_time: asStr(scheduleRaw.edit_start_time, defaults.schedule.edit_start_time),
      upload_start_time: asStr(scheduleRaw.upload_start_time, defaults.schedule.upload_start_time),
      upload_interval_minutes: Math.max(
        1,
        asInt(scheduleRaw.upload_interval_minutes, defaults.schedule.upload_interval_minutes),
      ),
      daily_upload_cap: Math.max(
        1,
        asInt(scheduleRaw.daily_upload_cap, defaults.schedule.daily_upload_cap),
      ),
      backlog_alert_days: Math.max(
        1,
        asInt(scheduleRaw.backlog_alert_days, defaults.schedule.backlog_alert_days),
      ),
      timezone: asStr(scheduleRaw.timezone, defaults.schedule.timezone),
      state_file: asStr(scheduleRaw.state_file, defaults.schedule.state_file),
      platforms:
        scheduleRaw.platforms !== undefined
          ? normalizePlatforms(scheduleRaw.platforms)
          : defaults.schedule.platforms,
    },
    uploader: {
      youtube_privacy_status: normalizePrivacyStatus(
        uploaderRaw.youtube_privacy_status ?? defaults.uploader.youtube_privacy_status,
      ),
      youtube_category_id: asStr(
        uploaderRaw.youtube_category_id,
        defaults.uploader.youtube_category_id,
      ),
      graph_api_version: asStr(
        uploaderRaw.graph_api_version,
        defaults.uploader.graph_api_version,
      ),
      request_timeout_seconds: Math.max(
        10,
        asInt(uploaderRaw.request_timeout_seconds, defaults.uploader.request_timeout_seconds),
      ),
    },
  };

  return { config: normalized, warnings };
}

export function serializeConfigForExport(cfg: ClipForgeConfig): Record<string, unknown> {
  const facecamOut: Record<string, unknown> = {
    enabled: Boolean(cfg.editor.facecam.enabled),
    layout: normalizeFacecamLayout(cfg.editor.facecam.layout),
    radius: Math.max(0, Math.round(cfg.editor.facecam.radius)),
    size_ratio: Number(Math.min(0.55, Math.max(0.14, cfg.editor.facecam.size_ratio)).toFixed(2)),
    split_ratio: Number(Math.min(0.75, Math.max(0.25, cfg.editor.facecam.split_ratio)).toFixed(2)),
    position: normalizeFacecamPosition(cfg.editor.facecam.position),
    margin_x: Math.max(0, Math.round(cfg.editor.facecam.margin_x)),
    margin_y: Math.max(0, Math.round(cfg.editor.facecam.margin_y)),
    sample_frames: Math.max(3, Math.round(cfg.editor.facecam.sample_frames)),
    min_detection_confidence: Number(
      Math.min(0.99, Math.max(0.1, cfg.editor.facecam.min_detection_confidence)).toFixed(2),
    ),
  };

  if (cfg.editor.facecam.x_offset != null && cfg.editor.facecam.y_offset != null) {
    facecamOut.x_offset = Math.round(cfg.editor.facecam.x_offset);
    facecamOut.y_offset = Math.round(cfg.editor.facecam.y_offset);
  }
  if (cfg.editor.facecam.model_path && cfg.editor.facecam.model_path.trim() !== '') {
    facecamOut.model_path = cfg.editor.facecam.model_path.trim();
  }

  const subtitlesOut: Record<string, unknown> = {
    enabled: Boolean(cfg.editor.subtitles.enabled),
    font: normalizeSubtitleFont(cfg.editor.subtitles.font),
    available_fonts: [...AVAILABLE_FONT_NAMES],
    size: Math.max(24, Math.round(cfg.editor.subtitles.size)),
    position: normalizeSubtitlePosition(cfg.editor.subtitles.position),
    weight: normalizeSubtitleWeight(cfg.editor.subtitles.weight),
    animation: normalizeSubtitleAnimation(cfg.editor.subtitles.animation),
    filter: normalizeSubtitleFilter(cfg.editor.subtitles.filter),
    fonts_dir: cfg.editor.subtitles.fonts_dir.trim() || 'assets/fonts',
    max_words_per_line: Math.max(1, Math.round(cfg.editor.subtitles.max_words_per_line)),
    primary_color: normalizeHexColor(cfg.editor.subtitles.primary_color, '#FFFFFF'),
    highlight_color: normalizeHexColor(cfg.editor.subtitles.highlight_color, '#FFE600'),
  };
  if (
    cfg.editor.subtitles.whisper_model &&
    cfg.editor.subtitles.whisper_model.trim() !== '' &&
    cfg.editor.subtitles.whisper_model.trim() !== cfg.moments.whisper_model
  ) {
    subtitlesOut.whisper_model = cfg.editor.subtitles.whisper_model.trim();
  }

  return {
    brand_name: cfg.brand_name.trim() || 'ClipForge',
    channels: cfg.channels.map((ch) => ({
      name: ch.name.trim(),
      channel_id: ch.channel_id.trim(),
      handle: ch.handle && ch.handle.trim() !== '' ? ch.handle.trim() : null,
      enabled: Boolean(ch.enabled),
    })),
    scanner: {
      lookback_hours: Math.max(1, Math.round(cfg.scanner.lookback_hours)),
      max_rss_entries: Math.max(1, Math.round(cfg.scanner.max_rss_entries)),
      request_timeout_seconds: Math.max(1, Math.round(cfg.scanner.request_timeout_seconds)),
      include_shorts: Boolean(cfg.scanner.include_shorts),
      english_only: Boolean(cfg.scanner.english_only),
      allow_unknown_language: Boolean(cfg.scanner.allow_unknown_language),
    },
    download: {
      output_dir: cfg.download.output_dir.trim() || 'temp/downloads',
      chunks_dir: cfg.download.chunks_dir.trim() || 'temp/chunks',
      format_spec: cfg.download.format_spec.trim(),
      format_sort: [...cfg.download.format_sort],
      js_runtimes: [...cfg.download.js_runtimes],
      merge_output_format: cfg.download.merge_output_format.trim() || 'mp4',
      cookies_file: cfg.download.cookies_file.trim(),
      chunk_duration_seconds: Math.max(60, Math.round(cfg.download.chunk_duration_seconds)),
    },
    moments: {
      clips_dir: cfg.moments.clips_dir.trim() || 'temp/aclips',
      min_clip_seconds: Number(cfg.moments.min_clip_seconds.toFixed(1)),
      max_clip_seconds: Number(cfg.moments.max_clip_seconds.toFixed(1)),
      target_clip_seconds: Number(cfg.moments.target_clip_seconds.toFixed(1)),
      min_gap_seconds: Number(cfg.moments.min_gap_seconds.toFixed(1)),
      energy_threshold_z: Number(cfg.moments.energy_threshold_z.toFixed(2)),
      min_score_threshold: Number(cfg.moments.min_score_threshold.toFixed(2)),
      whisper_model: cfg.moments.whisper_model.trim() || 'base',
      whisper_device: cfg.moments.whisper_device.trim() || 'cpu',
      whisper_compute_type: cfg.moments.whisper_compute_type.trim() || 'int8',
      whisper_cpu_threads: Math.max(1, Math.round(cfg.moments.whisper_cpu_threads)),
      whisper_language:
        cfg.moments.whisper_language && cfg.moments.whisper_language.trim() !== ''
          ? cfg.moments.whisper_language.trim()
          : null,
      freellm_model: cfg.moments.freellm_model.trim() || 'gpt-4o-mini',
      freellm_timeout_seconds: Math.max(10, Math.round(cfg.moments.freellm_timeout_seconds)),
      reencode_clips: Boolean(cfg.moments.reencode_clips),
      deduplicate_clips: Boolean(cfg.moments.deduplicate_clips),
      dedup_overlap_ratio: Number(
        Math.min(1.0, Math.max(0.1, cfg.moments.dedup_overlap_ratio)).toFixed(2),
      ),
      clip_history_file: cfg.moments.clip_history_file.trim() || 'temp/clip_history.json',
    },
    drive: {
      aclips_folder_name: cfg.drive.aclips_folder_name.trim() || 'Aclips',
      cclips_folder_name: cfg.drive.cclips_folder_name.trim() || 'Cclips',
      pclips_folder_name: cfg.drive.pclips_folder_name.trim() || 'Pclips',
      top_k: Math.max(1, Math.round(cfg.drive.top_k)),
    },
    editor: {
      output_dir: cfg.editor.output_dir.trim() || 'temp/cclips',
      target_width: Math.max(64, Math.round(cfg.editor.target_width)),
      target_height: Math.max(64, Math.round(cfg.editor.target_height)),
      fps: Math.max(15, Math.round(cfg.editor.fps)),
      video_crf: Math.min(51, Math.max(0, Math.round(cfg.editor.video_crf))),
      video_preset: cfg.editor.video_preset.trim() || 'fast',
      audio_bitrate: cfg.editor.audio_bitrate.trim() || '192k',
      facecam: facecamOut,
      subtitles: subtitlesOut,
      branding: {
        enabled: Boolean(cfg.editor.branding.enabled),
        brand_text: cfg.editor.branding.brand_text.trim() || cfg.brand_name.trim() || 'ClipForge',
        watermark_position: normalizeWatermarkPosition(cfg.editor.branding.watermark_position),
        watermark_opacity: Number(
          Math.min(1.0, Math.max(0.15, cfg.editor.branding.watermark_opacity)).toFixed(2),
        ),
        end_card_enabled: Boolean(cfg.editor.branding.end_card_enabled),
        end_card_seconds: Number(Math.max(0, cfg.editor.branding.end_card_seconds).toFixed(1)),
        end_card_subtitle:
          cfg.editor.branding.end_card_subtitle.trim() || 'Subscribe & Follow',
      },
    },
    schedule: {
      edit_start_time: cfg.schedule.edit_start_time.trim() || '05:00',
      upload_start_time: cfg.schedule.upload_start_time.trim() || '07:00',
      upload_interval_minutes: Math.max(1, Math.round(cfg.schedule.upload_interval_minutes)),
      daily_upload_cap: Math.max(1, Math.round(cfg.schedule.daily_upload_cap)),
      backlog_alert_days: Math.max(1, Math.round(cfg.schedule.backlog_alert_days)),
      timezone: cfg.schedule.timezone.trim() || 'UTC',
      state_file: cfg.schedule.state_file.trim() || 'temp/scheduler_state.json',
      platforms: normalizePlatforms(cfg.schedule.platforms),
    },
    uploader: {
      youtube_privacy_status: normalizePrivacyStatus(cfg.uploader.youtube_privacy_status),
      youtube_category_id: cfg.uploader.youtube_category_id.trim() || '20',
      graph_api_version: cfg.uploader.graph_api_version.trim() || 'v21.0',
      request_timeout_seconds: Math.max(10, Math.round(cfg.uploader.request_timeout_seconds)),
    },
  };
}

export interface ValidationIssue {
  path: string;
  message: string;
  severity: 'error' | 'warning';
}

const HHMM_RE = /^([01]\d|2[0-3]):[0-5]\d$/;

export function validateConfig(cfg: ClipForgeConfig): ValidationIssue[] {
  const issues: ValidationIssue[] = [];

  if (!cfg.brand_name.trim()) {
    issues.push({ path: 'brand_name', message: 'Brand name cannot be empty.', severity: 'error' });
  }
  if (cfg.channels.length === 0) {
    issues.push({
      path: 'channels',
      message: 'No source channels configured.',
      severity: 'warning',
    });
  } else {
    cfg.channels.forEach((ch, idx) => {
      if (!ch.name.trim()) {
        issues.push({
          path: `channels[${idx}].name`,
          message: `Channel #${idx + 1} needs a display name.`,
          severity: 'error',
        });
      }
      if (!ch.channel_id.trim()) {
        issues.push({
          path: `channels[${idx}].channel_id`,
          message: `Channel "${ch.name || idx + 1}" needs a YouTube channel_id (UC...).`,
          severity: 'error',
        });
      }
    });
    if (cfg.channels.every((c) => !c.enabled)) {
      issues.push({
        path: 'channels',
        message: 'All channels are currently disabled; daily scan will find 0 videos.',
        severity: 'warning',
      });
    }
  }

  if (cfg.moments.min_clip_seconds > cfg.moments.max_clip_seconds) {
    issues.push({
      path: 'moments.min_clip_seconds',
      message: 'Min clip seconds must be <= max clip seconds.',
      severity: 'error',
    });
  }
  if (cfg.moments.deduplicate_clips && !cfg.moments.clip_history_file.trim()) {
    issues.push({
      path: 'moments.clip_history_file',
      message: 'Clip history file path is required when deduplication is enabled.',
      severity: 'error',
    });
  }

  if (!HHMM_RE.test(cfg.schedule.edit_start_time.trim())) {
    issues.push({
      path: 'schedule.edit_start_time',
      message: 'Edit start time must be 24-hour HH:MM (e.g. 05:00).',
      severity: 'error',
    });
  }
  if (!HHMM_RE.test(cfg.schedule.upload_start_time.trim())) {
    issues.push({
      path: 'schedule.upload_start_time',
      message: 'Upload start time must be 24-hour HH:MM (e.g. 07:00).',
      severity: 'error',
    });
  }
  if (cfg.schedule.platforms.length === 0) {
    issues.push({
      path: 'schedule.platforms',
      message: 'Select at least one target upload platform.',
      severity: 'warning',
    });
  }

  return issues;
}

export function computeDailyUploadSlotsPreview(
  startHHMM: string,
  intervalMinutes: number,
  cap: number,
): string[] {
  const m = HHMM_RE.exec(startHHMM.trim());
  const baseH = m ? Number(m[1]) : 7;
  const baseM = m ? Number(startHHMM.trim().split(':')[1]) : 0;
  const startTotal = baseH * 60 + baseM;
  const count = Math.min(24, Math.max(1, Math.round(cap)));
  const step = Math.max(1, Math.round(intervalMinutes));
  const slots: string[] = [];
  for (let i = 0; i < count; i++) {
    const mins = (startTotal + i * step) % (24 * 60);
    const hh = String(Math.floor(mins / 60)).padStart(2, '0');
    const mm = String(mins % 60).padStart(2, '0');
    slots.push(`${hh}:${mm}`);
  }
  return slots;
}
