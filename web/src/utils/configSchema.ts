import {
  AVAILABLE_FONT_NAMES,
  FONT_PRESETS,
  createDefaultConfig,
} from '../data/presets';
import type {
  AIProviderId,
  BrandLogoShape,
  CampaignBrief,
  CampaignMarketplace,
  CampaignSubmissionRecord,
  ChannelConfig,
  ClipForgeConfig,
  CreatorTagPosition,
  CustomPlatformConfig,
  EditorConfig,
  FacecamLayout,
  FacecamPosition,
  HealerMode,
  MusicEnergy,
  MusicMood,
  MusicPoolStrategy,
  MusicSelectionMode,
  MusicSource,
  MusicTrackConfig,
  MusicVolumeMode,
  PoTokenMode,
  ProfanityFilterMode,
  SocialPlatform,
  SourcePlatform,
  StorageMode,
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
  rounded: 'square',
  rounded_square: 'square',
  pip: 'square',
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

const CREATOR_TAG_POSITION_SET = new Set<CreatorTagPosition>([
  'below_cam',
  'top_left',
  'top_right',
  'bottom_left',
  'bottom_right',
  'custom',
]);

const SUBTITLE_POSITION_SET = new Set<SubtitlePosition>(['top', 'center', 'bottom', 'custom']);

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
  'custom',
  'none',
]);

const LOGO_SHAPE_SET = new Set<BrandLogoShape>(['original', 'rounded', 'circle']);
const LOGO_DATA_URL_RE = /^data:image\/(png|jpeg|jpg|webp);base64,([A-Za-z0-9+/=\s]+)$/i;
const MAX_LOGO_DATA_URL_CHARS = 300_000;

function hasValidImageMagicBytes(mimeSubtype: string, b64Body: string): boolean {
  const cleanB64 = b64Body.replace(/\s+/g, '');
  if (!cleanB64 || cleanB64.length % 4 === 1) return false;
  try {
    const bin = atob(cleanB64.slice(0, 32));
    if (bin.length < 4) return false;
    const b0 = bin.charCodeAt(0);
    const b1 = bin.charCodeAt(1);
    const b2 = bin.charCodeAt(2);
    const b3 = bin.charCodeAt(3);
    const sub = mimeSubtype.toLowerCase();
    if (sub === 'png') {
      return (
        bin.length >= 8 &&
        b0 === 0x89 &&
        b1 === 0x50 &&
        b2 === 0x4e &&
        b3 === 0x47 &&
        bin.charCodeAt(4) === 0x0d &&
        bin.charCodeAt(5) === 0x0a &&
        bin.charCodeAt(6) === 0x1a &&
        bin.charCodeAt(7) === 0x0a
      );
    }
    if (sub === 'jpeg' || sub === 'jpg') {
      return b0 === 0xff && b1 === 0xd8 && b2 === 0xff;
    }
    if (sub === 'webp') {
      return (
        bin.length >= 12 &&
        bin.slice(0, 4) === 'RIFF' &&
        bin.slice(8, 12) === 'WEBP'
      );
    }
    return false;
  } catch {
    return false;
  }
}

export function normalizeLogoShape(raw: unknown): BrandLogoShape {
  if (typeof raw === 'string') {
    const k = raw.trim().toLowerCase() as BrandLogoShape;
    if (LOGO_SHAPE_SET.has(k)) return k;
  }
  return 'rounded';
}

export function normalizeLogoDataUrl(raw: unknown): { value: string; warning?: string } {
  if (typeof raw !== 'string') return { value: '' };
  const trimmed = raw.trim();
  if (!trimmed) return { value: '' };
  if (trimmed.length > MAX_LOGO_DATA_URL_CHARS) {
    return {
      value: '',
      warning: 'Ignored branding.logo_data_url exceeding 300 KB limit.',
    };
  }
  const match = LOGO_DATA_URL_RE.exec(trimmed);
  if (!match) {
    return {
      value: '',
      warning: 'Ignored invalid branding.logo_data_url (must be base64 PNG/JPEG/WebP data URL).',
    };
  }
  if (!hasValidImageMagicBytes(match[1], match[2])) {
    return {
      value: '',
      warning: 'Ignored invalid branding.logo_data_url (corrupted or mismatched image header).',
    };
  }
  return { value: trimmed.replace(/\s+/g, '') };
}

const PLATFORM_SET = new Set<SocialPlatform>(['youtube', 'instagram', 'facebook']);
const SOURCE_PLATFORM_SET = new Set<SourcePlatform>(['youtube', 'kick', 'twitch', 'custom']);
const MUSIC_SOURCE_SET = new Set<MusicSource>(['local', 'drive', 'local_or_drive']);
const MUSIC_SELECTION_MODE_SET = new Set<MusicSelectionMode>(['auto_pool', 'fixed']);
const MUSIC_POOL_STRATEGY_SET = new Set<MusicPoolStrategy>([
  'energy_match',
  'round_robin',
  'random_no_repeat',
]);
const MUSIC_VOLUME_MODE_SET = new Set<MusicVolumeMode>(['auto', 'manual']);
const MUSIC_MOOD_SET = new Set<MusicMood>([
  'hype',
  'gaming',
  'chill',
  'suspense',
  'cinematic',
  'comedy',
]);
const MUSIC_ENERGY_SET = new Set<MusicEnergy>(['high', 'medium', 'low']);
const ENV_VAR_NAME_RE = /^[A-Za-z_][A-Za-z0-9_]*$/;

export function looksLikeRawSecret(value: string): boolean {
  const cleaned = value.trim();
  if (!cleaned) return false;
  if (cleaned.length > 64) return true;
  if (/^(sk-|ghp_|gho_|eyJ|ya29\.|AIza|Bearer\s+)/i.test(cleaned)) return true;
  return !ENV_VAR_NAME_RE.test(cleaned);
}

const PO_TOKEN_MODE_SET = new Set<PoTokenMode>(['auto', 'server', 'script', 'off']);

const AI_PROVIDER_SET = new Set<AIProviderId>([
  'auto',
  'gemini',
  'openai',
  'anthropic',
  'nvidia',
  'groq',
  'openrouter',
  'deepseek',
  'mistral',
  'xai',
  'custom',
]);

const AI_PROVIDER_ALIASES: Record<string, AIProviderId> = {
  google: 'gemini',
  google_gemini: 'gemini',
  claude: 'anthropic',
  nim: 'nvidia',
  nvidia_nim: 'nvidia',
  grok: 'xai',
  openai_compatible: 'custom',
  ollama: 'custom',
  vllm: 'custom',
  freellm: 'custom',
};

export function normalizeAIProvider(raw: unknown): AIProviderId {
  if (typeof raw === 'string') {
    const key = normalizeSlug(raw);
    if (key in AI_PROVIDER_ALIASES) return AI_PROVIDER_ALIASES[key];
    if (AI_PROVIDER_SET.has(key as AIProviderId)) return key as AIProviderId;
  }
  return 'auto';
}

export function normalizeFallbackProviders(raw: unknown): Exclude<AIProviderId, 'auto'>[] {
  if (!Array.isArray(raw)) return [];
  const out: Exclude<AIProviderId, 'auto'>[] = [];
  for (const item of raw) {
    const norm = normalizeAIProvider(item);
    if (norm !== 'auto' && !out.includes(norm)) {
      out.push(norm);
    }
  }
  return out;
}

function normalizePoTokenMode(raw: unknown): PoTokenMode {
  if (typeof raw === 'string') {
    const k = raw.trim().toLowerCase() as PoTokenMode;
    if (PO_TOKEN_MODE_SET.has(k)) return k;
  }
  return 'auto';
}

const STORAGE_MODE_SET = new Set<StorageMode>(['auto', 'lite_15gb', 'high_capacity']);
const HEALER_MODE_SET = new Set<HealerMode>(['hybrid', 'auto_push', 'pr', 'dry_run']);

function normalizeHealerMode(raw: unknown): HealerMode {
  if (typeof raw === 'string') {
    const k = raw.trim().toLowerCase() as HealerMode;
    if (HEALER_MODE_SET.has(k)) return k;
  }
  return 'hybrid';
}

function normalizeStorageMode(raw: unknown): StorageMode {
  if (typeof raw === 'string') {
    const k = raw.trim().toLowerCase() as StorageMode;
    if (STORAGE_MODE_SET.has(k)) return k;
  }
  return 'auto';
}

export function normalizeSourcePlatform(raw: unknown): SourcePlatform {
  if (typeof raw === 'string') {
    const k = raw.trim().toLowerCase() as SourcePlatform;
    if (SOURCE_PLATFORM_SET.has(k)) return k;
  }
  return 'youtube';
}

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

function clampInt(value: unknown, min: number, max: number, fallback: number): number {
  const safeFallback = Math.min(max, Math.max(min, Math.round(fallback)));
  const num = asInt(value, safeFallback);
  if (!Number.isFinite(num)) return safeFallback;
  return Math.min(max, Math.max(min, num));
}

