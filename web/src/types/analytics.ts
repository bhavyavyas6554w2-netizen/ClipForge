import type { SocialPlatform } from './config';

export type AnalyticsDateRange = '24h' | '7d' | '28d' | '90d' | '365d' | 'since_published';
export type AnalyticsPlatformTab = 'total' | SocialPlatform | (string & {});
export type AnalyticsDataMode = 'live' | 'partial' | 'not_connected';

export interface KpiMetricValue {
  value: number;
  previous: number;
  delta_pct: number;
}

export interface NullableCurrencyKpiValue {
  value: number | null;
  previous: number | null;
  delta_pct: number;
}

export interface ConnectedSourceStatus {
  connected: boolean;
  status: string;
  account_name?: string | null;
  account_id?: string | null;
  scopes?: string[];
  error?: string | null;
  note?: string | null;
}

export interface SchedulerTelemetrySummary {
  found: boolean;
  total_logged_uploads: number;
  last_upload_date?: string | null;
  platforms_active?: string[];
}

export interface TotalDailyPoint {
  date: string;
  label: string;
  total_views: number;
  youtube_views: number;
  instagram_views: number;
  facebook_views: number;
  total_reach: number;
  youtube_reach: number;
  instagram_reach: number;
  facebook_reach: number;
  total_watch_hours: number;
  youtube_watch_hours: number;
  instagram_watch_hours: number;
  facebook_watch_hours: number;
  total_interactions: number;
  youtube_interactions: number;
  instagram_interactions: number;
  facebook_interactions: number;
  total_followers_gained: number;
  youtube_subs_gained: number;
  instagram_followers_gained: number;
  facebook_followers_gained: number;
}

export interface PlatformShareCard {
  platform: string;
  label: string;
  views: number;
  views_share_pct: number;
  reach: number;
  watch_time_hours: number;
  interactions: number;
  followers_total: number;
  followers_gained: number;
  engagement_rate_pct: number;
  avg_watch_seconds: number;
  hook_hold_pct: number;
  shares_per_1k: number;
  estimated_revenue_usd: number | null;
}

export interface SourceChannelAttribution {
  channel_name: string;
  channel_id: string;
  handle: string | null;
  clips_published: number;
  total_views: number;
  youtube_views: number;
  instagram_views: number;
  facebook_views: number;
  avg_score: number;
  avg_retention_pct: number;
  engagement_rate_pct: number;
  best_platform: SocialPlatform;
}

export interface SlotPerformanceMetric {
  slot_time: string;
  pool: 'Cclips' | 'Pclips' | 'Mixed';
  uploads: number;
  avg_views: number;
  avg_hook_pct: number;
  avg_shares: number;
}

export interface CrossPlatformClipMetric {
  clip_id: string;
  title: string;
  description?: string;
  visibility?: 'public' | 'unlisted' | 'private';
  playlists?: string[];
  source_channel: string;
  published_at: string;
  duration_seconds: number;
  upload_slot: string;
  source_pool: 'Cclips' | 'Pclips';
  facecam_layout: string;
  subtitle_font: string;
  total_views: number;
  total_reach: number;
  total_interactions: number;
  best_platform: SocialPlatform;
  youtube: {
    views: number;
    engaged_views: number;
    watch_time_hours: number;
    avg_view_duration_sec: number;
    avg_pct_viewed: number;
    viewed_pct: number;
    swiped_away_pct: number;
    impressions: number;
    ctr_pct: number;
    likes: number;
    dislikes?: number;
    comments: number;
    shares: number;
    subs_gained: number;
    remixes: number;
    retention_curve: number[];
  };
  instagram: {
    views: number;
    initial_plays: number;
    replays: number;
    reach: number;
    accounts_engaged: number;
    followers_pct: number;
    non_followers_pct: number;
    avg_watch_sec: number;
    watch_time_hours: number;
    skip_rate_pct: number;
    likes: number;
    comments: number;
    shares: number;
    saves: number;
    profile_visits: number;
    follows_from_reel: number;
  };
  facebook: {
    views: number;
    three_sec_views: number;
    one_min_views: number;
    reach: number;
    followers_reach_pct: number;
    non_followers_reach_pct: number;
    avg_watch_sec: number;
    minutes_viewed: number;
    reactions: {
      like: number;
      love: number;
      haha: number;
      wow: number;
      sad: number;
      angry: number;
    };
    comments: number;
    shares: number;
    saves: number;
    net_follows: number;
    est_earnings_usd: number | null;
  };
}

