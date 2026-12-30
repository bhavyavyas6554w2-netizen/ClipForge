import type { ClipForgeConfig } from '../types/config';
import {
  normalizeCreatorTagPosition,
  normalizeFacecamLayout,
  normalizeFacecamPosition,
  normalizeHexColor,
  normalizeLogoDataUrl,
  normalizeLogoShape,
  normalizeSubtitleAnimation,
  normalizeSubtitleFilter,
  normalizeSubtitleFont,
  normalizeSubtitlePosition,
  normalizeSubtitleWeight,
  normalizeWatermarkPosition,
} from './configSchema';

export const GITHUB_CONN_STORAGE_KEY = 'clipforge_manual_github_v1';

export interface GitHubConnectionConfig {
  repo: string;
  branch: string;
  token: string;
}

export interface ManualVideoUrlCheck {
  valid: boolean;
  normalizedUrl: string;
  error?: string;
  videoId: string | null;
  hostname: string | null;
  thumbnailUrl: string | null;
  isYouTube: boolean;
}

export interface ManualWorkflowRun {
  id: number;
  run_number: number;
  status: string;
  conclusion: string | null;
  html_url: string;
  created_at: string;
  updated_at: string;
  head_branch: string;
  display_title: string;
}

const YT_ID_RE = /^[0-9A-Za-z_-]{11}$/;
const SHELL_META_RE = /[;|`$<>(){}'"\\!*[\]]/;
const REPO_SLUG_RE = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/;
const BRANCH_RE = /^[A-Za-z0-9_./-]+$/;

function isPrivateOrLocalHost(hostname: string): boolean {
  const host = hostname.trim().toLowerCase().replace(/^\[|\]$/g, '');
  if (
    host === 'localhost' ||
    host === 'ip6-localhost' ||
    host === '::1' ||
    host.endsWith('.localhost') ||
    host.endsWith('.local') ||
    host.endsWith('.internal')
  ) {
    return true;
  }
  const ipv4Match = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
  if (ipv4Match) {
    const a = Number(ipv4Match[1]);
    const b = Number(ipv4Match[2]);
    if (a === 10 || a === 127 || a === 0) return true;
    if (a === 169 && b === 254) return true;
    if (a === 192 && b === 168) return true;
    if (a === 172 && b >= 16 && b <= 31) return true;
  }
  return false;
}

export function extractYouTubeVideoId(rawUrl: string): string | null {
  try {
    const parsed = new URL(rawUrl.trim());
    const host = parsed.hostname.toLowerCase();
    if (host === 'youtu.be' || host === 'www.youtu.be') {
      const seg = parsed.pathname.replace(/^\/+/, '').split('/')[0] ?? '';
      return YT_ID_RE.test(seg) ? seg : null;
    }
    if (
      host === 'youtube.com' ||
      host.endsWith('.youtube.com') ||
      host.endsWith('.youtube-nocookie.com')
    ) {
      const vParam = parsed.searchParams.get('v')?.trim() ?? '';
      if (YT_ID_RE.test(vParam)) return vParam;
      const parts = parsed.pathname.split('/').filter(Boolean);
      if (parts.length >= 2 && ['shorts', 'live', 'embed', 'v'].includes(parts[0])) {
        const cand = parts[1].trim();
        if (YT_ID_RE.test(cand)) return cand;
      }
    }
  } catch {
    return null;
  }
  return null;
}

function hasWhitespaceOrControlChar(value: string): boolean {
  if (/\s/.test(value)) return true;
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (code < 32 || code === 127) return true;
  }
  return false;
}

export function validateManualVideoUrl(rawInput: string): ManualVideoUrlCheck {
  const trimmed = rawInput.trim();
  if (!trimmed) {
    return {
      valid: false,
      normalizedUrl: '',
      videoId: null,
      hostname: null,
      thumbnailUrl: null,
      isYouTube: false,
    };
  }
  if (trimmed.length > 2048) {
    return {
      valid: false,
      normalizedUrl: trimmed,
      error: 'URL exceeds the 2048-character limit.',
      videoId: null,
      hostname: null,
      thumbnailUrl: null,
      isYouTube: false,
    };
  }
  if (trimmed.startsWith('-')) {
    return {
      valid: false,
      normalizedUrl: trimmed,
      error: 'URL cannot start with "-" (CLI flag injection blocked).',
      videoId: null,
      hostname: null,
      thumbnailUrl: null,
      isYouTube: false,
    };
  }
  if (hasWhitespaceOrControlChar(trimmed)) {
    return {
      valid: false,
      normalizedUrl: trimmed,
      error: 'URL cannot contain spaces or control characters.',
      videoId: null,
      hostname: null,
      thumbnailUrl: null,
      isYouTube: false,
    };
  }
  if (trimmed.includes('&&') || SHELL_META_RE.test(trimmed)) {
    return {
      valid: false,
      normalizedUrl: trimmed,
      error: 'URL contains disallowed shell metacharacters.',
      videoId: null,
      hostname: null,
      thumbnailUrl: null,
      isYouTube: false,
    };
  }

  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return {
      valid: false,
      normalizedUrl: trimmed,
      error: 'Enter a valid http:// or https:// video URL.',
      videoId: null,
      hostname: null,
      thumbnailUrl: null,
      isYouTube: false,
    };
  }

  const scheme = parsed.protocol.toLowerCase();
  if (scheme !== 'http:' && scheme !== 'https:') {
    return {
      valid: false,
      normalizedUrl: trimmed,
      error: 'Only http:// and https:// URLs are allowed.',
      videoId: null,
      hostname: null,
      thumbnailUrl: null,
      isYouTube: false,
    };
  }
  if (parsed.username || parsed.password) {
    return {
      valid: false,
      normalizedUrl: trimmed,
      error: 'URL must not contain embedded username or password credentials.',
      videoId: null,
      hostname: null,
      thumbnailUrl: null,
      isYouTube: false,
    };
  }
  const hostname = parsed.hostname.toLowerCase();
  if (!hostname || isPrivateOrLocalHost(hostname)) {
    return {
      valid: false,
      normalizedUrl: trimmed,
      error: 'Localhost and private network URLs are blocked.',
      videoId: null,
      hostname: null,
      thumbnailUrl: null,
      isYouTube: false,
    };
  }

  const isPurePlaylist =
    ['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(hostname) &&
    parsed.pathname.replace(/\/+$/, '') === '/playlist' &&
    !parsed.searchParams.get('v');
  if (isPurePlaylist) {
    return {
      valid: false,
      normalizedUrl: trimmed,
      error: 'Playlist URLs without a specific video ID (?v=...) are not supported in Manual Mode.',
      videoId: null,
      hostname,
      thumbnailUrl: null,
      isYouTube: true,
    };
  }

  const videoId = extractYouTubeVideoId(trimmed);
  const isYouTube =
    videoId !== null ||
    hostname === 'youtu.be' ||
    hostname === 'youtube.com' ||
    hostname.endsWith('.youtube.com');

  return {
    valid: true,
    normalizedUrl: trimmed,
    videoId,
    hostname,
    thumbnailUrl: videoId ? `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg` : null,
    isYouTube,
  };
}

export function buildCompactStyleOverrides(config: ClipForgeConfig): Record<string, unknown> {
  const { facecam, subtitles, branding } = config.editor;
  const subPos = normalizeSubtitlePosition(subtitles.position);
  const wmPos = normalizeWatermarkPosition(branding.watermark_position);

  return {
    brand_name: config.brand_name.trim() || 'ClipForge',
    facecam: {
      enabled: Boolean(facecam.enabled),
      layout: normalizeFacecamLayout(facecam.layout),
      radius: Math.max(0, Math.round(facecam.radius)),
      size_ratio: Number(Math.min(0.55, Math.max(0.14, facecam.size_ratio)).toFixed(2)),
      split_ratio: Number(Math.min(0.75, Math.max(0.25, facecam.split_ratio)).toFixed(2)),
      position: normalizeFacecamPosition(facecam.position),
      margin_x: Math.max(0, Math.round(facecam.margin_x)),
      margin_y: Math.max(0, Math.round(facecam.margin_y)),
      ...(facecam.x_offset != null && facecam.y_offset != null
        ? {
            x_offset: Math.round(facecam.x_offset),
            y_offset: Math.round(facecam.y_offset),
          }
        : { x_offset: null, y_offset: null }),
      sample_frames: Math.max(3, Math.round(facecam.sample_frames)),
      min_detection_confidence: Number(
        Math.min(0.99, Math.max(0.1, facecam.min_detection_confidence)).toFixed(2),
      ),
      creator_tag_enabled: Boolean(facecam.creator_tag_enabled ?? true),
      creator_tag_position: normalizeCreatorTagPosition(facecam.creator_tag_position),
      creator_tag_x: Number(Math.min(1, Math.max(0, facecam.creator_tag_x ?? 0.5)).toFixed(4)),
      creator_tag_y: Number(Math.min(1, Math.max(0, facecam.creator_tag_y ?? 0.36)).toFixed(4)),
      creator_tag_bg_opacity: Number(
        Math.min(1, Math.max(0, facecam.creator_tag_bg_opacity ?? 0.7)).toFixed(2),
      ),
    },
    subtitles: {
      enabled: Boolean(subtitles.enabled),
      font: normalizeSubtitleFont(subtitles.font),
      size: Math.max(24, Math.round(subtitles.size)),
      position: subPos,
      ...(subPos === 'custom' || subtitles.x_percent != null || subtitles.y_percent != null
        ? {
            x_percent: Math.min(100, Math.max(0, Math.round(subtitles.x_percent ?? 50))),
            y_percent: Math.min(95, Math.max(5, Math.round(subtitles.y_percent ?? 82))),
          }
        : {}),
      weight: normalizeSubtitleWeight(subtitles.weight),
      animation: normalizeSubtitleAnimation(subtitles.animation),
      filter: normalizeSubtitleFilter(subtitles.filter),
      max_words_per_line: Math.max(1, Math.round(subtitles.max_words_per_line)),
      primary_color: normalizeHexColor(subtitles.primary_color, '#FFFFFF'),
      highlight_color: normalizeHexColor(subtitles.highlight_color, '#FFE600'),
      profanity_filter_enabled: Boolean(subtitles.profanity_filter_enabled ?? true),
      profanity_filter_mode: subtitles.profanity_filter_mode ?? 'mask',
      custom_blocked_words: Array.isArray(subtitles.custom_blocked_words)
        ? subtitles.custom_blocked_words.map((w) => w.trim()).filter(Boolean)
        : [],
    },
    branding: {
      enabled: Boolean(branding.enabled),
      brand_text: branding.brand_text.trim() || config.brand_name.trim() || 'ClipForge',
      ...(normalizeLogoDataUrl(branding.logo_data_url).value &&
      branding.logo_data_url.length <= 153_600
        ? { logo_data_url: normalizeLogoDataUrl(branding.logo_data_url).value }
        : {}),
      ...(branding.logo_path.trim() ? { logo_path: branding.logo_path.trim() } : {}),
      logo_shape: normalizeLogoShape(branding.logo_shape),
      logo_size: Math.min(96, Math.max(14, Math.round(branding.logo_size ?? 28))),
      show_logo_in_watermark: Boolean(branding.show_logo_in_watermark),
      show_logo_in_end_card: Boolean(branding.show_logo_in_end_card),
      watermark_position: wmPos,
      ...(wmPos === 'custom' ||
      branding.watermark_x_percent != null ||
      branding.watermark_y_percent != null
        ? {
            watermark_x_percent: Math.min(
              100,
              Math.max(0, Math.round(branding.watermark_x_percent ?? 14)),
            ),
            watermark_y_percent: Math.min(
              100,
              Math.max(0, Math.round(branding.watermark_y_percent ?? 8)),
            ),
          }
        : {}),
      watermark_opacity: Number(
        Math.min(1.0, Math.max(0.15, branding.watermark_opacity)).toFixed(2),
      ),
      watermark_bg_opacity: Number(
        Math.min(1.0, Math.max(0.0, branding.watermark_bg_opacity ?? 0.78)).toFixed(2),
      ),
      end_card_enabled: Boolean(branding.end_card_enabled),
      end_card_seconds: Number(Math.max(0, branding.end_card_seconds).toFixed(1)),
      end_card_subtitle: branding.end_card_subtitle.trim() || 'Subscribe & Follow',
    },
    editor: {
      target_width: Math.min(
        2160,
        Math.max(
          64,
          Math.round(
            Number.isFinite(config.editor.target_width) ? config.editor.target_width : 1080,
          ),
        ),
      ),
      target_height: Math.min(
        3840,
        Math.max(
          64,
          Math.round(
            Number.isFinite(config.editor.target_height) ? config.editor.target_height : 1920,
          ),
        ),
      ),
      fps: Math.min(
        60,
        Math.max(15, Math.round(Number.isFinite(config.editor.fps) ? config.editor.fps : 30)),
      ),
      video_crf: Math.min(
        35,
        Math.max(
          14,
          Math.round(Number.isFinite(config.editor.video_crf) ? config.editor.video_crf : 22),
        ),
      ),
      video_preset: config.editor.video_preset.trim() || 'fast',
      audio_bitrate: config.editor.audio_bitrate.trim() || '192k',
    },
  };
}

function shellQuoteSingle(value: string): string {
  return `'${value.replace(/'/g, "'\\''")}'`;
}

