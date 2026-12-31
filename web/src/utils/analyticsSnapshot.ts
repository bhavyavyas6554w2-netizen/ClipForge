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

function finiteNumber(raw: unknown, fallback = 0): number {
  if (typeof raw === 'number' && Number.isFinite(raw)) return raw;
  if (typeof raw === 'string' && raw.trim() !== '') {
    const parsed = Number(raw);
    if (Number.isFinite(parsed)) return parsed;
  }
  return fallback;
}

function finiteOrNull(raw: unknown): number | null {
  if (raw === null || raw === undefined) return null;
  if (typeof raw === 'number') return Number.isFinite(raw) ? raw : null;
  if (typeof raw === 'string' && raw.trim() !== '') {
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function sanitizeArrayNumbers(value: unknown): unknown {
  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : 0;
  }
  if (Array.isArray(value)) {
    return value.map((item) => sanitizeArrayNumbers(item));
  }
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      if (v === null && /(_usd|rpm|cpm|previous|value)$/i.test(k)) {
        out[k] = null;
      } else {
        out[k] = sanitizeArrayNumbers(v);
      }
    }
    return out;
  }
  return value;
}

const NULLABLE_STRING_KEYS = new Set([
  'account_name',
  'last_upload_date',
  'error',
  'published_url',
  'remote_id',
  'top_moment_label',
  'peak_window_label',
]);

