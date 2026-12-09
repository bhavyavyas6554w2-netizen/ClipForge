import type {
  ClipForgeConfig,
  FacecamLayout,
  FacecamPosition,
  SocialPlatform,
  SubtitleAnimation,
  SubtitleFilter,
  SubtitlePosition,
  SubtitleWeight,
  WatermarkPosition,
} from '../types/config';

export interface FontPresetMeta {
  preset_name: string;
  slug: string;
  cssFamily: string;
  googleImport?: string;
  supportedWeights: number[];
  category: 'Geometric' | 'Display' | 'Condensed' | 'Comic' | 'Editorial' | 'Mono';
  sampleTag: string;
}

export const FONT_PRESETS: FontPresetMeta[] = [
  {
    preset_name: 'Montserrat Captions',
    slug: 'montserrat',
    cssFamily: "'Montserrat', sans-serif",
    googleImport: 'Montserrat:wght@400;500;700;800',
    supportedWeights: [400, 500, 700, 800],
    category: 'Geometric',
    sampleTag: 'Viral Default',
  },
  {
    preset_name: 'The Bold Font Captions',
    slug: 'the_bold_font',
    cssFamily: "'Archivo Black', Impact, sans-serif",
    googleImport: 'Archivo+Black:wght@400',
    supportedWeights: [400],
    category: 'Display',
    sampleTag: 'Ultra Heavy',
  },
  {
    preset_name: 'Komika Axis',
    slug: 'komika_axis',
    cssFamily: "'Bangers', cursive",
    googleImport: 'Bangers:wght@400',
    supportedWeights: [400],
    category: 'Comic',
    sampleTag: 'Gaming Punch',
  },
  {
    preset_name: 'Anton',
    slug: 'anton',
    cssFamily: "'Anton', sans-serif",
    googleImport: 'Anton:wght@400',
    supportedWeights: [400],
    category: 'Display',
    sampleTag: 'Tall Impact',
  },
  {
    preset_name: 'Bebas Neue',
    slug: 'bebas_neue',
    cssFamily: "'Bebas Neue', sans-serif",
    googleImport: 'Bebas+Neue:wght@400',
    supportedWeights: [400],
    category: 'Condensed',
    sampleTag: 'All-Caps',
  },
  {
    preset_name: 'Oswald',
    slug: 'oswald',
    cssFamily: "'Oswald', sans-serif",
    googleImport: 'Oswald:wght@400;500;700',
    supportedWeights: [400, 500, 700],
    category: 'Condensed',
    sampleTag: 'Crisp Tall',
  },
  {
    preset_name: 'Barlow Condensed',
    slug: 'barlow_condensed',
    cssFamily: "'Barlow Condensed', sans-serif",
    googleImport: 'Barlow+Condensed:wght@400;500;700',
    supportedWeights: [400, 500, 700],
    category: 'Condensed',
    sampleTag: 'Stream Clean',
  },
  {
    preset_name: 'Inter',
    slug: 'inter',
    cssFamily: "'Inter', sans-serif",
    googleImport: 'Inter:wght@400;500;700',
    supportedWeights: [400, 500, 700],
    category: 'Geometric',
    sampleTag: 'Modern UI',
  },
  {
    preset_name: 'Poppins',
    slug: 'poppins',
    cssFamily: "'Poppins', sans-serif",
    googleImport: 'Poppins:wght@400;500;700',
    supportedWeights: [400, 500, 700],
    category: 'Geometric',
    sampleTag: 'Friendly Pop',
  },
  {
    preset_name: 'Roboto',
    slug: 'roboto',
    cssFamily: "'Roboto', sans-serif",
    googleImport: 'Roboto:wght@400;500;700',
    supportedWeights: [400, 500, 700],
    category: 'Geometric',
    sampleTag: 'Neutral',
  },
  {
    preset_name: 'Plus Jakarta Sans',
    slug: 'plus_jakarta_sans',
    cssFamily: "'Plus Jakarta Sans', sans-serif",
    googleImport: 'Plus+Jakarta+Sans:wght@400;500;700',
    supportedWeights: [400, 500, 700],
    category: 'Geometric',
    sampleTag: 'Tech Creator',
  },
  {
    preset_name: 'DM Sans',
    slug: 'dm_sans',
    cssFamily: "'DM Sans', sans-serif",
    googleImport: 'DM+Sans:wght@400;500;700',
    supportedWeights: [400, 500, 700],
    category: 'Geometric',
    sampleTag: 'Minimalist',
  },
  {
    preset_name: 'Helvetica Neue',
    slug: 'helvetica_neue',
    cssFamily: "'Helvetica Neue', Helvetica, 'Inter', Arial, sans-serif",
    supportedWeights: [400, 500, 700],
    category: 'Geometric',
    sampleTag: 'Classic Swiss',
  },
  {
    preset_name: 'Rubik',
    slug: 'rubik',
    cssFamily: "'Rubik', sans-serif",
    googleImport: 'Rubik:wght@400;500;700',
    supportedWeights: [400, 500, 700],
    category: 'Geometric',
    sampleTag: 'Rounded Edge',
  },
  {
    preset_name: 'Bangers',
    slug: 'bangers',
    cssFamily: "'Bangers', cursive",
    googleImport: 'Bangers:wght@400',
    supportedWeights: [400],
    category: 'Comic',
    sampleTag: 'Hype Comic',
  },
  {
    preset_name: 'Impact',
    slug: 'impact',
    cssFamily: "Impact, 'Anton', sans-serif",
    supportedWeights: [400],
    category: 'Display',
    sampleTag: 'Meme Classic',
  },
  {
    preset_name: 'Fredoka',
    slug: 'fredoka',
    cssFamily: "'Fredoka', sans-serif",
    googleImport: 'Fredoka:wght@400;500;700',
    supportedWeights: [400, 500, 700],
    category: 'Comic',
    sampleTag: 'Playful',
  },
  {
    preset_name: 'Playfair Display',
    slug: 'playfair_display',
    cssFamily: "'Playfair Display', serif",
    googleImport: 'Playfair+Display:wght@400;500;700',
    supportedWeights: [400, 500, 700],
    category: 'Editorial',
    sampleTag: 'Storyteller',
  },
  {
    preset_name: 'Courier Prime',
    slug: 'courier_prime',
    cssFamily: "'Courier Prime', monospace",
    googleImport: 'Courier+Prime:wght@400;700',
    supportedWeights: [400, 700],
    category: 'Mono',
    sampleTag: 'Typewriter',
  },
  {
    preset_name: 'Cinzel',
    slug: 'cinzel',
    cssFamily: "'Cinzel', serif",
    googleImport: 'Cinzel:wght@400;500;700',
    supportedWeights: [400, 500, 700],
    category: 'Editorial',
    sampleTag: 'Cinematic #20',
  },
];

