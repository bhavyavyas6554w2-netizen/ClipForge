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

export type CreatorTagPosition =
  | 'below_cam'
  | 'top_left'
  | 'top_right'
  | 'bottom_left'
  | 'bottom_right'
  | 'custom';

export type SubtitlePosition = 'top' | 'center' | 'bottom' | 'custom';

export type SubtitleWeight = 'regular' | 'medium' | 'bold';

export type ProfanityFilterMode = 'mask' | 'remove' | 'off';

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
  | 'custom'
  | 'none';

export type BrandLogoShape = 'original' | 'rounded' | 'circle';

export type SocialPlatform = 'youtube' | 'instagram' | 'facebook';

export type SourcePlatform = 'youtube' | 'kick' | 'twitch' | 'custom';

export type YouTubePrivacyStatus = 'public' | 'unlisted' | 'private';

export type MusicSource = 'local' | 'drive' | 'local_or_drive';
export type MusicSelectionMode = 'auto_pool' | 'fixed';
export type MusicPoolStrategy = 'energy_match' | 'round_robin' | 'random_no_repeat';
export type MusicVolumeMode = 'auto' | 'manual';
export type MusicMood = 'hype' | 'gaming' | 'chill' | 'suspense' | 'cinematic' | 'comedy';
export type MusicEnergy = 'high' | 'medium' | 'low';

export interface MusicTrackConfig {
  id: string;
  title: string;
  filename: string;
  mood: MusicMood;
  energy: MusicEnergy;
  enabled: boolean;
  source_note: string;
}

export interface MusicConfig {
  enabled: boolean;
  source: MusicSource;
  local_music_dir: string;
  drive_music_folder_name: string;
  selection_mode: MusicSelectionMode;
  pool_strategy: MusicPoolStrategy;
  fixed_track_id: string;
  volume_mode: MusicVolumeMode;
  manual_volume: number;
  auto_duck_level_db: number;
  auto_normal_level_db: number;
  voice_volume: number;
  fade_in_seconds: number;
  fade_out_seconds: number;
  loop_if_shorter: boolean;
  history_file: string;
  tracks: MusicTrackConfig[];
}

export type CampaignMarketplace = 'whop' | 'vyro' | 'other';

export type CampaignSubmissionStatus = 'ready_to_submit' | 'submitted';

export interface CampaignDiscoveryFilters {
  min_cpm_usd: number;
  min_remaining_budget_usd: number;
  allowed_platforms: string[];
  open_only: boolean;
}

export interface CampaignBrief {
  id: string;
  name: string;
  marketplace: CampaignMarketplace;
  cpm_usd: number;
  budget_remaining_usd: number;
  source_urls: string[];
  brief_text: string;
  required_hashtags: string[];
  required_caption_prefix: string;
  min_seconds: number;
  max_seconds: number;
  banned_keywords: string[];
  watermark_text: string;
  allowed_platforms: string[];
  submission_page_url: string;
  enabled: boolean;
}

export interface CampaignsConfig {
  enabled: boolean;
  discovery_feed_url: string;
  discovery_api_key_env_var: string;
  filters: CampaignDiscoveryFilters;
  min_compliance_score: number;
  submissions_file: string;
  active_campaigns: CampaignBrief[];
}

export interface DiscoveredCampaignItem {
  id: string;
  title: string;
  marketplace: CampaignMarketplace;
  cpm_usd: number;
  budget_remaining_usd: number;
  platforms: string[];
  open_only: boolean;
  brief_text: string;
  campaign_url: string;
  opportunity_score: number;
  source_urls?: string[];
  required_hashtags?: string[];
  required_caption_prefix?: string;
  min_seconds?: number;
  max_seconds?: number;
  banned_keywords?: string[];
  watermark_text?: string;
}

export interface CampaignSubmissionRecord {
  submission_id: string;
  clip_id: string;
  campaign_id: string;
  campaign_name: string;
  marketplace: CampaignMarketplace;
  platform: string;
  published_url: string;
  remote_id?: string | null;
  submission_page_url: string;
  status: CampaignSubmissionStatus;
  compliance_score?: number | null;
  created_at: string;
}

export interface ChannelConfig {
  name: string;
  channel_id: string;
  handle: string | null;
  enabled: boolean;
  platform?: SourcePlatform;
  source_url?: string | null;
}

export interface ScannerConfig {
  lookback_hours: number;
  max_rss_entries: number;
  request_timeout_seconds: number;
  include_shorts: boolean;
  english_only: boolean;
  allow_unknown_language: boolean;
}

export type PoTokenMode = 'auto' | 'server' | 'script' | 'off';

export type AIProviderId =
  | 'auto'
  | 'gemini'
  | 'openai'
  | 'anthropic'
  | 'nvidia'
  | 'groq'
  | 'openrouter'
  | 'deepseek'
  | 'mistral'
  | 'xai'
  | 'custom';

export interface AIConfig {
  provider: AIProviderId;
  model: string;
  base_url: string;
  temperature: number;
  max_tokens: number;
  timeout_seconds: number;
  fallback_providers: Exclude<AIProviderId, 'auto'>[];
}