function mergeSnapshotWithTemplate(template: unknown, incoming: unknown, keyName = ''): unknown {
  if (template === null) {
    if (NULLABLE_STRING_KEYS.has(keyName)) {
      return typeof incoming === 'string' ? incoming : null;
    }
    return finiteOrNull(incoming);
  }
  if (typeof template === 'number') {
    return finiteNumber(incoming, template);
  }
  if (typeof template === 'boolean') {
    return typeof incoming === 'boolean' ? incoming : template;
  }
  if (typeof template === 'string') {
    return typeof incoming === 'string' ? incoming : template;
  }
  if (Array.isArray(template)) {
    if (!Array.isArray(incoming)) return [...template];
    return incoming.map((item) => sanitizeArrayNumbers(item));
  }
  if (template && typeof template === 'object') {
    const tplObj = template as Record<string, unknown>;
    const inObj =
      incoming && typeof incoming === 'object' && !Array.isArray(incoming)
        ? (incoming as Record<string, unknown>)
        : {};
    const out: Record<string, unknown> = {};
    for (const [k, tplChild] of Object.entries(tplObj)) {
      out[k] = mergeSnapshotWithTemplate(tplChild, inObj[k], k);
    }
    // Preserve additional dynamic keys safely (e.g. extra connected_sources or active_hours_by_day keys)
    for (const [k, inChild] of Object.entries(inObj)) {
      if (!Object.hasOwn(out, k)) {
        if (NULLABLE_STRING_KEYS.has(k) && (inChild === null || typeof inChild === 'string')) {
          out[k] = inChild;
        } else {
          out[k] = sanitizeArrayNumbers(inChild);
        }
      }
    }
    return out;
  }
  return incoming;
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

  const totalRaw = obj.total as Partial<AnalyticsSnapshot['total']> | undefined;
  if (!totalRaw || !obj.youtube || !obj.instagram || !obj.facebook) {
    throw new Error(
      'Invalid analytics_snapshot.json: missing one of required sections (total, youtube, instagram, facebook).',
    );
  }
  if (!totalRaw.kpis || !Array.isArray(totalRaw.daily_series)) {
    throw new Error('Invalid analytics_snapshot.json: total section is missing kpis or daily_series.');
  }

  const rawRange = String(obj.date_range ?? '28d').trim() as AnalyticsDateRange;
  const safeRange: AnalyticsDateRange = DATE_RANGE_OPTIONS.some((r) => r.value === rawRange)
    ? rawRange
    : '28d';

  const minimalConfig = {
    brand_name: typeof obj.brand_name === 'string' && obj.brand_name.trim() ? obj.brand_name.trim() : 'ClipForge',
    custom_platforms: [],
  } as unknown as ClipForgeConfig;
  const template = createEmptyAnalyticsSnapshot(minimalConfig, safeRange);
  const merged = mergeSnapshotWithTemplate(template, obj) as AnalyticsSnapshot;

  // Ensure platform_share falls back to template cards only if missing/empty, or keeps sanitized list
  const rawTotalShare = Array.isArray(totalRaw.platform_share)
    ? (sanitizeArrayNumbers(totalRaw.platform_share) as PlatformShareCard[])
    : template.total.platform_share;

  const cleanTotalViews = Math.max(0, finiteNumber(merged.total.kpis.views.value, 0));
  const cleanTotalPrev = Math.max(0, finiteNumber(merged.total.kpis.views.previous, 0));

  // Sanitize & validate nested collections and dynamic records so views never crash on malformed elements
  const filterRecordArray = <T>(arr: unknown): T[] =>
    Array.isArray(arr)
      ? (arr.filter((item) => Boolean(item && typeof item === 'object' && !Array.isArray(item))) as T[])
      : [];

  const cleanDailyTotal = filterRecordArray<AnalyticsSnapshot['total']['daily_series'][number]>(
    merged.total.daily_series,
  ).map((d) => ({
    ...d,
    date: String(d.date ?? ''),
    label: String(d.label ?? d.date ?? ''),
    total_views: Math.max(0, finiteNumber(d.total_views, 0)),
    youtube_views: Math.max(0, finiteNumber(d.youtube_views, 0)),
    instagram_views: Math.max(0, finiteNumber(d.instagram_views, 0)),
    facebook_views: Math.max(0, finiteNumber(d.facebook_views, 0)),
    total_reach: Math.max(0, finiteNumber(d.total_reach, 0)),
    total_watch_hours: Math.max(0, finiteNumber(d.total_watch_hours, 0)),
    total_interactions: Math.max(0, finiteNumber(d.total_interactions, 0)),
    total_followers_gained: finiteNumber(d.total_followers_gained, 0),
  }));

  const cleanRetention = filterRecordArray<AnalyticsSnapshot['youtube']['retention_curve'][number]>(
    merged.youtube?.retention_curve,
  );

  const rawIgHours = merged.instagram?.audience?.active_hours_by_day;
  const cleanIgHours: Record<string, number[]> = {};
  if (rawIgHours && typeof rawIgHours === 'object' && !Array.isArray(rawIgHours)) {
    for (const [dayKey, dayVals] of Object.entries(rawIgHours as Record<string, unknown>)) {
      if (Array.isArray(dayVals)) {
        cleanIgHours[dayKey] = dayVals.map((v) => Math.max(0, finiteNumber(v, 0)));
      }
    }
  }

  return {
    ...merged,
    mode: dataMode,
    data_mode: dataMode,
    date_range: safeRange,
    days: Math.max(1, Math.min(3650, Math.round(finiteNumber(obj.days, template.days)))),
    updated_at: String(obj.updated_at ?? obj.generated_at ?? ''),
    generated_at: String(obj.generated_at ?? obj.updated_at ?? ''),
    notes: Array.isArray(obj.notes) ? obj.notes.map(String) : [],
    custom_platforms: Array.isArray(obj.custom_platforms)
      ? (sanitizeArrayNumbers(
          obj.custom_platforms.filter((cp) => Boolean(cp && typeof cp === 'object' && !Array.isArray(cp))),
        ) as CustomPlatformAnalyticsData[])
      : [],
    youtube: {
      ...merged.youtube,
      daily_series: filterRecordArray<AnalyticsSnapshot['youtube']['daily_series'][number]>(
        merged.youtube?.daily_series,
      ),
      retention_curve: cleanRetention,
    },
    instagram: {
      ...merged.instagram,
      daily_series: filterRecordArray<AnalyticsSnapshot['instagram']['daily_series'][number]>(
        merged.instagram?.daily_series,
      ),
      audience: {
        ...merged.instagram.audience,
        active_hours_by_day: cleanIgHours,
      },
    },
    facebook: {
      ...merged.facebook,
      daily_series: filterRecordArray<AnalyticsSnapshot['facebook']['daily_series'][number]>(
        merged.facebook?.daily_series,
      ),
    },
    total: {
      ...merged.total,
      daily_series: cleanDailyTotal,
      source_channels: filterRecordArray<AnalyticsSnapshot['total']['source_channels'][number]>(
        merged.total.source_channels,
      ),
      slot_performance: filterRecordArray<AnalyticsSnapshot['total']['slot_performance'][number]>(
        merged.total.slot_performance,
      ),
      top_clips: filterRecordArray<AnalyticsSnapshot['total']['top_clips'][number]>(
        merged.total.top_clips,
      ),
      kpis: {
        ...merged.total.kpis,
        views: {
          ...merged.total.kpis.views,
          value: cleanTotalViews,
          previous: cleanTotalPrev,
        },
        reach: {
          ...merged.total.kpis.reach,
          value: Math.max(0, finiteNumber(merged.total.kpis.reach.value, 0)),
          previous: Math.max(0, finiteNumber(merged.total.kpis.reach.previous, 0)),
        },
        watch_time_hours: {
          ...merged.total.kpis.watch_time_hours,
          value: Math.max(0, finiteNumber(merged.total.kpis.watch_time_hours.value, 0)),
          previous: Math.max(0, finiteNumber(merged.total.kpis.watch_time_hours.previous, 0)),
        },
        interactions: {
          ...merged.total.kpis.interactions,
          value: Math.max(0, finiteNumber(merged.total.kpis.interactions.value, 0)),
          previous: Math.max(0, finiteNumber(merged.total.kpis.interactions.previous, 0)),
        },
      },
      platform_share: rawTotalShare,
    },
  };
}