export const AVAILABLE_FONT_NAMES: string[] = FONT_PRESETS.map((f) => f.preset_name);

export const FACECAM_LAYOUTS: Array<{
  id: FacecamLayout;
  label: string;
  shortLabel: string;
  kind: 'pip' | 'split';
  description: string;
}> = [
  {
    id: 'round',
    label: 'Round PiP',
    shortLabel: 'Round',
    kind: 'pip',
    description: 'Circular webcam badge floating over blurred/full 9:16 gameplay.',
  },
  {
    id: 'square',
    label: 'Square PiP',
    shortLabel: 'Square',
    kind: 'pip',
    description: 'Rounded-rectangle webcam window with configurable corner radius.',
  },
  {
    id: 'top_half',
    label: 'Top Half Cam',
    shortLabel: 'Top Split',
    kind: 'split',
    description: 'Vertical split stack — facecam on top, gameplay on bottom.',
  },
  {
    id: 'bottom_half',
    label: 'Bottom Half Cam',
    shortLabel: 'Bottom Split',
    kind: 'split',
    description: 'Reversed vertical split — gameplay on top, facecam on bottom.',
  },
  {
    id: 'left_split',
    label: 'Left Split Cam',
    shortLabel: 'Left Split',
    kind: 'split',
    description: 'Side-by-side vertical split with facecam on the left pane.',
  },
  {
    id: 'right_split',
    label: 'Right Split Cam',
    shortLabel: 'Right Split',
    kind: 'split',
    description: 'Reversed side-by-side split with facecam on the right pane.',
  },
];

export const FACECAM_POSITIONS: Array<{ id: FacecamPosition; label: string }> = [
  { id: 'top_left', label: 'Top Left' },
  { id: 'top_center', label: 'Top Center' },
  { id: 'top_right', label: 'Top Right' },
  { id: 'center', label: 'Center' },
  { id: 'bottom_left', label: 'Bottom Left' },
  { id: 'bottom_center', label: 'Bottom Center' },
  { id: 'bottom_right', label: 'Bottom Right' },
];