function clampFloat(value: unknown, min: number, max: number, fallback: number): number {
  const safeFallback = Math.min(max, Math.max(min, fallback));
  const num = asFloat(value, safeFallback);
  if (!Number.isFinite(num)) return safeFallback;
  return Math.min(max, Math.max(min, num));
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

export function normalizeProfanityFilterMode(raw: unknown): ProfanityFilterMode {
  if (typeof raw === 'string') {
    const key = normalizeSlug(raw);
    if (key === 'mask' || key === 'remove' || key === 'off') {
      return key;
    }
  }
  return 'mask';
}

export function normalizeFacecamLayout(raw: unknown): FacecamLayout {
  if (typeof raw === 'string') {
    const key = normalizeSlug(raw);
    if (Object.hasOwn(LAYOUT_ALIASES, key)) return LAYOUT_ALIASES[key];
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

const TRAILING_CREATOR_SUFFIX_SEP_RE =
  /[\s_\-|./]+(?:gaming|gamer|games|vlogs?|live|clips|shorts|plays|reacts|streams|official|tv|yt|hd)\s*$/i;
const TRAILING_CREATOR_SUFFIX_CAMEL_RE =
  /(?<=[a-z0-9])(?:Gaming|Gamer|Games|Vlogs|Vlog|Live|Clips|Shorts|Plays|Reacts|Streams|Official|TV|YT|HD)$/;

export function stripCreatorNameSuffixes(raw: string): string {
  let s = raw.replace(/\s+/g, ' ').trim().replace(/^@+/, '').trim();
  if (!s) return '';
  while (true) {
    const prev = s;
    const cand1 = s.replace(TRAILING_CREATOR_SUFFIX_SEP_RE, '').replace(/[\s\-_|./]+$/, '').trim();
    if (cand1) s = cand1;
    const cand2 = s.replace(TRAILING_CREATOR_SUFFIX_CAMEL_RE, '').replace(/[\s\-_|./]+$/, '').trim();
    if (cand2) s = cand2;
    if (s === prev) break;
  }
  return s;
}

export function normalizeCreatorTagPosition(raw: unknown): CreatorTagPosition {
  if (typeof raw === 'string') {
    const key = normalizeSlug(raw) as CreatorTagPosition;
    if (CREATOR_TAG_POSITION_SET.has(key)) return key;
  }
  return 'below_cam';
}

export function resolveCreatorTagNormXY(
  editor: EditorConfig,
  positionOverride?: CreatorTagPosition,
): { x: number; y: number } {
  const clampNum = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
  const { facecam } = editor;
  const targetW = editor.target_width || 1080;
  const targetH = editor.target_height || 1920;
  const pos = positionOverride ?? normalizeCreatorTagPosition(facecam.creator_tag_position);

  if (pos === 'custom') {
    const rawX = Number.isFinite(facecam.creator_tag_x) ? facecam.creator_tag_x : 0.5;
    const rawY = Number.isFinite(facecam.creator_tag_y) ? facecam.creator_tag_y : 0.36;
    return {
      x: clampNum(rawX, 0, 1),
      y: clampNum(rawY, 0, 1),
    };
  }
  if (pos === 'top_left') return { x: 0.16, y: 0.08 };
  if (pos === 'top_right') return { x: 0.84, y: 0.08 };
  if (pos === 'bottom_left') return { x: 0.16, y: 0.80 };
  if (pos === 'bottom_right') return { x: 0.84, y: 0.80 };

  const layout = normalizeFacecamLayout(facecam.layout);
  if (layout === 'round' || layout === 'square') {
    const sizeRatio = clampNum(facecam.size_ratio, 0.14, 0.55);
    const camSize = targetW * sizeRatio;
    let camX: number;
    let camY: number;
    if (facecam.x_offset != null && facecam.y_offset != null) {
      camX = clampNum(facecam.x_offset, 0, Math.max(0, targetW - camSize));
      camY = clampNum(facecam.y_offset, 0, Math.max(0, targetH - camSize));
    } else {
      const mx = Math.max(0, facecam.margin_x);
      const my = Math.max(0, facecam.margin_y);
      switch (facecam.position) {
        case 'top_left':
          camX = mx;
          camY = my;
          break;
        case 'top_center':
          camX = (targetW - camSize) / 2;
          camY = my;
          break;
        case 'bottom_left':
          camX = mx;
          camY = targetH - camSize - my;
          break;
        case 'bottom_right':
          camX = targetW - camSize - mx;
          camY = targetH - camSize - my;
          break;
        case 'bottom_center':
          camX = (targetW - camSize) / 2;
          camY = targetH - camSize - my;
          break;
        case 'center':
          camX = (targetW - camSize) / 2;
          camY = (targetH - camSize) / 2;
          break;
        default:
          camX = targetW - camSize - mx;
          camY = my;
      }
      camX = clampNum(camX, 0, Math.max(0, targetW - camSize));
      camY = clampNum(camY, 0, Math.max(0, targetH - camSize));
    }

    const cxNorm = clampNum((camX + camSize / 2) / targetW, 0.14, 0.86);
    const gapPx = Math.max(24, targetH * 0.018);
    const cyPx =
      camY + camSize + gapPx + 22 > targetH - 40
        ? camY - gapPx
        : camY + camSize + gapPx;
    return {
      x: cxNorm,
      y: clampNum(cyPx / targetH, 0.04, 0.96),
    };
  }

  const splitRatio = clampNum(facecam.split_ratio, 0.25, 0.75);
  if (layout === 'top_half') {
    return { x: 0.5, y: clampNum(splitRatio - 0.045, 0.06, 0.94) };
  }
  if (layout === 'bottom_half') {
    return { x: 0.5, y: clampNum(1 - splitRatio + 0.045, 0.06, 0.94) };
  }
  if (layout === 'left_split') {
    return { x: clampNum(splitRatio / 2, 0.14, 0.86), y: 0.74 };
  }
  if (layout === 'right_split') {
    return { x: clampNum(1 - splitRatio / 2, 0.14, 0.86), y: 0.74 };
  }
  return { x: 0.5, y: 0.36 };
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
    if (Object.hasOwn(ANIMATION_ALIASES, k)) return ANIMATION_ALIASES[k];
  }
  return 'karaoke_color_fill';
}

export function normalizeSubtitleFilter(raw: unknown): SubtitleFilter {
  if (typeof raw === 'string') {
    const k = normalizeSlug(raw);
    if (Object.hasOwn(FILTER_ALIASES, k)) return FILTER_ALIASES[k];
  }
  return 'thick_outer_stroke';
}

export function normalizeWatermarkPosition(raw: unknown): WatermarkPosition {
  if (typeof raw === 'string') {
    const k = normalizeSlug(raw);
    if (k === 'off' || k === 'disabled' || k === 'hidden') return 'none';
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

export function normalizeMusicSource(raw: unknown): MusicSource {
  if (typeof raw === 'string') {
    const k = raw.trim().toLowerCase() as MusicSource;
    if (MUSIC_SOURCE_SET.has(k)) return k;
  }
  return 'local_or_drive';
}

export function normalizeMusicSelectionMode(raw: unknown): MusicSelectionMode {
  if (typeof raw === 'string') {
    const k = raw.trim().toLowerCase() as MusicSelectionMode;
    if (MUSIC_SELECTION_MODE_SET.has(k)) return k;
  }
  return 'auto_pool';
}

export function normalizeMusicPoolStrategy(raw: unknown): MusicPoolStrategy {
  if (typeof raw === 'string') {
    const k = raw.trim().toLowerCase() as MusicPoolStrategy;
    if (MUSIC_POOL_STRATEGY_SET.has(k)) return k;
  }
  return 'energy_match';
}

export function normalizeMusicVolumeMode(raw: unknown): MusicVolumeMode {
  if (typeof raw === 'string') {
    const k = raw.trim().toLowerCase() as MusicVolumeMode;
    if (MUSIC_VOLUME_MODE_SET.has(k)) return k;
  }
  return 'auto';
}

export function normalizeMusicMood(raw: unknown): MusicMood {
  if (typeof raw === 'string') {
    const k = raw.trim().toLowerCase() as MusicMood;
    if (MUSIC_MOOD_SET.has(k)) return k;
  }
  return 'hype';
}

export function normalizeMusicEnergy(raw: unknown): MusicEnergy {
  if (typeof raw === 'string') {
    const k = raw.trim().toLowerCase() as MusicEnergy;
    if (MUSIC_ENERGY_SET.has(k)) return k;
  }
  return 'medium';
}

const CAMPAIGN_PLATFORM_ALIASES: Record<string, string> = {
  yt: 'youtube',
  youtube: 'youtube',
  youtube_shorts: 'youtube',
  shorts: 'youtube',
  ig: 'instagram',
  insta: 'instagram',
  instagram: 'instagram',
  instagram_reels: 'instagram',
  reels: 'instagram',
  fb: 'facebook',
  facebook: 'facebook',
  facebook_reels: 'facebook',
  tt: 'tiktok',
  tik_tok: 'tiktok',
  tiktok: 'tiktok',
};

function hostnameMatchesAllowedDomain(hostname: string, domain: string): boolean {
  const host = hostname.toLowerCase().replace(/\.+$/, '');
  return host === domain || host.endsWith(`.${domain}`);
}

export function normalizeCampaignMarketplace(
  raw: unknown,
  urlFallback = '',
): CampaignMarketplace {
  if (typeof raw === 'string') {
    const lower = raw.trim().toLowerCase();
    if (lower === 'whop' || /^whop\b/.test(lower)) return 'whop';
    if (lower === 'vyro' || /^vyro\b/.test(lower)) return 'vyro';
    if (lower === 'other') return 'other';
  }
  const trimmedUrl = urlFallback.trim();
  if (trimmedUrl) {
    try {
      const parsed = new URL(trimmedUrl);
      const host = parsed.hostname.toLowerCase().replace(/\.+$/, '');
      if (hostnameMatchesAllowedDomain(host, 'whop.com')) return 'whop';
      if (
        hostnameMatchesAllowedDomain(host, 'vyro.ai') ||
        hostnameMatchesAllowedDomain(host, 'vyro.com') ||
        hostnameMatchesAllowedDomain(host, 'vyro.app')
      ) {
        return 'vyro';
      }
    } catch {
      // Ignore malformed URLs when inferring marketplace
    }
  }
  return raw ? 'other' : 'whop';
}

export function normalizeCampaignPlatforms(
  raw: unknown,
  fallback: string[] = ['youtube', 'instagram'],
): string[] {
  let items: string[] = [];
  if (Array.isArray(raw)) {
    items = raw.map((x) => String(x ?? '').trim()).filter(Boolean);
  } else if (typeof raw === 'string') {
    items = raw
      .split(',')
      .map((x) => x.trim())
      .filter(Boolean);
  } else {
    return [...fallback];
  }
  const out: string[] = [];
  for (const item of items) {
    const slug = normalizeSlug(item);
    const canonical = Object.hasOwn(CAMPAIGN_PLATFORM_ALIASES, slug)
      ? CAMPAIGN_PLATFORM_ALIASES[slug]
      : slug;
    if (canonical && !out.includes(canonical)) {
      out.push(canonical);
    }
  }
  return out;
}

export function normalizeCampaignHashtags(raw: unknown): string[] {
  let items: string[] = [];
  if (Array.isArray(raw)) {
    items = raw.map((x) => String(x ?? '').trim()).filter(Boolean);
  } else if (typeof raw === 'string') {
    items = raw
      .split(/[\s,]+/)
      .map((x) => x.trim())
      .filter(Boolean);
  }
  const out: string[] = [];
  const seen = new Set<string>();
  for (const item of items) {
    const cleanBody = item.replace(/\s+/g, '').replace(/^#+/, '');
    if (!cleanBody) continue;
    const tag = `#${cleanBody}`;
    if (!seen.has(tag.toLowerCase())) {
      seen.add(tag.toLowerCase());
      out.push(tag);
    }
  }
  return out;
}

export function normalizeStringList(raw: unknown): string[] {
  let items: string[] = [];
  if (Array.isArray(raw)) {
    items = raw.map((x) => String(x ?? '').trim()).filter(Boolean);
  } else if (typeof raw === 'string') {
    items = raw
      .split(/[\r\n,]+/)
      .map((x) => x.trim())
      .filter(Boolean);
  }
  const out: string[] = [];
  const seen = new Set<string>();
  for (const item of items) {
    const k = item.toLowerCase();
    if (!seen.has(k)) {
      seen.add(k);
      out.push(item);
    }
  }
  return out;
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
        const platform = normalizeSourcePlatform(ch.platform);
        const channel_id = asStrAllowEmpty(ch.channel_id, '').trim();
        const source_url =
          typeof ch.source_url === 'string' && ch.source_url.trim() !== ''
            ? ch.source_url.trim()
            : null;
        if (platform === 'youtube' && !channel_id) {
          warnings.push(`Channel "${name}" is missing channel_id.`);
        } else if (platform !== 'youtube' && !channel_id && !source_url) {
          warnings.push(`Channel "${name}" (${platform}) needs a slug or source_url.`);
        }
        return {
          name,
          channel_id,
          handle: typeof ch.handle === 'string' && ch.handle.trim() !== '' ? ch.handle.trim() : null,
          enabled: asBool(ch.enabled, true),
          platform,
          source_url,
        };
      });
  }

  const scannerRaw = asRecord(data.scanner);
  const dlRaw = asRecord(data.download);
  const momentsRaw = asRecord(data.moments);
  const aiRaw = asRecord(data.ai);
  const driveRaw = asRecord(data.drive);
  const storageRaw = asRecord(data.storage);
  const editorRaw = asRecord(data.editor);
  const facecamRaw = asRecord(editorRaw.facecam);
  const subtitlesRaw = asRecord(editorRaw.subtitles);
  const brandingRaw = asRecord(editorRaw.branding);
  const musicRaw = asRecord(editorRaw.music);
  const scheduleRaw = asRecord(data.schedule);
  const uploaderRaw = asRecord(data.uploader);
  const campaignsRaw = asRecord(data.campaigns);
  const campFiltersRaw = asRecord(campaignsRaw.filters);
  const healerRaw = asRecord(data.healer);

  const normalizedMusicTracks: MusicTrackConfig[] = Array.isArray(musicRaw.tracks)
    ? musicRaw.tracks
        .filter((t): t is Record<string, unknown> => Boolean(t && typeof t === 'object'))
        .map((t, idx) => ({
          id: asStr(t.id, `track_${String(idx + 1).padStart(2, '0')}`).trim(),
          title: asStr(t.title, `Track ${idx + 1}`).trim(),
          filename: asStrAllowEmpty(t.filename, '').trim(),
          mood: normalizeMusicMood(t.mood),
          energy: normalizeMusicEnergy(t.energy),
          enabled: asBool(t.enabled, true),
          source_note: asStr(t.source_note, 'YouTube Studio Audio Library').trim(),
        }))
    : defaults.editor.music.tracks.map((t) => ({ ...t }));

  const discEnvVar = asStr(
    campaignsRaw.discovery_api_key_env_var,
    defaults.campaigns.discovery_api_key_env_var,
  ).trim();
  if (looksLikeRawSecret(discEnvVar)) {
    warnings.push(
      'campaigns.discovery_api_key_env_var must be an environment variable NAME only, never a raw API key.',
    );
  }

  const activeCampaigns: CampaignBrief[] = Array.isArray(campaignsRaw.active_campaigns)
    ? campaignsRaw.active_campaigns
        .filter((c): c is Record<string, unknown> => Boolean(c && typeof c === 'object'))
        .map((c, idx) => {
          const name = asStr(c.name ?? c.title, `Campaign ${idx + 1}`).trim();
          const rawId = asStrAllowEmpty(c.id, '').trim();
          const id = normalizeSlug(rawId || name) || `campaign_${idx + 1}`;
          const subUrl = asStrAllowEmpty(c.submission_page_url ?? c.campaign_url, '').trim();
          const minSec = Math.max(1, asFloat(c.min_seconds, 15));
          const maxSec = Math.max(minSec, asFloat(c.max_seconds, 60));
          return {
            id,
            name,
            marketplace: normalizeCampaignMarketplace(c.marketplace, subUrl),
            cpm_usd: Math.max(0, asFloat(c.cpm_usd, 0)),
            budget_remaining_usd: Math.max(0, asFloat(c.budget_remaining_usd, 0)),
            source_urls: normalizeStringList(c.source_urls),
            brief_text: asStrAllowEmpty(c.brief_text, '').trim(),
            required_hashtags: normalizeCampaignHashtags(c.required_hashtags),
            required_caption_prefix: asStrAllowEmpty(c.required_caption_prefix, '').trim(),
            min_seconds: minSec,
            max_seconds: maxSec,
            banned_keywords: normalizeStringList(c.banned_keywords),
            watermark_text: asStrAllowEmpty(c.watermark_text, '').trim(),
            allowed_platforms:
              c.allowed_platforms !== undefined
                ? normalizeCampaignPlatforms(c.allowed_platforms, [])
                : ['youtube', 'instagram'],
            submission_page_url: subUrl,
            enabled: asBool(c.enabled, true),
          };
        })
    : [];

  if (aiRaw.api_key !== undefined && String(aiRaw.api_key ?? '').trim() !== '') {
    warnings.push(
      'Removed "ai.api_key": API keys must never be stored in config.json; add them via .env or GitHub Secrets.',
    );
  }

  const rawWhisperLang = momentsRaw.whisper_language;
  const whisperLang =
    typeof rawWhisperLang === 'string' && rawWhisperLang.trim() !== ''
      ? rawWhisperLang.trim()
      : null;

  const hasCustomX = facecamRaw.x_offset !== undefined && facecamRaw.x_offset !== null;
  const hasCustomY = facecamRaw.y_offset !== undefined && facecamRaw.y_offset !== null;
  const directUploadRaw = asRecord(data.direct_upload);
  const logoDataRes = normalizeLogoDataUrl(brandingRaw.logo_data_url);
  if (logoDataRes.warning) {
    warnings.push(logoDataRes.warning);
  }

  const importedMinClip = clampFloat(momentsRaw.min_clip_seconds, 1, 600, defaults.moments.min_clip_seconds);
  const importedMaxClip = clampFloat(
    momentsRaw.max_clip_seconds,
    importedMinClip,
    600,
    Math.max(importedMinClip, defaults.moments.max_clip_seconds),
  );
  const importedTargetClip = clampFloat(
    momentsRaw.target_clip_seconds,
    importedMinClip,
    importedMaxClip,
    defaults.moments.target_clip_seconds,
  );

  const normalized: ClipForgeConfig = {
    brand_name,
    channels,
    scanner: {
      lookback_hours: clampInt(scannerRaw.lookback_hours, 1, 720, defaults.scanner.lookback_hours),
      max_rss_entries: clampInt(scannerRaw.max_rss_entries, 1, 100, defaults.scanner.max_rss_entries),
      request_timeout_seconds: clampInt(
        scannerRaw.request_timeout_seconds,
        1,
        300,
        defaults.scanner.request_timeout_seconds,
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
      use_po_token: asBool(dlRaw.use_po_token, defaults.download.use_po_token),
      po_token_mode: normalizePoTokenMode(dlRaw.po_token_mode ?? defaults.download.po_token_mode),
      po_token_server_url: asStr(
        dlRaw.po_token_server_url,
        defaults.download.po_token_server_url,
      ),
      player_clients:
        Array.isArray(dlRaw.player_clients) && dlRaw.player_clients.length > 0
          ? dlRaw.player_clients.map((c) => String(c).trim()).filter(Boolean)
          : defaults.download.player_clients,
      cookies_fallback: asBool(dlRaw.cookies_fallback, defaults.download.cookies_fallback),
      merge_output_format: asStr(dlRaw.merge_output_format, defaults.download.merge_output_format),
      cookies_file: asStrAllowEmpty(dlRaw.cookies_file, defaults.download.cookies_file),
      chunk_duration_seconds: clampInt(
        dlRaw.chunk_duration_seconds,
        60,
        14400,
        defaults.download.chunk_duration_seconds,
      ),
      section_duration_seconds: clampInt(
        dlRaw.section_duration_seconds,
        300,
        21600,
        defaults.download.section_duration_seconds,
      ),
      long_video_threshold_seconds: clampInt(
        dlRaw.long_video_threshold_seconds,
        600,
        43200,
        defaults.download.long_video_threshold_seconds,
      ),
      full_download_max_hours: clampFloat(
        dlRaw.full_download_max_hours,
        0.5,
        24,
        defaults.download.full_download_max_hours,
      ),
      long_video_max_height: clampInt(
        dlRaw.long_video_max_height,
        240,
        2160,
        defaults.download.long_video_max_height,
      ),
      disk_safety_ratio: clampFloat(
        dlRaw.disk_safety_ratio,
        0.1,
        0.9,
        defaults.download.disk_safety_ratio,
      ),
    },
    moments: {
      clips_dir: asStr(momentsRaw.clips_dir, defaults.moments.clips_dir),
      min_clip_seconds: importedMinClip,
      max_clip_seconds: importedMaxClip,
      target_clip_seconds: importedTargetClip,
      min_gap_seconds: clampFloat(momentsRaw.min_gap_seconds, 0, 600, defaults.moments.min_gap_seconds),
      energy_threshold_z: clampFloat(
        momentsRaw.energy_threshold_z,
        -5,
        20,
        defaults.moments.energy_threshold_z,
      ),
      min_score_threshold: clampFloat(
        momentsRaw.min_score_threshold,
        0,
        1,
        defaults.moments.min_score_threshold,
      ),
      whisper_model: asStr(momentsRaw.whisper_model, defaults.moments.whisper_model),
      whisper_device: asStr(momentsRaw.whisper_device, defaults.moments.whisper_device),
      whisper_compute_type: asStr(
        momentsRaw.whisper_compute_type,
        defaults.moments.whisper_compute_type,
      ),
      whisper_cpu_threads: clampInt(
        momentsRaw.whisper_cpu_threads,
        1,
        32,
        defaults.moments.whisper_cpu_threads,
      ),
      whisper_language: whisperLang,
      freellm_model: asStr(momentsRaw.freellm_model, defaults.moments.freellm_model),
      freellm_timeout_seconds: clampInt(
        momentsRaw.freellm_timeout_seconds,
        10,
        600,
        defaults.moments.freellm_timeout_seconds,
      ),
      reencode_clips: asBool(momentsRaw.reencode_clips, defaults.moments.reencode_clips),
      deduplicate_clips: asBool(
        momentsRaw.deduplicate_clips,
        defaults.moments.deduplicate_clips,
      ),
      dedup_overlap_ratio: clampFloat(
        momentsRaw.dedup_overlap_ratio,
        0.1,
        1.0,
        defaults.moments.dedup_overlap_ratio,
      ),
      clip_history_file: asStr(
        momentsRaw.clip_history_file,
        defaults.moments.clip_history_file,
      ),
      windowed_transcription: asBool(
        momentsRaw.windowed_transcription,
        defaults.moments.windowed_transcription,
      ),
      use_groq_whisper: asBool(
        momentsRaw.use_groq_whisper,
        defaults.moments.use_groq_whisper,
      ),
      groq_whisper_model: asStr(
        momentsRaw.groq_whisper_model,
        defaults.moments.groq_whisper_model,
      ),
      groq_whisper_timeout_seconds: clampInt(
        momentsRaw.groq_whisper_timeout_seconds,
        15,
        600,
        defaults.moments.groq_whisper_timeout_seconds,
      ),
      section_overlap_seconds: clampFloat(
        momentsRaw.section_overlap_seconds,
        0,
        60,
        defaults.moments.section_overlap_seconds,
      ),
    },
    ai: {
      provider: normalizeAIProvider(aiRaw.provider ?? defaults.ai.provider),
      model: asStrAllowEmpty(aiRaw.model, defaults.ai.model).trim(),
      base_url: asStrAllowEmpty(aiRaw.base_url, defaults.ai.base_url).trim(),
      temperature: clampFloat(aiRaw.temperature, 0.0, 2.0, defaults.ai.temperature),
      max_tokens: clampInt(aiRaw.max_tokens, 64, 131072, defaults.ai.max_tokens),
      timeout_seconds: clampInt(
        aiRaw.timeout_seconds,
        10,
        600,
        momentsRaw.freellm_timeout_seconds !== undefined
          ? clampInt(momentsRaw.freellm_timeout_seconds, 10, 600, defaults.ai.timeout_seconds)
          : defaults.ai.timeout_seconds,
      ),
      fallback_providers: normalizeFallbackProviders(aiRaw.fallback_providers),
    },
    drive: {
      aclips_folder_name: asStr(driveRaw.aclips_folder_name, defaults.drive.aclips_folder_name),
      cclips_folder_name: asStr(driveRaw.cclips_folder_name, defaults.drive.cclips_folder_name),
      pclips_folder_name: asStr(driveRaw.pclips_folder_name, defaults.drive.pclips_folder_name),
      music_folder_name: asStr(
        driveRaw.music_folder_name,
        asStr(musicRaw.drive_music_folder_name, defaults.drive.music_folder_name),
      ),
      state_folder_name: asStr(
        driveRaw.state_folder_name,
        defaults.drive.state_folder_name,
      ),
      top_k: clampInt(driveRaw.top_k, 1, 100, defaults.drive.top_k),
    },
    storage: {
      mode: normalizeStorageMode(storageRaw.mode ?? defaults.storage.mode),
      safety_buffer_gb: clampFloat(storageRaw.safety_buffer_gb, 0.25, 1000, defaults.storage.safety_buffer_gb),
      lite_threshold_gb: clampFloat(
        storageRaw.lite_threshold_gb,
        2.0,
        10000,
        defaults.storage.lite_threshold_gb,
      ),
      lite_aclips_cap: clampInt(
        storageRaw.lite_aclips_cap,
        1,
        500,
        defaults.storage.lite_aclips_cap,
      ),
      high_aclips_cap: clampInt(
        storageRaw.high_aclips_cap,
        1,
        2000,
        defaults.storage.high_aclips_cap,
      ),
      lite_matrix_workers: clampInt(
        storageRaw.lite_matrix_workers,
        1,
        5,
        defaults.storage.lite_matrix_workers,
      ),
      high_matrix_workers: clampInt(
        storageRaw.high_matrix_workers,
        1,
        10,
        defaults.storage.high_matrix_workers,
      ),
      delete_after_upload: asBool(
        storageRaw.delete_after_upload,
        defaults.storage.delete_after_upload,
      ),
      state_folder_name: asStr(
        storageRaw.state_folder_name,
        asStr(driveRaw.state_folder_name, defaults.storage.state_folder_name),
      ),
      soft_timeout_minutes: clampInt(
        storageRaw.soft_timeout_minutes,
        15,
        350,
        defaults.storage.soft_timeout_minutes,
      ),
      ingestion_state_file: asStr(
        storageRaw.ingestion_state_file,
        defaults.storage.ingestion_state_file,
      ),
    },
    editor: {
      output_dir: asStr(editorRaw.output_dir, defaults.editor.output_dir),
      target_width: clampInt(editorRaw.target_width, 64, 2160, defaults.editor.target_width),
      target_height: clampInt(editorRaw.target_height, 64, 3840, defaults.editor.target_height),
      fps: clampInt(editorRaw.fps, 15, 60, defaults.editor.fps),
      video_crf: clampInt(editorRaw.video_crf, 14, 35, defaults.editor.video_crf),
      video_preset: asStr(editorRaw.video_preset, defaults.editor.video_preset),
      audio_bitrate: asStr(editorRaw.audio_bitrate, defaults.editor.audio_bitrate),
      facecam: {
        enabled: asBool(facecamRaw.enabled, defaults.editor.facecam.enabled),
        layout: normalizeFacecamLayout(facecamRaw.layout ?? defaults.editor.facecam.layout),
        radius: clampInt(facecamRaw.radius, 0, 200, defaults.editor.facecam.radius),
        size_ratio: clampFloat(
          facecamRaw.size_ratio,
          0.14,
          0.55,
          defaults.editor.facecam.size_ratio,
        ),
        split_ratio: clampFloat(
          facecamRaw.split_ratio,
          0.25,
          0.75,
          defaults.editor.facecam.split_ratio,
        ),
        position: normalizeFacecamPosition(
          facecamRaw.position ?? defaults.editor.facecam.position,
        ),
        margin_x: clampInt(facecamRaw.margin_x, 0, 2000, defaults.editor.facecam.margin_x),
        margin_y: clampInt(facecamRaw.margin_y, 0, 2000, defaults.editor.facecam.margin_y),
        ...(hasCustomX ? { x_offset: clampInt(facecamRaw.x_offset, 0, 3840, 0) } : {}),
        ...(hasCustomY ? { y_offset: clampInt(facecamRaw.y_offset, 0, 3840, 0) } : {}),
        sample_frames: clampInt(
          facecamRaw.sample_frames,
          3,
          60,
          defaults.editor.facecam.sample_frames,
        ),
        min_detection_confidence: clampFloat(
          facecamRaw.min_detection_confidence,
          0.1,
          0.99,
          defaults.editor.facecam.min_detection_confidence,
        ),
        ...(typeof facecamRaw.model_path === 'string' && facecamRaw.model_path.trim() !== ''
          ? { model_path: facecamRaw.model_path.trim() }
          : {}),
        creator_tag_enabled: asBool(
          facecamRaw.creator_tag_enabled,
          defaults.editor.facecam.creator_tag_enabled,
        ),
        creator_tag_position: normalizeCreatorTagPosition(
          facecamRaw.creator_tag_position ?? defaults.editor.facecam.creator_tag_position,
        ),
        creator_tag_x: Number(
          clampFloat(
            facecamRaw.creator_tag_x,
            0,
            1,
            defaults.editor.facecam.creator_tag_x,
          ).toFixed(4),
        ),
        creator_tag_y: Number(
          clampFloat(
            facecamRaw.creator_tag_y,
            0,
            1,
            defaults.editor.facecam.creator_tag_y,
          ).toFixed(4),
        ),
        creator_tag_bg_opacity: Number(
          clampFloat(
            facecamRaw.creator_tag_bg_opacity,
            0,
            1,
            defaults.editor.facecam.creator_tag_bg_opacity,
          ).toFixed(2),
        ),
      },
      subtitles: {
        enabled: asBool(subtitlesRaw.enabled, defaults.editor.subtitles.enabled),
        font: normalizeSubtitleFont(subtitlesRaw.font ?? defaults.editor.subtitles.font),
        available_fonts: [...AVAILABLE_FONT_NAMES],
        size: clampInt(subtitlesRaw.size, 24, 140, defaults.editor.subtitles.size),
        position: normalizeSubtitlePosition(
          subtitlesRaw.position ?? defaults.editor.subtitles.position,
        ),
        ...(subtitlesRaw.x_percent != null
          ? { x_percent: Number(clampFloat(subtitlesRaw.x_percent, 0, 100, 50).toFixed(1)) }
          : {}),
        ...(subtitlesRaw.y_percent != null
          ? { y_percent: Number(clampFloat(subtitlesRaw.y_percent, 5, 95, 82).toFixed(1)) }
          : {}),
        weight: normalizeSubtitleWeight(subtitlesRaw.weight ?? defaults.editor.subtitles.weight),
        animation: normalizeSubtitleAnimation(
          subtitlesRaw.animation ?? defaults.editor.subtitles.animation,
        ),
        filter: normalizeSubtitleFilter(subtitlesRaw.filter ?? defaults.editor.subtitles.filter),
        fonts_dir: asStr(subtitlesRaw.fonts_dir, defaults.editor.subtitles.fonts_dir),
        max_words_per_line: clampInt(
          subtitlesRaw.max_words_per_line,
          1,
          10,
          defaults.editor.subtitles.max_words_per_line,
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
        profanity_filter_enabled: asBool(
          subtitlesRaw.profanity_filter_enabled,
          defaults.editor.subtitles.profanity_filter_enabled ?? true,
        ),
        profanity_filter_mode: normalizeProfanityFilterMode(
          subtitlesRaw.profanity_filter_mode ??
            defaults.editor.subtitles.profanity_filter_mode,
        ),
        custom_blocked_words: normalizeStringList(
          subtitlesRaw.custom_blocked_words ??
            defaults.editor.subtitles.custom_blocked_words,
        ),
      },
      branding: {
        enabled: asBool(brandingRaw.enabled, defaults.editor.branding.enabled),
        brand_text: asStr(brandingRaw.brand_text, brand_name),
        logo_data_url: logoDataRes.value,
        logo_path: asStrAllowEmpty(brandingRaw.logo_path, defaults.editor.branding.logo_path).trim(),
        logo_shape: normalizeLogoShape(
          brandingRaw.logo_shape ?? defaults.editor.branding.logo_shape,
        ),
        logo_size: Math.min(
          96,
          Math.max(14, asInt(brandingRaw.logo_size, defaults.editor.branding.logo_size)),
        ),
        show_logo_in_watermark: asBool(
          brandingRaw.show_logo_in_watermark,
          defaults.editor.branding.show_logo_in_watermark,
        ),
        show_logo_in_end_card: asBool(
          brandingRaw.show_logo_in_end_card,
          defaults.editor.branding.show_logo_in_end_card,
        ),
        watermark_position: normalizeWatermarkPosition(
          brandingRaw.watermark_position ?? defaults.editor.branding.watermark_position,
        ),
        ...(brandingRaw.watermark_x_percent != null
          ? {
              watermark_x_percent: Number(
                clampFloat(brandingRaw.watermark_x_percent, 0, 100, 14).toFixed(1),
              ),
            }
          : {}),
        ...(brandingRaw.watermark_y_percent != null
          ? {
              watermark_y_percent: Number(
                clampFloat(brandingRaw.watermark_y_percent, 0, 100, 8).toFixed(1),
              ),
            }
          : {}),
        watermark_opacity: Math.min(
          1.0,
          Math.max(
            0.15,
            asFloat(brandingRaw.watermark_opacity, defaults.editor.branding.watermark_opacity),
          ),
        ),
        watermark_bg_opacity: Number(
          clampFloat(
            brandingRaw.watermark_bg_opacity,
            0.0,
            1.0,
            defaults.editor.branding.watermark_bg_opacity,
          ).toFixed(2),
        ),
        end_card_enabled: asBool(
          brandingRaw.end_card_enabled,
          defaults.editor.branding.end_card_enabled,
        ),
        end_card_seconds: clampFloat(
          brandingRaw.end_card_seconds,
          0,
          10,
          defaults.editor.branding.end_card_seconds,
        ),
        end_card_subtitle: asStr(
          brandingRaw.end_card_subtitle,
          defaults.editor.branding.end_card_subtitle,
        ),
      },
      music: {
        enabled: asBool(musicRaw.enabled, defaults.editor.music.enabled),
        source: normalizeMusicSource(musicRaw.source ?? defaults.editor.music.source),
        local_music_dir: asStr(musicRaw.local_music_dir, defaults.editor.music.local_music_dir),
        drive_music_folder_name: asStr(
          musicRaw.drive_music_folder_name,
          defaults.editor.music.drive_music_folder_name,
        ),
        selection_mode: normalizeMusicSelectionMode(
          musicRaw.selection_mode ?? defaults.editor.music.selection_mode,
        ),
        pool_strategy: normalizeMusicPoolStrategy(
          musicRaw.pool_strategy ?? defaults.editor.music.pool_strategy,
        ),
        fixed_track_id: asStrAllowEmpty(
          musicRaw.fixed_track_id,
          defaults.editor.music.fixed_track_id,
        ).trim(),
        volume_mode: normalizeMusicVolumeMode(
          musicRaw.volume_mode ?? defaults.editor.music.volume_mode,
        ),
        manual_volume: Math.min(
          1.0,
          Math.max(0.0, asFloat(musicRaw.manual_volume, defaults.editor.music.manual_volume)),
        ),
        auto_duck_level_db: Math.min(
          0.0,
          Math.max(
            -48.0,
            asFloat(musicRaw.auto_duck_level_db, defaults.editor.music.auto_duck_level_db),
          ),
        ),
        auto_normal_level_db: Math.min(
          0.0,
          Math.max(
            -40.0,
            asFloat(musicRaw.auto_normal_level_db, defaults.editor.music.auto_normal_level_db),
          ),
        ),
        voice_volume: Math.min(
          1.5,
          Math.max(0.0, asFloat(musicRaw.voice_volume, defaults.editor.music.voice_volume)),
        ),
        fade_in_seconds: clampFloat(
          musicRaw.fade_in_seconds,
          0.0,
          10.0,
          defaults.editor.music.fade_in_seconds,
        ),
        fade_out_seconds: clampFloat(
          musicRaw.fade_out_seconds,
          0.0,
          10.0,
          defaults.editor.music.fade_out_seconds,
        ),
        loop_if_shorter: asBool(musicRaw.loop_if_shorter, defaults.editor.music.loop_if_shorter),
        history_file: asStr(musicRaw.history_file, defaults.editor.music.history_file),
        tracks: normalizedMusicTracks,
      },
    },
    schedule: {
      edit_start_time: asStr(scheduleRaw.edit_start_time, defaults.schedule.edit_start_time),
      upload_start_time: asStr(scheduleRaw.upload_start_time, defaults.schedule.upload_start_time),
      upload_interval_minutes: clampInt(
        scheduleRaw.upload_interval_minutes,
        1,
        120,
        defaults.schedule.upload_interval_minutes,
      ),
      daily_upload_cap: clampInt(
        scheduleRaw.daily_upload_cap,
        1,
        50,
        defaults.schedule.daily_upload_cap,
      ),
      backlog_alert_days: clampInt(
        scheduleRaw.backlog_alert_days,
        1,
        90,
        defaults.schedule.backlog_alert_days,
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
      request_timeout_seconds: clampInt(
        uploaderRaw.request_timeout_seconds,
        5,
        600,
        defaults.uploader.request_timeout_seconds,
      ),
    },
    custom_platforms: Array.isArray(data.custom_platforms)
      ? data.custom_platforms
          .filter((cp): cp is Record<string, unknown> => Boolean(cp && typeof cp === 'object'))
          .map((cp, idx): CustomPlatformConfig => {
            const upRaw = asRecord(cp.upload);
            const anRaw = asRecord(cp.analytics);
            const mmapRaw = asRecord(anRaw.metrics_map);
            const id = normalizeSlug(asStr(cp.id, `custom_${idx + 1}`)) || `custom_${idx + 1}`;
            const name = asStr(cp.name, id);
            const upEnv = asStrAllowEmpty(upRaw.api_key_env_var, '').trim();
            const anEnv = asStrAllowEmpty(anRaw.api_key_env_var, '').trim();
            if (looksLikeRawSecret(upEnv) || looksLikeRawSecret(anEnv)) {
              warnings.push(
                `Custom platform "${name}" has an invalid api_key_env_var (use an env var NAME only, never a raw token).`,
              );
            }
            const upHeadersRaw = asRecord(upRaw.extra_headers);
            const extra_headers: Record<string, string> = {};
            for (const [k, v] of Object.entries(upHeadersRaw)) {
              if (k.trim()) extra_headers[k.trim()] = String(v ?? '');
            }
            const upFieldsRaw = asRecord(upRaw.extra_fields);
            const extra_fields: Record<string, string> = {};
            for (const [k, v] of Object.entries(upFieldsRaw)) {
              if (k.trim()) extra_fields[k.trim()] = String(v ?? '');
            }

            const upMethodRaw = asStr(upRaw.method, 'POST').toUpperCase();
            const upAuthRaw = asStr(upRaw.auth_type, 'bearer').toLowerCase();
            const upPayloadRaw = asStr(upRaw.payload_mode, 'multipart_file').toLowerCase();
            const anMethodRaw = asStr(anRaw.method, 'GET').toUpperCase();
            const anAuthRaw = asStr(anRaw.auth_type, 'bearer').toLowerCase();

            return {
              id,
              name,
              enabled: asBool(cp.enabled, true),
              accent_color: normalizeHexColor(cp.accent_color, '#38BDF8'),
              upload: {
                enabled: asBool(upRaw.enabled, true),
                endpoint_url: asStrAllowEmpty(upRaw.endpoint_url, '').trim(),
                method: upMethodRaw === 'PUT' ? 'PUT' : 'POST',
                auth_type:
                  upAuthRaw === 'header' || upAuthRaw === 'none' ? upAuthRaw : 'bearer',
                auth_header_name: asStr(upRaw.auth_header_name, 'Authorization'),
                api_key_env_var: upEnv,
                payload_mode: upPayloadRaw === 'json_video_url' ? 'json_video_url' : 'multipart_file',
                file_field_name: asStr(upRaw.file_field_name, 'video'),
                extra_headers,
                extra_fields,
              },
              analytics: {
                enabled: asBool(anRaw.enabled, false),
                endpoint_url: asStrAllowEmpty(anRaw.endpoint_url, '').trim(),
                method: anMethodRaw === 'POST' ? 'POST' : 'GET',
                auth_type:
                  anAuthRaw === 'header' || anAuthRaw === 'none' ? anAuthRaw : 'bearer',
                auth_header_name: asStr(anRaw.auth_header_name, 'Authorization'),
                api_key_env_var: anEnv,
                metrics_map: {
                  views_path: asStr(mmapRaw.views_path, 'views'),
                  likes_path: asStr(mmapRaw.likes_path, 'likes'),
                  comments_path: asStr(mmapRaw.comments_path, 'comments'),
                  shares_path: asStr(mmapRaw.shares_path, 'shares'),
                  followers_path: asStr(mmapRaw.followers_path, 'followers'),
                },
              },
            };
          })
      : [],
    campaigns: {
      enabled: asBool(campaignsRaw.enabled, defaults.campaigns.enabled),
      discovery_feed_url: asStrAllowEmpty(
        campaignsRaw.discovery_feed_url,
        defaults.campaigns.discovery_feed_url,
      ).trim(),
      discovery_api_key_env_var: discEnvVar || defaults.campaigns.discovery_api_key_env_var,
      filters: {
        min_cpm_usd: Math.max(
          0,
          asFloat(campFiltersRaw.min_cpm_usd, defaults.campaigns.filters.min_cpm_usd),
        ),
        min_remaining_budget_usd: Math.max(
          0,
          asFloat(
            campFiltersRaw.min_remaining_budget_usd,
            defaults.campaigns.filters.min_remaining_budget_usd,
          ),
        ),
        allowed_platforms:
          campFiltersRaw.allowed_platforms !== undefined
            ? normalizeCampaignPlatforms(campFiltersRaw.allowed_platforms, [])
            : [...defaults.campaigns.filters.allowed_platforms],
        open_only: asBool(campFiltersRaw.open_only, defaults.campaigns.filters.open_only),
      },
      min_compliance_score: Math.min(
        100,
        Math.max(0, asInt(campaignsRaw.min_compliance_score, defaults.campaigns.min_compliance_score)),
      ),
      submissions_file: asStr(
        campaignsRaw.submissions_file,
        defaults.campaigns.submissions_file,
      ),
      active_campaigns: activeCampaigns,
    },
    healer: {
      enabled: asBool(healerRaw.enabled, defaults.healer.enabled),
      mode: normalizeHealerMode(healerRaw.mode ?? defaults.healer.mode),
      max_attempts_per_error: Math.max(
        1,
        asInt(healerRaw.max_attempts_per_error, defaults.healer.max_attempts_per_error),
      ),
      max_auto_push_files: Math.max(
        1,
        asInt(healerRaw.max_auto_push_files, defaults.healer.max_auto_push_files),
      ),
      max_auto_push_changed_lines: Math.max(
        1,
        asInt(
          healerRaw.max_auto_push_changed_lines,
          defaults.healer.max_auto_push_changed_lines,
        ),
      ),
      rerun_failed_workflow: asBool(
        healerRaw.rerun_failed_workflow,
        defaults.healer.rerun_failed_workflow,
      ),
      notify_gmail_on_fix: asBool(
        healerRaw.notify_gmail_on_fix,
        defaults.healer.notify_gmail_on_fix,
      ),
      notify_gmail_on_escalation: asBool(
        healerRaw.notify_gmail_on_escalation,
        defaults.healer.notify_gmail_on_escalation,
      ),
    },
    direct_upload: {
      enabled: asBool(directUploadRaw.enabled, defaults.direct_upload.enabled),
      drive_folder:
        asStr(directUploadRaw.drive_folder, defaults.direct_upload.drive_folder).trim() ||
        'CVideo',
      skip_clipping_pipeline: asBool(
        directUploadRaw.skip_clipping_pipeline,
        defaults.direct_upload.skip_clipping_pipeline,
      ),
      delete_after_upload: asBool(
        directUploadRaw.delete_after_upload,
        defaults.direct_upload.delete_after_upload,
      ),
      use_ai_metadata: asBool(
        directUploadRaw.use_ai_metadata,
        defaults.direct_upload.use_ai_metadata,
      ),
      default_hashtags:
        directUploadRaw.default_hashtags !== undefined
          ? normalizeCampaignHashtags(directUploadRaw.default_hashtags)
          : [...defaults.direct_upload.default_hashtags],
      title_template: asStrAllowEmpty(
        directUploadRaw.title_template,
        defaults.direct_upload.title_template,
      ),
      description_template: asStrAllowEmpty(
        directUploadRaw.description_template,
        defaults.direct_upload.description_template,
      ),
      platforms: Array.isArray(directUploadRaw.platforms)
        ? directUploadRaw.platforms
            .map((p) => String(p ?? '').trim().toLowerCase())
            .filter(Boolean)
        : [...defaults.direct_upload.platforms],
      max_uploads_per_run: clampInt(
        directUploadRaw.max_uploads_per_run,
        1,
        50,
        defaults.direct_upload.max_uploads_per_run,
      ),
      history_filename:
        asStr(directUploadRaw.history_filename, defaults.direct_upload.history_filename).trim() ||
        'direct_upload_history.json',
    },
  };

  return { config: normalized, warnings };
}

export function serializeConfigForExport(cfg: ClipForgeConfig): Record<string, unknown> {
  const facecamOut: Record<string, unknown> = {
    enabled: Boolean(cfg.editor.facecam.enabled),
    layout: normalizeFacecamLayout(cfg.editor.facecam.layout),
    radius: clampInt(cfg.editor.facecam.radius, 0, 200, 24),
    size_ratio: Number(clampFloat(cfg.editor.facecam.size_ratio, 0.14, 0.55, 0.28).toFixed(2)),
    split_ratio: Number(clampFloat(cfg.editor.facecam.split_ratio, 0.25, 0.75, 0.5).toFixed(2)),
    position: normalizeFacecamPosition(cfg.editor.facecam.position),
    margin_x: clampInt(cfg.editor.facecam.margin_x, 0, 2000, 36),
    margin_y: clampInt(cfg.editor.facecam.margin_y, 0, 2000, 72),
    sample_frames: clampInt(cfg.editor.facecam.sample_frames, 3, 60, 12),
    min_detection_confidence: Number(
      clampFloat(cfg.editor.facecam.min_detection_confidence, 0.1, 0.99, 0.5).toFixed(2),
    ),
    creator_tag_enabled: Boolean(cfg.editor.facecam.creator_tag_enabled ?? true),
    creator_tag_position: normalizeCreatorTagPosition(cfg.editor.facecam.creator_tag_position),
    creator_tag_x: Number(clampFloat(cfg.editor.facecam.creator_tag_x, 0, 1, 0.5).toFixed(4)),
    creator_tag_y: Number(clampFloat(cfg.editor.facecam.creator_tag_y, 0, 1, 0.36).toFixed(4)),
    creator_tag_bg_opacity: Number(
      clampFloat(cfg.editor.facecam.creator_tag_bg_opacity, 0, 1, 0.7).toFixed(2),
    ),
  };

  if (cfg.editor.facecam.x_offset != null && cfg.editor.facecam.y_offset != null) {
    facecamOut.x_offset = clampInt(cfg.editor.facecam.x_offset, 0, 3840, 0);
    facecamOut.y_offset = clampInt(cfg.editor.facecam.y_offset, 0, 3840, 0);
  }
  if (cfg.editor.facecam.model_path && cfg.editor.facecam.model_path.trim() !== '') {
    facecamOut.model_path = cfg.editor.facecam.model_path.trim();
  }

  const subPos = normalizeSubtitlePosition(cfg.editor.subtitles.position);
  const subtitlesOut: Record<string, unknown> = {
    enabled: Boolean(cfg.editor.subtitles.enabled),
    font: normalizeSubtitleFont(cfg.editor.subtitles.font),
    available_fonts: [...AVAILABLE_FONT_NAMES],
    size: clampInt(cfg.editor.subtitles.size, 24, 140, 54),
    position: subPos,
    ...(subPos === 'custom' ||
    cfg.editor.subtitles.x_percent != null ||
    cfg.editor.subtitles.y_percent != null
      ? {
          x_percent: Number(clampFloat(cfg.editor.subtitles.x_percent, 0, 100, 50).toFixed(1)),
          y_percent: Number(clampFloat(cfg.editor.subtitles.y_percent, 5, 95, 82).toFixed(1)),
        }
      : {}),
    weight: normalizeSubtitleWeight(cfg.editor.subtitles.weight),
    animation: normalizeSubtitleAnimation(cfg.editor.subtitles.animation),
    filter: normalizeSubtitleFilter(cfg.editor.subtitles.filter),
    fonts_dir: cfg.editor.subtitles.fonts_dir.trim() || 'assets/fonts',
    max_words_per_line: clampInt(cfg.editor.subtitles.max_words_per_line, 1, 10, 4),
    primary_color: normalizeHexColor(cfg.editor.subtitles.primary_color, '#FFFFFF'),
    highlight_color: normalizeHexColor(cfg.editor.subtitles.highlight_color, '#FFE600'),
    profanity_filter_enabled: Boolean(
      cfg.editor.subtitles.profanity_filter_enabled ?? true,
    ),
    profanity_filter_mode: normalizeProfanityFilterMode(
      cfg.editor.subtitles.profanity_filter_mode,
    ),
    custom_blocked_words: normalizeStringList(cfg.editor.subtitles.custom_blocked_words),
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
    channels: cfg.channels.map((ch) => {
      const plat = ch.platform ?? 'youtube';
      const out: Record<string, unknown> = {
        name: ch.name.trim(),
        channel_id: ch.channel_id.trim(),
        handle: ch.handle && ch.handle.trim() !== '' ? ch.handle.trim() : null,
        enabled: Boolean(ch.enabled),
      };
      if (plat !== 'youtube') {
        out.platform = plat;
      }
      if (ch.source_url && ch.source_url.trim() !== '') {
        out.source_url = ch.source_url.trim();
      }
      return out;
    }),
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
      use_po_token: Boolean(cfg.download.use_po_token),
      po_token_mode: normalizePoTokenMode(cfg.download.po_token_mode),
      po_token_server_url: cfg.download.po_token_server_url.trim() || 'http://127.0.0.1:4416',
      player_clients:
        cfg.download.player_clients.length > 0
          ? cfg.download.player_clients.map((c) => c.trim()).filter(Boolean)
          : ['tv_downgraded', 'tv_samsung', 'web_embedded', 'android_vr', 'mweb', 'web_safari', 'web'],
      cookies_fallback: Boolean(cfg.download.cookies_fallback),
      merge_output_format: cfg.download.merge_output_format.trim() || 'mp4',
      cookies_file: cfg.download.cookies_file.trim(),
      chunk_duration_seconds: Math.max(60, Math.round(cfg.download.chunk_duration_seconds)),
      section_duration_seconds: Math.max(
        300,
        Math.round(cfg.download.section_duration_seconds),
      ),
      long_video_threshold_seconds: Math.max(
        600,
        Math.round(cfg.download.long_video_threshold_seconds),
      ),
      full_download_max_hours: Number(
        Math.max(0.5, cfg.download.full_download_max_hours).toFixed(1),
      ),
      long_video_max_height: Math.max(
        240,
        Math.round(cfg.download.long_video_max_height),
      ),
      disk_safety_ratio: Number(
        Math.min(0.9, Math.max(0.1, cfg.download.disk_safety_ratio)).toFixed(2),
      ),
    },
    moments: {
      clips_dir: cfg.moments.clips_dir.trim() || 'temp/aclips',
      min_clip_seconds: Number(clampFloat(cfg.moments.min_clip_seconds, 1, 600, 20).toFixed(1)),
      max_clip_seconds: Number(
        clampFloat(
          cfg.moments.max_clip_seconds,
          clampFloat(cfg.moments.min_clip_seconds, 1, 600, 20),
          600,
          60,
        ).toFixed(1),
      ),
      target_clip_seconds: Number(
        clampFloat(
          cfg.moments.target_clip_seconds,
          clampFloat(cfg.moments.min_clip_seconds, 1, 600, 20),
          clampFloat(
            cfg.moments.max_clip_seconds,
            clampFloat(cfg.moments.min_clip_seconds, 1, 600, 20),
            600,
            60,
          ),
          45,
        ).toFixed(1),
      ),
      min_gap_seconds: Number(clampFloat(cfg.moments.min_gap_seconds, 0, 600, 15).toFixed(1)),
      energy_threshold_z: Number(clampFloat(cfg.moments.energy_threshold_z, -5, 20, 1).toFixed(2)),
      min_score_threshold: Number(clampFloat(cfg.moments.min_score_threshold, 0, 1, 0.5).toFixed(2)),
      whisper_model: cfg.moments.whisper_model.trim() || 'base',
      whisper_device: cfg.moments.whisper_device.trim() || 'cpu',
      whisper_compute_type: cfg.moments.whisper_compute_type.trim() || 'int8',
      whisper_cpu_threads: clampInt(cfg.moments.whisper_cpu_threads, 1, 32, 2),
      whisper_language:
        cfg.moments.whisper_language && cfg.moments.whisper_language.trim() !== ''
          ? cfg.moments.whisper_language.trim()
          : null,
      freellm_model: cfg.moments.freellm_model.trim() || 'gpt-4o-mini',
      freellm_timeout_seconds: clampInt(cfg.moments.freellm_timeout_seconds, 10, 600, 90),
      reencode_clips: Boolean(cfg.moments.reencode_clips),
      deduplicate_clips: Boolean(cfg.moments.deduplicate_clips),
      dedup_overlap_ratio: Number(
        clampFloat(cfg.moments.dedup_overlap_ratio, 0.1, 1.0, 0.5).toFixed(2),
      ),
      clip_history_file: cfg.moments.clip_history_file.trim() || 'temp/clip_history.json',
      windowed_transcription: Boolean(cfg.moments.windowed_transcription),
      use_groq_whisper: Boolean(cfg.moments.use_groq_whisper),
      groq_whisper_model:
        cfg.moments.groq_whisper_model.trim() || 'whisper-large-v3-turbo',
      groq_whisper_timeout_seconds: clampInt(cfg.moments.groq_whisper_timeout_seconds, 15, 600, 120),
      section_overlap_seconds: Number(
        clampFloat(cfg.moments.section_overlap_seconds, 0, 60, 15).toFixed(1),
      ),
    },
    ai: {
      provider: normalizeAIProvider(cfg.ai.provider),
      model: cfg.ai.model.trim(),
      base_url: cfg.ai.base_url.trim(),
      temperature: Number(clampFloat(cfg.ai.temperature, 0.0, 2.0, 0.2).toFixed(2)),
      max_tokens: clampInt(cfg.ai.max_tokens, 64, 131072, 1024),
      timeout_seconds: clampInt(cfg.ai.timeout_seconds, 10, 600, 90),
      fallback_providers: normalizeFallbackProviders(cfg.ai.fallback_providers),
    },
    drive: {
      aclips_folder_name: cfg.drive.aclips_folder_name.trim() || 'Aclips',
      cclips_folder_name: cfg.drive.cclips_folder_name.trim() || 'Cclips',
      pclips_folder_name: cfg.drive.pclips_folder_name.trim() || 'Pclips',
      music_folder_name: cfg.drive.music_folder_name.trim() || 'Music',
      state_folder_name: cfg.drive.state_folder_name.trim() || '_clipforge_state',
      top_k: clampInt(cfg.drive.top_k, 1, 100, 6),
    },
    storage: {
      mode: normalizeStorageMode(cfg.storage.mode),
      safety_buffer_gb: Number(clampFloat(cfg.storage.safety_buffer_gb, 0.25, 1000, 2.0).toFixed(2)),
      lite_threshold_gb: Number(clampFloat(cfg.storage.lite_threshold_gb, 2.0, 10000, 30.0).toFixed(1)),
      lite_aclips_cap: clampInt(cfg.storage.lite_aclips_cap, 1, 500, 12),
      high_aclips_cap: clampInt(cfg.storage.high_aclips_cap, 1, 2000, 200),
      lite_matrix_workers: clampInt(cfg.storage.lite_matrix_workers, 1, 5, 3),
      high_matrix_workers: clampInt(cfg.storage.high_matrix_workers, 1, 10, 6),
      delete_after_upload: Boolean(cfg.storage.delete_after_upload),
      state_folder_name: cfg.storage.state_folder_name.trim() || '_clipforge_state',
      soft_timeout_minutes: clampInt(cfg.storage.soft_timeout_minutes, 15, 350, 270),
      ingestion_state_file:
        cfg.storage.ingestion_state_file.trim() || 'temp/ingestion_state.json',
    },
    editor: {
      output_dir: cfg.editor.output_dir.trim() || 'temp/cclips',
      target_width: clampInt(cfg.editor.target_width, 64, 2160, 1080),
      target_height: clampInt(cfg.editor.target_height, 64, 3840, 1920),
      fps: clampInt(cfg.editor.fps, 15, 60, 30),
      video_crf: clampInt(cfg.editor.video_crf, 14, 35, 22),
      video_preset: cfg.editor.video_preset.trim() || 'fast',
      audio_bitrate: cfg.editor.audio_bitrate.trim() || '192k',
      facecam: facecamOut,
      subtitles: subtitlesOut,
      branding: {
        enabled: Boolean(cfg.editor.branding.enabled),
        brand_text: cfg.editor.branding.brand_text.trim() || cfg.brand_name.trim() || 'ClipForge',
        logo_data_url: normalizeLogoDataUrl(cfg.editor.branding.logo_data_url).value,
        logo_path: cfg.editor.branding.logo_path.trim(),
        logo_shape: normalizeLogoShape(cfg.editor.branding.logo_shape),
        logo_size: clampInt(cfg.editor.branding.logo_size ?? 28, 14, 96, 28),
        show_logo_in_watermark: Boolean(cfg.editor.branding.show_logo_in_watermark),
        show_logo_in_end_card: Boolean(cfg.editor.branding.show_logo_in_end_card),
        watermark_position: normalizeWatermarkPosition(cfg.editor.branding.watermark_position),
        ...(normalizeWatermarkPosition(cfg.editor.branding.watermark_position) === 'custom' ||
        cfg.editor.branding.watermark_x_percent != null ||
        cfg.editor.branding.watermark_y_percent != null
          ? {
              watermark_x_percent: Number(
                clampFloat(cfg.editor.branding.watermark_x_percent, 0, 100, 14).toFixed(1),
              ),
              watermark_y_percent: Number(
                clampFloat(cfg.editor.branding.watermark_y_percent, 0, 100, 8).toFixed(1),
              ),
            }
          : {}),
        watermark_opacity: Number(
          clampFloat(cfg.editor.branding.watermark_opacity, 0.15, 1.0, 0.78).toFixed(2),
        ),
        watermark_bg_opacity: Number(
          clampFloat(cfg.editor.branding.watermark_bg_opacity, 0.0, 1.0, 0.78).toFixed(2),
        ),
        end_card_enabled: Boolean(cfg.editor.branding.end_card_enabled),
        end_card_seconds: Number(clampFloat(cfg.editor.branding.end_card_seconds, 0, 10, 1.6).toFixed(1)),
        end_card_subtitle:
          cfg.editor.branding.end_card_subtitle.trim() || 'Subscribe & Follow',
      },
      music: {
        enabled: Boolean(cfg.editor.music.enabled),
        source: normalizeMusicSource(cfg.editor.music.source),
        local_music_dir: cfg.editor.music.local_music_dir.trim() || 'assets/music',
        drive_music_folder_name: cfg.editor.music.drive_music_folder_name.trim() || 'Music',
        selection_mode: normalizeMusicSelectionMode(cfg.editor.music.selection_mode),
        pool_strategy: normalizeMusicPoolStrategy(cfg.editor.music.pool_strategy),
        fixed_track_id: cfg.editor.music.fixed_track_id.trim(),
        volume_mode: normalizeMusicVolumeMode(cfg.editor.music.volume_mode),
        manual_volume: Number(
          clampFloat(cfg.editor.music.manual_volume, 0.0, 1.0, 0.18).toFixed(2),
        ),
        auto_duck_level_db: Number(
          clampFloat(cfg.editor.music.auto_duck_level_db, -48.0, 0.0, -24.0).toFixed(1),
        ),
        auto_normal_level_db: Number(
          clampFloat(cfg.editor.music.auto_normal_level_db, -40.0, 0.0, -15.0).toFixed(1),
        ),
        voice_volume: Number(
          clampFloat(cfg.editor.music.voice_volume, 0.0, 1.5, 1.0).toFixed(2),
        ),
        fade_in_seconds: Number(clampFloat(cfg.editor.music.fade_in_seconds, 0.0, 10.0, 0.8).toFixed(1)),
        fade_out_seconds: Number(clampFloat(cfg.editor.music.fade_out_seconds, 0.0, 10.0, 1.2).toFixed(1)),
        loop_if_shorter: Boolean(cfg.editor.music.loop_if_shorter),
        history_file: cfg.editor.music.history_file.trim() || 'temp/music_history.json',
        tracks: (cfg.editor.music.tracks ?? []).map((t, idx) => ({
          id: t.id.trim() || `track_${String(idx + 1).padStart(2, '0')}`,
          title: t.title.trim() || `Track ${idx + 1}`,
          filename: t.filename.trim(),
          mood: normalizeMusicMood(t.mood),
          energy: normalizeMusicEnergy(t.energy),
          enabled: Boolean(t.enabled),
          source_note: t.source_note.trim() || 'YouTube Studio Audio Library',
        })),
      },
    },
    schedule: {
      edit_start_time: cfg.schedule.edit_start_time.trim() || '17:00',
      upload_start_time: cfg.schedule.upload_start_time.trim() || '07:00',
      upload_interval_minutes: clampInt(cfg.schedule.upload_interval_minutes, 1, 120, 10),
      daily_upload_cap: clampInt(cfg.schedule.daily_upload_cap, 1, 50, 6),
      backlog_alert_days: clampInt(cfg.schedule.backlog_alert_days, 1, 90, 7),
      timezone: cfg.schedule.timezone.trim() || 'America/New_York',
      state_file: cfg.schedule.state_file.trim() || 'temp/scheduler_state.json',
      platforms: normalizePlatforms(cfg.schedule.platforms),
    },
    uploader: {
      youtube_privacy_status: normalizePrivacyStatus(cfg.uploader.youtube_privacy_status),
      youtube_category_id: cfg.uploader.youtube_category_id.trim() || '20',
      graph_api_version: cfg.uploader.graph_api_version.trim() || 'v21.0',
      request_timeout_seconds: clampInt(cfg.uploader.request_timeout_seconds, 5, 600, 30),
    },
    custom_platforms: (cfg.custom_platforms ?? []).map((cp) => {
      const upEnvRaw = cp.upload.api_key_env_var.trim();
      const anEnvRaw = cp.analytics.api_key_env_var.trim();
      return {
        id: normalizeSlug(cp.id) || 'custom',
        name: cp.name.trim() || cp.id,
        enabled: Boolean(cp.enabled),
        accent_color: normalizeHexColor(cp.accent_color, '#38BDF8'),
        upload: {
          enabled: Boolean(cp.upload.enabled),
          endpoint_url: cp.upload.endpoint_url.trim(),
          method: cp.upload.method === 'PUT' ? 'PUT' : 'POST',
          auth_type: cp.upload.auth_type,
          auth_header_name: cp.upload.auth_header_name.trim() || 'Authorization',
          api_key_env_var: looksLikeRawSecret(upEnvRaw) ? '' : upEnvRaw,
          payload_mode: cp.upload.payload_mode,
          file_field_name: cp.upload.file_field_name.trim() || 'video',
          extra_headers: { ...cp.upload.extra_headers },
          extra_fields: { ...cp.upload.extra_fields },
        },
        analytics: {
          enabled: Boolean(cp.analytics.enabled),
          endpoint_url: cp.analytics.endpoint_url.trim(),
          method: cp.analytics.method === 'POST' ? 'POST' : 'GET',
          auth_type: cp.analytics.auth_type,
          auth_header_name: cp.analytics.auth_header_name.trim() || 'Authorization',
          api_key_env_var: looksLikeRawSecret(anEnvRaw) ? '' : anEnvRaw,
          metrics_map: {
            views_path: cp.analytics.metrics_map.views_path.trim() || 'views',
            likes_path: cp.analytics.metrics_map.likes_path.trim() || 'likes',
            comments_path: cp.analytics.metrics_map.comments_path.trim() || 'comments',
            shares_path: cp.analytics.metrics_map.shares_path.trim() || 'shares',
            followers_path: cp.analytics.metrics_map.followers_path.trim() || 'followers',
          },
        },
      };
    }),
    campaigns: {
      enabled: Boolean(cfg.campaigns.enabled),
      discovery_feed_url: cfg.campaigns.discovery_feed_url.trim(),
      discovery_api_key_env_var: looksLikeRawSecret(cfg.campaigns.discovery_api_key_env_var)
        ? 'CAMPAIGN_DISCOVERY_API_KEY'
        : cfg.campaigns.discovery_api_key_env_var.trim() || 'CAMPAIGN_DISCOVERY_API_KEY',
      filters: {
        min_cpm_usd: Number(Math.max(0, cfg.campaigns.filters.min_cpm_usd).toFixed(2)),
        min_remaining_budget_usd: Number(
          Math.max(0, cfg.campaigns.filters.min_remaining_budget_usd).toFixed(2),
        ),
        allowed_platforms: normalizeCampaignPlatforms(cfg.campaigns.filters.allowed_platforms, []),
        open_only: Boolean(cfg.campaigns.filters.open_only),
      },
      min_compliance_score: Math.min(
        100,
        Math.max(0, Math.round(cfg.campaigns.min_compliance_score)),
      ),
      submissions_file:
        cfg.campaigns.submissions_file.trim() || 'temp/campaign_submissions.json',
      active_campaigns: (cfg.campaigns.active_campaigns ?? []).map((c, idx) => {
        const minSec = Math.max(1, Number(c.min_seconds || 15));
        const maxSec = Math.max(minSec, Number(c.max_seconds || 60));
        return {
          id: normalizeSlug(c.id || c.name) || `campaign_${idx + 1}`,
          name: c.name.trim() || `Campaign ${idx + 1}`,
          marketplace: normalizeCampaignMarketplace(c.marketplace, c.submission_page_url),
          cpm_usd: Number(Math.max(0, c.cpm_usd).toFixed(2)),
          budget_remaining_usd: Number(Math.max(0, c.budget_remaining_usd).toFixed(2)),
          source_urls: normalizeStringList(c.source_urls),
          brief_text: c.brief_text.trim(),
          required_hashtags: normalizeCampaignHashtags(c.required_hashtags),
          required_caption_prefix: c.required_caption_prefix.trim(),
          min_seconds: Number(minSec.toFixed(1)),
          max_seconds: Number(maxSec.toFixed(1)),
          banned_keywords: normalizeStringList(c.banned_keywords),
          watermark_text: c.watermark_text.trim(),
          allowed_platforms: normalizeCampaignPlatforms(c.allowed_platforms, []),
          submission_page_url: c.submission_page_url.trim(),
          enabled: Boolean(c.enabled),
        };
      }),
    },
    healer: {
      enabled: Boolean(cfg.healer.enabled),
      mode: normalizeHealerMode(cfg.healer.mode),
      max_attempts_per_error: Math.max(1, Math.round(cfg.healer.max_attempts_per_error)),
      max_auto_push_files: Math.max(1, Math.round(cfg.healer.max_auto_push_files)),
      max_auto_push_changed_lines: Math.max(
        1,
        Math.round(cfg.healer.max_auto_push_changed_lines),
      ),
      rerun_failed_workflow: Boolean(cfg.healer.rerun_failed_workflow),
      notify_gmail_on_fix: Boolean(cfg.healer.notify_gmail_on_fix),
      notify_gmail_on_escalation: Boolean(cfg.healer.notify_gmail_on_escalation),
    },
    direct_upload: {
      enabled: Boolean(cfg.direct_upload.enabled),
      drive_folder: cfg.direct_upload.drive_folder.trim() || 'CVideo',
      skip_clipping_pipeline: Boolean(cfg.direct_upload.skip_clipping_pipeline),
      delete_after_upload: Boolean(cfg.direct_upload.delete_after_upload),
      use_ai_metadata: Boolean(cfg.direct_upload.use_ai_metadata),
      default_hashtags: normalizeCampaignHashtags(cfg.direct_upload.default_hashtags),
      title_template: cfg.direct_upload.title_template,
      description_template: cfg.direct_upload.description_template,
      platforms: Array.from(
        new Set(
          (cfg.direct_upload.platforms ?? [])
            .map((p) => String(p ?? '').trim().toLowerCase())
            .filter(Boolean),
        ),
      ),
      max_uploads_per_run: Math.max(1, Math.round(cfg.direct_upload.max_uploads_per_run || 1)),
      history_filename: cfg.direct_upload.history_filename.trim() || 'direct_upload_history.json',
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
      const plat = ch.platform ?? 'youtube';
      if (!ch.name.trim()) {
        issues.push({
          path: `channels[${idx}].name`,
          message: `Channel #${idx + 1} needs a display name.`,
          severity: 'error',
        });
      }
      if (plat === 'youtube' && !ch.channel_id.trim()) {
        issues.push({
          path: `channels[${idx}].channel_id`,
          message: `Channel "${ch.name || idx + 1}" needs a YouTube channel_id (UC...).`,
          severity: 'error',
        });
      } else if (plat === 'custom' && !(ch.source_url ?? '').trim() && !ch.channel_id.trim()) {
        issues.push({
          path: `channels[${idx}].source_url`,
          message: `Custom channel "${ch.name || idx + 1}" needs a yt-dlp source URL.`,
          severity: 'error',
        });
      } else if ((plat === 'kick' || plat === 'twitch') && !ch.channel_id.trim() && !(ch.source_url ?? '').trim()) {
        issues.push({
          path: `channels[${idx}].channel_id`,
          message: `${plat.toUpperCase()} channel "${ch.name || idx + 1}" needs a channel slug or URL.`,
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
  if (cfg.ai.provider === 'custom' && !cfg.ai.base_url.trim()) {
    issues.push({
      path: 'ai.base_url',
      message:
        'Custom AI provider needs a Base URL (or set LLM_BASE_URL in .env / GitHub Secrets).',
      severity: 'warning',
    });
  }
  if (cfg.ai.base_url.trim() && /:\/\/[^/\s:@]+:[^/\s@]+@/.test(cfg.ai.base_url)) {
    issues.push({
      path: 'ai.base_url',
      message: 'AI Base URL must not embed credentials.',
      severity: 'error',
    });
  }

  if (cfg.direct_upload.enabled && !cfg.direct_upload.drive_folder.trim()) {
    issues.push({
      path: 'direct_upload.drive_folder',
      message: 'Direct Upload Drive folder name cannot be empty when enabled (default: CVideo).',
      severity: 'error',
    });
  }

  if (cfg.editor.music.enabled) {
    const activeTracks = cfg.editor.music.tracks.filter((t) => t.enabled);
    if (activeTracks.length === 0) {
      issues.push({
        path: 'editor.music.tracks',
        message: 'Background music is enabled, but no pool tracks are currently enabled.',
        severity: 'warning',
      });
    } else if (
      cfg.editor.music.selection_mode === 'auto_pool' &&
      (activeTracks.length < 4 || activeTracks.length > 6)
    ) {
      issues.push({
        path: 'editor.music.tracks',
        message: `Auto-pool works best with 4–6 active tracks (currently ${activeTracks.length}).`,
        severity: 'warning',
      });
    }
    if (
      cfg.editor.music.selection_mode === 'fixed' &&
      (!cfg.editor.music.fixed_track_id.trim() ||
        !activeTracks.some((t) => t.id === cfg.editor.music.fixed_track_id.trim()))
    ) {
      issues.push({
        path: 'editor.music.fixed_track_id',
        message: 'Fixed selection mode needs an active track selected from your pool.',
        severity: 'warning',
      });
    }
    activeTracks.forEach((track, idx) => {
      if (!track.filename.trim()) {
        issues.push({
          path: `editor.music.tracks[${idx}].filename`,
          message: `Enabled track "${track.title || track.id}" needs an audio filename (e.g. song.mp3).`,
          severity: 'warning',
        });
      }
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
  if (cfg.schedule.platforms.length === 0 && (cfg.custom_platforms ?? []).every((cp) => !cp.enabled)) {
    issues.push({
      path: 'schedule.platforms',
      message: 'Select at least one target upload platform.',
      severity: 'warning',
    });
  }

  const seenCpIds = new Set<string>();
  (cfg.custom_platforms ?? []).forEach((cp, idx) => {
    if (!cp.id.trim()) {
      issues.push({
        path: `custom_platforms[${idx}].id`,
        message: `Custom platform #${idx + 1} needs a unique slug id.`,
        severity: 'error',
      });
    } else if (seenCpIds.has(cp.id.trim().toLowerCase())) {
      issues.push({
        path: `custom_platforms[${idx}].id`,
        message: `Duplicate custom platform id "${cp.id}".`,
        severity: 'error',
      });
    } else {
      seenCpIds.add(cp.id.trim().toLowerCase());
    }

    if (looksLikeRawSecret(cp.upload.api_key_env_var)) {
      issues.push({
        path: `custom_platforms[${idx}].upload.api_key_env_var`,
        message: `Enter an environment variable NAME (e.g. TIKTOK_TOKEN), never a raw secret.`,
        severity: 'error',
      });
    }
    if (looksLikeRawSecret(cp.analytics.api_key_env_var)) {
      issues.push({
        path: `custom_platforms[${idx}].analytics.api_key_env_var`,
        message: `Enter an environment variable NAME (e.g. TIKTOK_TOKEN), never a raw secret.`,
        severity: 'error',
      });
    }
  });

  if (looksLikeRawSecret(cfg.campaigns.discovery_api_key_env_var)) {
    issues.push({
      path: 'campaigns.discovery_api_key_env_var',
      message: 'Enter an environment variable NAME (e.g. CAMPAIGN_DISCOVERY_API_KEY), never a raw key.',
      severity: 'error',
    });
  }
  if (cfg.campaigns.min_compliance_score < 0 || cfg.campaigns.min_compliance_score > 100) {
    issues.push({
      path: 'campaigns.min_compliance_score',
      message: 'Compliance score threshold must be between 0 and 100.',
      severity: 'error',
    });
  }
  const seenCampIds = new Set<string>();
  (cfg.campaigns.active_campaigns ?? []).forEach((c, idx) => {
    const cid = c.id.trim().toLowerCase();
    if (!cid) {
      issues.push({
        path: `campaigns.active_campaigns[${idx}].id`,
        message: `Campaign #${idx + 1} needs a unique id.`,
        severity: 'error',
      });
    } else if (seenCampIds.has(cid)) {
      issues.push({
        path: `campaigns.active_campaigns[${idx}].id`,
        message: `Duplicate campaign id "${c.id}".`,
        severity: 'error',
      });
    } else {
      seenCampIds.add(cid);
    }
    if (!c.name.trim()) {
      issues.push({
        path: `campaigns.active_campaigns[${idx}].name`,
        message: `Campaign #${idx + 1} needs a display name.`,
        severity: 'error',
      });
    }
    if (c.min_seconds > c.max_seconds) {
      issues.push({
        path: `campaigns.active_campaigns[${idx}].min_seconds`,
        message: `Campaign "${c.name || idx + 1}" min_seconds must be <= max_seconds.`,
        severity: 'error',
      });
    }
    if (cfg.campaigns.enabled && c.enabled && !c.brief_text.trim()) {
      issues.push({
        path: `campaigns.active_campaigns[${idx}].brief_text`,
        message: `Campaign "${c.name || idx + 1}" has an empty brief_text; Policy Judge will use generic rules only.`,
        severity: 'warning',
      });
    }
  });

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
  const count = Math.min(50, Math.max(1, Math.round(cap)));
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

export function parseSubmissionsPayload(raw: unknown): CampaignSubmissionRecord[] {
  let items: unknown[] = [];
  if (Array.isArray(raw)) {
    items = raw;
  } else if (
    raw &&
    typeof raw === 'object' &&
    Array.isArray((raw as Record<string, unknown>).submissions)
  ) {
    items = (raw as Record<string, unknown>).submissions as unknown[];
  } else {
    throw new Error('Expected a JSON array or {"submissions": [...]} object.');
  }

  const seenIds = new Set<string>();
  return items.map((entry, idx) => {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) {
      throw new Error(`Submission record at index ${idx} must be a JSON object.`);
    }
    const obj = entry as Record<string, unknown>;
    const subId = typeof obj.submission_id === 'string' ? obj.submission_id.trim() : '';
    const clipId = typeof obj.clip_id === 'string' ? obj.clip_id.trim() : '';
    const subUrl = String(obj.submission_page_url ?? '').trim();
    const pubUrl = String(obj.published_url ?? '').trim();
    if (!subId || !clipId || (!pubUrl && !subUrl)) {
      throw new Error(
        `Submission record at index ${idx} is missing required fields (submission_id, clip_id, and URL).`,
      );
    }
    if (seenIds.has(subId)) {
      throw new Error(`Duplicate submission_id "${subId}" in submissions payload.`);
    }
    seenIds.add(subId);
    const rawStatus = String(obj.status ?? 'ready_to_submit').trim().toLowerCase();
    return {
      submission_id: subId,
      clip_id: clipId,
      campaign_id: String(obj.campaign_id ?? ''),
      campaign_name: String(obj.campaign_name ?? 'Campaign'),
      marketplace: normalizeCampaignMarketplace(obj.marketplace, subUrl),
      platform: String(obj.platform ?? 'youtube').toLowerCase(),
      published_url: pubUrl,
      remote_id: obj.remote_id ? String(obj.remote_id) : null,
      submission_page_url: subUrl,
      status: rawStatus === 'submitted' ? 'submitted' : 'ready_to_submit',
      compliance_score:
        typeof obj.compliance_score === 'number' ? Math.round(obj.compliance_score) : null,
      created_at: String(obj.created_at ?? ''),
    };
  });
}