export const CLOUD_SNAPSHOT_MISSING_MESSAGE =
  "No cloud snapshot yet — click 'Trigger Cloud Sync (GitHub Actions)' once, wait ~1 min, then click Sync Live API.";

export class GitHubSnapshotMissingError extends Error {
  constructor(message = CLOUD_SNAPSHOT_MISSING_MESSAGE) {
    super(message);
    this.name = 'GitHubSnapshotMissingError';
  }
}

function decodeBase64Utf8(b64: string): string {
  const binary = atob(b64.replace(/\s+/g, ''));
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new TextDecoder('utf-8').decode(bytes);
}

export async function fetchGitHubAnalyticsSnapshot(
  conn: GitHubConnectionConfig,
  options?: { signal?: AbortSignal },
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

  // Fetch directly via CORS-enabled GitHub Contents API (never Azure Blob artifact redirects):
  // 1) dedicated orphan `analytics-data` branch (zero `main` CI noise)
  // 2) fallback to default branch snapshot paths if present
  const candidates: Array<{ ref: string; path: string }> = [
    { ref: 'analytics-data', path: 'analytics_snapshot.json' },
    { ref: branch, path: 'analytics_snapshot.json' },
    { ref: branch, path: 'temp/analytics_snapshot.json' },
  ];

  let lastAuthOrServerError: string | null = null;
  for (const candidate of candidates) {
    const resp = await fetch(
      `https://api.github.com/repos/${repo}/contents/${candidate.path}?ref=${encodeURIComponent(candidate.ref)}`,
      { headers, cache: 'no-store', signal: options?.signal },
    );
    if (resp.ok) {
      const meta = (await resp.json()) as {
        content?: string;
        encoding?: string;
        download_url?: string;
      };
      if (meta.content && meta.encoding === 'base64') {
        const decoded = decodeBase64Utf8(meta.content);
        return validateAndParseAnalyticsSnapshot(JSON.parse(decoded));
      }
      if (meta.download_url) {
        const rawResp = await fetch(meta.download_url, {
          cache: 'no-store',
          signal: options?.signal,
        });
        if (rawResp.ok) {
          return validateAndParseAnalyticsSnapshot(await rawResp.json());
        }
      }
    } else if (resp.status === 401 || resp.status === 403) {
      lastAuthOrServerError = `GitHub access denied (HTTP ${resp.status}) while reading ${repo}. Verify your PAT has repo contents read permission.`;
      break;
    } else if (resp.status !== 404) {
      lastAuthOrServerError = `GitHub Contents API returned HTTP ${resp.status} for ${repo}.`;
    }
  }

  if (lastAuthOrServerError) {
    throw new Error(lastAuthOrServerError);
  }
  throw new GitHubSnapshotMissingError(CLOUD_SNAPSHOT_MISSING_MESSAGE);
}

export async function fetchProxyAnalyticsSnapshot(
  options?: { signal?: AbortSignal },
): Promise<AnalyticsSnapshot> {
  const resp = await fetch('/api/ops/analytics', {
    method: 'GET',
    cache: 'no-store',
    signal: options?.signal,
  });
  if (resp.status === 404) {
    throw new GitHubSnapshotMissingError(CLOUD_SNAPSHOT_MISSING_MESSAGE);
  }
  if (!resp.ok) {
    let msg = `Cloudflare Ops proxy returned HTTP ${resp.status}.`;
    try {
      const errBody = (await resp.json()) as { error?: string };
      if (typeof errBody?.error === 'string' && errBody.error.trim()) {
        msg = errBody.error;
      }
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  const data: unknown = await resp.json();
  return validateAndParseAnalyticsSnapshot(data);
}

export async function dispatchAnalyticsSyncWorkflow(
  conn: GitHubConnectionConfig,
  dateRange: AnalyticsDateRange,
  options?: { signal?: AbortSignal },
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
      signal: options?.signal,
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