export const SUBTITLE_POSITIONS: Array<{ id: SubtitlePosition; label: string; hint: string }> = [
  { id: 'top', label: 'Top', hint: 'Y ~190px' },
  { id: 'center', label: 'Center', hint: 'Mid frame' },
  { id: 'bottom', label: 'Bottom Safe', hint: 'Above Shorts UI' },
];

export const SUBTITLE_WEIGHTS: Array<{ id: SubtitleWeight; label: string; numeric: number }> = [
  { id: 'regular', label: 'Regular', numeric: 400 },
  { id: 'medium', label: 'Medium', numeric: 500 },
  { id: 'bold', label: 'Bold', numeric: 700 },
];

export const SUBTITLE_ANIMATIONS: Array<{
  id: SubtitleAnimation;
  label: string;
  description: string;
  wordLevel: boolean;
}> = [
  {
    id: 'karaoke_color_fill',
    label: 'Karaoke Color Fill',
    description: 'Active spoken word fills cleanly with highlight color.',
    wordLevel: true,
  },
  {
    id: 'moving_background_box',
    label: 'Moving Background Box',
    description: 'High-contrast dark pill behind line with active word highlight.',
    wordLevel: true,
  },
  {
    id: 'active_word_pop',
    label: 'Active Word Pop / Scale-Up',
    description: 'Each spoken word scales to 120% and snaps back smoothly.',
    wordLevel: true,
  },
  {
    id: 'spring_elastic_pop_in',
    label: 'Spring / Elastic Pop-In',
    description: 'Bouncy 62% → 118% → 96% → 100% overshoot line entry.',
    wordLevel: false,
  },
  {
    id: 'blur_in',
    label: 'Blur-In',
    description: 'Caption line sharpens rapidly from soft Gaussian blur.',
    wordLevel: false,
  },
  {
    id: 'mask_slide_up',
    label: 'Mask Slide-Up',
    description: 'Crisp 36px upward slide reveal with quick fade-in.',
    wordLevel: false,
  },
  {
    id: 'drop_shadow',
    label: 'Drop Shadow',
    description: 'Clean fade-in paired with deep directional drop shadow.',
    wordLevel: false,
  },
  {
    id: 'thick_outer_stroke',
    label: 'Thick Outer Stroke',
    description: 'Punchy 8px outline stroke entrance for high contrast.',
    wordLevel: false,
  },
  {
    id: 'glitch_rgb_split',
    label: 'Glitch / RGB Split',
    description: 'Cyan & magenta horizontal chromatic offset burst on entry.',
    wordLevel: false,
  },
  {
    id: 'tracking_expand',
    label: 'Tracking Expand',
    description: 'Letter spacing expands dynamically from -3px to +5px.',
    wordLevel: false,
  },
];