export interface TotalAnalyticsData {
  kpis: {
    views: KpiMetricValue;
    reach: KpiMetricValue;
    watch_time_hours: KpiMetricValue;
    interactions: KpiMetricValue;
    followers_gained: KpiMetricValue;
    engagement_rate_pct: KpiMetricValue;
    estimated_revenue_usd: NullableCurrencyKpiValue;
  };
  daily_series: TotalDailyPoint[];
  platform_share: PlatformShareCard[];
  source_channels: SourceChannelAttribution[];
  slot_performance: SlotPerformanceMetric[];
  top_clips: CrossPlatformClipMetric[];
}

export interface YouTubeDailyPoint {
  date: string;
  label: string;
  views: number;
  typical_low: number;
  typical_high: number;
  watch_time_hours: number;
  subscribers_net: number;
  estimated_revenue_usd: number;
  impressions: number;
  ctr_pct: number;
  engaged_views: number;
  uploads_count: number;
}

export interface YouTubeStudioData {
  channel_summary: {
    subscriber_count: number;
    total_channel_views: number;
    video_count: number;
  };
  kpis: {
    views: KpiMetricValue & { typical_low: number; typical_high: number };
    watch_time_hours: KpiMetricValue & { typical_low: number; typical_high: number };
    subscribers_gained: KpiMetricValue & {
      gained: number;
      lost: number;
      typical_low: number;
      typical_high: number;
    };
    estimated_revenue_usd: NullableCurrencyKpiValue & {
      rpm_usd: number | null;
      cpm_usd: number | null;
    };
    impressions: KpiMetricValue;
    ctr_pct: KpiMetricValue;
  };
  daily_series: YouTubeDailyPoint[];
  realtime: {
    live_subscribers: number;
    views_48h_total: number;
    views_60m_total: number;
    hourly_48h: Array<{ hour_label: string; views: number }>;
    minute_60m: Array<{ minute_label: string; views: number }>;
    top_48h_content: Array<{
      clip_id: string;
      title: string;
      views_48h: number;
      views_60m: number;
      duration_seconds: number;
    }>;
  };
  shorts_metrics: {
    shown_in_feed: number;
    viewed_pct: number;
    swiped_away_pct: number;
    engaged_views: number;
    avg_view_duration_sec: number;
    avg_percentage_viewed: number;
    likes: number;
    dislikes: number;
    like_vs_dislike_pct: number;
    comments: number;
    shares: number;
    remixes: number;
  };
  reach_funnel: {
    impressions: number;
    ctr_pct: number;
    views_from_impressions: number;
    engaged_views: number;
    unique_viewers: number;
    avg_views_per_viewer: number;
  };
  traffic_sources: Array<{
    source: string;
    views: number;
    share_pct: number;
    avg_duration_sec: number;
  }>;
  search_terms: Array<{
    term: string;
    views: number;
    share_pct: number;
  }>;
  external_sources?: Array<{ app: string; views: number; share_pct: number }>;
  playlists_featuring?: Array<{ title: string; views: number; share_pct: number }>;
  content_suggesting?: Array<{ title: string; views: number; share_pct: number }>;
  subscriber_notifications?: {
    bell_enabled_pct: number;
    notification_ctr_pct: number;
    views_from_notifications: number;
  };
  top_remixed?: Array<{
    clip_id: string;
    title: string;
    remixes: number;
    views_from_remixes: number;
  }>;
  device_types?: Array<{
    device: string;
    watch_time_pct: number;
    views: number;
  }>;
  comments?: Array<{
    id: string;
    author: string;
    video_title: string;
    text: string;
    published_at: string;
    likes: number;
    responded: boolean;
  }>;
  retention_curve: Array<{
    pct_progress: number;
    retention_pct: number;
    typical_low: number;
    typical_high: number;
  }>;
  retention_highlights: {
    intro_3s_pct: number;
    top_moment_pct: number;
    top_moment_label: string;
    drop_point_pct: number;
  };
  audience: {
    unique_viewers: number;
    returning_viewers: number;
    new_viewers: number;
    returning_vs_new_series: Array<{ label: string; returning: number; new_viewers: number }>;
    watch_time_subscription: { subscribed_pct: number; not_subscribed_pct: number };
    watch_behavior_tiers?: Array<{
      tier: string;
      pct: number;
      description: string;
    }>;
    what_audience_watches?: Array<{
      title: string;
      channel: string;
      format: string;
      affinity: string;
    }>;
    channels_audience_watches?: Array<{
      channel_name: string;
      handle: string;
      overlap_pct: number;
    }>;
    active_hours_heatmap: number[][];
    peak_window_label: string;
    age_groups: Array<{ bracket: string; pct: number }>;
    gender: Array<{ label: string; pct: number }>;
    top_geographies: Array<{
      country: string;
      code: string;
      views_pct: number;
      watch_time_pct: number;
    }>;
    subtitle_languages: Array<{ language: string; pct: number }>;
  };
  research_trends: Array<{
    topic: string;
    niche_tag: string;
    search_volume: 'High' | 'Medium';
    growth_label: string;
    opportunity_note: string;
  }>;
  revenue: {
    monetization_enabled: boolean;
    estimated_revenue_usd: number | null;
    shorts_feed_ads_usd: number | null;
    youtube_premium_usd: number | null;
    watch_page_ads_usd: number | null;
    fan_funding_usd: number | null;
    rpm_usd: number | null;
    playback_cpm_usd: number | null;
    ypp_progress: {
      subscribers_current: number;
      subscribers_target: number;
      shorts_views_90d: number;
      shorts_views_target: number;
    };
  };
  content_breakdown: {
    all: { count: number; views: number; watch_time_hours: number; subs_gained: number };
    shorts: { count: number; views: number; watch_time_hours: number; subs_gained: number };
    videos: { count: number; views: number; watch_time_hours: number; subs_gained: number };
  };
}