export function buildManualCliCommand(params: {
  url: string;
  maxClips: number;
  minDuration: number;
  maxDuration: number;
  uploadDrive: boolean;
  autoUpload: boolean;
  skipDedup?: boolean;
  styleOverridesJson: string;
}): string {
  const parts = [
    'python -m clipforge manual',
    `--url ${shellQuoteSingle(params.url)}`,
    `--max-clips ${Math.max(1, Math.round(params.maxClips))}`,
    `--min-duration ${Math.max(5, Math.round(params.minDuration))}`,
    `--max-duration ${Math.max(5, Math.round(params.maxDuration))}`,
    '--no-music',
  ];
  if (params.skipDedup) {
    parts.push('--skip-dedup');
  }
  if (params.uploadDrive) {
    parts.push('--upload-drive');
  }
  if (params.autoUpload) {
    parts.push('--auto-upload');
  }
  if (params.styleOverridesJson.trim()) {
    parts.push(`--config-override ${shellQuoteSingle(params.styleOverridesJson.trim())}`);
  }
  return parts.join(' ');
}

export function validateGitHubConnection(conn: GitHubConnectionConfig): string | null {
  const repo = conn.repo.trim();
  const branch = conn.branch.trim() || 'main';
  const token = conn.token.trim();

  if (!repo || repo.length > 140 || !REPO_SLUG_RE.test(repo) || repo.includes('..')) {
    return 'Enter a valid GitHub repository in owner/repo format.';
  }
  if (!branch || branch.length > 120 || !BRANCH_RE.test(branch) || branch.includes('..')) {
    return 'Enter a valid branch name (e.g. main).';
  }
  if (!token || token.length > 300 || /\s/.test(token)) {
    return 'Enter a valid Fine-Grained PAT (no spaces) with Actions: Read and write permission.';
  }
  return null;
}