export const SUBTITLE_FILTERS: Array<{
  id: SubtitleFilter;
  label: string;
  tier: 'spec_core' | 'spec_overlay' | 'mvp_core';
  description: string;
}> = [
  // 12 Visual Filters from Spec
  {
    id: 'soft_white_glow',
    label: 'Soft White Glow',
    tier: 'spec_core',
    description: 'Subtle luminous white outer aura around glyphs.',
  },
  {
    id: 'deep_glow',
    label: 'Deep Glow',
    tier: 'spec_core',
    description: 'Rich accent-colored bloom halo matching highlight color.',
  },
  {
    id: 'halation',
    label: 'Halation',
    tier: 'spec_overlay',
    description: 'Warm filmic light bleed around high-contrast highlights.',
  },
  {
    id: 'soft_drop_shadow',
    label: 'Soft Drop Shadow',
    tier: 'spec_core',
    description: 'Diffused shadow with gentle edge blur for clean readability.',
  },
  {
    id: 'hard_drop_shadow',
    label: 'Hard Drop Shadow',
    tier: 'spec_core',
    description: 'Sharp 8px offset shadow with comic-book crispness.',
  },
  {
    id: 'dark_bottom_vignette',
    label: 'Dark Bottom Vignette',
    tier: 'spec_core',
    description: 'Smooth lower-third dark gradient scrim behind captions.',
  },
  {
    id: 'gradient_overlay',
    label: 'Gradient Overlay',
    tier: 'spec_core',
    description: 'Bottom cinematic gradient fade for bright gameplay scenes.',
  },
  {
    id: 'glassmorphism',
    label: 'Glassmorphism',
    tier: 'spec_overlay',
    description: 'Frosted translucent dark glass backing pill behind text.',
  },
  {
    id: 'metallic_chrome',
    label: 'Metallic / Chrome',
    tier: 'spec_overlay',
    description: 'Cool silver-steel sheen with crisp dark rim & deep shadow.',
  },
  {
    id: 'chromatic_aberration',
    label: 'Chromatic Aberration',
    tier: 'spec_overlay',
    description: 'Subtle cyan/magenta prismatic channel fringe on edges.',
  },
  {
    id: '3d_extrude',
    label: '3D Extrude / Bevel',
    tier: 'spec_overlay',
    description: 'Stacked depth extrusion & beveled hard relief shadow.',
  },
  {
    id: 'motion_blur',
    label: 'Motion Blur',
    tier: 'spec_overlay',
    description: 'Directional kinetic blur sweep on line entrance.',
  },
  // 3 Additional Core ASS Presets from MVP config.json / subtitles.py
  {
    id: 'thick_outer_stroke',
    label: 'Thick Outer Stroke',
    tier: 'mvp_core',
    description: 'Default ClipForge MVP style — bold 7px black outline.',
  },
  {
    id: 'box',
    label: 'Background Box',
    tier: 'mvp_core',
    description: 'Solid semi-opaque ASS opaque-box backing around captions.',
  },
  {
    id: 'karaoke_highlight',
    label: 'Karaoke Highlight',
    tier: 'mvp_core',
    description: 'Balanced 6px outline + 3px shadow tuned for word fills.',
  },
];

export const WATERMARK_POSITIONS: Array<{ id: WatermarkPosition; label: string }> = [
  { id: 'top_left', label: 'Top Left' },
  { id: 'top_right', label: 'Top Right' },
  { id: 'bottom_left', label: 'Bottom Left' },
  { id: 'bottom_right', label: 'Bottom Right' },
  { id: 'none', label: 'Hidden (None)' },
];

export const PLATFORM_OPTIONS: Array<{
  id: SocialPlatform;
  label: string;
  destination: string;
}> = [
  { id: 'youtube', label: 'YouTube Shorts', destination: 'youtube.upload (Data API v3)' },
  { id: 'instagram', label: 'Instagram Reels', destination: 'IG Graph API v21.0' },
  { id: 'facebook', label: 'Facebook Reels', destination: 'Page Reels Graph API' },
];

export const COMMON_TIMEZONES = [
  'UTC',
  'America/New_York',
  'America/Chicago',
  'America/Los_Angeles',
  'Europe/London',
  'Europe/Madrid',
  'Asia/Kolkata',
  'Asia/Jakarta',
  'Asia/Tokyo',
  'Australia/Sydney',
];

export const DEFAULT_FORMAT_SPEC =
  'bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=en][format_note*=original][ext=m4a]/' +
  'bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=en][ext=m4a]/' +
  'bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=en]/' +
  'bestvideo[ext=mp4]+bestaudio[language^=en][ext=m4a]/' +
  'bestvideo[ext=mp4]+bestaudio[language^=en]/' +
  'bestvideo+bestaudio[language^=en]/' +
  'best[language^=en][ext=mp4]/' +
  'best[language^=en]/' +
  'bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=?en][ext=m4a]/' +
  'bestvideo[vcodec^=avc1][ext=mp4]+bestaudio[language^=?en]/' +
  'bestvideo[ext=mp4]+bestaudio[language^=?en][ext=m4a]/' +
  'bestvideo[ext=mp4]+bestaudio[language^=?en]/' +
  'bestvideo+bestaudio[language^=?en]/' +
  'best[language^=?en][ext=mp4]/' +
  'best[language^=?en]';