export interface InstagramDailyPoint {
  date: string;
  label: string;
  views: number;
  reach: number;
  accounts_engaged: number;
  follows: number;
  unfollows: number;
  net_follows: number;
  profile_visits: number;
}

export interface InstagramInsightsData {
  profile_summary: {
    username: string;
    followers_count: number;
    media_count: number;
  };
  kpis: {
    views: KpiMetricValue;
    accounts_reached: KpiMetricValue;
    accounts_engaged: KpiMetricValue;
    profile_activity: KpiMetricValue & {
      profile_visits: number;
      external_link_taps: number;
    };
    followers_gained: KpiMetricValue & {
      follows: number;
      unfollows: number;
    };
  };
  daily_series: InstagramDailyPoint[];
  reach_split: {
    followers_pct: number;
    non_followers_pct: number;
    views_followers_pct: number;
    views_non_followers_pct: number;
  };
  placement_breakdown: Array<{ placement: string; views: number; share_pct: number }>;
  reels_metrics: {
    initial_plays: number;
    replays: number;
    total_views: number;
    avg_watch_time_sec: number;
    total_watch_time_hours: number;
    reels_skip_rate_pct: number;
    likes: number;
    comments: number;
    shares_sends: number;
    saves: number;
    sends_per_reach_pct: number;
    saves_per_reach_pct: number;
  };
  profile_funnel: {
    accounts_reached: number;
    profile_visits: number;
    external_link_taps: number;
    follows_from_content: number;
  };
  audience: {
    total_followers: number;
    top_cities: Array<{ name: string; pct: number }>;
    top_countries: Array<{ name: string; code: string; pct: number }>;
    age_ranges: Array<{ bracket: string; all_pct: number; men_pct: number; women_pct: number }>;
    gender: Array<{ label: string; pct: number }>;
    active_hours_by_day: Record<string, number[]>;
  };
}

