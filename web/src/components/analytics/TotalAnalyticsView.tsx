import { useMemo, useState } from 'react';
import {
  ArrowRight,
  Clock,
  DollarSign,
  Eye,
  Flame,
  Heart,
  Plug,
  Search,
  Sparkles,
  TrendingUp,
  UserPlus,
  Users,
} from 'lucide-react';
import { FacebookBrandIcon, InstagramBrandIcon, YouTubeBrandIcon } from './PlatformIcons';
import {
  formatCompactNumber,
  formatCurrencyUsd,
  formatWholeNumber,
} from '../../data/analyticsMock';
import type {
  AnalyticsPlatformTab,
  AnalyticsSnapshot,
  CrossPlatformClipMetric,
} from '../../types/analytics';
import { StudioCard } from '../ui/StudioControls';
import { SegmentedControl } from '../ui/SegmentedControl';
import {
  DonutBreakdownChart,
  KpiStatCard,
  TimeSeriesAreaChart,
} from './charts/AnalyticsCharts';

type TotalChartMetric = 'views' | 'reach' | 'watch_time' | 'interactions' | 'followers';
type ClipSortKey = 'total_views' | 'youtube' | 'instagram' | 'facebook' | 'interactions';

export function TotalAnalyticsView({
  snapshot,
  onNavigatePlatform,
  onSelectClip,
}: {
  snapshot: AnalyticsSnapshot;
  onNavigatePlatform: (tab: AnalyticsPlatformTab) => void;
  onSelectClip: (clip: CrossPlatformClipMetric) => void;
}) {
  const { total } = snapshot;
  const [chartMetric, setChartMetric] = useState<TotalChartMetric>('views');
  const [clipSearch, setClipSearch] = useState('');
  const [clipSort, setClipSort] = useState<ClipSortKey>('total_views');

  const chartSeries = useMemo(() => {
    const labels = total.daily_series.map((d) => d.label);
    if (chartMetric === 'reach') {
      return {
        labels,
        formatter: formatCompactNumber,
        series: [
          {
            id: 'total',
            label: 'Combined Reach',
            color: '#f5b932',
            values: total.daily_series.map((d) => d.total_reach),
            dashed: true,
          },
          {
            id: 'youtube',
            label: 'YouTube Unique',
            color: '#ef4444',
            values: total.daily_series.map((d) => d.youtube_reach),
            area: true,
          },
          {
            id: 'instagram',
            label: 'Instagram Reach',
            color: '#ec4899',
            values: total.daily_series.map((d) => d.instagram_reach),
            area: true,
          },
          {
            id: 'facebook',
            label: 'Facebook Reach',
            color: '#3b82f6',
            values: total.daily_series.map((d) => d.facebook_reach),
            area: true,
          },
        ],
      };
    }
    if (chartMetric === 'watch_time') {
      return {
        labels,
        formatter: (v: number) => `${v.toFixed(1)}h`,
        series: [
          {
            id: 'total',
            label: 'Total Watch Hours',
            color: '#f5b932',
            values: total.daily_series.map((d) => d.total_watch_hours),
            dashed: true,
          },
          {
            id: 'youtube',
            label: 'YouTube',
            color: '#ef4444',
            values: total.daily_series.map((d) => d.youtube_watch_hours),
            area: true,
          },
          {
            id: 'instagram',
            label: 'Instagram',
            color: '#ec4899',
            values: total.daily_series.map((d) => d.instagram_watch_hours),
            area: true,
          },
          {
            id: 'facebook',
            label: 'Facebook',
            color: '#3b82f6',
            values: total.daily_series.map((d) => d.facebook_watch_hours),
            area: true,
          },
        ],
      };
    }
    if (chartMetric === 'interactions') {
      return {
        labels,
        formatter: formatCompactNumber,
        series: [
          {
            id: 'total',
            label: 'Combined Interactions',
            color: '#f5b932',
            values: total.daily_series.map((d) => d.total_interactions),
            dashed: true,
          },
          {
            id: 'youtube',
            label: 'YouTube',
            color: '#ef4444',
            values: total.daily_series.map((d) => d.youtube_interactions),
            area: true,
          },
          {
            id: 'instagram',
            label: 'Instagram',
            color: '#ec4899',
            values: total.daily_series.map((d) => d.instagram_interactions),
            area: true,
          },
          {
            id: 'facebook',
            label: 'Facebook',
            color: '#3b82f6',
            values: total.daily_series.map((d) => d.facebook_interactions),
            area: true,
          },
        ],
      };
    }
    if (chartMetric === 'followers') {
      return {
        labels,
        formatter: formatWholeNumber,
        series: [
          {
            id: 'total',
            label: 'Net Followers + Subs',
            color: '#f5b932',
            values: total.daily_series.map((d) => d.total_followers_gained),
            dashed: true,
          },
          {
            id: 'youtube',
            label: 'YouTube Subs',
            color: '#ef4444',
            values: total.daily_series.map((d) => d.youtube_subs_gained),
            area: true,
          },
          {
            id: 'instagram',
            label: 'Instagram Followers',
            color: '#ec4899',
            values: total.daily_series.map((d) => d.instagram_followers_gained),
            area: true,
          },
          {
            id: 'facebook',
            label: 'Facebook Follows',
            color: '#3b82f6',
            values: total.daily_series.map((d) => d.facebook_followers_gained),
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
          id: 'total',
          label: 'Total Cross-Platform Views',
          color: '#f5b932',
          values: total.daily_series.map((d) => d.total_views),
          dashed: true,
        },
        {
          id: 'youtube',
          label: 'YouTube Shorts',
          color: '#ef4444',
          values: total.daily_series.map((d) => d.youtube_views),
          area: true,
        },
        {
          id: 'instagram',
          label: 'Instagram Reels',
          color: '#ec4899',
          values: total.daily_series.map((d) => d.instagram_views),
          area: true,
        },
        {
          id: 'facebook',
          label: 'Facebook Reels',
          color: '#3b82f6',
          values: total.daily_series.map((d) => d.facebook_views),
          area: true,
        },
      ],
    };
  }, [chartMetric, total.daily_series]);

  const filteredClips = useMemo(() => {
    const q = clipSearch.trim().toLowerCase();
    const list = q
      ? total.top_clips.filter(
          (c) =>
            c.title.toLowerCase().includes(q) ||
            c.source_channel.toLowerCase().includes(q) ||
            c.clip_id.toLowerCase().includes(q),
        )
      : [...total.top_clips];

    list.sort((a, b) => {
      if (clipSort === 'youtube') return b.youtube.views - a.youtube.views;
      if (clipSort === 'instagram') return b.instagram.views - a.instagram.views;
      if (clipSort === 'facebook') return b.facebook.views - a.facebook.views;
      if (clipSort === 'interactions') return b.total_interactions - a.total_interactions;
      return b.total_views - a.total_views;
    });
    return list;
  }, [clipSearch, clipSort, total.top_clips]);

  const platformVisuals: Record<
    string,
    {
      icon: typeof YouTubeBrandIcon;
      color: string;
      border: string;
      badgeBg: string;
    }
  > = {
    youtube: {
      icon: YouTubeBrandIcon,
      color: '#ef4444',
      border: 'border-red-500/30',
      badgeBg: 'bg-red-500/15 text-red-400',
    },
    instagram: {
      icon: InstagramBrandIcon,
      color: '#ec4899',
      border: 'border-pink-500/30',
      badgeBg: 'bg-pink-500/15 text-pink-400',
    },
    facebook: {
      icon: FacebookBrandIcon,
      color: '#3b82f6',
      border: 'border-blue-500/30',
      badgeBg: 'bg-blue-500/15 text-blue-400',
    },
  };

  const getPlatformVisual = (platformId: string) => {
    const builtIn = platformVisuals[platformId];
    if (builtIn) return builtIn;
    const customMatch = (snapshot.custom_platforms ?? []).find((c) => c.id === platformId);
    return {
      icon: Plug,
      color: customMatch?.accent_color || '#38bdf8',
      border: 'border-sky-500/30',
      badgeBg: 'bg-sky-500/15 text-sky-400',
    };
  };

  return (
    <div className="cf-enter-up space-y-5" data-testid="analytics-view-total">
      {/* 6 Grand Cross-Platform KPIs (2 roomy 3-card rows on desktop so numbers never truncate) */}
      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-3">
        <KpiStatCard
          title={
            total.platform_share.length > 3
              ? `Total Views (${total.platform_share.length} Platforms)`
              : 'Total Views (All 3)'
          }
          valueText={formatCompactNumber(total.kpis.views.value)}
          deltaPct={total.kpis.views.delta_pct}
          subtitle="vs prev period"
          active={chartMetric === 'views'}
          onClick={() => setChartMetric('views')}
          icon={<Eye className="h-4 w-4 text-primary" />}
          sparkValues={total.daily_series.map((d) => d.total_views)}
          testId="total-kpi-views"
        />
        <KpiStatCard
          title="Total Unique Reach"
          valueText={formatCompactNumber(total.kpis.reach.value)}
          deltaPct={total.kpis.reach.delta_pct}
          subtitle="YT + IG + FB"
          active={chartMetric === 'reach'}
          onClick={() => setChartMetric('reach')}
          accentColor="#38bdf8"
          icon={<Users className="h-4 w-4 text-sky-400" />}
          sparkValues={total.daily_series.map((d) => d.total_reach)}
        />
        <KpiStatCard
          title="Total Watch Time"
          valueText={formatCompactNumber(total.kpis.watch_time_hours.value)}
          deltaPct={total.kpis.watch_time_hours.delta_pct}
          subtitle="hours watched"
          active={chartMetric === 'watch_time'}
          onClick={() => setChartMetric('watch_time')}
          accentColor="#a855f7"
          icon={<Clock className="h-4 w-4 text-purple-400" />}
          sparkValues={total.daily_series.map((d) => d.total_watch_hours)}
        />
        <KpiStatCard
          title="Total Interactions"
          valueText={formatCompactNumber(total.kpis.interactions.value)}
          deltaPct={total.kpis.interactions.delta_pct}
          subtitle="likes, shares, saves"
          active={chartMetric === 'interactions'}
          onClick={() => setChartMetric('interactions')}
          accentColor="#ec4899"
          icon={<Heart className="h-4 w-4 text-pink-400" />}
          sparkValues={total.daily_series.map((d) => d.total_interactions)}
        />
        <KpiStatCard
          title="Net Followers + Subs"
          valueText={`+${formatCompactNumber(total.kpis.followers_gained.value)}`}
          deltaPct={total.kpis.followers_gained.delta_pct}
          subtitle="new audience"
          active={chartMetric === 'followers'}
          onClick={() => setChartMetric('followers')}
          accentColor="#22c55e"
          icon={<UserPlus className="h-4 w-4 text-emerald-400" />}
          sparkValues={total.daily_series.map((d) => d.total_followers_gained)}
        />
        <KpiStatCard
          title="Engagement & Est. Rev"
          valueText={`${total.kpis.engagement_rate_pct.value}%`}
          deltaPct={total.kpis.engagement_rate_pct.delta_pct}
          subtitle={formatCurrencyUsd(total.kpis.estimated_revenue_usd.value)}
          accentColor="#10b981"
          icon={<DollarSign className="h-4 w-4 text-emerald-400" />}
        />
      </div>

      {/* Multi-Platform Comparison Chart + Platform Share Donut */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        <StudioCard
          className="xl:col-span-8"
          title="Cross-Platform Performance Over Time"
          description="Side-by-side daily comparison across YouTube Shorts, Instagram Reels, Facebook Reels & Combined Total."
          badge={snapshot.date_range}
          rightSlot={
            <SegmentedControl<TotalChartMetric>
              size="sm"
              aria-label="Total chart metric"
              value={chartMetric}
              onChange={setChartMetric}
              options={[
                { value: 'views', label: 'Views' },
                { value: 'reach', label: 'Reach' },
                { value: 'watch_time', label: 'Watch Hrs' },
                { value: 'interactions', label: 'Engagement' },
                { value: 'followers', label: 'Followers' },
              ]}
            />
          }
        >
          <TimeSeriesAreaChart
            labels={chartSeries.labels}
            series={chartSeries.series}
            valueFormatter={chartSeries.formatter}
            height={250}
          />
        </StudioCard>

        <StudioCard
          className="xl:col-span-4"
          title="Platform View Share"
          description="Distribution of total views and audience growth across all 3 destinations."
        >
          <div className="space-y-5">
            <DonutBreakdownChart
              centerTop={formatCompactNumber(total.kpis.views.value)}
              centerBottom="Total Views"
              segments={total.platform_share.map((p) => ({
                label: p.label,
                value: p.views,
                color: getPlatformVisual(p.platform).color,
                displayText: `${p.views_share_pct}%`,
              }))}
            />

            <div className="space-y-2 border-t border-border/60 pt-4 text-xs">
              {total.platform_share.map((p) => (
                <div key={p.platform} className="flex items-center justify-between">
                  <span className="text-muted-foreground">{p.label} Followers</span>
                  <span className="font-mono font-semibold text-foreground tabular-nums">
                    {formatCompactNumber(p.followers_total)}{' '}
                    <span className="text-emerald-400">(+{formatCompactNumber(p.followers_gained)})</span>
                  </span>
                </div>
              ))}
            </div>
          </div>
        </StudioCard>
      </div>

      {/* 3 Platform Health Summary Cards with Direct Drill-Down */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {total.platform_share.map((card) => {
          const meta = getPlatformVisual(card.platform);
          const Icon = meta.icon;
          const conn = snapshot.connected_sources[card.platform];
          return (
            <div
              key={card.platform}
              className={`studio-interactive-card flex flex-col justify-between rounded-xl border ${meta.border} p-5`}
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <div className={`flex h-9 w-9 items-center justify-center rounded-lg ${meta.badgeBg}`}>
                      <Icon className="h-4 w-4" />
                    </div>
                    <div>
                      <div className="text-sm font-bold text-foreground">{card.label}</div>
                      <div className="text-[11px] text-muted-foreground">
                        {conn?.account_name || 'Connected Account'} •{' '}
                        <span className={conn?.connected ? 'text-emerald-400' : 'text-amber-300'}>
                          {conn?.connected ? 'Live API' : 'Demo Telemetry'}
                        </span>
                      </div>
                    </div>
                  </div>
                  <span className="rounded-md bg-muted px-2 py-1 font-mono text-xs font-semibold text-foreground">
                    {card.views_share_pct}% share
                  </span>
                </div>

                <div className="mt-4 grid grid-cols-3 gap-2.5 rounded-xl border border-border/60 bg-background/50 p-3 text-xs">
                  <div>
                    <div className="text-[10px] text-muted-foreground">Views</div>
                    <div className="mt-0.5 font-mono font-bold text-foreground">
                      {formatCompactNumber(card.views)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-muted-foreground">Reach</div>
                    <div className="mt-0.5 font-mono font-bold text-foreground">
                      {formatCompactNumber(card.reach)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-muted-foreground">Hook Hold</div>
                    <div className="mt-0.5 font-mono font-bold text-emerald-400">
                      {card.hook_hold_pct}%
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-muted-foreground">Avg Watch</div>
                    <div className="mt-0.5 font-mono font-semibold text-foreground">
                      {card.avg_watch_seconds}s
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-muted-foreground">Eng. Rate</div>
                    <div className="mt-0.5 font-mono font-semibold text-foreground">
                      {card.engagement_rate_pct}%
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-muted-foreground">Shares / 1K</div>
                    <div className="mt-0.5 font-mono font-semibold text-primary">
                      {card.shares_per_1k}
                    </div>
                  </div>
                </div>
              </div>

              <button
                type="button"
                onClick={() => onNavigatePlatform(card.platform)}
                className="mt-4 inline-flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-lg border border-border bg-muted/70 px-3 py-2 text-xs font-semibold text-foreground transition-colors hover:border-primary/60 hover:bg-muted"
              >
                Open {card.label} Analytics
                <ArrowRight className="h-3.5 w-3.5 text-primary" />
              </button>
            </div>
          );
        })}
      </div>

      {/* Source Channel Attribution + Upload Slot Performance */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        <StudioCard
          className="xl:col-span-7"
          title="8-Channel Source Attribution"
          description="Which source creators produce the highest combined views, retention, and engagement across your ClipForge channels."
          badge={`${total.source_channels.length} channels`}
        >
          <div className="overflow-x-auto">
            <table className="w-full min-w-[540px] text-left text-xs">
              <thead>
                <tr className="border-b border-border/70 text-[11px] text-muted-foreground">
                  <th className="pb-2.5 font-medium">Source Channel</th>
                  <th className="pb-2.5 font-medium">Clips</th>
                  <th className="pb-2.5 font-medium">Total Views</th>
                  <th className="pb-2.5 font-medium">Platform Split (YT / IG / FB)</th>
                  <th className="pb-2.5 font-medium">Avg Retention</th>
                  <th className="pb-2.5 font-medium text-right">Best On</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/40">
                {total.source_channels.map((ch) => {
                  const tot = Math.max(1, ch.total_views);
                  const ytW = (ch.youtube_views / tot) * 100;
                  const igW = (ch.instagram_views / tot) * 100;
                  const fbW = Math.max(0, 100 - ytW - igW);
                  return (
                    <tr key={ch.channel_id} className="hover:bg-white/[0.02]">
                      <td className="py-2.5 pr-3">
                        <div className="font-semibold text-foreground">{ch.channel_name}</div>
                        <div className="font-mono text-[10px] text-muted-foreground">
                          {ch.handle || ch.channel_id} • score {ch.avg_score}
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-slate-300">{ch.clips_published}</td>
                      <td className="py-2.5 pr-3 font-mono font-semibold text-foreground tabular-nums">
                        {formatCompactNumber(ch.total_views)}
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="flex h-2 w-32 overflow-hidden rounded-full bg-muted">
                          <div style={{ width: `${ytW}%` }} className="bg-red-500" />
                          <div style={{ width: `${igW}%` }} className="bg-pink-500" />
                          <div style={{ width: `${fbW}%` }} className="bg-blue-500" />
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-emerald-400">
                        {ch.avg_retention_pct}%
                      </td>
                      <td className="py-2.5 text-right">
                        <span
                          className={`inline-block rounded-md px-2 py-0.5 text-[10px] font-semibold uppercase ${
                            platformVisuals[ch.best_platform].badgeBg
                          }`}
                        >
                          {ch.best_platform}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </StudioCard>

        <StudioCard
          className="xl:col-span-5"
          title="Schedule Slot & Backlog Performance"
          description="Average cross-platform views per 10-min upload slot (50/50 fresh Cclips/ vs Pclips/ backlog)."
          badge="07:00 Cadence"
        >
          <div className="space-y-3">
            {total.slot_performance.map((slot) => {
              const maxSlotViews = Math.max(
                1,
                ...total.slot_performance.map((s) => s.avg_views),
              );
              const pct = Math.round((slot.avg_views / maxSlotViews) * 100);
              return (
                <div
                  key={slot.slot_time}
                  className="rounded-lg border border-border/60 bg-background/50 p-3"
                >
                  <div className="flex items-center justify-between text-xs">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-primary">{slot.slot_time}</span>
                      <span
                        className={`rounded-sm px-1.5 py-0.5 font-mono text-[10px] ${
                          slot.pool === 'Cclips'
                            ? 'bg-emerald-500/15 text-emerald-300'
                            : 'bg-sky-500/15 text-sky-300'
                        }`}
                      >
                        {slot.pool}
                      </span>
                    </div>
                    <div className="flex items-center gap-3 font-mono text-[11px]">
                      <span className="text-muted-foreground">Hook {slot.avg_hook_pct}%</span>
                      <span className="font-semibold text-foreground">
                        {formatCompactNumber(slot.avg_views)} avg
                      </span>
                    </div>
                  </div>
                  <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-muted">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-amber-500 to-amber-300"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </StudioCard>
      </div>

      {/* Cross-Platform Clip Leaderboard */}
      <StudioCard
        title="Cross-Platform Top Clips Leaderboard"
        description="Compare the same ClipForge clip side-by-side across YouTube Shorts, Instagram Reels, and Facebook Reels. Click any row for deep retention & engagement details."
        badge={`${filteredClips.length} clips`}
        rightSlot={
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-muted-foreground" />
              <input
                type="text"
                value={clipSearch}
                onChange={(e) => setClipSearch(e.target.value)}
                placeholder="Filter clips or creator..."
                aria-label="Filter cross-platform clips"
                className="w-44 rounded-lg border border-border bg-muted py-1.5 pr-2.5 pl-8 text-xs text-foreground outline-none focus:border-primary"
              />
            </div>
            <select
              value={clipSort}
              onChange={(e) => setClipSort(e.target.value as ClipSortKey)}
              aria-label="Sort clips by metric"
              className="rounded-lg border border-border bg-muted px-2.5 py-1.5 text-xs text-foreground outline-none focus:border-primary"
            >
              <option value="total_views">Sort: Total Views</option>
              <option value="youtube">Sort: YouTube Views</option>
              <option value="instagram">Sort: Instagram Views</option>
              <option value="facebook">Sort: Facebook Views</option>
              <option value="interactions">Sort: Interactions</option>
            </select>
          </div>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full min-w-[740px] text-left text-xs">
            <thead>
              <tr className="border-b border-border/70 text-[11px] text-muted-foreground">
                <th className="pb-2.5 font-medium">Clip / Source</th>
                <th className="pb-2.5 font-medium">Slot / Style</th>
                <th className="pb-2.5 font-medium text-right text-red-400">YouTube</th>
                <th className="pb-2.5 font-medium text-right text-pink-400">Instagram</th>
                <th className="pb-2.5 font-medium text-right text-blue-400">Facebook</th>
                <th className="pb-2.5 font-medium text-right text-primary">Total Views</th>
                <th className="pb-2.5 font-medium text-right">Interactions</th>
                <th className="pb-2.5 font-medium text-right">Winner</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/40">
              {filteredClips.map((clip) => (
                <tr
                  key={clip.clip_id}
                  onClick={() => onSelectClip(clip)}
                  className="cursor-pointer transition-colors hover:bg-primary/5"
                >
                  <td className="py-3 pr-3">
                    <div className="flex items-center gap-2">
                      <Flame className="h-3.5 w-3.5 shrink-0 text-primary" />
                      <div className="min-w-0">
                        <div className="max-w-[260px] truncate font-semibold text-foreground">
                          {clip.title}
                        </div>
                        <div className="text-[10px] text-muted-foreground">
                          {clip.source_channel} • {clip.duration_seconds}s • {clip.published_at}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td className="py-3 pr-3">
                    <div className="font-mono text-[11px] text-slate-300">
                      {clip.upload_slot} ({clip.source_pool})
                    </div>
                    <div className="text-[10px] text-muted-foreground">
                      <Sparkles className="mr-1 inline h-2.5 w-2.5 text-primary" />
                      {clip.facecam_layout} • {clip.subtitle_font}
                    </div>
                  </td>
                  <td className="py-3 pr-3 text-right font-mono text-slate-200 tabular-nums">
                    {formatCompactNumber(clip.youtube.views)}
                  </td>
                  <td className="py-3 pr-3 text-right font-mono text-slate-200 tabular-nums">
                    {formatCompactNumber(clip.instagram.views)}
                  </td>
                  <td className="py-3 pr-3 text-right font-mono text-slate-200 tabular-nums">
                    {formatCompactNumber(clip.facebook.views)}
                  </td>
                  <td className="py-3 pr-3 text-right font-mono font-bold text-primary tabular-nums">
                    {formatCompactNumber(clip.total_views)}
                  </td>
                  <td className="py-3 pr-3 text-right font-mono text-slate-300 tabular-nums">
                    <TrendingUp className="mr-1 inline h-3 w-3 text-emerald-400" />
                    {formatCompactNumber(clip.total_interactions)}
                  </td>
                  <td className="py-3 text-right">
                    <span
                      className={`inline-block rounded-md px-2 py-0.5 text-[10px] font-semibold uppercase ${
                        platformVisuals[clip.best_platform].badgeBg
                      }`}
                    >
                      {clip.best_platform}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </StudioCard>
    </div>
  );
}