export function createDefaultConfig(): ClipForgeConfig {
  return {
    brand_name: 'ClipForge',
    channels: [
      {
        name: 'IShowSpeed',
        channel_id: 'UCWsDFcIhY2DBi3GB5uykGXA',
        handle: '@IShowSpeed',
        enabled: true,
      },
      {
        name: 'MrBeast Gaming',
        channel_id: 'UCIPPMRA040LQr5QPyJEbmXA',
        handle: '@MrBeastGaming',
        enabled: true,
      },
      {
        name: 'Mikecrack',
        channel_id: 'UCqJ5zFEED1hWs0KNQCQuYdQ',
        handle: '@Mikecrack',
        enabled: true,
      },
      {
        name: 'JuegaGerman',
        channel_id: 'UCYiGq8XF7YQD00x7wAd62Zg',
        handle: '@JuegaGerman',
        enabled: true,
      },
      {
        name: 'Jess No Limit',
        channel_id: 'UCvh1at6xpV1ytYOAzxmqUsA',
        handle: '@JessNoLimit',
        enabled: true,
      },
      {
        name: 'Fernanfloo',
        channel_id: 'UCV4xOVpbcV8SdueDCOxLXtQ',
        handle: '@Fernanfloo',
        enabled: true,
      },
      {
        name: 'Skibidi Toilet',
        channel_id: 'UCsSsgPaZ2GSmO6il8Cb5iGA',
        handle: '@skibidi',
        enabled: true,
      },
      {
        name: 'TheDonato',
        channel_id: 'UCaHEdZtk6k7SVP-umnzifmQ',
        handle: '@TheDonato',
        enabled: true,
      },
    ],
    scanner: {
      lookback_hours: 24,
      max_rss_entries: 15,
      request_timeout_seconds: 15,
      include_shorts: true,
      english_only: true,
      allow_unknown_language: true,
    },
    download: {
      output_dir: 'temp/downloads',
      chunks_dir: 'temp/chunks',
      format_spec: DEFAULT_FORMAT_SPEC,
      format_sort: ['lang', 'vcodec:h264', 'ext:mp4:m4a', 'acodec:aac'],
      js_runtimes: ['node'],
      merge_output_format: 'mp4',
      cookies_file: 'cookies.txt',
      chunk_duration_seconds: 3600,
    },
    moments: {
      clips_dir: 'temp/aclips',
      min_clip_seconds: 20.0,
      max_clip_seconds: 60.0,
      target_clip_seconds: 45.0,
      min_gap_seconds: 15.0,
      energy_threshold_z: 1.0,
      min_score_threshold: 0.5,
      whisper_model: 'base',
      whisper_device: 'cpu',
      whisper_compute_type: 'int8',
      whisper_cpu_threads: 2,
      whisper_language: null,
      freellm_model: 'gpt-4o-mini',
      freellm_timeout_seconds: 90,
      reencode_clips: true,
      deduplicate_clips: true,
      dedup_overlap_ratio: 0.5,
      clip_history_file: 'temp/clip_history.json',
    },
    drive: {
      aclips_folder_name: 'Aclips',
      cclips_folder_name: 'Cclips',
      pclips_folder_name: 'Pclips',
      top_k: 6,
    },
    editor: {
      output_dir: 'temp/cclips',
      target_width: 1080,
      target_height: 1920,
      fps: 30,
      video_crf: 20,
      video_preset: 'fast',
      audio_bitrate: '192k',
      facecam: {
        enabled: true,
        layout: 'round',
        radius: 24,
        size_ratio: 0.28,
        split_ratio: 0.5,
        position: 'top_right',
        margin_x: 36,
        margin_y: 72,
        sample_frames: 12,
        min_detection_confidence: 0.5,
      },
      subtitles: {
        enabled: true,
        font: 'Montserrat Captions',
        available_fonts: [...AVAILABLE_FONT_NAMES],
        size: 54,
        position: 'bottom',
        weight: 'bold',
        animation: 'karaoke_color_fill',
        filter: 'thick_outer_stroke',
        fonts_dir: 'assets/fonts',
        max_words_per_line: 4,
        primary_color: '#FFFFFF',
        highlight_color: '#FFE600',
      },
      branding: {
        enabled: true,
        brand_text: 'ClipForge',
        watermark_position: 'top_left',
        watermark_opacity: 0.78,
        end_card_enabled: true,
        end_card_seconds: 1.6,
        end_card_subtitle: 'Subscribe & Follow',
      },
    },
    schedule: {
      edit_start_time: '05:00',
      upload_start_time: '07:00',
      upload_interval_minutes: 10,
      daily_upload_cap: 6,
      backlog_alert_days: 7,
      timezone: 'UTC',
      state_file: 'temp/scheduler_state.json',
      platforms: ['youtube', 'instagram', 'facebook'],
    },
    uploader: {
      youtube_privacy_status: 'public',
      youtube_category_id: '20',
      graph_api_version: 'v21.0',
      request_timeout_seconds: 120,
    },
  };
}