export function loadGitHubConnection(): GitHubConnectionConfig {
  try {
    const raw = window.localStorage.getItem(GITHUB_CONN_STORAGE_KEY);
    if (!raw) return { repo: '', branch: 'main', token: '' };
    const parsed = JSON.parse(raw) as Partial<GitHubConnectionConfig>;
    return {
      repo: typeof parsed.repo === 'string' ? parsed.repo : '',
      branch: typeof parsed.branch === 'string' && parsed.branch.trim() ? parsed.branch : 'main',
      token: typeof parsed.token === 'string' ? parsed.token : '',
    };
  } catch {
    return { repo: '', branch: 'main', token: '' };
  }
}

export function saveGitHubConnection(conn: GitHubConnectionConfig): boolean {
  try {
    window.localStorage.setItem(
      GITHUB_CONN_STORAGE_KEY,
      JSON.stringify({
        repo: conn.repo.trim(),
        branch: conn.branch.trim() || 'main',
        token: conn.token.trim(),
      }),
    );
    return true;
  } catch {
    return false;
  }
}

export function clearGitHubToken(repo: string, branch: string): {
  connection: GitHubConnectionConfig;
  persisted: boolean;
} {
  const cleared: GitHubConnectionConfig = {
    repo: repo.trim(),
    branch: branch.trim() || 'main',
    token: '',
  };
  try {
    if (cleared.repo) {
      window.localStorage.setItem(GITHUB_CONN_STORAGE_KEY, JSON.stringify(cleared));
    } else {
      window.localStorage.removeItem(GITHUB_CONN_STORAGE_KEY);
    }
    return { connection: cleared, persisted: true };
  } catch {
    try {
      window.localStorage.removeItem(GITHUB_CONN_STORAGE_KEY);
      return { connection: cleared, persisted: true };
    } catch {
      return { connection: cleared, persisted: false };
    }
  }
}

