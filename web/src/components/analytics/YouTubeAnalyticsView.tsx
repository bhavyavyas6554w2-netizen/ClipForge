import { useMemo, useState } from 'react';
import {
  Activity,
  Award,
  Bell,
  Clock,
  DollarSign,
  ExternalLink,
  Eye,
  Flame,
  Globe,
  ListVideo,
  MessageSquare,
  Monitor,
  Radio,
  Repeat,
  Search,
  Share2,
  SlidersHorizontal,
  Smartphone,
  Sparkles,
  Tablet,
  ThumbsUp,
  TrendingUp,
  Tv,
  Users,
} from 'lucide-react';
import {
  formatCompactNumber,
  formatCurrencyUsd,
  formatDurationSec,
  formatPlatformStatusLabel,
  formatWholeNumber,
} from '../../utils/analyticsSnapshot';
import type { AnalyticsSnapshot, CrossPlatformClipMetric } from '../../types/analytics';
import { captureOriginRect, type ModalOriginRect } from '../../utils/motion';
import { CircularSelectButton } from '../ui/CircularSelectButton';
import { TactileButton } from '../ui/MotionPrimitives';
import { SegmentedControl } from '../ui/SegmentedControl';
import { FrostedModal, StudioCard } from '../ui/StudioControls';
import { YouTubeBrandIcon } from './PlatformIcons';
import {
  ActivityHeatmapGrid,
  DonutBreakdownChart,
  HorizontalRatioBar,
  KpiStatCard,
  MicroBarHistogram,
  RetentionCurveChart,
  TimeSeriesAreaChart,
} from './charts/AnalyticsCharts';

type YtStudioTab =
  | 'overview'
  | 'content'
  | 'reach'
  | 'engagement'
  | 'audience'
  | 'comments'
  | 'research'
  | 'revenue';

type YtOverviewMetric = 'views' | 'watch_time' | 'subscribers' | 'revenue';
type YtReachMetric = 'views' | 'unique_viewers' | 'impressions';
type YtEngageMetric = 'engaged_views' | 'avg_duration' | 'likes' | 'shares';
type YtAudienceMetric = 'unique_viewers' | 'subscribers';
type YtContentFilter = 'all' | 'shorts' | 'videos' | 'live' | 'playlists';
type RealtimeWindow = '48h' | '60m';
type AdvancedDimension = 'content' | 'traffic' | 'geography' | 'device' | 'subscription';

