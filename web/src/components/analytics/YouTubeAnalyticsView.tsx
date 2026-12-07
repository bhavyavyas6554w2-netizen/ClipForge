import { useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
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
  X,
} from 'lucide-react';
import {
  formatCompactNumber,
  formatCurrencyUsd,
  formatDurationSec,
  formatWholeNumber,
} from '../../data/analyticsMock';
import type { AnalyticsSnapshot, CrossPlatformClipMetric } from '../../types/analytics';
import { SegmentedControl } from '../ui/SegmentedControl';
import { StudioCard } from '../ui/StudioControls';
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
  onSelectClip: (clip: CrossPlatformClipMetric) => void;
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
            color: '#3ea6ff',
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
            color: '#22c55e',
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
            color: '#10b981',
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
          color: '#3ea6ff',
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
            color: '#3ea6ff',
            values: youtube.daily_series.map((d) => d.impressions),
            area: true,
          },
        ],
      };
    }
    if (reachMetric === 'unique_viewers') {
      return {
        labels,
        series: [
          {
            id: 'yt-uniq',
            label: 'Unique viewers',
            color: '#a855f7',
            values: youtube.daily_series.map((d) => Math.round(d.views * 0.83)),
            area: true,
          },
        ],
      };
    }
    return {
      labels,
      series: [
        {
          id: 'yt-reach-v',
          label: 'Views',
          color: '#3ea6ff',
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
        labels,
        formatter: (v: number) => formatDurationSec(v),
        series: [
          {
            id: 'yt-avd',
            label: 'Average view duration (s)',
            color: '#3ea6ff',
            values: youtube.daily_series.map((_, i) => Math.round(25 + Math.sin(i * 0.4) * 3)),
            area: true,
          },
        ],
      };
    }
    if (engageMetric === 'likes') {
      return {
        labels,
        formatter: formatCompactNumber,
        series: [
          {
            id: 'yt-likes',
            label: 'Likes',
            color: '#22c55e',
            values: youtube.daily_series.map((d) => Math.round(d.views * 0.047)),
            area: true,
          },
        ],
      };
    }
    if (engageMetric === 'shares') {
      return {
        labels,
        formatter: formatCompactNumber,
        series: [
          {
            id: 'yt-shares',
            label: 'Shares',
            color: '#f5b932',
            values: youtube.daily_series.map((d) => Math.round(d.views * 0.0068)),
            area: true,
          },
        ],
      };
    }
    return {
      labels,
      formatter: formatCompactNumber,
      series: [
        {
          id: 'yt-eng',
          label: 'Engaged views',
          color: '#3ea6ff',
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
    bell_enabled_pct: 28.4,
    notification_ctr_pct: 4.9,
    views_from_notifications: Math.round(youtube.kpis.views.value * 0.016),
  };
  const topRemixed = youtube.top_remixed ?? [];
  const deviceTypes = youtube.device_types ?? [];
  const watchBehaviorTiers = youtube.audience.watch_behavior_tiers ?? [];
  const whatAudienceWatches = youtube.audience.what_audience_watches ?? [];
  const channelsAudienceWatches = youtube.audience.channels_audience_watches ?? [];

  const deviceIcon = (name: string) => {
    const low = name.toLowerCase();
    if (low.includes('mobile')) return <Smartphone className="h-3.5 w-3.5 text-sky-400" />;
    if (low.includes('computer')) return <Monitor className="h-3.5 w-3.5 text-purple-400" />;
    if (low.includes('tv')) return <Tv className="h-3.5 w-3.5 text-emerald-400" />;
    return <Tablet className="h-3.5 w-3.5 text-amber-300" />;
  };

  return (
    <div className="cf-enter-up space-y-5" data-testid="analytics-view-youtube">
      {/* YouTube Studio Header + Exact Tabs + Advanced Mode */}
      <div className="studio-surface flex flex-col justify-between gap-4 rounded-xl p-4">
        <div className="flex flex-col justify-between gap-3 md:flex-row md:items-center">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-red-500/30 bg-red-500/15 text-red-500">
              <YouTubeBrandIcon className="h-5 w-5" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-bold text-foreground">
                  YouTube Studio — {conn?.account_name || `${snapshot.brand_name} Shorts`}
                </h2>
                <span className="rounded-md border border-white/[0.08] bg-white/[0.04] px-2 py-0.5 font-mono text-[10px] text-zinc-300">
                  {formatCompactNumber(youtube.channel_summary.subscriber_count)} subscribers
                </span>
                <span className="rounded-md border border-white/[0.08] bg-white/[0.04] px-2 py-0.5 font-mono text-[10px] text-zinc-300">
                  {youtube.channel_summary.video_count} videos
                </span>
              </div>
              <p className="mt-0.5 text-xs text-muted-foreground">
                Full YouTube Studio parity: Overview, Content Library, Reach, Engagement, Audience, Comments, Research &amp; Revenue.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setAdvancedOpen(true)}
            data-testid="yt-advanced-mode-btn"
            className="inline-flex cursor-pointer items-center gap-1.5 self-start rounded-lg border border-white/[0.12] bg-white/[0.05] px-3 py-1.5 text-xs font-semibold text-zinc-100 transition-all hover:border-white/25 hover:bg-white/[0.1] md:self-auto"
          >
            <SlidersHorizontal className="h-3.5 w-3.5 text-sky-400" />
            Advanced Mode
          </button>
        </div>

        <div className="border-t border-white/[0.07] pt-3">
          <SegmentedControl<YtStudioTab>
            kind="tabs"
            variant="underline"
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
                  accentColor="#3ea6ff"
                  icon={<Eye className="h-3.5 w-3.5 text-sky-400" />}
                />
                <KpiStatCard
                  title="Watch time (hours)"
                  valueText={`${formatCompactNumber(youtube.kpis.watch_time_hours.value)}`}
                  deltaPct={youtube.kpis.watch_time_hours.delta_pct}
                  subtitle="hours"
                  active={overviewMetric === 'watch_time'}
                  onClick={() => setOverviewMetric('watch_time')}
                  accentColor="#3ea6ff"
                  icon={<Clock className="h-3.5 w-3.5 text-sky-400" />}
                />
                <KpiStatCard
                  title="Subscribers"
                  valueText={`+${formatCompactNumber(youtube.kpis.subscribers_gained.value)}`}
                  deltaPct={youtube.kpis.subscribers_gained.delta_pct}
                  subtitle={`+${youtube.kpis.subscribers_gained.gained} / -${youtube.kpis.subscribers_gained.lost}`}
                  active={overviewMetric === 'subscribers'}
                  onClick={() => setOverviewMetric('subscribers')}
                  accentColor="#22c55e"
                  icon={<Users className="h-3.5 w-3.5 text-emerald-400" />}
                />
                <KpiStatCard
                  title="Estimated revenue"
                  valueText={formatCurrencyUsd(youtube.kpis.estimated_revenue_usd.value)}
                  deltaPct={youtube.kpis.estimated_revenue_usd.delta_pct}
                  subtitle={`RPM ${formatCurrencyUsd(youtube.kpis.estimated_revenue_usd.rpm_usd)}`}
                  active={overviewMetric === 'revenue'}
                  onClick={() => setOverviewMetric('revenue')}
                  accentColor="#10b981"
                  icon={<DollarSign className="h-3.5 w-3.5 text-emerald-400" />}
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
                    <button
                      type="button"
                      onClick={() => setShowTypicalBand((v) => !v)}
                      className={`cursor-pointer rounded-lg border px-2.5 py-1 text-[11px] font-medium transition-colors ${
                        showTypicalBand
                          ? 'border-sky-500/40 bg-sky-500/15 text-sky-300'
                          : 'border-white/10 bg-white/[0.04] text-muted-foreground'
                      }`}
                    >
                      Typical performance: {showTypicalBand ? 'On' : 'Off'}
                    </button>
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
                <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300">
                  <Radio className="h-3 w-3 animate-pulse" />
                  Updating live
                </span>
              }
            >
              <div className="space-y-4">
                <div className="flex items-center justify-between rounded-xl border border-white/[0.08] bg-black/40 p-3.5">
                  <div>
                    <div className="text-lg font-bold text-foreground tabular-nums">
                      {formatWholeNumber(youtube.realtime.live_subscribers)}
                    </div>
                    <div className="text-[11px] text-muted-foreground">Subscribers • See live count</div>
                  </div>
                  <span className="rounded-md bg-emerald-500/15 px-2 py-1 font-mono text-[11px] font-semibold text-emerald-400">
                    +{youtube.kpis.subscribers_gained.value}
                  </span>
                </div>

                <div className="space-y-2.5 rounded-xl border border-white/[0.08] bg-black/40 p-3.5">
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
                    barColor="#3ea6ff"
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

                <div className="space-y-2">
                  <div className="flex items-center justify-between text-xs font-semibold text-zinc-200">
                    <span>How viewers found your Shorts</span>
                    <span className="text-[11px] font-normal text-muted-foreground">48h</span>
                  </div>
                  {youtube.traffic_sources.slice(0, 3).map((src) => (
                    <div key={src.source} className="space-y-1">
                      <div className="flex justify-between text-[11px]">
                        <span className="text-zinc-300">{src.source}</span>
                        <span className="font-mono text-zinc-200">{src.share_pct}%</span>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
                        <div
                          className="h-full rounded-full bg-sky-400"
                          style={{ width: `${src.share_pct}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </StudioCard>
          </div>

          {/* Inline Overview Engagement & Audience Summaries (Exact Video 3 00:16-00:19 layout!) */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
            <StudioCard
              title="Audience retention"
              description="Overview mini retention curve"
              rightSlot={
                <button
                  type="button"
                  onClick={() => setSubTab('engagement')}
                  className="cursor-pointer text-[11px] font-semibold text-sky-400 hover:underline"
                >
                  See Engagement →
                </button>
              }
            >
              <RetentionCurveChart points={youtube.retention_curve} accentColor="#3ea6ff" />
            </StudioCard>

            <StudioCard
              title="How viewers engaged"
              description="Stayed to watch vs. Swiped away"
              badge={`${youtube.shorts_metrics.viewed_pct}% stayed`}
              rightSlot={
                <button
                  type="button"
                  onClick={() => setSubTab('engagement')}
                  className="cursor-pointer text-[11px] font-semibold text-sky-400 hover:underline"
                >
                  Details →
                </button>
              }
            >
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div className="rounded-lg border border-white/[0.08] bg-black/35 p-3">
                    <div className="text-lg font-bold text-sky-400 tabular-nums">
                      {youtube.shorts_metrics.viewed_pct}%
                    </div>
                    <div className="text-[11px] text-muted-foreground">Stayed to watch</div>
                  </div>
                  <div className="rounded-lg border border-white/[0.08] bg-black/35 p-3">
                    <div className="text-lg font-bold text-zinc-300 tabular-nums">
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
                      color: '#3ea6ff',
                    },
                    {
                      label: 'Swiped away',
                      pct: youtube.shorts_metrics.swiped_away_pct,
                      color: '#52525b',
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
                  className="cursor-pointer text-[11px] font-semibold text-sky-400 hover:underline"
                >
                  See Audience →
                </button>
              }
            >
              <div className="space-y-3 text-xs">
                <div className="flex items-center justify-between rounded-lg border border-white/[0.08] bg-black/35 px-3 py-2.5">
                  <span className="text-zinc-300">Likes (vs Dislikes)</span>
                  <span className="font-mono font-bold text-emerald-400">
                    {formatCompactNumber(youtube.shorts_metrics.likes)} ({youtube.shorts_metrics.like_vs_dislike_pct}%)
                  </span>
                </div>
                <div className="flex items-center justify-between rounded-lg border border-white/[0.08] bg-black/35 px-3 py-2.5">
                  <span className="text-zinc-300">Top Age Group</span>
                  <span className="font-mono font-bold text-foreground">
                    18–24 ({youtube.audience.age_groups[1]?.pct ?? 44.6}%)
                  </span>
                </div>
                <div className="flex items-center justify-between rounded-lg border border-white/[0.08] bg-black/35 px-3 py-2.5">
                  <span className="text-zinc-300">Top Geography</span>
                  <span className="font-mono font-bold text-foreground">
                    {youtube.audience.top_geographies[0]?.country} ({youtube.audience.top_geographies[0]?.views_pct}%)
                  </span>
                </div>
              </div>
            </StudioCard>
          </div>

          {/* Your Top Content in This Period */}
          <StudioCard
            title="Your top content in this period"
            description="Click any Short to open full Video Details, Insights, Retention Curve & Comments."
            badge={`${total.top_clips.length} Shorts`}
          >
            <div className="overflow-x-auto">
              <table className="w-full min-w-[700px] text-left text-xs">
                <thead>
                  <tr className="border-b border-white/[0.08] text-[11px] text-muted-foreground">
                    <th className="pb-2.5 font-medium">Content</th>
                    <th className="pb-2.5 font-medium text-right">Stayed %</th>
                    <th className="pb-2.5 font-medium text-right">Avg View Duration</th>
                    <th className="pb-2.5 font-medium text-right">Avg % Viewed</th>
                    <th className="pb-2.5 font-medium text-right">Impressions / CTR</th>
                    <th className="pb-2.5 font-medium text-right">Watch Time</th>
                    <th className="pb-2.5 font-medium text-right">Views</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.05]">
                  {total.top_clips.map((clip) => (
                    <tr
                      key={clip.clip_id}
                      onClick={() => onSelectClip(clip)}
                      className="cursor-pointer transition-colors hover:bg-white/[0.03]"
                    >
                      <td className="py-2.5 pr-3">
                        <div className="flex items-center gap-2.5">
                          <span className="flex h-8 w-5 shrink-0 items-center justify-center rounded-sm border border-red-500/30 bg-red-500/15 font-mono text-[9px] font-bold text-red-400">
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
                      <td className="py-2.5 pr-3 text-right font-mono text-sky-400">
                        {clip.youtube.viewed_pct}%
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-zinc-200">
                        {formatDurationSec(clip.youtube.avg_view_duration_sec)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-emerald-400">
                        {clip.youtube.avg_pct_viewed}%
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-zinc-300">
                        {formatCompactNumber(clip.youtube.impressions)} ({clip.youtube.ctr_pct}%)
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-zinc-300">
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
          </StudioCard>
        </div>
      )}

      {/* 2. CONTENT LIBRARY TAB (Matches Video 3 00:01-00:07 & 00:27-00:48) */}
      {subTab === 'content' && (
        <div className="cf-enter-up space-y-5">
          <StudioCard
            title="Channel content"
            description="YouTube Studio Content Library with visibility, date, views, comments, likes ratio & quick Video Insights drill-down."
            badge={`${filteredContentClips.length} items`}
            rightSlot={
              <div className="relative">
                <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-muted-foreground" />
                <input
                  type="text"
                  value={contentSearch}
                  onChange={(e) => setContentSearch(e.target.value)}
                  placeholder="Filter content..."
                  aria-label="Filter YouTube content"
                  className="w-48 rounded-lg border border-white/[0.1] bg-black/50 py-1.5 pr-2.5 pl-8 text-xs text-foreground outline-none focus:border-white/30"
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
                      className="studio-interactive-card rounded-xl p-4"
                    >
                      <ListVideo className="h-4 w-4 text-sky-400" />
                      <div className="mt-2 text-sm font-bold text-foreground">{pl.title}</div>
                      <div className="mt-1 font-mono text-xs text-muted-foreground">
                        {formatCompactNumber(pl.views)} views ({pl.share_pct}% share)
                      </div>
                    </div>
                  ))}
                </div>
              ) : filteredContentClips.length === 0 ? (
                <div className="rounded-xl border border-dashed border-white/10 bg-black/30 p-8 text-center text-xs text-muted-foreground">
                  No {contentFilter} found matching current filter.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[780px] text-left text-xs">
                    <thead>
                      <tr className="border-b border-white/[0.08] text-[11px] text-muted-foreground">
                        <th className="pb-2.5 font-medium">Short / Video</th>
                        <th className="pb-2.5 font-medium">Visibility</th>
                        <th className="pb-2.5 font-medium">Restrictions</th>
                        <th className="pb-2.5 font-medium">Date</th>
                        <th className="pb-2.5 font-medium text-right">Views</th>
                        <th className="pb-2.5 font-medium text-right">Comments</th>
                        <th className="pb-2.5 font-medium text-right">Likes (vs. dislikes)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.05]">
                      {filteredContentClips.map((clip) => {
                        const dislikes = clip.youtube.dislikes ?? 4;
                        const ratio = (
                          (clip.youtube.likes / Math.max(1, clip.youtube.likes + dislikes)) *
                          100
                        ).toFixed(1);
                        return (
                          <tr
                            key={clip.clip_id}
                            onClick={() => onSelectClip(clip)}
                            className="group cursor-pointer transition-colors hover:bg-white/[0.03]"
                          >
                            <td className="py-3 pr-3">
                              <div className="flex items-start gap-3">
                                <div className="relative flex h-14 w-9 shrink-0 items-center justify-center rounded-md border border-white/15 bg-gradient-to-b from-zinc-800 to-zinc-950 font-mono text-[9px] font-bold text-zinc-200">
                                  SHORTS
                                  <span className="absolute right-0.5 bottom-0.5 rounded bg-black/85 px-1 text-[8px]">
                                    0:{clip.duration_seconds}
                                  </span>
                                </div>
                                <div className="min-w-0">
                                  <div className="max-w-[280px] truncate font-semibold text-foreground group-hover:text-sky-300">
                                    {clip.title}
                                  </div>
                                  <div className="mt-0.5 max-w-[280px] truncate text-[11px] text-muted-foreground">
                                    {clip.description}
                                  </div>
                                  <div className="mt-1 flex items-center gap-2 opacity-80 group-hover:opacity-100">
                                    <span className="rounded bg-white/[0.06] px-1.5 py-0.5 text-[10px] text-zinc-300">
                                      Details
                                    </span>
                                    <span className="rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] text-sky-300">
                                      Insights
                                    </span>
                                  </div>
                                </div>
                              </div>
                            </td>
                            <td className="py-3 pr-3">
                              <span
                                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium capitalize ${
                                  clip.visibility === 'unlisted'
                                    ? 'bg-amber-500/15 text-amber-300'
                                    : 'bg-emerald-500/15 text-emerald-400'
                                }`}
                              >
                                <Globe className="h-3 w-3" />
                                {clip.visibility ?? 'public'}
                              </span>
                            </td>
                            <td className="py-3 pr-3 text-muted-foreground">None</td>
                            <td className="py-3 pr-3 font-mono text-[11px] text-zinc-300">
                              {clip.published_at}
                            </td>
                            <td className="py-3 pr-3 text-right font-mono font-bold text-foreground tabular-nums">
                              {formatWholeNumber(clip.youtube.views)}
                            </td>
                            <td className="py-3 pr-3 text-right font-mono text-zinc-300">
                              {clip.youtube.comments}
                            </td>
                            <td className="py-3 text-right font-mono text-emerald-400">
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

      {/* 3. REACH TAB (Matches Video 3 00:58-01:05) */}
      {subTab === 'reach' && (
        <div className="cf-enter-up space-y-5">
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
            <KpiStatCard
              title="Views"
              valueText={formatCompactNumber(youtube.kpis.views.value)}
              deltaPct={youtube.kpis.views.delta_pct}
              active={reachMetric === 'views'}
              onClick={() => setReachMetric('views')}
              accentColor="#3ea6ff"
              icon={<Eye className="h-4 w-4 text-sky-400" />}
            />
            <KpiStatCard
              title="Unique viewers"
              valueText={formatCompactNumber(youtube.reach_funnel.unique_viewers)}
              subtitle={`${youtube.reach_funnel.avg_views_per_viewer}x views/viewer`}
              active={reachMetric === 'unique_viewers'}
              onClick={() => setReachMetric('unique_viewers')}
              accentColor="#a855f7"
              icon={<Users className="h-4 w-4 text-purple-400" />}
            />
            <KpiStatCard
              title="Impressions"
              valueText={formatCompactNumber(youtube.reach_funnel.impressions)}
              deltaPct={youtube.kpis.impressions.delta_pct}
              active={reachMetric === 'impressions'}
              onClick={() => setReachMetric('impressions')}
              accentColor="#3ea6ff"
              icon={<Sparkles className="h-4 w-4 text-sky-400" />}
            />
            <KpiStatCard
              title="Impressions CTR"
              valueText={`${youtube.reach_funnel.ctr_pct}%`}
              deltaPct={youtube.kpis.ctr_pct.delta_pct}
              subtitle="click-through rate"
              icon={<TrendingUp className="h-4 w-4 text-emerald-400" />}
            />
          </div>

          <StudioCard
            title="Reach Key Metrics Over Time"
            description="Views, Unique viewers, and Impressions trajectory."
          >
            <TimeSeriesAreaChart
              labels={reachChart.labels}
              series={reachChart.series}
              height={235}
            />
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
                  <div key={src.source} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="text-zinc-200">{src.source}</span>
                      <span className="font-mono text-zinc-300">
                        {formatCompactNumber(src.views)} ({src.share_pct}%)
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-white/[0.06]">
                      <div
                        className="h-full rounded-full bg-sky-400"
                        style={{ width: `${src.share_pct}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </StudioCard>

            {/* Subscriber Notifications (Exact Video 3 purple mobile push bell card!) */}
            <StudioCard
              className="lg:col-span-6"
              title="Subscriber notifications"
              description="Mobile push notifications · Excluding inbox delivery"
              badge={`${notif.notification_ctr_pct}% bell CTR`}
            >
              <div className="flex flex-col gap-5 sm:flex-row sm:items-center">
                <div className="flex h-28 w-24 shrink-0 flex-col items-center justify-center rounded-2xl border border-purple-500/40 bg-gradient-to-b from-purple-500/25 to-purple-950/30 p-3 text-center">
                  <Bell className="h-8 w-8 text-purple-400" />
                  <span className="mt-2 font-mono text-xs font-bold text-purple-200">
                    {notif.bell_enabled_pct}%
                  </span>
                  <span className="text-[9px] text-purple-300/80">All Bell</span>
                </div>
                <div className="flex-1 space-y-3 text-xs">
                  <div>
                    <div className="flex justify-between">
                      <span className="text-zinc-300">Turned on YouTube &amp; Bell</span>
                      <span className="font-mono font-semibold text-purple-300">
                        {notif.bell_enabled_pct}%
                      </span>
                    </div>
                    <div className="mt-1 h-2 w-full overflow-hidden rounded-full bg-white/[0.06]">
                      <div
                        className="h-full rounded-full bg-purple-400"
                        style={{ width: `${notif.bell_enabled_pct}%` }}
                      />
                    </div>
                  </div>
                  <div>
                    <div className="flex justify-between">
                      <span className="text-zinc-300">Notification click-through rate</span>
                      <span className="font-mono font-semibold text-sky-300">
                        {notif.notification_ctr_pct}%
                      </span>
                    </div>
                    <div className="mt-1 h-2 w-full overflow-hidden rounded-full bg-white/[0.06]">
                      <div
                        className="h-full rounded-full bg-sky-400"
                        style={{ width: `${Math.min(100, notif.notification_ctr_pct * 5)}%` }}
                      />
                    </div>
                  </div>
                  <div className="rounded-lg border border-white/[0.07] bg-black/35 px-3 py-2 text-[11px] text-muted-foreground">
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
                    <span className="flex items-center gap-1.5 text-zinc-200">
                      <ExternalLink className="h-3 w-3 text-sky-400" />
                      {ext.app}
                    </span>
                    <span className="font-mono text-zinc-300">{ext.share_pct}%</span>
                  </div>
                ))}
              </div>
            </StudioCard>

            <StudioCard title="YouTube search terms" description="Top search queries">
              <div className="space-y-2 text-xs">
                {youtube.search_terms.map((t) => (
                  <div key={t.term} className="flex items-center justify-between gap-2">
                    <span className="truncate text-zinc-200">{t.term}</span>
                    <span className="shrink-0 font-mono text-zinc-300">{t.share_pct}%</span>
                  </div>
                ))}
              </div>
            </StudioCard>

            <StudioCard title="Playlists featuring content" description="Watch time from playlists">
              <div className="space-y-2.5 text-xs">
                {playlistsFeaturing.map((pl) => (
                  <div key={pl.title} className="flex items-center justify-between gap-2">
                    <span className="truncate text-zinc-200">{pl.title}</span>
                    <span className="shrink-0 font-mono text-zinc-300">{pl.share_pct}%</span>
                  </div>
                ))}
              </div>
            </StudioCard>

            <StudioCard title="Content suggesting yours" description="Suggested Shorts & videos">
              <div className="space-y-2.5 text-xs">
                {contentSuggesting.map((cs) => (
                  <div key={cs.title} className="flex items-center justify-between gap-2">
                    <span className="truncate text-zinc-200">{cs.title}</span>
                    <span className="shrink-0 font-mono text-zinc-300">{cs.share_pct}%</span>
                  </div>
                ))}
              </div>
            </StudioCard>
          </div>
        </div>
      )}

      {/* 4. ENGAGEMENT TAB (Matches Video 3 01:06-01:12) */}
      {subTab === 'engagement' && (
        <div className="cf-enter-up space-y-5">
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
            <KpiStatCard
              title="Engaged views"
              valueText={formatCompactNumber(youtube.shorts_metrics.engaged_views)}
              subtitle="watched past opening"
              active={engageMetric === 'engaged_views'}
              onClick={() => setEngageMetric('engaged_views')}
              accentColor="#3ea6ff"
              icon={<Eye className="h-4 w-4 text-sky-400" />}
            />
            <KpiStatCard
              title="Average view duration"
              valueText={formatDurationSec(youtube.shorts_metrics.avg_view_duration_sec)}
              subtitle={`${youtube.shorts_metrics.avg_percentage_viewed}% avg viewed`}
              active={engageMetric === 'avg_duration'}
              onClick={() => setEngageMetric('avg_duration')}
              accentColor="#3ea6ff"
              icon={<Clock className="h-4 w-4 text-sky-400" />}
            />
            <KpiStatCard
              title="Likes"
              valueText={formatCompactNumber(youtube.shorts_metrics.likes)}
              subtitle={`${youtube.shorts_metrics.like_vs_dislike_pct}% vs dislikes`}
              active={engageMetric === 'likes'}
              onClick={() => setEngageMetric('likes')}
              accentColor="#22c55e"
              icon={<ThumbsUp className="h-4 w-4 text-emerald-400" />}
            />
            <KpiStatCard
              title="Shares"
              valueText={formatCompactNumber(youtube.shorts_metrics.shares)}
              subtitle={`${youtube.shorts_metrics.remixes} Shorts remixes`}
              active={engageMetric === 'shares'}
              onClick={() => setEngageMetric('shares')}
              accentColor="#f5b932"
              icon={<Share2 className="h-4 w-4 text-amber-400" />}
            />
          </div>

          <StudioCard
            title="Engagement Metric Trend"
            description="Engaged views, Average view duration, Likes, and Shares over time."
          >
            <TimeSeriesAreaChart
              labels={engageChart.labels}
              series={engageChart.series}
              valueFormatter={engageChart.formatter}
              height={225}
            />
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
                <RetentionCurveChart points={youtube.retention_curve} accentColor="#3ea6ff" />
                <div className="grid grid-cols-3 gap-2.5 text-xs">
                  <div className="rounded-lg border border-white/[0.08] bg-black/35 p-2.5">
                    <div className="text-[10px] text-muted-foreground">Intro (3s)</div>
                    <div className="mt-0.5 font-mono font-bold text-emerald-400">
                      {youtube.retention_highlights.intro_3s_pct}%
                    </div>
                  </div>
                  <div className="rounded-lg border border-white/[0.08] bg-black/35 p-2.5">
                    <div className="text-[10px] text-muted-foreground">Top Moment Spike</div>
                    <div className="mt-0.5 font-mono font-bold text-sky-300">
                      {youtube.retention_highlights.top_moment_pct}%
                    </div>
                  </div>
                  <div className="rounded-lg border border-white/[0.08] bg-black/35 p-2.5">
                    <div className="text-[10px] text-muted-foreground">End Retention</div>
                    <div className="mt-0.5 font-mono font-bold text-amber-300">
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
                        color: '#3ea6ff',
                      },
                      {
                        label: 'Swiped away',
                        pct: youtube.shorts_metrics.swiped_away_pct,
                        color: '#52525b',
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
                      className="flex items-center justify-between rounded-lg border border-white/[0.07] bg-black/35 px-3 py-2 text-xs"
                    >
                      <span className="flex min-w-0 items-center gap-2">
                        <Repeat className="h-3.5 w-3.5 shrink-0 text-sky-400" />
                        <span className="truncate text-zinc-200">{rx.title}</span>
                      </span>
                      <span className="shrink-0 font-mono text-sky-300">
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

      {/* 5. AUDIENCE TAB (Matches Video 3 01:13-01:19) */}
      {subTab === 'audience' && (
        <div className="cf-enter-up space-y-5">
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-3">
            <KpiStatCard
              title="Unique viewers"
              valueText={formatCompactNumber(youtube.audience.unique_viewers)}
              subtitle="estimated individuals"
              active={audienceMetric === 'unique_viewers'}
              onClick={() => setAudienceMetric('unique_viewers')}
              accentColor="#a855f7"
              icon={<Users className="h-4 w-4 text-purple-400" />}
            />
            <KpiStatCard
              title="Subscribers"
              valueText={`+${formatCompactNumber(youtube.kpis.subscribers_gained.value)}`}
              deltaPct={youtube.kpis.subscribers_gained.delta_pct}
              subtitle="net subscribers"
              active={audienceMetric === 'subscribers'}
              onClick={() => setAudienceMetric('subscribers')}
              accentColor="#22c55e"
              icon={<Activity className="h-4 w-4 text-emerald-400" />}
            />
            <KpiStatCard
              title="Returning vs New"
              valueText={`${Math.round(
                (youtube.audience.returning_viewers /
                  Math.max(1, youtube.audience.unique_viewers)) *
                  100,
              )}% returning`}
              subtitle={`${formatCompactNumber(youtube.audience.new_viewers)} new viewers`}
              icon={<Sparkles className="h-4 w-4 text-amber-400" />}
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
                    color: '#38bdf8',
                    values: youtube.audience.returning_vs_new_series.map((p) => p.new_viewers),
                    area: true,
                  },
                  {
                    id: 'ret',
                    label: 'Returning viewers',
                    color: '#a855f7',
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
              <ActivityHeatmapGrid matrix={youtube.audience.active_hours_heatmap} color="purple" />
            </StudioCard>
          </div>

          {/* Watch behavior row: Watch behavior tiers + Subtitles + Device Type + Subscribers */}
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-4">
            <StudioCard title="Audience by watch behavior" description="New, Casual & Regular viewers">
              <div className="space-y-3">
                {watchBehaviorTiers.map((tier) => (
                  <div key={tier.tier} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="font-medium text-zinc-200">{tier.tier}</span>
                      <span className="font-mono font-bold text-purple-300">{tier.pct}%</span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-white/[0.06]">
                      <div
                        className="h-full rounded-full bg-purple-500"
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
                  <div key={dev.device} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="flex items-center gap-1.5 text-zinc-200">
                        {deviceIcon(dev.device)}
                        {dev.device}
                      </span>
                      <span className="font-mono text-foreground">{dev.watch_time_pct}%</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
                      <div
                        className="h-full rounded-full bg-sky-400"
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
                  <div key={sub.language} className="space-y-1">
                    <div className="flex justify-between gap-2 text-xs">
                      <span className="truncate text-zinc-200">{sub.language}</span>
                      <span className="shrink-0 font-mono text-foreground">{sub.pct}%</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
                      <div
                        className="h-full rounded-full bg-sky-400"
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
                    color: '#52525b',
                  },
                  {
                    label: 'Subscribed',
                    value: youtube.audience.watch_time_subscription.subscribed_pct,
                    color: '#ef4444',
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
                  <div key={ag.bracket} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="font-mono text-zinc-300">{ag.bracket}</span>
                      <span className="font-mono text-foreground">{ag.pct}%</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
                      <div className="h-full rounded-full bg-purple-400" style={{ width: `${ag.pct}%` }} />
                    </div>
                  </div>
                ))}
                <div className="flex flex-wrap gap-3 border-t border-white/[0.07] pt-2 text-[11px]">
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
                    <span className="flex items-center gap-2 text-zinc-200">
                      <Globe className="h-3.5 w-3.5 text-sky-400" />
                      {geo.country}
                    </span>
                    <span className="font-mono text-foreground">{geo.views_pct}%</span>
                  </div>
                ))}
              </div>
            </StudioCard>

            <StudioCard title="What your audience watches" description="Interests across YouTube">
              <div className="space-y-2.5 text-xs">
                {whatAudienceWatches.map((item) => (
                  <div
                    key={item.title}
                    className="rounded-lg border border-white/[0.07] bg-black/35 p-2.5"
                  >
                    <div className="truncate font-medium text-foreground">{item.title}</div>
                    <div className="mt-0.5 flex justify-between text-[10px] text-muted-foreground">
                      <span>{item.channel} • {item.format}</span>
                      <span className="text-sky-300">{item.affinity}</span>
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
                      <div className="truncate font-medium text-zinc-200">{ch.channel_name}</div>
                      <div className="font-mono text-[10px] text-muted-foreground">{ch.handle}</div>
                    </div>
                    <span className="rounded bg-white/[0.06] px-2 py-0.5 font-mono text-[11px] text-sky-300">
                      {ch.overlap_pct}%
                    </span>
                  </div>
                ))}
              </div>
            </StudioCard>
          </div>
        </div>
      )}

      {/* 6. COMMENTS TAB (Matches Video 3 00:25-00:26) */}
      {subTab === 'comments' && (
        <div className="cf-enter-up">
          <StudioCard
            title="Channel & Video Comments"
            description="Filter Published, Most relevant & Unresponded viewer comments across Shorts."
            rightSlot={
              <div className="flex flex-wrap items-center gap-2">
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
                <div className="relative">
                  <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-muted-foreground" />
                  <input
                    type="text"
                    value={commentSearch}
                    onChange={(e) => setCommentSearch(e.target.value)}
                    placeholder="Search comments..."
                    aria-label="Search comments"
                    className="w-44 rounded-lg border border-white/[0.1] bg-black/50 py-1.5 pr-2.5 pl-8 text-xs text-foreground outline-none focus:border-white/30"
                  />
                </div>
              </div>
            }
          >
            <div className="space-y-3">
              {filteredComments.map((c) => (
                <div
                  key={c.id}
                  className="flex flex-col justify-between gap-3 rounded-xl border border-white/[0.08] bg-black/35 p-4 sm:flex-row sm:items-center"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="font-mono font-semibold text-sky-300">{c.author}</span>
                      <span className="text-muted-foreground">• {c.published_at}</span>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                          c.responded
                            ? 'bg-emerald-500/15 text-emerald-400'
                            : 'bg-amber-500/15 text-amber-300'
                        }`}
                      >
                        {c.responded ? 'Responded' : 'Unresponded'}
                      </span>
                    </div>
                    <p className="text-xs text-foreground">{c.text}</p>
                    <div className="text-[11px] text-muted-foreground">
                      On Short: <span className="text-zinc-300">{c.video_title}</span>
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-3 text-xs">
                    <span className="inline-flex items-center gap-1 font-mono text-zinc-300">
                      <ThumbsUp className="h-3.5 w-3.5 text-emerald-400" />
                      {c.likes}
                    </span>
                    <span className="inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] text-zinc-300">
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
                  className="studio-interactive-card flex flex-col justify-between rounded-xl p-4"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="rounded-md bg-sky-500/15 px-2 py-0.5 text-[10px] font-semibold text-sky-300">
                        {trend.niche_tag}
                      </span>
                      <span
                        className={`rounded-md px-2 py-0.5 text-[10px] font-semibold ${
                          trend.search_volume === 'High'
                            ? 'bg-emerald-500/15 text-emerald-400'
                            : 'bg-amber-500/15 text-amber-300'
                        }`}
                      >
                        {trend.search_volume} Volume
                      </span>
                    </div>
                    <h3 className="mt-2.5 text-sm font-bold text-foreground">{trend.topic}</h3>
                    <p className="mt-1.5 text-xs text-muted-foreground">{trend.opportunity_note}</p>
                  </div>
                  <div className="mt-4 flex items-center gap-1.5 text-xs font-semibold text-emerald-400">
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
                <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3.5">
                  <div className="text-[11px] text-emerald-300">Estimated Revenue</div>
                  <div className="mt-1 font-mono text-xl font-bold text-foreground">
                    {formatCurrencyUsd(youtube.revenue.estimated_revenue_usd)}
                  </div>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-black/40 p-3.5">
                  <div className="text-[11px] text-muted-foreground">Shorts RPM (per 1K)</div>
                  <div className="mt-1 font-mono text-xl font-bold text-foreground">
                    {formatCurrencyUsd(youtube.revenue.rpm_usd)}
                  </div>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-black/40 p-3.5">
                  <div className="text-[11px] text-muted-foreground">Playback-based CPM</div>
                  <div className="mt-1 font-mono text-xl font-bold text-foreground">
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
                    value: youtube.revenue.shorts_feed_ads_usd,
                    color: '#10b981',
                    displayText: formatCurrencyUsd(youtube.revenue.shorts_feed_ads_usd),
                  },
                  {
                    label: 'YouTube Premium',
                    value: youtube.revenue.youtube_premium_usd,
                    color: '#3ea6ff',
                    displayText: formatCurrencyUsd(youtube.revenue.youtube_premium_usd),
                  },
                  {
                    label: 'Watch Page Ads',
                    value: youtube.revenue.watch_page_ads_usd,
                    color: '#f5b932',
                    displayText: formatCurrencyUsd(youtube.revenue.watch_page_ads_usd),
                  },
                  {
                    label: 'Fan Funding / Super Thanks',
                    value: youtube.revenue.fan_funding_usd,
                    color: '#a855f7',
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
            <div className="space-y-5">
              <div className="space-y-2 rounded-xl border border-white/[0.08] bg-black/40 p-4">
                <div className="flex items-center justify-between text-xs">
                  <span className="flex items-center gap-1.5 font-semibold text-foreground">
                    <Award className="h-4 w-4 text-emerald-400" />
                    Subscribers Requirement
                  </span>
                  <span className="font-mono text-emerald-400">
                    {formatWholeNumber(youtube.revenue.ypp_progress.subscribers_current)} /{' '}
                    {formatWholeNumber(youtube.revenue.ypp_progress.subscribers_target)}
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
                  <div
                    className="h-full rounded-full bg-emerald-500"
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

              <div className="space-y-2 rounded-xl border border-white/[0.08] bg-black/40 p-4">
                <div className="flex items-center justify-between text-xs">
                  <span className="flex items-center gap-1.5 font-semibold text-foreground">
                    <Flame className="h-4 w-4 text-primary" />
                    Valid Public Shorts Views (90d)
                  </span>
                  <span className="font-mono text-primary">
                    {formatCompactNumber(youtube.revenue.ypp_progress.shorts_views_90d)} /{' '}
                    {formatCompactNumber(youtube.revenue.ypp_progress.shorts_views_target)}
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
                  <div
                    className="h-full rounded-full bg-primary"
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

      {/* YOUTUBE STUDIO ADVANCED MODE MODAL (from Video 3 00:58 & 01:24) */}
      {advancedOpen &&
        createPortal(
          <div
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
            role="dialog"
            aria-modal="true"
            aria-label="YouTube Studio Advanced Mode"
            onClick={() => setAdvancedOpen(false)}
          >
          <div
            className="cf-modal-enter max-h-[90vh] w-full max-w-5xl overflow-y-auto rounded-2xl border border-white/15 bg-[#0a0a0e] shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.08] bg-[#0a0a0e]/95 px-6 py-4 backdrop-blur-md">
              <div>
                <div className="text-sm font-bold text-foreground">
                  YouTube Studio — Advanced Mode
                </div>
                <div className="text-xs text-muted-foreground">
                  Multi-dimension comparison table across Content, Traffic Source, Geography, Device &amp; Subscription Status.
                </div>
              </div>
              <button
                type="button"
                onClick={() => setAdvancedOpen(false)}
                aria-label="Close Advanced Mode"
                className="cursor-pointer rounded-lg border border-white/10 bg-white/[0.05] p-2 text-zinc-300 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-5 p-6">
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

              <div className="overflow-x-auto rounded-xl border border-white/[0.08] bg-black/35 p-4">
                {advDimension === 'content' && (
                  <table className="w-full min-w-[680px] text-left text-xs">
                    <thead>
                      <tr className="border-b border-white/[0.08] text-[11px] text-muted-foreground">
                        <th className="pb-2 font-medium">Short</th>
                        <th className="pb-2 font-medium text-right">Views</th>
                        <th className="pb-2 font-medium text-right">Engaged views</th>
                        <th className="pb-2 font-medium text-right">Watch time (hrs)</th>
                        <th className="pb-2 font-medium text-right">Subscribers</th>
                        <th className="pb-2 font-medium text-right">Impressions</th>
                        <th className="pb-2 font-medium text-right">CTR</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.05]">
                      {total.top_clips.map((c) => (
                        <tr key={c.clip_id} className="hover:bg-white/[0.02]">
                          <td className="py-2 pr-3 font-medium text-foreground">{c.title}</td>
                          <td className="py-2 pr-3 text-right font-mono">{formatWholeNumber(c.youtube.views)}</td>
                          <td className="py-2 pr-3 text-right font-mono">{formatWholeNumber(c.youtube.engaged_views)}</td>
                          <td className="py-2 pr-3 text-right font-mono">{c.youtube.watch_time_hours}</td>
                          <td className="py-2 pr-3 text-right font-mono text-emerald-400">+{c.youtube.subs_gained}</td>
                          <td className="py-2 pr-3 text-right font-mono">{formatCompactNumber(c.youtube.impressions)}</td>
                          <td className="py-2 text-right font-mono">{c.youtube.ctr_pct}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}

                {advDimension === 'traffic' && (
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-white/[0.08] text-[11px] text-muted-foreground">
                        <th className="pb-2 font-medium">Traffic source</th>
                        <th className="pb-2 font-medium text-right">Views</th>
                        <th className="pb-2 font-medium text-right">Share %</th>
                        <th className="pb-2 font-medium text-right">Avg view duration</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.05]">
                      {youtube.traffic_sources.map((s) => (
                        <tr key={s.source}>
                          <td className="py-2.5 font-medium text-foreground">{s.source}</td>
                          <td className="py-2.5 text-right font-mono">{formatWholeNumber(s.views)}</td>
                          <td className="py-2.5 text-right font-mono text-sky-400">{s.share_pct}%</td>
                          <td className="py-2.5 text-right font-mono">{formatDurationSec(s.avg_duration_sec)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}

                {advDimension === 'geography' && (
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-white/[0.08] text-[11px] text-muted-foreground">
                        <th className="pb-2 font-medium">Geography</th>
                        <th className="pb-2 font-medium text-right">Views %</th>
                        <th className="pb-2 font-medium text-right">Watch time %</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.05]">
                      {youtube.audience.top_geographies.map((g) => (
                        <tr key={g.code}>
                          <td className="py-2.5 font-medium text-foreground">{g.country} ({g.code})</td>
                          <td className="py-2.5 text-right font-mono">{g.views_pct}%</td>
                          <td className="py-2.5 text-right font-mono text-sky-400">{g.watch_time_pct}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}

                {advDimension === 'device' && (
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-white/[0.08] text-[11px] text-muted-foreground">
                        <th className="pb-2 font-medium">Device type</th>
                        <th className="pb-2 font-medium text-right">Views</th>
                        <th className="pb-2 font-medium text-right">Watch time %</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.05]">
                      {deviceTypes.map((d) => (
                        <tr key={d.device}>
                          <td className="py-2.5 font-medium text-foreground">{d.device}</td>
                          <td className="py-2.5 text-right font-mono">{formatWholeNumber(d.views)}</td>
                          <td className="py-2.5 text-right font-mono text-sky-400">{d.watch_time_pct}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}

                {advDimension === 'subscription' && (
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-white/[0.08] text-[11px] text-muted-foreground">
                        <th className="pb-2 font-medium">Subscription status</th>
                        <th className="pb-2 font-medium text-right">Watch time %</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.05]">
                      <tr>
                        <td className="py-2.5 font-medium text-foreground">Not subscribed</td>
                        <td className="py-2.5 text-right font-mono">{youtube.audience.watch_time_subscription.not_subscribed_pct}%</td>
                      </tr>
                      <tr>
                        <td className="py-2.5 font-medium text-foreground">Subscribed</td>
                        <td className="py-2.5 text-right font-mono text-emerald-400">{youtube.audience.watch_time_subscription.subscribed_pct}%</td>
                      </tr>
                    </tbody>
                  </table>
                )}
              </div>
            </div>
          </div>
        </div>,
          document.body,
        )}
    </div>
  );
}
