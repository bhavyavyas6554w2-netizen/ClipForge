import type {
  AnalyticsDataMode,
  AnalyticsDateRange,
  AnalyticsSnapshot,
  ConnectedSourceStatus,
  CustomPlatformAnalyticsData,
  PlatformShareCard,
} from '../types/analytics';
import type { ClipForgeConfig } from '../types/config';
import { validateGitHubConnection, type GitHubConnectionConfig } from './manualClip';

export const DATE_RANGE_OPTIONS: Array<{ value: AnalyticsDateRange; label: string; days: number }> = [
  { value: '24h', label: 'First 24 hours', days: 1 },
  { value: '7d', label: '7 days', days: 7 },
  { value: '28d', label: '28 days', days: 28 },
  { value: '90d', label: '90 days', days: 90 },
  { value: '365d', label: '365 days', days: 365 },
  { value: 'since_published', label: 'Since published', days: 180 },
];

export function formatCompactNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '0';
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(2)}B`;
  if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (abs >= 10_000) return `${(value / 1_000).toFixed(1)}K`;
  if (abs >= 1_000) return `${(value / 1_000).toFixed(2)}K`;
  return Math.round(value).toLocaleString('en-US');
}

export function formatWholeNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '0';
  return Math.round(value).toLocaleString('en-US');
}

export function formatDurationSec(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return '0:00';
  const safe = Math.max(0, Math.round(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${mins}:${String(secs).padStart(2, '0')}`;
}