function mapGitHubApiError(status: number, bodyText: string, repo: string): string {
  let apiMessage = '';
  try {
    const parsed = JSON.parse(bodyText) as { message?: string };
    if (parsed?.message) apiMessage = parsed.message;
  } catch {
    apiMessage = bodyText.slice(0, 160);
  }
  if (status === 401) {
    return 'GitHub rejected the token (401 Unauthorized). Check or regenerate your Fine-Grained PAT.';
  }
  if (status === 403) {
    return 'Permission denied (403). Ensure your Fine-Grained PAT grants "Actions: Read and write" on this repo.';
  }
  if (status === 404) {
    return `Not found (404) for ${repo}. Verify owner/repo, branch, and that .github/workflows/manual-clip.yml exists on that branch.`;
  }
  if (status === 422) {
    return `GitHub rejected workflow inputs (422): ${apiMessage || 'Verify branch and workflow inputs.'}`;
  }
  return `GitHub API error (${status}): ${apiMessage || 'Request failed.'}`;
}

export async function dispatchManualClipWorkflow(params: {
  conn: GitHubConnectionConfig;
  videoUrl: string;
  maxClips: number;
  minDuration: number;
  maxDuration: number;
  styleOverridesJson: string;
  uploadToDrive: boolean;
  autoUploadYouTube: boolean;
  signal?: AbortSignal;
}): Promise<void> {
  const validationErr = validateGitHubConnection(params.conn);
  if (validationErr) {
    throw new Error(validationErr);
  }

  const repo = params.conn.repo.trim();
  const branch = params.conn.branch.trim() || 'main';
  const token = params.conn.token.trim();

  const resp = await fetch(
    `https://api.github.com/repos/${repo}/actions/workflows/manual-clip.yml/dispatches`,
    {
      method: 'POST',
      signal: params.signal,
      headers: {
        Accept: 'application/vnd.github+json',
        Authorization: `Bearer ${token}`,
        'X-GitHub-Api-Version': '2022-11-28',
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        ref: branch,
        inputs: {
          video_url: params.videoUrl,
          max_clips: String(Math.min(500, Math.max(1, Math.round(params.maxClips || 1)))),
          min_duration: String(Math.min(600, Math.max(5, Math.round(params.minDuration || 25)))),
          max_duration: String(Math.min(600, Math.max(5, Math.round(params.maxDuration || 60)))),
          style_overrides_json: params.styleOverridesJson,
          upload_to_drive: params.uploadToDrive ? 'true' : 'false',
          auto_upload_youtube: params.autoUploadYouTube ? 'true' : 'false',
        },
      }),
    },
  );

  if (!resp.ok) {
    const errText = await resp.text();
    throw new Error(mapGitHubApiError(resp.status, errText, repo));
  }
}