export interface FacebookDailyPoint {
  date: string;
  label: string;
  views: number;
  three_sec_views: number;
  reach: number;
  interactions: number;
  net_follows: number;
}

export interface FacebookInsightsData {
  page_summary: {
    page_name: string;
    followers_count: number;
    page_likes: number;
  };
  kpis: {
    views: KpiMetricValue;
    reach: KpiMetricValue;
    three_sec_views: KpiMetricValue & { rate_pct: number };
    one_min_views: KpiMetricValue;
    content_interactions: KpiMetricValue;
    net_follows: KpiMetricValue & { follows: number; unfollows: number };
    link_clicks: KpiMetricValue;
  };
  daily_series: FacebookDailyPoint[];
  distribution: {
    followers_views_pct: number;
    non_followers_views_pct: number;
    organic_reach_pct: number;
    recommended_reels_pct: number;
    rewatch_ratio: number;
  };
  reactions_breakdown: {
    like: number;
    love: number;
    haha: number;
    wow: number;
    sad: number;
    angry: number;
    comments: number;
    shares: number;
    saves: number;
  };
  reels_metrics: {
    total_views: number;
    three_sec_views: number;
    three_sec_rate_pct: number;
    one_min_views: number;
    minutes_viewed: number;
    avg_watch_time_sec: number;
    share_rate_pct: number;
    like_rate_pct: number;
    comment_rate_pct: number;
  };
  audience: {
    age_gender: Array<{ bracket: string; men_pct: number; women_pct: number; total_pct: number }>;
    top_cities: Array<{ name: string; pct: number }>;
    top_countries: Array<{ name: string; code: string; pct: number }>;
    active_hours_heatmap: number[][];
  };
  monetization: {
    estimated_earnings_usd: number | null;
    ads_on_reels_usd: number | null;
    in_stream_ads_usd: number | null;
    stars_usd: number | null;
    bonus_usd: number | null;
    eligibility: {
      followers_current: number;
      followers_target: number;
      minutes_viewed_60d: number;
      minutes_target: number;
      active_videos: number;
      active_videos_target: number;
    };
  };
}

export interface CustomPlatformDailyPoint {
  date: string;
  label: string;
  views: number;
  interactions: number;
}

export interface CustomPlatformAnalyticsData {
  id: string;
  name: string;
  accent_color?: string;
  connected: boolean;
  status: string;
  error?: string | null;
  endpoint_url?: string;
  metrics_map?: {
    views_path: string;
    likes_path: string;
    comments_path: string;
    shares_path: string;
    followers_path: string;
  };
  followers_gained?: number;
  kpis: {
    views: KpiMetricValue;
    likes: KpiMetricValue;
    comments: KpiMetricValue;
    shares: KpiMetricValue;
    followers: KpiMetricValue;
    interactions: KpiMetricValue;
  };
  daily_series: CustomPlatformDailyPoint[];
}

export interface AnalyticsSnapshot {
  schema_version: string;
  mode?: AnalyticsDataMode;
  updated_at?: string;
  generated_at: string;
  date_range: AnalyticsDateRange;
  days: number;
  data_mode: AnalyticsDataMode;
  brand_name: string;
  notes?: string[];
  connected_sources: Record<string, ConnectedSourceStatus>;
  scheduler_state: SchedulerTelemetrySummary;
  total: TotalAnalyticsData;
  youtube: YouTubeStudioData;
  instagram: InstagramInsightsData;
  facebook: FacebookInsightsData;
  custom_platforms?: CustomPlatformAnalyticsData[];
}
