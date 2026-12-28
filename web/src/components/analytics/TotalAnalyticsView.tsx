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
  formatPlatformStatusLabel,
  formatWholeNumber,
} from '../../utils/analyticsSnapshot';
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
            color: 'var(--cf-primary)',
            values: total.daily_series.map((d) => d.total_reach),
            dashed: true,
          },
          {
            id: 'youtube',
            label: 'YouTube Unique',
            color: 'var(--cf-primary)',
            values: total.daily_series.map((d) => d.youtube_reach),
            area: true,
          },
          {
            id: 'instagram',
            label: 'Instagram Reach',
            color: 'var(--cf-text-secondary)',
            values: total.daily_series.map((d) => d.instagram_reach),
            area: true,
          },
          {
            id: 'facebook',
            label: 'Facebook Reach',
            color: 'var(--cf-muted)',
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
            color: 'var(--cf-primary)',
            values: total.daily_series.map((d) => d.total_watch_hours),
            dashed: true,
          },
          {
            id: 'youtube',
            label: 'YouTube',
            color: 'var(--cf-primary)',
            values: total.daily_series.map((d) => d.youtube_watch_hours),
            area: true,
          },
          {
            id: 'instagram',
            label: 'Instagram',
            color: 'var(--cf-text-secondary)',
            values: total.daily_series.map((d) => d.instagram_watch_hours),
            area: true,
          },
          {
            id: 'facebook',
            label: 'Facebook',
            color: 'var(--cf-muted)',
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
            color: 'var(--cf-primary)',
            values: total.daily_series.map((d) => d.total_interactions),
            dashed: true,
          },
          {
            id: 'youtube',
            label: 'YouTube',
            color: 'var(--cf-primary)',
            values: total.daily_series.map((d) => d.youtube_interactions),
            area: true,
          },
          {
            id: 'instagram',
            label: 'Instagram',
            color: 'var(--cf-text-secondary)',
            values: total.daily_series.map((d) => d.instagram_interactions),
            area: true,
          },
          {
            id: 'facebook',
            label: 'Facebook',
            color: 'var(--cf-muted)',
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
            color: 'var(--cf-primary)',
            values: total.daily_series.map((d) => d.total_followers_gained),
            dashed: true,
          },
          {
            id: 'youtube',
            label: 'YouTube Subs',
            color: 'var(--cf-primary)',
            values: total.daily_series.map((d) => d.youtube_subs_gained),
            area: true,
          },
          {
            id: 'instagram',
            label: 'Instagram Followers',
            color: 'var(--cf-text-secondary)',
            values: total.daily_series.map((d) => d.instagram_followers_gained),
            area: true,
          },
          {
            id: 'facebook',
            label: 'Facebook Follows',
            color: 'var(--cf-muted)',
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
          color: 'var(--cf-primary)',
          values: total.daily_series.map((d) => d.total_views),
          dashed: true,
        },
        {
          id: 'youtube',
          label: 'YouTube Shorts',
          color: 'var(--cf-primary)',
          values: total.daily_series.map((d) => d.youtube_views),
          area: true,
        },
        {
          id: 'instagram',
          label: 'Instagram Reels',
          color: 'var(--cf-text-secondary)',
          values: total.daily_series.map((d) => d.instagram_views),
          area: true,
        },
        {
          id: 'facebook',
          label: 'Facebook Reels',
          color: 'var(--cf-muted)',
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
      badgeBg: string;
    }
  > = {
    youtube: {
      icon: YouTubeBrandIcon,
      color: 'var(--cf-primary)',
      badgeBg: 'border border-[var(--cf-outline)] bg-accent text-foreground',
    },
    instagram: {
      icon: InstagramBrandIcon,
      color: 'var(--cf-text-secondary)',
      badgeBg: 'border border-border bg-[var(--cf-surface-elevated)] text-[var(--cf-text-secondary)]',
    },
    facebook: {
      icon: FacebookBrandIcon,
      color: 'var(--cf-muted)',
      badgeBg: 'border border-border/70 bg-[var(--cf-surface-recessed)] text-muted-foreground',
    },
  };

  const getPlatformVisual = (platformId: string) => {
    if (Object.hasOwn(platformVisuals, platformId)) {
      return platformVisuals[platformId];
    }
    return {
      icon: Plug,
      color: 'var(--cf-outline-strong)',
      badgeBg: 'border border-border bg-accent text-foreground',
    };
  };

  const formatSignedCompact = (value: number): string => {
    const formatted = formatCompactNumber(value);
    return value > 0 ? `+${formatted}` : formatted;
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
          icon={<Eye className="h-4 w-4" />}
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
          icon={<Users className="h-4 w-4" />}
          sparkValues={total.daily_series.map((d) => d.total_reach)}
        />
        <KpiStatCard
          title="Total Watch Time"
          valueText={formatCompactNumber(total.kpis.watch_time_hours.value)}
          deltaPct={total.kpis.watch_time_hours.delta_pct}
          subtitle="hours watched"
          active={chartMetric === 'watch_time'}
          onClick={() => setChartMetric('watch_time')}
          icon={<Clock className="h-4 w-4" />}
          sparkValues={total.daily_series.map((d) => d.total_watch_hours)}
        />
        <KpiStatCard
          title="Total Interactions"
          valueText={formatCompactNumber(total.kpis.interactions.value)}
          deltaPct={total.kpis.interactions.delta_pct}
          subtitle="likes, shares, saves"
          active={chartMetric === 'interactions'}
          onClick={() => setChartMetric('interactions')}
          icon={<Heart className="h-4 w-4" />}
          sparkValues={total.daily_series.map((d) => d.total_interactions)}
        />
        <KpiStatCard
          title="Net Followers + Subs"
          valueText={formatSignedCompact(total.kpis.followers_gained.value)}
          deltaPct={total.kpis.followers_gained.delta_pct}
          subtitle="new audience"
          active={chartMetric === 'followers'}
          onClick={() => setChartMetric('followers')}
          icon={<UserPlus className="h-4 w-4" />}
          sparkValues={total.daily_series.map((d) => d.total_followers_gained)}
        />
        <KpiStatCard
          title="Engagement & Est. Rev"
          valueText={`${total.kpis.engagement_rate_pct.value}%`}
          deltaPct={total.kpis.engagement_rate_pct.delta_pct}
          subtitle={formatCurrencyUsd(total.kpis.estimated_revenue_usd.value)}
          icon={<DollarSign className="h-4 w-4" />}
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
                    <span className="text-[var(--cf-text-secondary)]">
                      ({formatSignedCompact(p.followers_gained)})
                    </span>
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
              className="cf-glass-panel flex flex-col justify-between rounded-3xl p-5 transition-colors hover:border-[var(--cf-outline-strong)]"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-3">
                    <div className="flex h-10 w-10 items-center justify-center rounded-2xl border border-border bg-accent text-foreground">
                      <Icon className="h-4 w-4" />
                    </div>
                    <div>
                      <div className="text-sm font-bold text-foreground">{card.label}</div>
                      <div className="text-[11px] text-muted-foreground">
                        {conn?.account_name || 'Not Connected'} •{' '}
                        <span className="font-medium text-foreground">
                          {formatPlatformStatusLabel(conn)}
                        </span>
                      </div>
                    </div>
                  </div>
                  <span className="rounded-full border border-border bg-accent px-2.5 py-1 font-mono text-xs font-semibold text-foreground">
                    {card.views_share_pct}% share
                  </span>
                </div>

                <div className="cf-recessed-surface mt-4 grid grid-cols-3 gap-2.5 rounded-2xl p-3.5 text-xs">
                  <div>
                    <div className="text-[10px] text-muted-foreground">Views</div>
                    <div className="mt-0.5 font-mono font-bold text-foreground tabular-nums">
                      {formatCompactNumber(card.views)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-muted-foreground">Reach</div>
                    <div className="mt-0.5 font-mono font-bold text-foreground tabular-nums">
                      {formatCompactNumber(card.reach)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-muted-foreground">Hook Hold</div>
                    <div className="mt-0.5 font-mono font-bold text-foreground tabular-nums">
                      {card.hook_hold_pct}%
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-muted-foreground">Avg Watch</div>
                    <div className="mt-0.5 font-mono font-semibold text-foreground tabular-nums">
                      {card.avg_watch_seconds}s
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-muted-foreground">Eng. Rate</div>
                    <div className="mt-0.5 font-mono font-semibold text-foreground tabular-nums">
                      {card.engagement_rate_pct}%
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-muted-foreground">Shares / 1K</div>
                    <div className="mt-0.5 font-mono font-semibold text-foreground tabular-nums">
                      {card.shares_per_1k}
                    </div>
                  </div>
                </div>
              </div>

              <button
                type="button"
                onClick={() => onNavigatePlatform(card.platform)}
                className="mt-4 inline-flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-full border border-border bg-accent px-3.5 py-2 text-xs font-semibold text-foreground transition-colors hover:border-[var(--cf-outline-strong)] hover:bg-[var(--cf-surface-elevated)]"
              >
                Open {card.label} Analytics
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
          );
        })}
      </div>

      {/* Source Channel Attribution + Upload Slot Performance */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        <StudioCard
          className="xl:col-span-7"
          title="Channel Source Attribution"
          description="Source creator performance across synced ClipForge uploads."
          badge={`${total.source_channels.length} channels`}
        >
          {total.source_channels.length === 0 ? (
            <div className="cf-recessed-surface flex h-36 items-center justify-center rounded-2xl px-4 text-center text-xs text-muted-foreground">
              No synced channel attribution yet. Sync live APIs after publishing clips to inspect per-channel breakdown.
            </div>
          ) : (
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
                  const tot = ch.total_views;
                  const ytW = tot > 0 ? (ch.youtube_views / tot) * 100 : 0;
                  const igW = tot > 0 ? (ch.instagram_views / tot) * 100 : 0;
                  const fbW = tot > 0 ? (ch.facebook_views / tot) * 100 : 0;
                  return (
                    <tr key={ch.channel_id} className="transition-colors hover:bg-accent/40">
                      <td className="py-2.5 pr-3">
                        <div className="font-semibold text-foreground">{ch.channel_name}</div>
                        <div className="font-mono text-[10px] text-muted-foreground">
                          {ch.handle || ch.channel_id} • score {ch.avg_score}
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-[var(--cf-text-secondary)]">
                        {ch.clips_published}
                      </td>
                      <td className="py-2.5 pr-3 font-mono font-semibold text-foreground tabular-nums">
                        {formatCompactNumber(ch.total_views)}
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="flex h-2 w-32 overflow-hidden rounded-full border border-border/50 bg-[var(--cf-surface-elevated)]">
                          <div style={{ width: `${ytW}%`, backgroundColor: 'var(--cf-primary)' }} />
                          <div
                            style={{ width: `${igW}%`, backgroundColor: 'var(--cf-text-secondary)' }}
                          />
                          <div
                            style={{ width: `${fbW}%`, backgroundColor: 'var(--cf-outline-strong)' }}
                          />
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 font-mono font-semibold text-foreground">
                        {ch.avg_retention_pct}%
                      </td>
                      <td className="py-2.5 text-right">
                        <span
                          className={`inline-block rounded-full px-2.5 py-0.5 text-[10px] font-semibold uppercase ${
                            getPlatformVisual(ch.best_platform).badgeBg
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
          )}
        </StudioCard>

        <StudioCard
          className="xl:col-span-5"
          title="Schedule Slot & Backlog Performance"
          description="Average cross-platform views per 10-min upload slot (50/50 fresh Cclips/ vs Pclips/ backlog)."
          badge="07:00 Cadence"
        >
          {total.slot_performance.length === 0 ? (
            <div className="cf-recessed-surface flex h-36 items-center justify-center rounded-2xl px-4 text-center text-xs text-muted-foreground">
              No synced upload slot metrics yet.
            </div>
          ) : (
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
                  className="cf-recessed-surface rounded-2xl p-3"
                >
                  <div className="flex items-center justify-between text-xs">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-foreground">{slot.slot_time}</span>
                      <span
                        className={`rounded-full border px-2 py-0.5 font-mono text-[10px] ${
                          slot.pool === 'Cclips'
                            ? 'border-[var(--cf-outline-strong)] bg-primary font-semibold text-primary-foreground'
                            : 'border-border bg-[var(--cf-surface-elevated)] text-[var(--cf-text-secondary)]'
                        }`}
                      >
                        {slot.pool}
                      </span>
                    </div>
                    <div className="flex items-center gap-3 font-mono text-[11px]">
                      <span className="text-muted-foreground">Hook {slot.avg_hook_pct}%</span>
                      <span className="font-semibold text-foreground tabular-nums">
                        {formatCompactNumber(slot.avg_views)} avg
                      </span>
                    </div>
                  </div>
                  <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                    <div
                      className="h-full rounded-full bg-primary transition-all"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              );
            })}
            </div>
          )}
        </StudioCard>
      </div>

      {/* Cross-Platform Clip Leaderboard */}
      <StudioCard
        title="Cross-Platform Top Clips Leaderboard"
        description="Compare the same ClipForge clip side-by-side across YouTube Shorts, Instagram Reels, and Facebook Reels. Click any row for deep retention & engagement details."
        badge={`${filteredClips.length} clips`}
        rightSlot={
          <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
            <div className="relative w-full sm:w-auto">
              <Search className="pointer-events-none absolute top-2 left-3 h-3.5 w-3.5 text-muted-foreground" />
              <input
                type="text"
                value={clipSearch}
                onChange={(e) => setClipSearch(e.target.value)}
                placeholder="Filter clips or creator..."
                aria-label="Filter cross-platform clips"
                className="cf-recessed-surface w-full rounded-full py-1.5 pr-3 pl-8 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)] sm:w-48"
              />
            </div>
            <select
              value={clipSort}
              onChange={(e) => setClipSort(e.target.value as ClipSortKey)}
              aria-label="Sort clips by metric"
              className="cf-recessed-surface cursor-pointer rounded-full px-3 py-1.5 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
            >
              <option value="total_views" className="bg-card text-foreground">Sort: Total Views</option>
              <option value="youtube" className="bg-card text-foreground">Sort: YouTube Views</option>
              <option value="instagram" className="bg-card text-foreground">Sort: Instagram Views</option>
              <option value="facebook" className="bg-card text-foreground">Sort: Facebook Views</option>
              <option value="interactions" className="bg-card text-foreground">Sort: Interactions</option>
            </select>
          </div>
        }
      >
        {filteredClips.length === 0 ? (
          <div className="cf-recessed-surface flex h-32 items-center justify-center rounded-2xl px-4 text-center text-xs text-muted-foreground">
            No synced video metrics yet. Sync live APIs or import a real analytics_snapshot.json to view per-video performance.
          </div>
        ) : (
          <div className="overflow-x-auto">
          <table className="w-full min-w-[740px] text-left text-xs">
            <thead>
              <tr className="border-b border-border/70 text-[11px] text-muted-foreground">
                <th className="pb-2.5 font-medium">Clip / Source</th>
                <th className="pb-2.5 font-medium">Slot / Style</th>
                <th className="pb-2.5 font-medium text-right">YouTube</th>
                <th className="pb-2.5 font-medium text-right">Instagram</th>
                <th className="pb-2.5 font-medium text-right">Facebook</th>
                <th className="pb-2.5 font-medium text-right text-foreground">Total Views</th>
                <th className="pb-2.5 font-medium text-right">Interactions</th>
                <th className="pb-2.5 font-medium text-right">Winner</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/40">
              {filteredClips.map((clip) => (
                <tr
                  key={clip.clip_id}
                  onClick={() => onSelectClip(clip)}
                  className="cursor-pointer transition-colors hover:bg-accent/50"
                >
                  <td className="py-3 pr-3">
                    <div className="flex items-center gap-2.5">
                      <Flame className="h-3.5 w-3.5 shrink-0 text-foreground" />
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
                    <div className="font-mono text-[11px] text-[var(--cf-text-secondary)]">
                      {clip.upload_slot} ({clip.source_pool})
                    </div>
                    <div className="text-[10px] text-muted-foreground">
                      <Sparkles className="mr-1 inline h-2.5 w-2.5 text-foreground" />
                      {clip.facecam_layout} • {clip.subtitle_font}
                    </div>
                  </td>
                  <td className="py-3 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                    {formatCompactNumber(clip.youtube.views)}
                  </td>
                  <td className="py-3 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                    {formatCompactNumber(clip.instagram.views)}
                  </td>
                  <td className="py-3 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                    {formatCompactNumber(clip.facebook.views)}
                  </td>
                  <td className="py-3 pr-3 text-right font-mono font-bold text-foreground tabular-nums">
                    {formatCompactNumber(clip.total_views)}
                  </td>
                  <td className="py-3 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                    <TrendingUp className="mr-1 inline h-3 w-3 text-foreground" />
                    {formatCompactNumber(clip.total_interactions)}
                  </td>
                  <td className="py-3 text-right">
                    <span
                      className={`inline-block rounded-full px-2.5 py-0.5 text-[10px] font-semibold uppercase ${
                        getPlatformVisual(clip.best_platform).badgeBg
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
        )}
      </StudioCard>
    </div>
  );
}
