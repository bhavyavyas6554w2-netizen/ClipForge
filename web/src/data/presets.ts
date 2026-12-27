import type {
  AIProviderId,
  BrandLogoShape,
  CampaignBrief,
  CampaignMarketplace,
  CampaignSubmissionRecord,
  ClipForgeConfig,
  CustomPlatformConfig,
  FacecamLayout,
  FacecamPosition,
  MusicEnergy,
  MusicMood,
  MusicPoolStrategy,
  MusicSource,
  MusicTrackConfig,
  SocialPlatform,
  SourcePlatform,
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

export const SUBTITLE_POSITIONS: Array<{
  id: SubtitlePosition;
  label: string;
  hint: string;
  xPercent: number;
  yPercent: number;
}> = [
  { id: 'top', label: 'Top', hint: 'Y ~12%', xPercent: 50, yPercent: 12 },
  { id: 'center', label: 'Center', hint: 'Mid frame', xPercent: 50, yPercent: 50 },
  { id: 'bottom', label: 'Bottom', hint: 'Above Shorts UI', xPercent: 50, yPercent: 82 },
  { id: 'custom', label: 'Custom', hint: 'Free X/Y', xPercent: 50, yPercent: 82 },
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

export const WATERMARK_POSITIONS: Array<{
  id: WatermarkPosition;
  label: string;
  xPercent: number;
  yPercent: number;
}> = [
  { id: 'top_left', label: 'Top Left', xPercent: 14, yPercent: 8 },
  { id: 'top_right', label: 'Top Right', xPercent: 86, yPercent: 8 },
  { id: 'bottom_left', label: 'Bottom Left', xPercent: 14, yPercent: 92 },
  { id: 'bottom_right', label: 'Bottom Right', xPercent: 86, yPercent: 92 },
  { id: 'custom', label: 'Custom', xPercent: 14, yPercent: 8 },
  { id: 'none', label: 'Hidden', xPercent: 14, yPercent: 8 },
];

export const LOGO_SHAPES: Array<{ id: BrandLogoShape; label: string }> = [
  { id: 'original', label: 'Original' },
  { id: 'rounded', label: 'Rounded' },
  { id: 'circle', label: 'Circle' },
];

export const SOURCE_PLATFORM_OPTIONS: Array<{
  id: SourcePlatform;
  label: string;
  idPlaceholder: string;
  urlPlaceholder: string;
}> = [
  {
    id: 'youtube',
    label: 'YouTube',
    idPlaceholder: 'UC...',
    urlPlaceholder: 'Optional channel URL',
  },
  {
    id: 'kick',
    label: 'Kick',
    idPlaceholder: 'channel-slug',
    urlPlaceholder: 'https://kick.com/channel-slug',
  },
  {
    id: 'twitch',
    label: 'Twitch',
    idPlaceholder: 'streamer-login',
    urlPlaceholder: 'https://www.twitch.tv/streamer-login/videos',
  },
  {
    id: 'custom',
    label: 'Custom URL',
    idPlaceholder: 'source-slug',
    urlPlaceholder: 'https://example.com/channel/videos',
  },
];

export function createDefaultCustomPlatform(index = 1): CustomPlatformConfig {
  return {
    id: `custom_${index}`,
    name: `Custom Platform ${index}`,
    enabled: true,
    accent_color: '#38BDF8',
    upload: {
      enabled: true,
      endpoint_url: '',
      method: 'POST',
      auth_type: 'bearer',
      auth_header_name: 'Authorization',
      api_key_env_var: `CUSTOM_PLATFORM_${index}_API_KEY`,
      payload_mode: 'multipart_file',
      file_field_name: 'video',
      extra_headers: {},
      extra_fields: {},
    },
    analytics: {
      enabled: false,
      endpoint_url: '',
      method: 'GET',
      auth_type: 'bearer',
      auth_header_name: 'Authorization',
      api_key_env_var: `CUSTOM_PLATFORM_${index}_API_KEY`,
      metrics_map: {
        views_path: 'data.views',
        likes_path: 'data.likes',
        comments_path: 'data.comments',
        shares_path: 'data.shares',
        followers_path: 'data.followers',
      },
    },
  };
}

export const CAMPAIGN_MARKETPLACES: Array<{ id: CampaignMarketplace; label: string }> = [
  { id: 'whop', label: 'Whop Content Rewards' },
  { id: 'vyro', label: 'Vyro' },
  { id: 'other', label: 'Other Marketplace' },
];

export const CAMPAIGN_PLATFORM_OPTIONS: Array<{ id: string; label: string }> = [
  { id: 'youtube', label: 'YouTube Shorts' },
  { id: 'instagram', label: 'Instagram Reels' },
  { id: 'facebook', label: 'Facebook Reels' },
  { id: 'tiktok', label: 'TikTok' },
];

export function createDefaultCampaign(index = 1): CampaignBrief {
  return {
    id: `campaign_${index}`,
    name: `Campaign ${index}`,
    marketplace: 'whop',
    cpm_usd: 2.5,
    budget_remaining_usd: 5000,
    source_urls: [],
    brief_text: '',
    required_hashtags: ['#shorts'],
    required_caption_prefix: '',
    min_seconds: 15,
    max_seconds: 60,
    banned_keywords: ['sponsor', 'promo code'],
    watermark_text: 'ClipForge',
    allowed_platforms: ['youtube', 'instagram'],
    submission_page_url: '',
    enabled: true,
  };
}

export const SAMPLE_SUBMISSION_RECORDS: CampaignSubmissionRecord[] = [
  {
    submission_id: 'whop_creator_clash_2026_clip_01_youtube',
    clip_id: 'mrbeast_gaming_clutch_01',
    campaign_id: 'whop_creator_clash_2026',
    campaign_name: 'Whop Content Rewards — Viral Gaming Clutches',
    marketplace: 'whop',
    platform: 'youtube',
    published_url: 'https://youtube.com/shorts/demo_clutch_01',
    remote_id: 'demo_clutch_01',
    submission_page_url: 'https://whop.com/content-rewards/viral-gaming-clutches/',
    status: 'ready_to_submit',
    compliance_score: 94,
    created_at: '2026-12-14T07:10:00+00:00',
  },
  {
    submission_id: 'vyro_podcast_insights_q4_clip_02_instagram',
    clip_id: 'founder_hook_02',
    campaign_id: 'vyro_podcast_insights_q4',
    campaign_name: 'Vyro Creator Insights & Founder Stories',
    marketplace: 'vyro',
    platform: 'instagram',
    published_url: 'https://www.instagram.com/reel/demo_founder_02/',
    remote_id: 'demo_founder_02',
    submission_page_url: 'https://app.vyro.io/campaigns/creator-insights-q4',
    status: 'submitted',
    compliance_score: 91,
    created_at: '2026-12-13T07:20:00+00:00',
  },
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

export const DEFAULT_MUSIC_TRACKS: MusicTrackConfig[] = [
  {
    id: 'track_01',
    title: 'Turbo Arena Rush',
    filename: 'turbo_arena_rush.mp3',
    mood: 'hype',
    energy: 'high',
    enabled: true,
    source_note: 'YouTube Studio Audio Library',
  },
  {
    id: 'track_02',
    title: 'Neon Pixel Drift',
    filename: 'neon_pixel_drift.mp3',
    mood: 'gaming',
    energy: 'high',
    enabled: true,
    source_note: 'YouTube Studio Audio Library',
  },
  {
    id: 'track_03',
    title: 'Lo-Fi Late Night',
    filename: 'lofi_late_night.mp3',
    mood: 'chill',
    energy: 'low',
    enabled: true,
    source_note: 'YouTube Studio Audio Library',
  },
  {
    id: 'track_04',
    title: 'Shadow Clutch Tension',
    filename: 'shadow_clutch_tension.mp3',
    mood: 'suspense',
    energy: 'medium',
    enabled: true,
    source_note: 'YouTube Studio Audio Library',
  },
  {
    id: 'track_05',
    title: 'Epic Horizon Rise',
    filename: 'epic_horizon_rise.mp3',
    mood: 'cinematic',
    energy: 'medium',
    enabled: true,
    source_note: 'YouTube Studio Audio Library',
  },
  {
    id: 'track_06',
    title: 'Quirky Arcade Bounce',
    filename: 'quirky_arcade_bounce.mp3',
    mood: 'comedy',
    energy: 'medium',
    enabled: true,
    source_note: 'YouTube Studio Audio Library',
  },
];

export const MUSIC_SOURCES: Array<{ id: MusicSource; label: string; hint: string }> = [
  {
    id: 'local_or_drive',
    label: 'Local -> Drive Fallback',
    hint: 'Checks assets/music/ first, then downloads from Google Drive Music/.',
  },
  {
    id: 'local',
    label: 'Local Folder Only',
    hint: 'Reads tracks exclusively from assets/music/.',
  },
  {
    id: 'drive',
    label: 'Google Drive Only',
    hint: 'Fetches tracks from your Google Drive Music/ folder.',
  },
];

export const MUSIC_POOL_STRATEGIES: Array<{
  id: MusicPoolStrategy;
  label: string;
  description: string;
}> = [
  {
    id: 'energy_match',
    label: 'Energy Match',
    description: 'Matches track energy & mood to clip audio excitement and tags.',
  },
  {
    id: 'round_robin',
    label: 'Rotate (Round Robin)',
    description: 'Cycles sequentially through enabled pool tracks across clips.',
  },
  {
    id: 'random_no_repeat',
    label: 'Random No Repeat',
    description: 'Shuffles enabled tracks while avoiding back-to-back repeats.',
  },
];

export const MUSIC_MOODS: Array<{ id: MusicMood; label: string }> = [
  { id: 'hype', label: 'Hype' },
  { id: 'gaming', label: 'Gaming' },
  { id: 'chill', label: 'Chill' },
  { id: 'suspense', label: 'Suspense' },
  { id: 'cinematic', label: 'Cinematic' },
  { id: 'comedy', label: 'Comedy' },
];

export const MUSIC_ENERGIES: Array<{ id: MusicEnergy; label: string }> = [
  { id: 'high', label: 'High' },
  { id: 'medium', label: 'Medium' },
  { id: 'low', label: 'Low' },
];

export const AUTO_DUCK_PRESETS: Array<{
  id: 'subtle' | 'balanced' | 'energetic';
  label: string;
  duckDb: number;
  normalDb: number;
  description: string;
}> = [
  {
    id: 'subtle',
    label: 'Subtle',
    duckDb: -19.0,
    normalDb: -14.0,
    description: 'Gentle 5 dB dip under speech — keeps background beat present.',
  },
  {
    id: 'balanced',
    label: 'Balanced',
    duckDb: -24.0,
    normalDb: -15.0,
    description: 'Default 9 dB speech ducking — crisp commentary, smooth pauses.',
  },
  {
    id: 'energetic',
    label: 'Energetic',
    duckDb: -28.0,
    normalDb: -14.0,
    description: 'Deep 14 dB duck under fast talking, punchy swell in silent gaps.',
  },
];

export interface AIProviderPreset {
  id: AIProviderId;
  label: string;
  secretName: string;
  extraEnvHint?: string;
  defaultModel: string;
  defaultBaseUrl: string;
  notes: string;
}

export const AI_PROVIDER_PRESETS: AIProviderPreset[] = [
  {
    id: 'auto',
    label: 'Auto-Detect (Recommended)',
    secretName: 'GEMINI_API_KEY / OPENAI_API_KEY / ANTHROPIC_API_KEY / ...',
    extraEnvHint: 'Or set LLM_PROVIDER + LLM_API_KEY in .env / GitHub Secrets.',
    defaultModel: 'Provider default (auto)',
    defaultBaseUrl: 'Resolved automatically per provider',
    notes: 'Automatically selects whichever provider API key is configured in environment variables.',
  },
  {
    id: 'gemini',
    label: 'Google Gemini',
    secretName: 'GEMINI_API_KEY',
    defaultModel: 'gemini-3.8-flash',
    defaultBaseUrl: 'https://generativelanguage.googleapis.com/v1beta',
    notes: 'Official Gemini generateContent REST API using x-goog-api-key.',
  },
  {
    id: 'openai',
    label: 'OpenAI',
    secretName: 'OPENAI_API_KEY',
    defaultModel: 'gpt-4o-mini',
    defaultBaseUrl: 'https://api.openai.com/v1',
    notes: 'Official OpenAI Chat Completions API.',
  },
  {
    id: 'anthropic',
    label: 'Anthropic (Claude)',
    secretName: 'ANTHROPIC_API_KEY',
    defaultModel: 'claude-sonnet-4-20250514',
    defaultBaseUrl: 'https://api.anthropic.com/v1',
    notes: 'Official Anthropic Messages API with x-api-key header.',
  },
  {
    id: 'nvidia',
    label: 'NVIDIA NIM',
    secretName: 'NVIDIA_API_KEY',
    defaultModel: 'meta/llama-3.3-70b-instruct',
    defaultBaseUrl: 'https://integrate.api.nvidia.com/v1',
    notes: 'NVIDIA NIM OpenAI-compatible inference API.',
  },
  {
    id: 'groq',
    label: 'Groq',
    secretName: 'GROQ_API_KEY',
    defaultModel: 'llama-3.3-70b-versatile',
    defaultBaseUrl: 'https://api.groq.com/openai/v1',
    notes: 'Low-latency Groq OpenAI-compatible endpoint.',
  },
  {
    id: 'openrouter',
    label: 'OpenRouter',
    secretName: 'OPENROUTER_API_KEY',
    defaultModel: 'openai/gpt-4o-mini',
    defaultBaseUrl: 'https://openrouter.ai/api/v1',
    notes: 'Unified router across OpenAI, Anthropic, Gemini, Meta, and open weights.',
  },
  {
    id: 'deepseek',
    label: 'DeepSeek',
    secretName: 'DEEPSEEK_API_KEY',
    defaultModel: 'deepseek-chat',
    defaultBaseUrl: 'https://api.deepseek.com/v1',
    notes: 'Official DeepSeek OpenAI-compatible API.',
  },
  {
    id: 'mistral',
    label: 'Mistral',
    secretName: 'MISTRAL_API_KEY',
    defaultModel: 'mistral-small-latest',
    defaultBaseUrl: 'https://api.mistral.ai/v1',
    notes: 'Official Mistral OpenAI-compatible chat API.',
  },
  {
    id: 'xai',
    label: 'xAI (Grok)',
    secretName: 'XAI_API_KEY',
    defaultModel: 'grok-3-mini',
    defaultBaseUrl: 'https://api.x.ai/v1',
    notes: 'Official xAI Grok OpenAI-compatible API.',
  },
  {
    id: 'custom',
    label: 'Custom OpenAI-Compatible',
    secretName: 'LLM_API_KEY',
    extraEnvHint: 'Also set LLM_BASE_URL (or Base URL below) and optional LLM_MODEL (e.g. Ollama / vLLM).',
    defaultModel: 'gpt-4o-mini',
    defaultBaseUrl: 'http://localhost:11434/v1',
    notes: 'Any self-hosted vLLM, Ollama, LM Studio, or OpenAI-compatible endpoint.',
  },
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
      js_runtimes: ['deno', 'node'],
      use_po_token: true,
      po_token_mode: 'auto',
      po_token_server_url: 'http://127.0.0.1:4416',
      player_clients: [
        'tv_downgraded',
        'tv_samsung',
        'web_embedded',
        'android_vr',
        'mweb',
        'web_safari',
        'web',
      ],
      cookies_fallback: true,
      merge_output_format: 'mp4',
      cookies_file: 'cookies.txt',
      chunk_duration_seconds: 3600,
      section_duration_seconds: 5400,
      long_video_threshold_seconds: 7200,
      full_download_max_hours: 6.0,
      long_video_max_height: 720,
      disk_safety_ratio: 0.5,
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
      reencode_clips: false,
      deduplicate_clips: true,
      dedup_overlap_ratio: 0.5,
      clip_history_file: 'temp/clip_history.json',
      windowed_transcription: true,
      use_groq_whisper: true,
      groq_whisper_model: 'whisper-large-v3-turbo',
      groq_whisper_timeout_seconds: 120,
      section_overlap_seconds: 15.0,
    },
    ai: {
      provider: 'auto',
      model: '',
      base_url: '',
      temperature: 0.2,
      max_tokens: 2048,
      timeout_seconds: 45,
      fallback_providers: [],
    },
    drive: {
      aclips_folder_name: 'Aclips',
      cclips_folder_name: 'Cclips',
      pclips_folder_name: 'Pclips',
      music_folder_name: 'Music',
      state_folder_name: '_clipforge_state',
      top_k: 6,
    },
    storage: {
      mode: 'auto',
      safety_buffer_gb: 2.0,
      lite_threshold_gb: 30.0,
      lite_aclips_cap: 12,
      high_aclips_cap: 200,
      lite_matrix_workers: 3,
      high_matrix_workers: 6,
      delete_after_upload: true,
      state_folder_name: '_clipforge_state',
      soft_timeout_minutes: 270,
      ingestion_state_file: 'temp/ingestion_state.json',
    },
    editor: {
      output_dir: 'temp/cclips',
      target_width: 1080,
      target_height: 1920,
      fps: 30,
      video_crf: 22,
      video_preset: 'veryfast',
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
        logo_data_url: '',
        logo_path: '',
        logo_shape: 'rounded',
        logo_size: 28,
        show_logo_in_watermark: true,
        show_logo_in_end_card: true,
        watermark_position: 'top_left',
        watermark_opacity: 0.78,
        end_card_enabled: true,
        end_card_seconds: 1.6,
        end_card_subtitle: 'Subscribe & Follow',
      },
      music: {
        enabled: false,
        source: 'local_or_drive',
        local_music_dir: 'assets/music',
        drive_music_folder_name: 'Music',
        selection_mode: 'auto_pool',
        pool_strategy: 'energy_match',
        fixed_track_id: '',
        volume_mode: 'auto',
        manual_volume: 0.18,
        auto_duck_level_db: -24.0,
        auto_normal_level_db: -15.0,
        voice_volume: 1.0,
        fade_in_seconds: 0.8,
        fade_out_seconds: 1.2,
        loop_if_shorter: true,
        history_file: 'temp/music_history.json',
        tracks: DEFAULT_MUSIC_TRACKS.map((t) => ({ ...t })),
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
    custom_platforms: [],
    campaigns: {
      enabled: false,
      discovery_feed_url: '',
      discovery_api_key_env_var: 'CAMPAIGN_DISCOVERY_API_KEY',
      filters: {
        min_cpm_usd: 1.0,
        min_remaining_budget_usd: 500,
        allowed_platforms: ['youtube', 'instagram'],
        open_only: true,
      },
      min_compliance_score: 70,
      submissions_file: 'temp/campaign_submissions.json',
      active_campaigns: [],
    },
    healer: {
      enabled: true,
      mode: 'hybrid',
      max_attempts_per_error: 2,
      max_auto_push_files: 3,
      max_auto_push_changed_lines: 120,
      rerun_failed_workflow: true,
      notify_gmail_on_fix: true,
      notify_gmail_on_escalation: true,
    },
    direct_upload: {
      enabled: false,
      drive_folder: 'CVideo',
      skip_clipping_pipeline: false,
      delete_after_upload: false,
      use_ai_metadata: false,
      default_hashtags: ['#shorts', '#viral'],
      title_template: '{filename}',
      description_template: '',
      platforms: [],
      max_uploads_per_run: 1,
      history_filename: 'direct_upload_history.json',
    },
  };
}