export function YouTubeAnalyticsView({
  snapshot,
  onSelectClip,
}: {
  snapshot: AnalyticsSnapshot;
  onSelectClip: (clip: CrossPlatformClipMetric, originRect?: ModalOriginRect | null) => void;
}) {
  const { youtube, total } = snapshot;
  const conn = snapshot.connected_sources.youtube;
  const [subTab, setSubTab] = useState<YtStudioTab>('overview');
  const [overviewMetric, setOverviewMetric] = useState<YtOverviewMetric>('views');
  const [reachMetric, setReachMetric] = useState<YtReachMetric>('views');
  const [engageMetric, setEngageMetric] = useState<YtEngageMetric>('engaged_views');
  const [audienceMetric, setAudienceMetric] = useState<YtAudienceMetric>('unique_viewers');
  const [contentFilter, setContentFilter] = useState<YtContentFilter>('shorts');
  const [contentSearch, setContentSearch] = useState('');
  const [realtimeWindow, setRealtimeWindow] = useState<RealtimeWindow>('48h');
  const [showTypicalBand, setShowTypicalBand] = useState(true);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [advancedOrigin, setAdvancedOrigin] = useState<ModalOriginRect | null>(null);
  const [advDimension, setAdvDimension] = useState<AdvancedDimension>('content');
  const [commentFilter, setCommentFilter] = useState<'all' | 'unresponded'>('all');
  const [commentSearch, setCommentSearch] = useState('');

  const overviewChart = useMemo(() => {
    const labels = youtube.daily_series.map((d) => d.label);
    const uploads = youtube.daily_series.map((d) => d.uploads_count);
    if (overviewMetric === 'watch_time') {
      return {
        labels,
        uploads,
        formatter: (v: number) => `${v.toFixed(1)} hrs`,
        series: [
          {
            id: 'yt-wt',
            label: 'Watch time (hours)',
            color: 'var(--cf-primary)',
            values: youtube.daily_series.map((d) => d.watch_time_hours),
            area: true,
          },
        ],
        typicalBand: undefined,
      };
    }
    if (overviewMetric === 'subscribers') {
      return {
        labels,
        uploads,
        formatter: formatWholeNumber,
        series: [
          {
            id: 'yt-subs',
            label: 'Net Subscribers',
            color: 'var(--cf-primary)',
            values: youtube.daily_series.map((d) => d.subscribers_net),
            area: true,
          },
        ],
        typicalBand: undefined,
      };
    }
    if (overviewMetric === 'revenue') {
      return {
        labels,
        uploads,
        formatter: formatCurrencyUsd,
        series: [
          {
            id: 'yt-rev',
            label: 'Estimated Revenue (USD)',
            color: 'var(--cf-primary)',
            values: youtube.daily_series.map((d) => d.estimated_revenue_usd),
            area: true,
          },
        ],
        typicalBand: undefined,
      };
    }
    return {
      labels,
      uploads,
      formatter: formatCompactNumber,
      series: [
        {
          id: 'yt-views',
          label: 'Views',
          color: 'var(--cf-primary)',
          values: youtube.daily_series.map((d) => d.views),
          area: true,
        },
      ],
      typicalBand: showTypicalBand
        ? {
            low: youtube.daily_series.map((d) => d.typical_low),
            high: youtube.daily_series.map((d) => d.typical_high),
          }
        : undefined,
    };
  }, [overviewMetric, showTypicalBand, youtube.daily_series]);

  const reachChart = useMemo(() => {
    const labels = youtube.daily_series.map((d) => d.label);
    if (reachMetric === 'impressions') {
      return {
        labels,
        series: [
          {
            id: 'yt-impr',
            label: 'Impressions',
            color: 'var(--cf-primary)',
            values: youtube.daily_series.map((d) => d.impressions),
            area: true,
          },
        ],
      };
    }
    if (reachMetric === 'unique_viewers') {
      return {
        labels: [] as string[],
        series: [],
        unavailableNote:
          'Daily unique viewer history is not reported by YouTube Data API summary (period total shown above).',
      };
    }
    return {
      labels,
      series: [
        {
          id: 'yt-reach-v',
          label: 'Views',
          color: 'var(--cf-primary)',
          values: youtube.daily_series.map((d) => d.views),
          area: true,
        },
      ],
    };
  }, [reachMetric, youtube.daily_series]);

  const engageChart = useMemo(() => {
    const labels = youtube.daily_series.map((d) => d.label);
    if (engageMetric === 'avg_duration') {
      return {
        labels: [] as string[],
        formatter: (v: number) => formatDurationSec(v),
        series: [],
        unavailableNote:
          'Daily average view duration series is unavailable in YouTube summary snapshots (period average shown above).',
      };
    }
    if (engageMetric === 'likes') {
      return {
        labels: [] as string[],
        formatter: formatCompactNumber,
        series: [],
        unavailableNote:
          'Daily likes series is unavailable in YouTube summary snapshots (period total shown above).',
      };
    }
    if (engageMetric === 'shares') {
      return {
        labels: [] as string[],
        formatter: formatCompactNumber,
        series: [],
        unavailableNote:
          'Daily shares series is unavailable in YouTube summary snapshots (period total shown above).',
      };
    }
    return {
      labels,
      formatter: formatCompactNumber,
      series: [
        {
          id: 'yt-eng',
          label: 'Engaged views',
          color: 'var(--cf-primary)',
          values: youtube.daily_series.map((d) => d.engaged_views),
          area: true,
        },
      ],
    };
  }, [engageMetric, youtube.daily_series]);

  const filteredContentClips = useMemo(() => {
    const q = contentSearch.trim().toLowerCase();
    return total.top_clips.filter((c) => {
      if (contentFilter === 'videos' || contentFilter === 'live') return false;
      if (!q) return true;
      return (
        c.title.toLowerCase().includes(q) ||
        c.source_channel.toLowerCase().includes(q) ||
        (c.description ?? '').toLowerCase().includes(q)
      );
    });
  }, [contentFilter, contentSearch, total.top_clips]);

  const filteredComments = useMemo(() => {
    const list = youtube.comments ?? [];
    const q = commentSearch.trim().toLowerCase();
    return list.filter((c) => {
      if (commentFilter === 'unresponded' && c.responded) return false;
      if (!q) return true;
      return (
        c.text.toLowerCase().includes(q) ||
        c.author.toLowerCase().includes(q) ||
        c.video_title.toLowerCase().includes(q)
      );
    });
  }, [commentFilter, commentSearch, youtube.comments]);

  const externalSources = youtube.external_sources ?? [];
  const playlistsFeaturing = youtube.playlists_featuring ?? [];
  const contentSuggesting = youtube.content_suggesting ?? [];
  const notif = youtube.subscriber_notifications ?? {
    bell_enabled_pct: 0,
    notification_ctr_pct: 0,
    views_from_notifications: 0,
  };
  const topRemixed = youtube.top_remixed ?? [];
  const deviceTypes = youtube.device_types ?? [];
  const watchBehaviorTiers = youtube.audience.watch_behavior_tiers ?? [];
  const whatAudienceWatches = youtube.audience.what_audience_watches ?? [];
  const channelsAudienceWatches = youtube.audience.channels_audience_watches ?? [];

  const deviceIcon = (name: string) => {
    const low = name.toLowerCase();
    if (low.includes('mobile')) return <Smartphone className="h-3.5 w-3.5 text-foreground" />;
    if (low.includes('computer')) return <Monitor className="h-3.5 w-3.5 text-foreground" />;
    if (low.includes('tv')) return <Tv className="h-3.5 w-3.5 text-foreground" />;
    return <Tablet className="h-3.5 w-3.5 text-foreground" />;
  };

  return (
    <div className="cf-enter-up space-y-5" data-testid="analytics-view-youtube">
      {/* YouTube Studio Header + Exact Tabs + Advanced Mode */}
      <div className="cf-glass-panel flex flex-col justify-between gap-4 rounded-3xl p-4 sm:p-5">
        <div className="flex flex-col justify-between gap-3 md:flex-row md:items-center">
          <div className="flex items-center gap-3.5">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-border bg-accent text-foreground">
              <YouTubeBrandIcon className="h-5 w-5" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-bold text-foreground">
                  YouTube Studio — {conn?.account_name || 'Not Connected'}
                </h2>
                <span className="rounded-full border border-border bg-accent px-2.5 py-0.5 font-mono text-[10px] font-medium text-[var(--cf-text-secondary)]">
                  {formatPlatformStatusLabel(conn)}
                </span>
                <span className="rounded-full border border-border bg-accent px-2.5 py-0.5 font-mono text-[10px] font-medium text-[var(--cf-text-secondary)]">
                  {formatCompactNumber(youtube.channel_summary.subscriber_count)} subscribers
                </span>
                <span className="rounded-full border border-border bg-accent px-2.5 py-0.5 font-mono text-[10px] font-medium text-[var(--cf-text-secondary)]">
                  {youtube.channel_summary.video_count} videos
                </span>
              </div>
              <p className="mt-0.5 text-xs text-muted-foreground">
                Full YouTube Studio parity: Overview, Content Library, Reach, Engagement, Audience, Comments, Research &amp; Revenue.
              </p>
            </div>
          </div>

          <TactileButton
            type="button"
            spotlight
            onClick={(e) => {
              setAdvancedOrigin(captureOriginRect(e.currentTarget));
              setAdvancedOpen(true);
            }}
            data-testid="yt-advanced-mode-btn"
            className="inline-flex cursor-pointer items-center gap-1.5 self-start rounded-full border border-border bg-accent px-3.5 py-1.5 text-xs font-semibold text-foreground transition-colors hover:border-[var(--cf-outline-strong)] hover:bg-[var(--cf-surface-elevated)] md:self-auto"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            Advanced Mode
          </TactileButton>
        </div>

        <div className="border-t border-border/60 pt-3">
          <SegmentedControl<YtStudioTab>
            kind="tabs"
            size="sm"
            aria-label="YouTube Studio Tabs"
            value={subTab}
            onChange={setSubTab}
            options={[
              { value: 'overview', label: 'Overview' },
              { value: 'content', label: 'Content', count: total.top_clips.length },
              { value: 'reach', label: 'Reach' },
              { value: 'engagement', label: 'Engagement' },
              { value: 'audience', label: 'Audience' },
              { value: 'comments', label: 'Comments', count: (youtube.comments ?? []).length },
              { value: 'research', label: 'Research' },
              { value: 'revenue', label: 'Revenue' },
            ]}
          />
        </div>
      </div>

      {/* 1. OVERVIEW TAB (Matches Video 3 00:14-00:20 & 00:53-00:57) */}
      {subTab === 'overview' && (
        <div className="cf-enter-up space-y-5">
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
            {/* Key Metrics 4-card Switcher + Main Area Chart */}
            <div className="space-y-4 xl:col-span-8">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <KpiStatCard
                  title="Views"
                  valueText={formatCompactNumber(youtube.kpis.views.value)}
                  deltaPct={youtube.kpis.views.delta_pct}
                  subtitle="vs prev period"
                  active={overviewMetric === 'views'}
                  onClick={() => setOverviewMetric('views')}
                  icon={<Eye className="h-3.5 w-3.5" />}
                />
                <KpiStatCard
                  title="Watch time (hours)"
                  valueText={`${formatCompactNumber(youtube.kpis.watch_time_hours.value)}`}
                  deltaPct={youtube.kpis.watch_time_hours.delta_pct}
                  subtitle="hours"
                  active={overviewMetric === 'watch_time'}
                  onClick={() => setOverviewMetric('watch_time')}
                  icon={<Clock className="h-3.5 w-3.5" />}
                />
                <KpiStatCard
                  title="Subscribers"
                  valueText={`${youtube.kpis.subscribers_gained.value > 0 ? '+' : ''}${formatCompactNumber(youtube.kpis.subscribers_gained.value)}`}
                  deltaPct={youtube.kpis.subscribers_gained.delta_pct}
                  subtitle={`+${youtube.kpis.subscribers_gained.gained} / -${youtube.kpis.subscribers_gained.lost}`}
                  active={overviewMetric === 'subscribers'}
                  onClick={() => setOverviewMetric('subscribers')}
                  icon={<Users className="h-3.5 w-3.5" />}
                />
                <KpiStatCard
                  title="Estimated revenue"
                  valueText={formatCurrencyUsd(youtube.kpis.estimated_revenue_usd.value)}
                  deltaPct={youtube.kpis.estimated_revenue_usd.delta_pct}
                  subtitle={`RPM ${formatCurrencyUsd(youtube.kpis.estimated_revenue_usd.rpm_usd)}`}
                  active={overviewMetric === 'revenue'}
                  onClick={() => setOverviewMetric('revenue')}
                  icon={<DollarSign className="h-3.5 w-3.5" />}
                />
              </div>

              <StudioCard
                title={`Key metrics — ${
                  overviewMetric === 'views'
                    ? 'Views'
                    : overviewMetric === 'watch_time'
                      ? 'Watch time (hours)'
                      : overviewMetric === 'subscribers'
                        ? 'Subscribers'
                        : 'Estimated revenue'
                }`}
                description="YouTube Studio performance curve with shaded Typical performance range & publish markers."
                rightSlot={
                  overviewMetric === 'views' ? (
                    <CircularSelectButton
                      selected={showTypicalBand}
                      onClick={() => setShowTypicalBand((v) => !v)}
                      className={`cursor-pointer rounded-full border px-3 py-1 text-[11px] font-medium transition-[border-color,box-shadow,color] duration-200 ${
                        showTypicalBand
                          ? 'border-[var(--cf-outline-strong)] font-semibold text-primary-foreground'
                          : 'border-border bg-accent text-muted-foreground hover:text-foreground'
                      }`}
                    >
                      Typical performance: {showTypicalBand ? 'On' : 'Off'}
                    </CircularSelectButton>
                  ) : undefined
                }
              >
                <TimeSeriesAreaChart
                  labels={overviewChart.labels}
                  series={overviewChart.series}
                  typicalBand={overviewChart.typicalBand}
                  uploadDots={overviewChart.uploads}
                  valueFormatter={overviewChart.formatter}
                  height={255}
                />
              </StudioCard>
            </div>

            {/* Right Sidebar: Realtime (48h / 60m) + How Viewers Found Shorts */}
            <StudioCard
              className="xl:col-span-4"
              title="Realtime"
              description="Updating live across channel & Shorts"
              rightSlot={
                <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-accent px-2.5 py-0.5 text-[11px] font-medium text-foreground">
                  <Radio className={`h-3 w-3 ${conn?.connected ? 'animate-pulse' : ''}`} />
                  {formatPlatformStatusLabel(conn)}
                </span>
              }
            >
              <div className="space-y-4">
                <div className="cf-recessed-surface flex items-center justify-between rounded-2xl p-3.5">
                  <div>
                    <div className="text-lg font-bold text-foreground tabular-nums">
                      {formatWholeNumber(youtube.realtime.live_subscribers)}
                    </div>
                    <div className="text-[11px] text-muted-foreground">Subscribers • See live count</div>
                  </div>
                  <span className="rounded-full border border-border bg-accent px-2.5 py-1 font-mono text-[11px] font-semibold text-foreground tabular-nums">
                    +{youtube.kpis.subscribers_gained.value}
                  </span>
                </div>

                <div className="cf-recessed-surface space-y-2.5 rounded-2xl p-3.5">
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="text-lg font-bold text-foreground tabular-nums">
                        {formatWholeNumber(
                          realtimeWindow === '48h'
                            ? youtube.realtime.views_48h_total
                            : youtube.realtime.views_60m_total,
                        )}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        Views · {realtimeWindow === '48h' ? 'Last 48 hours' : 'Last 60 minutes'}
                      </div>
                    </div>
                    <SegmentedControl<RealtimeWindow>
                      size="sm"
                      aria-label="Realtime window"
                      value={realtimeWindow}
                      onChange={setRealtimeWindow}
                      options={[
                        { value: '48h', label: '48h' },
                        { value: '60m', label: '60m' },
                      ]}
                    />
                  </div>

                  <MicroBarHistogram
                    barColor="var(--cf-primary)"
                    height={86}
                    items={
                      realtimeWindow === '48h'
                        ? youtube.realtime.hourly_48h.map((h) => ({
                            label: h.hour_label,
                            value: h.views,
                          }))
                        : youtube.realtime.minute_60m.map((m) => ({
                            label: m.minute_label,
                            value: m.views,
                          }))
                    }
                  />
                </div>

                <div className="space-y-2.5">
                  <div className="flex items-center justify-between text-xs font-semibold text-foreground">
                    <span>How viewers found your Shorts</span>
                    <span className="text-[11px] font-normal text-muted-foreground">48h</span>
                  </div>
                  {youtube.traffic_sources.slice(0, 3).map((src) => (
                    <div key={src.source} className="space-y-1.5">
                      <div className="flex justify-between text-[11px]">
                        <span className="text-[var(--cf-text-secondary)]">{src.source}</span>
                        <span className="font-mono font-medium text-foreground tabular-nums">{src.share_pct}%</span>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                        <div
                          className="h-full rounded-full bg-primary transition-all"
                          style={{ width: `${src.share_pct}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </StudioCard>
          </div>

          {/* Inline Overview Engagement & Audience Summaries */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
            <StudioCard
              title="Audience retention"
              description="Overview mini retention curve"
              rightSlot={
                <button
                  type="button"
                  onClick={() => setSubTab('engagement')}
                  className="cursor-pointer text-[11px] font-semibold text-foreground hover:underline"
                >
                  See Engagement →
                </button>
              }
            >
              <RetentionCurveChart points={youtube.retention_curve} accentColor="var(--cf-primary)" />
            </StudioCard>

            <StudioCard
              title="How viewers engaged"
              description="Stayed to watch vs. Swiped away"
              badge={`${youtube.shorts_metrics.viewed_pct}% stayed`}
              rightSlot={
                <button
                  type="button"
                  onClick={() => setSubTab('engagement')}
                  className="cursor-pointer text-[11px] font-semibold text-foreground hover:underline"
                >
                  Details →
                </button>
              }
            >
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div className="cf-recessed-surface rounded-2xl p-3">
                    <div className="text-lg font-bold text-foreground tabular-nums">
                      {youtube.shorts_metrics.viewed_pct}%
                    </div>
                    <div className="text-[11px] text-muted-foreground">Stayed to watch</div>
                  </div>
                  <div className="cf-recessed-surface rounded-2xl p-3">
                    <div className="text-lg font-bold text-[var(--cf-text-secondary)] tabular-nums">
                      {youtube.shorts_metrics.swiped_away_pct}%
                    </div>
                    <div className="text-[11px] text-muted-foreground">Swiped away</div>
                  </div>
                </div>
                <HorizontalRatioBar
                  heightClass="h-3.5"
                  items={[
                    {
                      label: 'Stayed to watch',
                      pct: youtube.shorts_metrics.viewed_pct,
                      color: 'var(--cf-primary)',
                    },
                    {
                      label: 'Swiped away',
                      pct: youtube.shorts_metrics.swiped_away_pct,
                      color: 'var(--cf-outline-strong)',
                    },
                  ]}
                />
              </div>
            </StudioCard>

            <StudioCard
              title="Audience & Likes Snapshot"
              description="Watch behavior, demographics & likes"
              rightSlot={
                <button
                  type="button"
                  onClick={() => setSubTab('audience')}
                  className="cursor-pointer text-[11px] font-semibold text-foreground hover:underline"
                >
                  See Audience →
                </button>
              }
            >
              <div className="space-y-3 text-xs">
                <div className="cf-recessed-surface flex items-center justify-between rounded-2xl px-3.5 py-2.5">
                  <span className="text-[var(--cf-text-secondary)]">Likes (vs Dislikes)</span>
                  <span className="font-mono font-bold text-foreground tabular-nums">
                    {formatCompactNumber(youtube.shorts_metrics.likes)} ({youtube.shorts_metrics.like_vs_dislike_pct}%)
                  </span>
                </div>
                <div className="cf-recessed-surface flex items-center justify-between rounded-2xl px-3.5 py-2.5">
                  <span className="text-[var(--cf-text-secondary)]">Top Age Group</span>
                  <span className="font-mono font-bold text-foreground tabular-nums">
                    {youtube.audience.age_groups.length > 0
                      ? `${youtube.audience.age_groups[0].bracket} (${youtube.audience.age_groups[0].pct}%)`
                      : '—'}
                  </span>
                </div>
                <div className="cf-recessed-surface flex items-center justify-between rounded-2xl px-3.5 py-2.5">
                  <span className="text-[var(--cf-text-secondary)]">Top Geography</span>
                  <span className="font-mono font-bold text-foreground tabular-nums">
                    {youtube.audience.top_geographies.length > 0
                      ? `${youtube.audience.top_geographies[0].country} (${youtube.audience.top_geographies[0].views_pct}%)`
                      : '—'}
                  </span>
                </div>
              </div>
            </StudioCard>
          </div>

          {/* Your Top Content in This Period */}
          <StudioCard
            title="Your top content in this period"
            description="Click any Short to open full Video Details, Insights, Retention Curve & Comments."
            badge={`${total.top_clips.length} videos`}
          >
            {total.top_clips.length === 0 ? (
              <div className="cf-recessed-surface flex h-28 items-center justify-center rounded-2xl px-4 text-center text-xs text-muted-foreground">
                No recent YouTube uploads synced yet.
              </div>
            ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[700px] text-left text-xs">
                <thead>
                  <tr className="border-b border-border/70 text-[11px] text-muted-foreground">
                    <th className="pb-2.5 font-medium">Content</th>
                    <th className="pb-2.5 font-medium text-right">Stayed %</th>
                    <th className="pb-2.5 font-medium text-right">Avg View Duration</th>
                    <th className="pb-2.5 font-medium text-right">Avg % Viewed</th>
                    <th className="pb-2.5 font-medium text-right">Impressions / CTR</th>
                    <th className="pb-2.5 font-medium text-right">Watch Time</th>
                    <th className="pb-2.5 font-medium text-right">Views</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40">
                  {total.top_clips.map((clip) => (
                    <tr
                      key={clip.clip_id}
                      onClick={(e) => onSelectClip(clip, captureOriginRect(e.currentTarget))}
                      className="cursor-pointer transition-colors hover:bg-accent/50"
                    >
                      <td className="py-2.5 pr-3">
                        <div className="flex items-center gap-2.5">
                          <span className="cf-recessed-surface flex h-8 w-5 shrink-0 items-center justify-center rounded-md font-mono text-[9px] font-bold text-foreground">
                            9:16
                          </span>
                          <div className="min-w-0">
                            <div className="max-w-[260px] truncate font-semibold text-foreground">
                              {clip.title}
                            </div>
                            <div className="text-[10px] text-muted-foreground">
                              {clip.published_at} • {clip.youtube.likes} likes • {clip.youtube.comments} comments
                            </div>
                          </div>
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono font-semibold text-foreground tabular-nums">
                        {clip.youtube.viewed_pct}%
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                        {formatDurationSec(clip.youtube.avg_view_duration_sec)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono font-medium text-foreground tabular-nums">
                        {clip.youtube.avg_pct_viewed}%
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                        {formatCompactNumber(clip.youtube.impressions)} ({clip.youtube.ctr_pct}%)
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                        {clip.youtube.watch_time_hours} hrs
                      </td>
                      <td className="py-2.5 text-right font-mono font-bold text-foreground tabular-nums">
                        {formatCompactNumber(clip.youtube.views)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            )}
          </StudioCard>
        </div>
      )}

      {/* 2. CONTENT LIBRARY TAB */}
      {subTab === 'content' && (
        <div className="cf-enter-up space-y-5">
          <StudioCard
            title="Channel content"
            description="YouTube Studio Content Library with visibility, date, views, comments, likes ratio & quick Video Insights drill-down."
            badge={`${filteredContentClips.length} items`}
            rightSlot={
              <div className="relative w-full sm:w-auto">
                <Search className="pointer-events-none absolute top-2 left-3 h-3.5 w-3.5 text-muted-foreground" />
                <input
                  type="text"
                  value={contentSearch}
                  onChange={(e) => setContentSearch(e.target.value)}
                  placeholder="Filter content..."
                  aria-label="Filter YouTube content"
                  className="cf-recessed-surface w-full rounded-full py-1.5 pr-3 pl-8 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)] sm:w-48"
                />
              </div>
            }
          >
            <div className="space-y-4">
              <SegmentedControl<YtContentFilter>
                size="sm"
                aria-label="Channel Content Filter"
                value={contentFilter}
                onChange={setContentFilter}
                options={[
                  { value: 'all', label: 'All', count: youtube.content_breakdown.all.count },
                  { value: 'shorts', label: 'Shorts', count: total.top_clips.length },
                  { value: 'videos', label: 'Videos', count: 0 },
                  { value: 'live', label: 'Live', count: 0 },
                  { value: 'playlists', label: 'Playlists', count: playlistsFeaturing.length },
                ]}
              />

              {contentFilter === 'playlists' ? (
                <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                  {playlistsFeaturing.map((pl) => (
                    <div
                      key={pl.title}
                      className="cf-glass-panel rounded-3xl p-4"
                    >
                      <ListVideo className="h-4 w-4 text-foreground" />
                      <div className="mt-2 text-sm font-bold text-foreground">{pl.title}</div>
                      <div className="mt-1 font-mono text-xs text-muted-foreground">
                        {formatCompactNumber(pl.views)} views ({pl.share_pct}% share)
                      </div>
                    </div>
                  ))}
                </div>
              ) : filteredContentClips.length === 0 ? (
                <div className="cf-recessed-surface rounded-2xl border-dashed p-8 text-center text-xs text-muted-foreground">
                  No {contentFilter} found matching current filter.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[780px] text-left text-xs">
                    <thead>
                      <tr className="border-b border-border/70 text-[11px] text-muted-foreground">
                        <th className="pb-2.5 font-medium">Short / Video</th>
                        <th className="pb-2.5 font-medium">Visibility</th>
                        <th className="pb-2.5 font-medium">Restrictions</th>
                        <th className="pb-2.5 font-medium">Date</th>
                        <th className="pb-2.5 font-medium text-right">Views</th>
                        <th className="pb-2.5 font-medium text-right">Comments</th>
                        <th className="pb-2.5 font-medium text-right">Likes (vs. dislikes)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/40">
                      {filteredContentClips.map((clip) => {
                        const dislikes = clip.youtube.dislikes ?? 0;
                        const ratio = (
                          (clip.youtube.likes / Math.max(1, clip.youtube.likes + dislikes)) *
                          100
                        ).toFixed(1);
                        return (
                          <tr
                            key={clip.clip_id}
                            onClick={(e) => onSelectClip(clip, captureOriginRect(e.currentTarget))}
                            className="group cursor-pointer transition-colors hover:bg-accent/50"
                          >
                            <td className="py-3 pr-3">
                              <div className="flex items-start gap-3">
                                <div className="cf-recessed-surface relative flex h-14 w-9 shrink-0 items-center justify-center rounded-xl font-mono text-[9px] font-bold text-foreground">
                                  SHORTS
                                  <span className="absolute right-0.5 bottom-0.5 rounded bg-primary px-1 text-[8px] text-primary-foreground">
                                    {formatDurationSec(clip.duration_seconds)}
                                  </span>
                                </div>
                                <div className="min-w-0">
                                  <div className="max-w-[280px] truncate font-semibold text-foreground">
                                    {clip.title}
                                  </div>
                                  <div className="mt-0.5 max-w-[280px] truncate text-[11px] text-muted-foreground">
                                    {clip.description}
                                  </div>
                                  <div className="mt-1 flex items-center gap-2 opacity-80 group-hover:opacity-100">
                                    <span className="rounded-full border border-border bg-accent px-2 py-0.5 text-[10px] text-foreground">
                                      Details
                                    </span>
                                    <span className="rounded-full border border-border bg-[var(--cf-surface-elevated)] px-2 py-0.5 text-[10px] text-[var(--cf-text-secondary)]">
                                      Insights
                                    </span>
                                  </div>
                                </div>
                              </div>
                            </td>
                            <td className="py-3 pr-3">
                              <span
                                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium capitalize ${
                                  clip.visibility === 'unlisted'
                                    ? 'border-border bg-[var(--cf-surface-elevated)] text-[var(--cf-text-secondary)]'
                                    : 'border-[var(--cf-outline)] bg-accent text-foreground'
                                }`}
                              >
                                <Globe className="h-3 w-3" />
                                {clip.visibility ?? 'public'}
                              </span>
                            </td>
                            <td className="py-3 pr-3 text-muted-foreground">None</td>
                            <td className="py-3 pr-3 font-mono text-[11px] text-[var(--cf-text-secondary)]">
                              {clip.published_at}
                            </td>
                            <td className="py-3 pr-3 text-right font-mono font-bold text-foreground tabular-nums">
                              {formatWholeNumber(clip.youtube.views)}
                            </td>
                            <td className="py-3 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                              {clip.youtube.comments}
                            </td>
                            <td className="py-3 text-right font-mono font-semibold text-foreground tabular-nums">
                              {ratio}% ({formatCompactNumber(clip.youtube.likes)})
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </StudioCard>
        </div>
      )}

      {/* 3. REACH TAB */}
      {subTab === 'reach' && (
        <div className="cf-enter-up space-y-5">
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
            <KpiStatCard
              title="Views"
              valueText={formatCompactNumber(youtube.kpis.views.value)}
              deltaPct={youtube.kpis.views.delta_pct}
              active={reachMetric === 'views'}
              onClick={() => setReachMetric('views')}
              icon={<Eye className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Unique viewers"
              valueText={formatCompactNumber(youtube.reach_funnel.unique_viewers)}
              subtitle={`${youtube.reach_funnel.avg_views_per_viewer}x views/viewer`}
              active={reachMetric === 'unique_viewers'}
              onClick={() => setReachMetric('unique_viewers')}
              icon={<Users className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Impressions"
              valueText={formatCompactNumber(youtube.reach_funnel.impressions)}
              deltaPct={youtube.kpis.impressions.delta_pct}
              active={reachMetric === 'impressions'}
              onClick={() => setReachMetric('impressions')}
              icon={<Sparkles className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Impressions CTR"
              valueText={`${youtube.reach_funnel.ctr_pct}%`}
              deltaPct={youtube.kpis.ctr_pct.delta_pct}
              subtitle="click-through rate"
              icon={<TrendingUp className="h-4 w-4" />}
            />
          </div>

          <StudioCard
            title="Reach Key Metrics Over Time"
            description="Views, Unique viewers, and Impressions trajectory."
          >
            {reachChart.unavailableNote ? (
              <div className="cf-recessed-surface flex h-44 items-center justify-center rounded-2xl px-4 text-center text-xs text-muted-foreground">
                {reachChart.unavailableNote}
              </div>
            ) : (
              <TimeSeriesAreaChart
                labels={reachChart.labels}
                series={reachChart.series}
                height={235}
              />
            )}
          </StudioCard>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            {/* How viewers found this Short */}
            <StudioCard
              className="lg:col-span-6"
              title="How viewers found your Shorts"
              description="Traffic sources driving discovery across YouTube surfaces."
            >
              <div className="space-y-3">
                {youtube.traffic_sources.map((src) => (
                  <div key={src.source} className="space-y-1.5">
                    <div className="flex justify-between text-xs">
                      <span className="text-foreground">{src.source}</span>
                      <span className="font-mono text-[var(--cf-text-secondary)] tabular-nums">
                        {formatCompactNumber(src.views)} ({src.share_pct}%)
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                      <div
                        className="h-full rounded-full bg-primary transition-all"
                        style={{ width: `${src.share_pct}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </StudioCard>

            {/* Subscriber Notifications */}
            <StudioCard
              className="lg:col-span-6"
              title="Subscriber notifications"
              description="Mobile push notifications · Excluding inbox delivery"
              badge={`${notif.notification_ctr_pct}% bell CTR`}
            >
              <div className="flex flex-col gap-5 sm:flex-row sm:items-center">
                <div className="cf-recessed-surface flex h-28 w-24 shrink-0 flex-col items-center justify-center rounded-2xl p-3 text-center">
                  <Bell className="h-7 w-7 text-foreground" />
                  <span className="mt-2 font-mono text-xs font-bold text-foreground">
                    {notif.bell_enabled_pct}%
                  </span>
                  <span className="text-[9px] text-muted-foreground">All Bell</span>
                </div>
                <div className="flex-1 space-y-3 text-xs">
                  <div>
                    <div className="flex justify-between">
                      <span className="text-[var(--cf-text-secondary)]">Turned on YouTube &amp; Bell</span>
                      <span className="font-mono font-semibold text-foreground tabular-nums">
                        {notif.bell_enabled_pct}%
                      </span>
                    </div>
                    <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                      <div
                        className="h-full rounded-full bg-primary transition-all"
                        style={{ width: `${notif.bell_enabled_pct}%` }}
                      />
                    </div>
                  </div>
                  <div>
                    <div className="flex justify-between">
                      <span className="text-[var(--cf-text-secondary)]">Notification click-through rate</span>
                      <span className="font-mono font-semibold text-foreground tabular-nums">
                        {notif.notification_ctr_pct}%
                      </span>
                    </div>
                    <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                      <div
                        className="h-full rounded-full bg-[var(--cf-text-secondary)] transition-all"
                        style={{ width: `${Math.min(100, notif.notification_ctr_pct * 5)}%` }}
                      />
                    </div>
                  </div>
                  <div className="cf-recessed-surface rounded-2xl px-3.5 py-2.5 text-[11px] text-muted-foreground">
                    Views from notifications:{' '}
                    <strong className="font-mono text-foreground">
                      {formatCompactNumber(notif.views_from_notifications)}
                    </strong>
                  </div>
                </div>
              </div>
            </StudioCard>
          </div>

          <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-4">
            <StudioCard title="External sites or apps" description="Traffic from outside YouTube">
              <div className="space-y-2.5 text-xs">
                {externalSources.map((ext) => (
                  <div key={ext.app} className="flex items-center justify-between">
                    <span className="flex items-center gap-1.5 text-foreground">
                      <ExternalLink className="h-3 w-3 text-muted-foreground" />
                      {ext.app}
                    </span>
                    <span className="font-mono text-[var(--cf-text-secondary)] tabular-nums">{ext.share_pct}%</span>
                  </div>
                ))}
              </div>
            </StudioCard>

            <StudioCard title="YouTube search terms" description="Top search queries">
              <div className="space-y-2 text-xs">
                {youtube.search_terms.map((t) => (
                  <div key={t.term} className="flex items-center justify-between gap-2">
                    <span className="truncate text-foreground">{t.term}</span>
                    <span className="shrink-0 font-mono text-[var(--cf-text-secondary)] tabular-nums">{t.share_pct}%</span>
                  </div>
                ))}
              </div>
            </StudioCard>

            <StudioCard title="Playlists featuring content" description="Watch time from playlists">
              <div className="space-y-2.5 text-xs">
                {playlistsFeaturing.map((pl) => (
                  <div key={pl.title} className="flex items-center justify-between gap-2">
                    <span className="truncate text-foreground">{pl.title}</span>
                    <span className="shrink-0 font-mono text-[var(--cf-text-secondary)] tabular-nums">{pl.share_pct}%</span>
                  </div>
                ))}
              </div>
            </StudioCard>

            <StudioCard title="Content suggesting yours" description="Suggested Shorts & videos">
              <div className="space-y-2.5 text-xs">
                {contentSuggesting.map((cs) => (
                  <div key={cs.title} className="flex items-center justify-between gap-2">
                    <span className="truncate text-foreground">{cs.title}</span>
                    <span className="shrink-0 font-mono text-[var(--cf-text-secondary)] tabular-nums">{cs.share_pct}%</span>
                  </div>
                ))}
              </div>
            </StudioCard>
          </div>
        </div>
      )}

      {/* 4. ENGAGEMENT TAB */}
      {subTab === 'engagement' && (
        <div className="cf-enter-up space-y-5">
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
            <KpiStatCard
              title="Engaged views"
              valueText={formatCompactNumber(youtube.shorts_metrics.engaged_views)}
              subtitle="watched past opening"
              active={engageMetric === 'engaged_views'}
              onClick={() => setEngageMetric('engaged_views')}
              icon={<Eye className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Average view duration"
              valueText={formatDurationSec(youtube.shorts_metrics.avg_view_duration_sec)}
              subtitle={`${youtube.shorts_metrics.avg_percentage_viewed}% avg viewed`}
              active={engageMetric === 'avg_duration'}
              onClick={() => setEngageMetric('avg_duration')}
              icon={<Clock className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Likes"
              valueText={formatCompactNumber(youtube.shorts_metrics.likes)}
              subtitle={`${youtube.shorts_metrics.like_vs_dislike_pct}% vs dislikes`}
              active={engageMetric === 'likes'}
              onClick={() => setEngageMetric('likes')}
              icon={<ThumbsUp className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Shares"
              valueText={formatCompactNumber(youtube.shorts_metrics.shares)}
              subtitle={`${youtube.shorts_metrics.remixes} Shorts remixes`}
              active={engageMetric === 'shares'}
              onClick={() => setEngageMetric('shares')}
              icon={<Share2 className="h-4 w-4" />}
            />
          </div>

          <StudioCard
            title="Engagement Metric Trend"
            description="Engaged views, Average view duration, Likes, and Shares over time."
          >
            {engageChart.unavailableNote ? (
              <div className="cf-recessed-surface flex h-44 items-center justify-center rounded-2xl px-4 text-center text-xs text-muted-foreground">
                {engageChart.unavailableNote}
              </div>
            ) : (
              <TimeSeriesAreaChart
                labels={engageChart.labels}
                series={engageChart.series}
                valueFormatter={engageChart.formatter}
                height={225}
              />
            )}
          </StudioCard>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            {/* Key moments for audience retention */}
            <StudioCard
              className="lg:col-span-6"
              title="Key moments for audience retention"
              description="Intro hook, replay spikes & drop-offs across Shorts timeline."
              badge={`${youtube.shorts_metrics.avg_percentage_viewed}% avg viewed`}
            >
              <div className="space-y-4">
                <RetentionCurveChart points={youtube.retention_curve} accentColor="var(--cf-primary)" />
                <div className="grid grid-cols-3 gap-2.5 text-xs">
                  <div className="cf-recessed-surface rounded-2xl p-3">
                    <div className="text-[10px] text-muted-foreground">Intro (3s)</div>
                    <div className="mt-0.5 font-mono font-bold text-foreground tabular-nums">
                      {youtube.retention_highlights.intro_3s_pct}%
                    </div>
                  </div>
                  <div className="cf-recessed-surface rounded-2xl p-3">
                    <div className="text-[10px] text-muted-foreground">Top Moment Spike</div>
                    <div className="mt-0.5 font-mono font-bold text-foreground tabular-nums">
                      {youtube.retention_highlights.top_moment_pct}%
                    </div>
                  </div>
                  <div className="cf-recessed-surface rounded-2xl p-3">
                    <div className="text-[10px] text-muted-foreground">End Retention</div>
                    <div className="mt-0.5 font-mono font-bold text-foreground tabular-nums">
                      {youtube.retention_highlights.drop_point_pct}%
                    </div>
                  </div>
                </div>
              </div>
            </StudioCard>

            {/* How viewers engaged + Top Remixed */}
            <div className="space-y-5 lg:col-span-6">
              <StudioCard
                title="How viewers engaged (Shorts feed impressions)"
                description="Ratio of viewers who stayed to watch vs swiped away immediately."
                badge={youtube.shorts_metrics.viewed_pct >= 70 ? 'Viral Hook (>70%)' : 'Healthy'}
              >
                <div className="space-y-4">
                  <HorizontalRatioBar
                    heightClass="h-4"
                    items={[
                      {
                        label: 'Stayed to watch',
                        pct: youtube.shorts_metrics.viewed_pct,
                        color: 'var(--cf-primary)',
                      },
                      {
                        label: 'Swiped away',
                        pct: youtube.shorts_metrics.swiped_away_pct,
                        color: 'var(--cf-outline-strong)',
                      },
                    ]}
                  />
                  <div className="flex justify-between text-xs text-muted-foreground">
                    <span>
                      Shown in feed:{' '}
                      <strong className="font-mono text-foreground">
                        {formatCompactNumber(youtube.shorts_metrics.shown_in_feed)}
                      </strong>
                    </span>
                    <span>
                      Comments:{' '}
                      <strong className="font-mono text-foreground">
                        {formatCompactNumber(youtube.shorts_metrics.comments)}
                      </strong>
                    </span>
                  </div>
                </div>
              </StudioCard>

              <StudioCard
                title="Top remixed"
                description="Shorts audio/video remixes created by other YouTube creators."
              >
                <div className="space-y-2">
                  {topRemixed.map((rx) => (
                    <div
                      key={rx.clip_id}
                      className="cf-recessed-surface flex items-center justify-between rounded-2xl px-3.5 py-2.5 text-xs"
                    >
                      <span className="flex min-w-0 items-center gap-2">
                        <Repeat className="h-3.5 w-3.5 shrink-0 text-foreground" />
                        <span className="truncate text-foreground">{rx.title}</span>
                      </span>
                      <span className="shrink-0 font-mono text-[var(--cf-text-secondary)] tabular-nums">
                        {rx.remixes} remixes ({formatCompactNumber(rx.views_from_remixes)} views)
                      </span>
                    </div>
                  ))}
                </div>
              </StudioCard>
            </div>
          </div>
        </div>
      )}

      {/* 5. AUDIENCE TAB */}
      {subTab === 'audience' && (
        <div className="cf-enter-up space-y-5">
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-3">
            <KpiStatCard
              title="Unique viewers"
              valueText={formatCompactNumber(youtube.audience.unique_viewers)}
              subtitle="estimated individuals"
              active={audienceMetric === 'unique_viewers'}
              onClick={() => setAudienceMetric('unique_viewers')}
              icon={<Users className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Subscribers"
              valueText={`${youtube.kpis.subscribers_gained.value > 0 ? '+' : ''}${formatCompactNumber(youtube.kpis.subscribers_gained.value)}`}
              deltaPct={youtube.kpis.subscribers_gained.delta_pct}
              subtitle="net subscribers"
              active={audienceMetric === 'subscribers'}
              onClick={() => setAudienceMetric('subscribers')}
              icon={<Activity className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Returning vs New"
              valueText={`${Math.round(
                (youtube.audience.returning_viewers /
                  Math.max(1, youtube.audience.unique_viewers)) *
                  100,
              )}% returning`}
              subtitle={`${formatCompactNumber(youtube.audience.new_viewers)} new viewers`}
              icon={<Sparkles className="h-4 w-4" />}
            />
          </div>

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
            <StudioCard
              className="xl:col-span-7"
              title="Returning vs. New Viewers"
              description="Compares loyal returning viewers against algorithmic new-viewer reach."
            >
              <TimeSeriesAreaChart
                labels={youtube.audience.returning_vs_new_series.map((p) => p.label)}
                series={[
                  {
                    id: 'new',
                    label: 'New viewers',
                    color: 'var(--cf-primary)',
                    values: youtube.audience.returning_vs_new_series.map((p) => p.new_viewers),
                    area: true,
                  },
                  {
                    id: 'ret',
                    label: 'Returning viewers',
                    color: 'var(--cf-text-secondary)',
                    values: youtube.audience.returning_vs_new_series.map((p) => p.returning),
                    area: true,
                  },
                ]}
                height={220}
              />
            </StudioCard>

            <StudioCard
              className="xl:col-span-5"
              title="When your viewers are on YouTube"
              description={`Peak activity window: ${youtube.audience.peak_window_label}`}
              badge="7x24 Heatmap"
            >
              <ActivityHeatmapGrid matrix={youtube.audience.active_hours_heatmap} color="monochrome" />
            </StudioCard>
          </div>

          {/* Watch behavior row: Watch behavior tiers + Subtitles + Device Type + Subscribers */}
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-4">
            <StudioCard title="Audience by watch behavior" description="New, Casual & Regular viewers">
              <div className="space-y-3">
                {watchBehaviorTiers.map((tier) => (
                  <div key={tier.tier} className="space-y-1.5">
                    <div className="flex justify-between text-xs">
                      <span className="font-medium text-foreground">{tier.tier}</span>
                      <span className="font-mono font-bold text-foreground tabular-nums">{tier.pct}%</span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                      <div
                        className="h-full rounded-full bg-primary transition-all"
                        style={{ width: `${tier.pct}%` }}
                      />
                    </div>
                    <div className="text-[10px] text-muted-foreground">{tier.description}</div>
                  </div>
                ))}
              </div>
            </StudioCard>

            <StudioCard title="Device type" description="Watch time share by playback screen">
              <div className="space-y-3">
                {deviceTypes.map((dev) => (
                  <div key={dev.device} className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="flex items-center gap-1.5 text-foreground">
                        {deviceIcon(dev.device)}
                        {dev.device}
                      </span>
                      <span className="font-mono text-foreground tabular-nums">{dev.watch_time_pct}%</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                      <div
                        className="h-full rounded-full bg-primary transition-all"
                        style={{ width: `${dev.watch_time_pct}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </StudioCard>

            <StudioCard title="Top subtitle/CC languages" description="Viewer caption selection">
              <div className="space-y-2.5">
                {youtube.audience.subtitle_languages.map((sub) => (
                  <div key={sub.language} className="space-y-1.5">
                    <div className="flex justify-between gap-2 text-xs">
                      <span className="truncate text-foreground">{sub.language}</span>
                      <span className="shrink-0 font-mono text-foreground tabular-nums">{sub.pct}%</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                      <div
                        className="h-full rounded-full bg-primary transition-all"
                        style={{ width: `${sub.pct}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </StudioCard>

            <StudioCard title="Watch time from subscribers" description="Subscribed vs Not subscribed">
              <DonutBreakdownChart
                centerTop={`${youtube.audience.watch_time_subscription.not_subscribed_pct}%`}
                centerBottom="Non-subs"
                segments={[
                  {
                    label: 'Not subscribed',
                    value: youtube.audience.watch_time_subscription.not_subscribed_pct,
                    color: 'var(--cf-primary)',
                  },
                  {
                    label: 'Subscribed',
                    value: youtube.audience.watch_time_subscription.subscribed_pct,
                    color: 'var(--cf-outline-strong)',
                  },
                ]}
              />
            </StudioCard>
          </div>

          {/* Demographics + Interests across your channel */}
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-4">
            <StudioCard title="Age & Gender" description="Viewer demographics">
              <div className="space-y-2">
                {youtube.audience.age_groups.map((ag) => (
                  <div key={ag.bracket} className="space-y-1.5">
                    <div className="flex justify-between text-xs">
                      <span className="font-mono text-[var(--cf-text-secondary)]">{ag.bracket}</span>
                      <span className="font-mono text-foreground tabular-nums">{ag.pct}%</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                      <div
                        className="h-full rounded-full bg-primary transition-all"
                        style={{ width: `${ag.pct}%` }}
                      />
                    </div>
                  </div>
                ))}
                <div className="flex flex-wrap gap-3 border-t border-border/60 pt-2 text-[11px]">
                  {youtube.audience.gender.map((g) => (
                    <span key={g.label} className="text-muted-foreground">
                      {g.label}: <strong className="font-mono text-foreground">{g.pct}%</strong>
                    </span>
                  ))}
                </div>
              </div>
            </StudioCard>

            <StudioCard title="Top geographies" description="Views & Watch time share">
              <div className="space-y-2.5">
                {youtube.audience.top_geographies.map((geo) => (
                  <div key={geo.code} className="flex items-center justify-between text-xs">
                    <span className="flex items-center gap-2 text-foreground">
                      <Globe className="h-3.5 w-3.5 text-muted-foreground" />
                      {geo.country}
                    </span>
                    <span className="font-mono text-foreground tabular-nums">{geo.views_pct}%</span>
                  </div>
                ))}
              </div>
            </StudioCard>

            <StudioCard title="What your audience watches" description="Interests across YouTube">
              <div className="space-y-2.5 text-xs">
                {whatAudienceWatches.map((item) => (
                  <div
                    key={item.title}
                    className="cf-recessed-surface rounded-2xl p-3"
                  >
                    <div className="truncate font-medium text-foreground">{item.title}</div>
                    <div className="mt-0.5 flex justify-between text-[10px] text-muted-foreground">
                      <span>{item.channel} • {item.format}</span>
                      <span className="font-medium text-foreground">{item.affinity}</span>
                    </div>
                  </div>
                ))}
              </div>
            </StudioCard>

            <StudioCard title="Channels your audience watches" description="Creator audience overlap">
              <div className="space-y-2.5 text-xs">
                {channelsAudienceWatches.map((ch) => (
                  <div key={ch.channel_name} className="flex items-center justify-between">
                    <div className="min-w-0">
                      <div className="truncate font-medium text-foreground">{ch.channel_name}</div>
                      <div className="font-mono text-[10px] text-muted-foreground">{ch.handle}</div>
                    </div>
                    <span className="rounded-full border border-border bg-accent px-2.5 py-0.5 font-mono text-[11px] font-medium text-foreground tabular-nums">
                      {ch.overlap_pct}%
                    </span>
                  </div>
                ))}
              </div>
            </StudioCard>
          </div>
        </div>
      )}

      {/* 6. COMMENTS TAB */}
      {subTab === 'comments' && (
        <div className="cf-enter-up">
          <StudioCard
            title="Channel & Video Comments"
            description="Filter Published, Most relevant & Unresponded viewer comments across Shorts."
            rightSlot={
              <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
                <SegmentedControl<'all' | 'unresponded'>
                  size="sm"
                  aria-label="Comment response filter"
                  value={commentFilter}
                  onChange={setCommentFilter}
                  options={[
                    { value: 'all', label: 'Published' },
                    { value: 'unresponded', label: 'Unresponded' },
                  ]}
                />
                <div className="relative w-full sm:w-auto">
                  <Search className="pointer-events-none absolute top-2 left-3 h-3.5 w-3.5 text-muted-foreground" />
                  <input
                    type="text"
                    value={commentSearch}
                    onChange={(e) => setCommentSearch(e.target.value)}
                    placeholder="Search comments..."
                    aria-label="Search comments"
                    className="cf-recessed-surface w-full rounded-full py-1.5 pr-3 pl-8 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)] sm:w-44"
                  />
                </div>
              </div>
            }
          >
            <div className="space-y-3">
              {filteredComments.map((c) => (
                <div
                  key={c.id}
                  className="cf-recessed-surface flex flex-col justify-between gap-3 rounded-2xl p-4 sm:flex-row sm:items-center"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="font-mono font-semibold text-foreground">{c.author}</span>
                      <span className="text-muted-foreground">• {c.published_at}</span>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                          c.responded
                            ? 'border-[var(--cf-outline)] bg-accent text-foreground'
                            : 'border-border bg-[var(--cf-surface-elevated)] text-[var(--cf-text-secondary)]'
                        }`}
                      >
                        {c.responded ? 'Responded' : 'Unresponded'}
                      </span>
                    </div>
                    <p className="text-xs text-foreground">{c.text}</p>
                    <div className="text-[11px] text-muted-foreground">
                      On Short: <span className="text-[var(--cf-text-secondary)]">{c.video_title}</span>
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-3 text-xs">
                    <span className="inline-flex items-center gap-1 font-mono text-foreground">
                      <ThumbsUp className="h-3.5 w-3.5" />
                      {c.likes}
                    </span>
                    <span className="inline-flex items-center gap-1 rounded-full border border-border bg-accent px-3 py-1 text-[11px] font-medium text-foreground">
                      <MessageSquare className="h-3 w-3" />
                      Reply
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </StudioCard>
        </div>
      )}

      {/* 7. RESEARCH TAB */}
      {subTab === 'research' && (
        <div className="cf-enter-up">
          <StudioCard
            title="YouTube Research — Audience Searches & Breakout Topics"
            description="High-velocity gaming & creator clipping topics your YouTube Shorts audience searches for."
            badge="Niche Intelligence"
          >
            <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
              {youtube.research_trends.map((trend) => (
                <div
                  key={trend.topic}
                  className="cf-glass-panel flex flex-col justify-between rounded-3xl p-4 transition-colors hover:border-[var(--cf-outline-strong)]"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="rounded-full border border-border bg-accent px-2.5 py-0.5 text-[10px] font-semibold text-foreground">
                        {trend.niche_tag}
                      </span>
                      <span
                        className={`rounded-full border px-2.5 py-0.5 text-[10px] font-semibold ${
                          trend.search_volume === 'High'
                            ? 'border-[var(--cf-outline-strong)] bg-primary text-primary-foreground'
                            : 'border-border bg-[var(--cf-surface-elevated)] text-[var(--cf-text-secondary)]'
                        }`}
                      >
                        {trend.search_volume} Volume
                      </span>
                    </div>
                    <h3 className="mt-3 text-sm font-bold text-foreground">{trend.topic}</h3>
                    <p className="mt-1.5 text-xs text-muted-foreground">{trend.opportunity_note}</p>
                  </div>
                  <div className="mt-4 flex items-center gap-1.5 text-xs font-semibold text-foreground">
                    <TrendingUp className="h-3.5 w-3.5" />
                    {trend.growth_label}
                  </div>
                </div>
              ))}
            </div>
          </StudioCard>
        </div>
      )}

      {/* 8. REVENUE TAB */}
      {subTab === 'revenue' && (
        <div className="cf-enter-up grid grid-cols-1 gap-5 lg:grid-cols-12">
          <StudioCard
            className="lg:col-span-7"
            title="Estimated Revenue & Shorts Monetization Breakdown"
            description="Shorts Feed Ads, YouTube Premium, Watch Page Ads, and Fan Funding."
            badge={`RPM ${formatCurrencyUsd(youtube.revenue.rpm_usd)}`}
          >
            <div className="space-y-5">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                <div className="rounded-2xl border border-[var(--cf-outline-strong)] bg-accent p-3.5">
                  <div className="text-[11px] font-medium text-[var(--cf-text-secondary)]">Estimated Revenue</div>
                  <div className="mt-1 font-mono text-xl font-bold text-foreground tabular-nums">
                    {formatCurrencyUsd(youtube.revenue.estimated_revenue_usd)}
                  </div>
                </div>
                <div className="cf-recessed-surface rounded-2xl p-3.5">
                  <div className="text-[11px] text-muted-foreground">Shorts RPM (per 1K)</div>
                  <div className="mt-1 font-mono text-xl font-bold text-foreground tabular-nums">
                    {formatCurrencyUsd(youtube.revenue.rpm_usd)}
                  </div>
                </div>
                <div className="cf-recessed-surface rounded-2xl p-3.5">
                  <div className="text-[11px] text-muted-foreground">Playback-based CPM</div>
                  <div className="mt-1 font-mono text-xl font-bold text-foreground tabular-nums">
                    {formatCurrencyUsd(youtube.revenue.playback_cpm_usd)}
                  </div>
                </div>
              </div>

              <DonutBreakdownChart
                centerTop={formatCurrencyUsd(youtube.revenue.estimated_revenue_usd)}
                centerBottom="Total Est."
                segments={[
                  {
                    label: 'Shorts Feed Ads',
                    value: youtube.revenue.shorts_feed_ads_usd ?? 0,
                    color: 'var(--cf-primary)',
                    displayText: formatCurrencyUsd(youtube.revenue.shorts_feed_ads_usd),
                  },
                  {
                    label: 'YouTube Premium',
                    value: youtube.revenue.youtube_premium_usd ?? 0,
                    color: 'var(--cf-text-secondary)',
                    displayText: formatCurrencyUsd(youtube.revenue.youtube_premium_usd),
                  },
                  {
                    label: 'Watch Page Ads',
                    value: youtube.revenue.watch_page_ads_usd ?? 0,
                    color: 'var(--cf-muted)',
                    displayText: formatCurrencyUsd(youtube.revenue.watch_page_ads_usd),
                  },
                  {
                    label: 'Fan Funding / Super Thanks',
                    value: youtube.revenue.fan_funding_usd ?? 0,
                    color: 'var(--cf-outline-strong)',
                    displayText: formatCurrencyUsd(youtube.revenue.fan_funding_usd),
                  },
                ]}
              />
            </div>
          </StudioCard>

          <StudioCard
            className="lg:col-span-5"
            title="YouTube Partner Program (YPP) Tracker"
            description="Tracks 1,000 subscribers and 10M valid public Shorts views (90-day window)."
            badge="Earn Eligibility"
          >
            <div className="space-y-4">
              <div className="cf-recessed-surface space-y-2.5 rounded-2xl p-4">
                <div className="flex items-center justify-between text-xs">
                  <span className="flex items-center gap-1.5 font-semibold text-foreground">
                    <Award className="h-4 w-4" />
                    Subscribers Requirement
                  </span>
                  <span className="font-mono font-semibold text-foreground tabular-nums">
                    {formatWholeNumber(youtube.revenue.ypp_progress.subscribers_current)} /{' '}
                    {formatWholeNumber(youtube.revenue.ypp_progress.subscribers_target)}
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                  <div
                    className="h-full rounded-full bg-primary transition-all"
                    style={{
                      width: `${Math.min(
                        100,
                        (youtube.revenue.ypp_progress.subscribers_current /
                          Math.max(1, youtube.revenue.ypp_progress.subscribers_target)) *
                          100,
                      )}%`,
                    }}
                  />
                </div>
              </div>

              <div className="cf-recessed-surface space-y-2.5 rounded-2xl p-4">
                <div className="flex items-center justify-between text-xs">
                  <span className="flex items-center gap-1.5 font-semibold text-foreground">
                    <Flame className="h-4 w-4" />
                    Valid Public Shorts Views (90d)
                  </span>
                  <span className="font-mono font-semibold text-foreground tabular-nums">
                    {formatCompactNumber(youtube.revenue.ypp_progress.shorts_views_90d)} /{' '}
                    {formatCompactNumber(youtube.revenue.ypp_progress.shorts_views_target)}
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                  <div
                    className="h-full rounded-full bg-primary transition-all"
                    style={{
                      width: `${Math.min(
                        100,
                        (youtube.revenue.ypp_progress.shorts_views_90d /
                          Math.max(1, youtube.revenue.ypp_progress.shorts_views_target)) *
                          100,
                      )}%`,
                    }}
                  />
                </div>
              </div>
            </div>
          </StudioCard>
        </div>
      )}

      {/* YOUTUBE STUDIO ADVANCED MODE MODAL */}
      <FrostedModal
        open={advancedOpen}
        onClose={() => setAdvancedOpen(false)}
        originRect={advancedOrigin}
        title="YouTube Studio — Advanced Mode"
        subtitle="Multi-dimension comparison table across Content, Traffic Source, Geography, Device & Subscription Status."
        maxWidthClass="max-w-5xl"
      >
        <div className="space-y-5">
          <SegmentedControl<AdvancedDimension>
            size="sm"
            aria-label="Advanced Mode Dimension"
            value={advDimension}
            onChange={setAdvDimension}
            options={[
              { value: 'content', label: 'Content' },
              { value: 'traffic', label: 'Traffic source' },
              { value: 'geography', label: 'Geography' },
              { value: 'device', label: 'Device type' },
              { value: 'subscription', label: 'Subscription status' },
            ]}
          />

          <div className="cf-recessed-surface overflow-x-auto rounded-2xl p-4">
            {advDimension === 'content' && (
              <table className="w-full min-w-[680px] text-left text-xs">
                <thead>
                  <tr className="border-b border-border/70 text-[11px] text-muted-foreground">
                    <th className="pb-2.5 font-medium">Short</th>
                    <th className="pb-2.5 font-medium text-right">Views</th>
                    <th className="pb-2.5 font-medium text-right">Engaged views</th>
                    <th className="pb-2.5 font-medium text-right">Watch time (hrs)</th>
                    <th className="pb-2.5 font-medium text-right">Subscribers</th>
                    <th className="pb-2.5 font-medium text-right">Impressions</th>
                    <th className="pb-2.5 font-medium text-right">CTR</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40">
                  {total.top_clips.map((c) => (
                    <tr key={c.clip_id} className="transition-colors hover:bg-accent/40">
                      <td className="py-2 pr-3 font-medium text-foreground">{c.title}</td>
                      <td className="py-2 pr-3 text-right font-mono tabular-nums">{formatWholeNumber(c.youtube.views)}</td>
                      <td className="py-2 pr-3 text-right font-mono tabular-nums">{formatWholeNumber(c.youtube.engaged_views)}</td>
                      <td className="py-2 pr-3 text-right font-mono tabular-nums">{c.youtube.watch_time_hours}</td>
                      <td className="py-2 pr-3 text-right font-mono font-semibold text-foreground tabular-nums">+{c.youtube.subs_gained}</td>
                      <td className="py-2 pr-3 text-right font-mono tabular-nums">{formatCompactNumber(c.youtube.impressions)}</td>
                      <td className="py-2 text-right font-mono tabular-nums">{c.youtube.ctr_pct}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {advDimension === 'traffic' && (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border/70 text-[11px] text-muted-foreground">
                    <th className="pb-2.5 font-medium">Traffic source</th>
                    <th className="pb-2.5 font-medium text-right">Views</th>
                    <th className="pb-2.5 font-medium text-right">Share %</th>
                    <th className="pb-2.5 font-medium text-right">Avg view duration</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40">
                  {youtube.traffic_sources.map((s) => (
                    <tr key={s.source}>
                      <td className="py-2.5 font-medium text-foreground">{s.source}</td>
                      <td className="py-2.5 text-right font-mono tabular-nums">{formatWholeNumber(s.views)}</td>
                      <td className="py-2.5 text-right font-mono font-semibold text-foreground tabular-nums">{s.share_pct}%</td>
                      <td className="py-2.5 text-right font-mono tabular-nums">{formatDurationSec(s.avg_duration_sec)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {advDimension === 'geography' && (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border/70 text-[11px] text-muted-foreground">
                    <th className="pb-2.5 font-medium">Geography</th>
                    <th className="pb-2.5 font-medium text-right">Views %</th>
                    <th className="pb-2.5 font-medium text-right">Watch time %</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40">
                  {youtube.audience.top_geographies.map((g) => (
                    <tr key={g.code}>
                      <td className="py-2.5 font-medium text-foreground">{g.country} ({g.code})</td>
                      <td className="py-2.5 text-right font-mono tabular-nums">{g.views_pct}%</td>
                      <td className="py-2.5 text-right font-mono font-semibold text-foreground tabular-nums">{g.watch_time_pct}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {advDimension === 'device' && (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border/70 text-[11px] text-muted-foreground">
                    <th className="pb-2.5 font-medium">Device type</th>
                    <th className="pb-2.5 font-medium text-right">Views</th>
                    <th className="pb-2.5 font-medium text-right">Watch time %</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40">
                  {deviceTypes.map((d) => (
                    <tr key={d.device}>
                      <td className="py-2.5 font-medium text-foreground">{d.device}</td>
                      <td className="py-2.5 text-right font-mono tabular-nums">{formatWholeNumber(d.views)}</td>
                      <td className="py-2.5 text-right font-mono font-semibold text-foreground tabular-nums">{d.watch_time_pct}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {advDimension === 'subscription' && (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border/70 text-[11px] text-muted-foreground">
                    <th className="pb-2.5 font-medium">Subscription status</th>
                    <th className="pb-2.5 font-medium text-right">Watch time %</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40">
                  <tr>
                    <td className="py-2.5 font-medium text-foreground">Not subscribed</td>
                    <td className="py-2.5 text-right font-mono tabular-nums">{youtube.audience.watch_time_subscription.not_subscribed_pct}%</td>
                  </tr>
                  <tr>
                    <td className="py-2.5 font-medium text-foreground">Subscribed</td>
                    <td className="py-2.5 text-right font-mono font-semibold text-foreground tabular-nums">{youtube.audience.watch_time_subscription.subscribed_pct}%</td>
                  </tr>
                </tbody>
              </table>
            )}
          </div>
        </div>
      </FrostedModal>
    </div>
  );
}
