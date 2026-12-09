export type FacecamLayout =
  | 'round'
  | 'square'
  | 'top_half'
  | 'bottom_half'
  | 'left_split'
  | 'right_split';

export type FacecamPosition =
  | 'top_left'
  | 'top_center'
  | 'top_right'
  | 'center'
  | 'bottom_left'
  | 'bottom_center'
  | 'bottom_right';

export type SubtitlePosition = 'top' | 'center' | 'bottom';

export type SubtitleWeight = 'regular' | 'medium' | 'bold';

export type SubtitleAnimation =
  | 'karaoke_color_fill'
  | 'moving_background_box'
  | 'active_word_pop'
  | 'spring_elastic_pop_in'
  | 'blur_in'
  | 'mask_slide_up'
  | 'drop_shadow'
  | 'thick_outer_stroke'
  | 'glitch_rgb_split'
  | 'tracking_expand';

export type SubtitleFilter =
  | 'thick_outer_stroke'
  | 'soft_white_glow'
  | 'deep_glow'
  | 'halation'
  | 'soft_drop_shadow'
  | 'hard_drop_shadow'
  | 'dark_bottom_vignette'
  | 'gradient_overlay'
  | 'box'
  | 'karaoke_highlight'
  | 'glassmorphism'
  | 'metallic_chrome'
  | 'chromatic_aberration'
  | '3d_extrude'
  | 'motion_blur';

export type WatermarkPosition =
  | 'top_left'
  | 'top_right'
  | 'bottom_left'
  | 'bottom_right'
  | 'none';

export type SocialPlatform = 'youtube' | 'instagram' | 'facebook';

export type YouTubePrivacyStatus = 'public' | 'unlisted' | 'private';

export interface ChannelConfig {
  name: string;
  channel_id: string;
  handle: string | null;
  enabled: boolean;
}

export interface ScannerConfig {
  lookback_hours: number;
  max_rss_entries: number;
  request_timeout_seconds: number;
  include_shorts: boolean;
  english_only: boolean;
  allow_unknown_language: boolean;
}

export interface DownloadConfig {
  output_dir: string;
  chunks_dir: string;
  format_spec: string;
  format_sort: string[];
  js_runtimes: string[];
  merge_output_format: string;
  cookies_file: string;
  chunk_duration_seconds: number;
}

export interface MomentsConfig {
  clips_dir: string;
  min_clip_seconds: number;
  max_clip_seconds: number;
  target_clip_seconds: number;
  min_gap_seconds: number;
  energy_threshold_z: number;
  min_score_threshold: number;
  whisper_model: string;
  whisper_device: string;
  whisper_compute_type: string;
  whisper_cpu_threads: number;
  whisper_language: string | null;
  freellm_model: string;
  freellm_timeout_seconds: number;
  reencode_clips: boolean;
  deduplicate_clips: boolean;
  dedup_overlap_ratio: number;
  clip_history_file: string;
}

export interface DriveConfig {
  aclips_folder_name: string;
  cclips_folder_name: string;
  pclips_folder_name: string;
  top_k: number;
}

export interface FacecamConfig {
  enabled: boolean;
  layout: FacecamLayout;
  radius: number;
  size_ratio: number;
  split_ratio: number;
  position: FacecamPosition;
  margin_x: number;
  margin_y: number;
  x_offset?: number | null;
  y_offset?: number | null;
  sample_frames: number;
  min_detection_confidence: number;
  model_path?: string | null;
}

export interface SubtitlesConfig {
  enabled: boolean;
  font: string;
  available_fonts: string[];
  size: number;
  position: SubtitlePosition;
  weight: SubtitleWeight;
  animation: SubtitleAnimation;
  filter: SubtitleFilter;
  fonts_dir: string;
  max_words_per_line: number;
  primary_color: string;
  highlight_color: string;
  whisper_model?: string;
}

export interface BrandingConfig {
  enabled: boolean;
  brand_text: string;
  watermark_position: WatermarkPosition;
  watermark_opacity: number;
  end_card_enabled: boolean;
  end_card_seconds: number;
  end_card_subtitle: string;
}

export interface EditorConfig {
  output_dir: string;
  target_width: number;
  target_height: number;
  fps: number;
  video_crf: number;
  video_preset: string;
  audio_bitrate: string;
  facecam: FacecamConfig;
  subtitles: SubtitlesConfig;
  branding: BrandingConfig;
}

export interface ScheduleConfig {
  edit_start_time: string;
  upload_start_time: string;
  upload_interval_minutes: number;
  daily_upload_cap: number;
  backlog_alert_days: number;
  timezone: string;
  state_file: string;
  platforms: SocialPlatform[];
}

export interface UploaderConfig {
  youtube_privacy_status: YouTubePrivacyStatus;
  youtube_category_id: string;
  graph_api_version: string;
  request_timeout_seconds: number;
}

export interface ClipForgeConfig {
  brand_name: string;
  channels: ChannelConfig[];
  scanner: ScannerConfig;
  download: DownloadConfig;
  moments: MomentsConfig;
  drive: DriveConfig;
  editor: EditorConfig;
  schedule: ScheduleConfig;
  uploader: UploaderConfig;
}

export type StudioSectionId =
  | 'analytics'
  | 'channels'
  | 'facecam'
  | 'subtitles'
  | 'branding'
  | 'schedule'
  | 'pipeline'
  | 'json';