export interface DownloadConfig {
  output_dir: string;
  chunks_dir: string;
  format_spec: string;
  format_sort: string[];
  js_runtimes: string[];
  use_po_token: boolean;
  po_token_mode: PoTokenMode;
  po_token_server_url: string;
  player_clients: string[];
  cookies_fallback: boolean;
  merge_output_format: string;
  cookies_file: string;
  chunk_duration_seconds: number;
  section_duration_seconds: number;
  long_video_threshold_seconds: number;
  full_download_max_hours: number;
  long_video_max_height: number;
  disk_safety_ratio: number;
}

export type StorageMode = 'auto' | 'lite_15gb' | 'high_capacity';

export interface StorageConfig {
  mode: StorageMode;
  safety_buffer_gb: number;
  lite_threshold_gb: number;
  lite_aclips_cap: number;
  high_aclips_cap: number;
  lite_matrix_workers: number;
  high_matrix_workers: number;
  delete_after_upload: boolean;
  state_folder_name: string;
  soft_timeout_minutes: number;
  ingestion_state_file: string;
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
  windowed_transcription: boolean;
  use_groq_whisper: boolean;
  groq_whisper_model: string;
  groq_whisper_timeout_seconds: number;
  section_overlap_seconds: number;
}

export interface DriveConfig {
  aclips_folder_name: string;
  cclips_folder_name: string;
  pclips_folder_name: string;
  music_folder_name: string;
  state_folder_name: string;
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
  creator_tag_enabled: boolean;
  creator_tag_position: CreatorTagPosition;
  creator_tag_x: number;
  creator_tag_y: number;
  creator_tag_bg_opacity: number;
}

export interface SubtitlesConfig {
  enabled: boolean;
  font: string;
  available_fonts: string[];
  size: number;
  position: SubtitlePosition;
  x_percent?: number;
  y_percent?: number;
  weight: SubtitleWeight;
  animation: SubtitleAnimation;
  filter: SubtitleFilter;
  fonts_dir: string;
  max_words_per_line: number;
  primary_color: string;
  highlight_color: string;
  whisper_model?: string;
  profanity_filter_enabled?: boolean;
  profanity_filter_mode?: ProfanityFilterMode;
  custom_blocked_words?: string[];
}

export interface BrandingConfig {
  enabled: boolean;
  brand_text: string;
  logo_data_url: string;
  logo_path: string;
  logo_shape: BrandLogoShape;
  logo_size: number;
  show_logo_in_watermark: boolean;
  show_logo_in_end_card: boolean;
  watermark_position: WatermarkPosition;
  watermark_x_percent?: number;
  watermark_y_percent?: number;
  watermark_opacity: number;
  watermark_bg_opacity: number;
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
  music: MusicConfig;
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

export interface CustomPlatformUploadConfig {
  enabled: boolean;
  endpoint_url: string;
  method: 'POST' | 'PUT';
  auth_type: 'bearer' | 'header' | 'none';
  auth_header_name: string;
  api_key_env_var: string;
  payload_mode: 'multipart_file' | 'json_video_url';
  file_field_name: string;
  extra_headers: Record<string, string>;
  extra_fields: Record<string, string>;
}

export interface CustomPlatformMetricsMap {
  views_path: string;
  likes_path: string;
  comments_path: string;
  shares_path: string;
  followers_path: string;
}

export interface CustomPlatformAnalyticsConfig {
  enabled: boolean;
  endpoint_url: string;
  method: 'GET' | 'POST';
  auth_type: 'bearer' | 'header' | 'none';
  auth_header_name: string;
  api_key_env_var: string;
  metrics_map: CustomPlatformMetricsMap;
}

export interface CustomPlatformConfig {
  id: string;
  name: string;
  enabled: boolean;
  accent_color?: string;
  upload: CustomPlatformUploadConfig;
  analytics: CustomPlatformAnalyticsConfig;
}

export type HealerMode = 'hybrid' | 'auto_push' | 'pr' | 'dry_run';

export interface HealerConfig {
  enabled: boolean;
  mode: HealerMode;
  max_attempts_per_error: number;
  max_auto_push_files: number;
  max_auto_push_changed_lines: number;
  rerun_failed_workflow: boolean;
  notify_gmail_on_fix: boolean;
  notify_gmail_on_escalation: boolean;
}

export interface DirectUploadConfig {
  enabled: boolean;
  drive_folder: string;
  skip_clipping_pipeline: boolean;
  delete_after_upload: boolean;
  use_ai_metadata: boolean;
  default_hashtags: string[];
  title_template: string;
  description_template: string;
  platforms: string[];
  max_uploads_per_run: number;
  history_filename: string;
}

export interface ClipForgeConfig {
  brand_name: string;
  channels: ChannelConfig[];
  scanner: ScannerConfig;
  download: DownloadConfig;
  moments: MomentsConfig;
  ai: AIConfig;
  drive: DriveConfig;
  storage: StorageConfig;
  editor: EditorConfig;
  schedule: ScheduleConfig;
  uploader: UploaderConfig;
  custom_platforms: CustomPlatformConfig[];
  campaigns: CampaignsConfig;
  healer: HealerConfig;
  direct_upload: DirectUploadConfig;
}

export type StudioSectionId =
  | 'analytics'
  | 'channels'
  | 'facecam'
  | 'subtitles'
  | 'music'
  | 'branding'
  | 'schedule'
  | 'campaigns'
  | 'pipeline'
  | 'json';