export async function fetchManualWorkflowRuns(
  conn: GitHubConnectionConfig,
  perPage = 5,
  signal?: AbortSignal,
): Promise<ManualWorkflowRun[]> {
  const validationErr = validateGitHubConnection(conn);
  if (validationErr) {
    throw new Error(validationErr);
  }
  const repo = conn.repo.trim();
  const token = conn.token.trim();

  const resp = await fetch(
    `https://api.github.com/repos/${repo}/actions/workflows/manual-clip.yml/runs?per_page=${perPage}`,
    {
      method: 'GET',
      cache: 'no-store',
      signal,
      headers: {
        Accept: 'application/vnd.github+json',
        Authorization: `Bearer ${token}`,
        'X-GitHub-Api-Version': '2022-11-28',
      },
    },
  );

  if (!resp.ok) {
    const errText = await resp.text();
    throw new Error(mapGitHubApiError(resp.status, errText, repo));
  }

  const data = (await resp.json()) as { workflow_runs?: Array<Record<string, unknown>> };
  const runs = Array.isArray(data.workflow_runs) ? data.workflow_runs : [];
  return runs.map((run) => ({
    id: Number(run.id ?? 0),
    run_number: Number(run.run_number ?? 0),
    status: String(run.status ?? 'unknown'),
    conclusion: run.conclusion != null ? String(run.conclusion) : null,
    html_url: String(run.html_url ?? ''),
    created_at: String(run.created_at ?? ''),
    updated_at: String(run.updated_at ?? ''),
    head_branch: String(run.head_branch ?? ''),
    display_title: String(run.display_title ?? 'Manual Single-Video Clip'),
  }));
}