export function formatCurrencyUsd(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return `$${value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatPlatformStatusLabel(status: ConnectedSourceStatus | undefined): string {
  if (!status) return 'Not Connected';
  const s = (status.status || '').toLowerCase();
  if (status.connected || s === 'live' || s === 'connected') return 'Live';
  if (s === 'sync_error' || s === 'api_error' || s === 'error') return 'Sync Error';
  if (s === 'disabled') return 'Disabled';
  return 'Not Connected';
}

export function formatSyncModeLabel(mode: AnalyticsDataMode | string | undefined): string {
  if (mode === 'live') return 'Live';
  if (mode === 'partial') return 'Partial';
  return 'Not Connected';
}

export function createEmptyAnalyticsSnapshot(
  config: ClipForgeConfig,
  dateRange: AnalyticsDateRange = '28d',
): AnalyticsSnapshot {
  const rangeMeta = DATE_RANGE_OPTIONS.find((r) => r.value === dateRange) ?? DATE_RANGE_OPTIONS[2];
  const days = rangeMeta.days;
  const brand = config.brand_name.trim() || 'ClipForge';
  const customEnabled = (config.custom_platforms ?? []).filter((cp) => cp.enabled);

  const customPlatformsData: CustomPlatformAnalyticsData[] = customEnabled.map((cp) => ({
    id: cp.id,
    name: cp.name,
    accent_color: cp.accent_color || '#FAFAFA',
    connected: false,
    status: 'not_connected',
    error: null,
    endpoint_url: cp.analytics.endpoint_url,
    metrics_map: { ...cp.analytics.metrics_map },
    followers_gained: 0,
    kpis: {
      views: { value: 0, previous: 0, delta_pct: 0 },
      likes: { value: 0, previous: 0, delta_pct: 0 },
      comments: { value: 0, previous: 0, delta_pct: 0 },
      shares: { value: 0, previous: 0, delta_pct: 0 },
      followers: { value: 0, previous: 0, delta_pct: 0 },
      interactions: { value: 0, previous: 0, delta_pct: 0 },
    },
    daily_series: [],
  }));

  const connectedSources: Record<string, ConnectedSourceStatus> = {
    youtube: { connected: false, status: 'not_connected', account_name: null },
    instagram: { connected: false, status: 'not_connected', account_name: null },
    facebook: { connected: false, status: 'not_connected', account_name: null },
  };
  for (const cp of customPlatformsData) {
    connectedSources[cp.id] = {
      connected: false,
      status: 'not_connected',
      account_name: cp.name,
      account_id: cp.id,
    };
  }

  const platformShare: PlatformShareCard[] = [
    {
      platform: 'youtube',
      label: 'YouTube Shorts',
      views: 0,
      views_share_pct: 0,
      reach: 0,
      watch_time_hours: 0,
      interactions: 0,
      followers_total: 0,
      followers_gained: 0,
      engagement_rate_pct: 0,
      avg_watch_seconds: 0,
      hook_hold_pct: 0,
      shares_per_1k: 0,
      estimated_revenue_usd: null,
    },
    {
      platform: 'instagram',
      label: 'Instagram Reels',
      views: 0,
      views_share_pct: 0,
      reach: 0,
      watch_time_hours: 0,
      interactions: 0,
      followers_total: 0,
      followers_gained: 0,
      engagement_rate_pct: 0,
      avg_watch_seconds: 0,
      hook_hold_pct: 0,
      shares_per_1k: 0,
      estimated_revenue_usd: null,
    },
    {
      platform: 'facebook',
      label: 'Facebook Reels',
      views: 0,
      views_share_pct: 0,
      reach: 0,
      watch_time_hours: 0,
      interactions: 0,
      followers_total: 0,
      followers_gained: 0,
      engagement_rate_pct: 0,
      avg_watch_seconds: 0,
      hook_hold_pct: 0,
      shares_per_1k: 0,
      estimated_revenue_usd: null,
    },
    ...customPlatformsData.map((cp) => ({
      platform: cp.id,
      label: cp.name,
      views: 0,
      views_share_pct: 0,
      reach: 0,
      watch_time_hours: 0,
      interactions: 0,
      followers_total: 0,
      followers_gained: 0,
      engagement_rate_pct: 0,
      avg_watch_seconds: 0,
      hook_hold_pct: 0,
      shares_per_1k: 0,
      estimated_revenue_usd: null,
    })),
  ];

  return {
    schema_version: '2.0',
    mode: 'not_connected',
    updated_at: '',
    generated_at: '',
    date_range: dateRange,
    days,
    data_mode: 'not_connected',
    brand_name: brand,
    notes: [],
    connected_sources: connectedSources,
    scheduler_state: {
      found: false,
      total_logged_uploads: 0,
      last_upload_date: null,
      platforms_active: [],
    },
    total: {
      kpis: {
        views: { value: 0, previous: 0, delta_pct: 0 },
        reach: { value: 0, previous: 0, delta_pct: 0 },
        watch_time_hours: { value: 0, previous: 0, delta_pct: 0 },
        interactions: { value: 0, previous: 0, delta_pct: 0 },
        followers_gained: { value: 0, previous: 0, delta_pct: 0 },
        engagement_rate_pct: { value: 0, previous: 0, delta_pct: 0 },
        estimated_revenue_usd: { value: null, previous: null, delta_pct: 0 },
      },
      daily_series: [],
      platform_share: platformShare,
      source_channels: [],
      slot_performance: [],
      top_clips: [],
    },
    custom_platforms: customPlatformsData,
    youtube: {
      channel_summary: {
        subscriber_count: 0,
        total_channel_views: 0,
        video_count: 0,
      },
      kpis: {
        views: { value: 0, previous: 0, delta_pct: 0, typical_low: 0, typical_high: 0 },
        watch_time_hours: { value: 0, previous: 0, delta_pct: 0, typical_low: 0, typical_high: 0 },
        subscribers_gained: {
          value: 0,
          previous: 0,
          delta_pct: 0,
          gained: 0,
          lost: 0,
          typical_low: 0,
          typical_high: 0,
        },
        estimated_revenue_usd: {
          value: null,
          previous: null,
          delta_pct: 0,
          rpm_usd: null,
          cpm_usd: null,
        },
        impressions: { value: 0, previous: 0, delta_pct: 0 },
        ctr_pct: { value: 0, previous: 0, delta_pct: 0 },
      },
      daily_series: [],
      realtime: {
        live_subscribers: 0,
        views_48h_total: 0,
        views_60m_total: 0,
        hourly_48h: [],
        minute_60m: [],
        top_48h_content: [],
      },
      shorts_metrics: {
        shown_in_feed: 0,
        viewed_pct: 0,
        swiped_away_pct: 0,
        engaged_views: 0,
        avg_view_duration_sec: 0,
        avg_percentage_viewed: 0,
        likes: 0,
        dislikes: 0,
        like_vs_dislike_pct: 0,
        comments: 0,
        shares: 0,
        remixes: 0,
      },
      reach_funnel: {
        impressions: 0,
        ctr_pct: 0,
        views_from_impressions: 0,
        engaged_views: 0,
        unique_viewers: 0,
        avg_views_per_viewer: 0,
      },
      traffic_sources: [],
      search_terms: [],
      external_sources: [],
      playlists_featuring: [],
      content_suggesting: [],
      subscriber_notifications: {
        bell_enabled_pct: 0,
        notification_ctr_pct: 0,
        views_from_notifications: 0,
      },
      top_remixed: [],
      device_types: [],
      comments: [],
      retention_curve: [],
      retention_highlights: {
        intro_3s_pct: 0,
        top_moment_pct: 0,
        top_moment_label: '',
        drop_point_pct: 0,
      },
      audience: {
        unique_viewers: 0,
        returning_viewers: 0,
        new_viewers: 0,
        returning_vs_new_series: [],
        watch_time_subscription: { subscribed_pct: 0, not_subscribed_pct: 0 },
        watch_behavior_tiers: [],
        what_audience_watches: [],
        channels_audience_watches: [],
        active_hours_heatmap: [],
        peak_window_label: '',
        age_groups: [],
        gender: [],
        top_geographies: [],
        subtitle_languages: [],
      },
      research_trends: [],
      revenue: {
        monetization_enabled: false,
        estimated_revenue_usd: null,
        shorts_feed_ads_usd: null,
        youtube_premium_usd: null,
        watch_page_ads_usd: null,
        fan_funding_usd: null,
        rpm_usd: null,
        playback_cpm_usd: null,
        ypp_progress: {
          subscribers_current: 0,
          subscribers_target: 1000,
          shorts_views_90d: 0,
          shorts_views_target: 10_000_000,
        },
      },
      content_breakdown: {
        all: { count: 0, views: 0, watch_time_hours: 0, subs_gained: 0 },
        shorts: { count: 0, views: 0, watch_time_hours: 0, subs_gained: 0 },
        videos: { count: 0, views: 0, watch_time_hours: 0, subs_gained: 0 },
      },
    },
    instagram: {
      profile_summary: {
        username: '',
        followers_count: 0,
        media_count: 0,
      },
      kpis: {
        views: { value: 0, previous: 0, delta_pct: 0 },
        accounts_reached: { value: 0, previous: 0, delta_pct: 0 },
        accounts_engaged: { value: 0, previous: 0, delta_pct: 0 },
        profile_activity: {
          value: 0,
          previous: 0,
          delta_pct: 0,
          profile_visits: 0,
          external_link_taps: 0,
        },
        followers_gained: {
          value: 0,
          previous: 0,
          delta_pct: 0,
          follows: 0,
          unfollows: 0,
        },
      },
      daily_series: [],
      reach_split: {
        followers_pct: 0,
        non_followers_pct: 0,
        views_followers_pct: 0,
        views_non_followers_pct: 0,
      },
      placement_breakdown: [],
      reels_metrics: {
        initial_plays: 0,
        replays: 0,
        total_views: 0,
        avg_watch_time_sec: 0,
        total_watch_time_hours: 0,
        reels_skip_rate_pct: 0,
        likes: 0,
        comments: 0,
        shares_sends: 0,
        saves: 0,
        sends_per_reach_pct: 0,
        saves_per_reach_pct: 0,
      },
      profile_funnel: {
        accounts_reached: 0,
        profile_visits: 0,
        external_link_taps: 0,
        follows_from_content: 0,
      },
      audience: {
        total_followers: 0,
        top_cities: [],
        top_countries: [],
        age_ranges: [],
        gender: [],
        active_hours_by_day: {},
      },
    },
    facebook: {
      page_summary: {
        page_name: '',
        followers_count: 0,
        page_likes: 0,
      },
      kpis: {
        views: { value: 0, previous: 0, delta_pct: 0 },
        reach: { value: 0, previous: 0, delta_pct: 0 },
        three_sec_views: { value: 0, previous: 0, delta_pct: 0, rate_pct: 0 },
        one_min_views: { value: 0, previous: 0, delta_pct: 0 },
        content_interactions: { value: 0, previous: 0, delta_pct: 0 },
        net_follows: { value: 0, previous: 0, delta_pct: 0, follows: 0, unfollows: 0 },
        link_clicks: { value: 0, previous: 0, delta_pct: 0 },
      },
      daily_series: [],
      distribution: {
        followers_views_pct: 0,
        non_followers_views_pct: 0,
        organic_reach_pct: 0,
        recommended_reels_pct: 0,
        rewatch_ratio: 0,
      },
      reactions_breakdown: {
        like: 0,
        love: 0,
        haha: 0,
        wow: 0,
        sad: 0,
        angry: 0,
        comments: 0,
        shares: 0,
        saves: 0,
      },
      reels_metrics: {
        total_views: 0,
        three_sec_views: 0,
        three_sec_rate_pct: 0,
        one_min_views: 0,
        minutes_viewed: 0,
        avg_watch_time_sec: 0,
        share_rate_pct: 0,
        like_rate_pct: 0,
        comment_rate_pct: 0,
      },
      audience: {
        age_gender: [],
        top_cities: [],
        top_countries: [],
        active_hours_heatmap: [],
      },
      monetization: {
        estimated_earnings_usd: null,
        ads_on_reels_usd: null,
        in_stream_ads_usd: null,
        stars_usd: null,
        bonus_usd: null,
        eligibility: {
          followers_current: 0,
          followers_target: 10_000,
          minutes_viewed_60d: 0,
          minutes_target: 600_000,
          active_videos: 0,
          active_videos_target: 5,
        },
      },
    },
  };
}

function normalizeDataMode(rawMode: unknown): AnalyticsDataMode {
  const m = String(rawMode ?? '').trim().toLowerCase();
  if (m === 'demo' || m.startsWith('demo_')) {
    throw new Error(
      'Legacy demo/mock analytics snapshots are rejected. Sync or import a real analytics_snapshot.json.',
    );
  }
  if (m === 'live' || m === 'live_api') return 'live';
  if (m === 'partial' || m === 'hybrid') return 'partial';
  return 'not_connected';
}

export function validateAndParseAnalyticsSnapshot(raw: unknown): AnalyticsSnapshot {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    throw new Error('Analytics JSON must be an object.');
  }
  const obj = raw as Record<string, unknown>;
  const dataMode = normalizeDataMode(obj.mode ?? obj.data_mode);

  const sources = obj.connected_sources;
  if (sources && typeof sources === 'object' && !Array.isArray(sources)) {
    for (const val of Object.values(sources as Record<string, unknown>)) {
      if (val && typeof val === 'object') {
        const st = String((val as Record<string, unknown>).status ?? '').toLowerCase();
        if (st === 'demo' || st.startsWith('demo_')) {
          throw new Error(
            'Legacy mock snapshots are rejected. Sync live APIs for real analytics.',
          );
        }
      }
    }
  }

  const total = obj.total as Partial<AnalyticsSnapshot['total']> | undefined;
  if (!total || !obj.youtube || !obj.instagram || !obj.facebook) {
    throw new Error(
      'Invalid analytics_snapshot.json: missing one of required sections (total, youtube, instagram, facebook).',
    );
  }
  if (!total.kpis || !Array.isArray(total.daily_series)) {
    throw new Error('Invalid analytics_snapshot.json: total section is missing kpis or daily_series.');
  }

  const typed = obj as unknown as AnalyticsSnapshot;
  return {
    ...typed,
    mode: dataMode,
    data_mode: dataMode,
    updated_at: String(obj.updated_at ?? obj.generated_at ?? ''),
    generated_at: String(obj.generated_at ?? obj.updated_at ?? ''),
    notes: Array.isArray(typed.notes) ? typed.notes : [],
    custom_platforms: Array.isArray(typed.custom_platforms) ? typed.custom_platforms : [],
  };
}

async function extractFirstJsonFromZip(buf: ArrayBuffer): Promise<unknown> {
  const bytes = new Uint8Array(buf);
  const view = new DataView(buf);
  let offset = 0;

  while (offset + 30 <= bytes.length) {
    const sig = view.getUint32(offset, true);
    if (sig !== 0x04034b50) break;
    const compression = view.getUint16(offset + 8, true);
    const compSize = view.getUint32(offset + 18, true);
    const nameLen = view.getUint16(offset + 26, true);
    const extraLen = view.getUint16(offset + 28, true);
    const nameBytes = bytes.slice(offset + 30, offset + 30 + nameLen);
    const fileName = new TextDecoder().decode(nameBytes);
    const dataStart = offset + 30 + nameLen + extraLen;
    const dataEnd = dataStart + compSize;
    if (dataEnd > bytes.length) break;

    if (fileName.endsWith('.json')) {
      const compBytes = bytes.slice(dataStart, dataEnd);
      let text = '';
      if (compression === 0) {
        text = new TextDecoder().decode(compBytes);
      } else if (compression === 8 && typeof DecompressionStream !== 'undefined') {
        const ds = new DecompressionStream('deflate-raw');
        const writer = ds.writable.getWriter();
        await writer.write(compBytes);
        await writer.close();
        const outBuf = await new Response(ds.readable).arrayBuffer();
        text = new TextDecoder().decode(outBuf);
      } else {
        throw new Error('Browser cannot decompress workflow artifact zip.');
      }
      return JSON.parse(text);
    }
    offset = dataEnd;
  }
  throw new Error('No analytics JSON file found inside GitHub artifact archive.');
}

export async function fetchGitHubAnalyticsSnapshot(
  conn: GitHubConnectionConfig,
): Promise<AnalyticsSnapshot> {
  const err = validateGitHubConnection(conn);
  if (err) {
    throw new Error(err);
  }
  const repo = conn.repo.trim();
  const branch = conn.branch.trim() || 'main';
  const headers = {
    Accept: 'application/vnd.github+json',
    Authorization: `Bearer ${conn.token.trim()}`,
    'X-GitHub-Api-Version': '2022-11-28',
  };

  // 1. Check for a snapshot file inside the private repository if present
  for (const path of ['analytics_snapshot.json', 'temp/analytics_snapshot.json']) {
    const contentResp = await fetch(
      `https://api.github.com/repos/${repo}/contents/${path}?ref=${encodeURIComponent(branch)}`,
      { headers, cache: 'no-store' },
    );
    if (contentResp.ok) {
      const meta = (await contentResp.json()) as { content?: string; encoding?: string };
      if (meta.content && meta.encoding === 'base64') {
        const decoded = atob(meta.content.replace(/\n/g, ''));
        return validateAndParseAnalyticsSnapshot(JSON.parse(decoded));
      }
    }
  }

  // 2. Fallback to the latest completed analytics-sync.yml Actions artifact
  const runsResp = await fetch(
    `https://api.github.com/repos/${repo}/actions/workflows/analytics-sync.yml/runs?status=completed&per_page=1`,
    { headers, cache: 'no-store' },
  );
  if (!runsResp.ok) {
    throw new Error(
      `No analytics_snapshot.json found in ${repo} and analytics-sync.yml runs unavailable (HTTP ${runsResp.status}).`,
    );
  }
  const runsData = (await runsResp.json()) as {
    workflow_runs?: Array<{ id?: number; conclusion?: string }>;
  };
  const latestRun = (runsData.workflow_runs ?? [])[0];
  if (!latestRun?.id) {
    throw new Error(
      `No completed analytics-sync.yml runs found for ${repo}. Run "Trigger Cloud Sync" or use local analytics-serve.`,
    );
  }

  const artResp = await fetch(
    `https://api.github.com/repos/${repo}/actions/runs/${latestRun.id}/artifacts`,
    { headers, cache: 'no-store' },
  );
  if (!artResp.ok) {
    throw new Error(`Could not list artifacts for run #${latestRun.id} (HTTP ${artResp.status}).`);
  }
  const artData = (await artResp.json()) as {
    artifacts?: Array<{ id?: number; name?: string; archive_download_url?: string }>;
  };
  const artifact = (artData.artifacts ?? []).find((a) =>
    (a.name ?? '').includes('analytics-snapshot'),
  );
  if (!artifact?.archive_download_url) {
    throw new Error(`Run #${latestRun.id} did not contain an analytics-snapshot artifact.`);
  }

  const zipResp = await fetch(artifact.archive_download_url, { headers, cache: 'no-store' });
  if (!zipResp.ok) {
    throw new Error(`Failed to download analytics artifact (HTTP ${zipResp.status}).`);
  }
  const parsed = await extractFirstJsonFromZip(await zipResp.arrayBuffer());
  return validateAndParseAnalyticsSnapshot(parsed);
}

export async function dispatchAnalyticsSyncWorkflow(
  conn: GitHubConnectionConfig,
  dateRange: AnalyticsDateRange,
): Promise<void> {
  const err = validateGitHubConnection(conn);
  if (err) {
    throw new Error(err);
  }
  const repo = conn.repo.trim();
  const branch = conn.branch.trim() || 'main';
  const resp = await fetch(
    `https://api.github.com/repos/${repo}/actions/workflows/analytics-sync.yml/dispatches`,
    {
      method: 'POST',
      headers: {
        Accept: 'application/vnd.github+json',
        Authorization: `Bearer ${conn.token.trim()}`,
        'X-GitHub-Api-Version': '2022-11-28',
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        ref: branch,
        inputs: { range: dateRange },
      }),
    },
  );
  if (!resp.ok) {
    throw new Error(`Failed to dispatch analytics-sync.yml (HTTP ${resp.status}).`);
  }
}
