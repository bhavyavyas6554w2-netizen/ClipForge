import { useMemo, useState } from 'react';
import {
  Award,
  Clock,
  DollarSign,
  Eye,
  Heart,
  Link2,
  Play,
  Share2,
  Sparkles,
  UserPlus,
  Users,
} from 'lucide-react';
import { FacebookBrandIcon } from './PlatformIcons';
import {
  formatCompactNumber,
  formatCurrencyUsd,
  formatDurationSec,
  formatWholeNumber,
} from '../../data/analyticsMock';
import type { AnalyticsSnapshot, CrossPlatformClipMetric } from '../../types/analytics';
import { SegmentedControl } from '../ui/SegmentedControl';
import { StudioCard } from '../ui/StudioControls';
import {
  ActivityHeatmapGrid,
  DonutBreakdownChart,
  HorizontalRatioBar,
  KpiStatCard,
  TimeSeriesAreaChart,
} from './charts/AnalyticsCharts';

type FbTab = 'overview' | 'reels' | 'audience' | 'monetization';
type FbChartMetric = 'views' | 'three_sec' | 'reach' | 'interactions';

export function FacebookAnalyticsView({
  snapshot,
  onSelectClip,
}: {
  snapshot: AnalyticsSnapshot;
  onSelectClip: (clip: CrossPlatformClipMetric) => void;
}) {
  const { facebook, total } = snapshot;
  const conn = snapshot.connected_sources.facebook;
  const [subTab, setSubTab] = useState<FbTab>('overview');
  const [chartMetric, setChartMetric] = useState<FbChartMetric>('views');

  const chartSeries = useMemo(() => {
    const labels = facebook.daily_series.map((d) => d.label);
    if (chartMetric === 'three_sec') {
      return {
        labels,
        series: [
          {
            id: 'fb-3s',
            label: '3-Second Views',
            color: '#06b6d4',
            values: facebook.daily_series.map((d) => d.three_sec_views),
            area: true,
          },
          {
            id: 'fb-v',
            label: 'Total Views',
            color: '#3b82f6',
            values: facebook.daily_series.map((d) => d.views),
            dashed: true,
          },
        ],
      };
    }
    if (chartMetric === 'reach') {
      return {
        labels,
        series: [
          {
            id: 'fb-reach',
            label: 'Accounts Reached',
            color: '#3b82f6',
            values: facebook.daily_series.map((d) => d.reach),
            area: true,
          },
        ],
      };
    }
    if (chartMetric === 'interactions') {
      return {
        labels,
        series: [
          {
            id: 'fb-int',
            label: 'Content Interactions',
            color: '#6366f1',
            values: facebook.daily_series.map((d) => d.interactions),
            area: true,
          },
        ],
      };
    }
    return {
      labels,
      series: [
        {
          id: 'fb-views',
          label: 'Total Views',
          color: '#3b82f6',
          values: facebook.daily_series.map((d) => d.views),
          area: true,
        },
        {
          id: 'fb-3s',
          label: '3-Second Views',
          color: '#06b6d4',
          values: facebook.daily_series.map((d) => d.three_sec_views),
        },
        {
          id: 'fb-reach',
          label: 'Reach',
          color: '#818cf8',
          values: facebook.daily_series.map((d) => d.reach),
          dashed: true,
        },
      ],
    };
  }, [chartMetric, facebook.daily_series]);

  const reactionItems = [
    { label: 'Like', emoji: '👍', value: facebook.reactions_breakdown.like, color: 'bg-blue-500' },
    { label: 'Haha', emoji: '😂', value: facebook.reactions_breakdown.haha, color: 'bg-amber-400' },
    { label: 'Love', emoji: '❤️', value: facebook.reactions_breakdown.love, color: 'bg-rose-500' },
    { label: 'Wow', emoji: '😮', value: facebook.reactions_breakdown.wow, color: 'bg-yellow-400' },
    { label: 'Sad', emoji: '😢', value: facebook.reactions_breakdown.sad, color: 'bg-sky-400' },
    { label: 'Angry', emoji: '😡', value: facebook.reactions_breakdown.angry, color: 'bg-orange-600' },
  ];
  const maxReaction = Math.max(1, ...reactionItems.map((r) => r.value));

  return (
    <div className="cf-enter-up space-y-5" data-testid="analytics-view-facebook">
      {/* Facebook Meta Business Suite Header */}
      <div className="studio-surface flex flex-col justify-between gap-4 rounded-xl border border-blue-500/25 p-4 md:flex-row md:items-center">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-500/15 text-blue-400">
            <FacebookBrandIcon className="h-5 w-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-bold text-foreground">
                Meta Business Suite — {conn?.account_name || facebook.page_summary.page_name}
              </h2>
              <span className="rounded-md bg-muted px-2 py-0.5 font-mono text-[10px] text-slate-300">
                {formatCompactNumber(facebook.page_summary.followers_count)} followers
              </span>
              <span className="rounded-md bg-muted px-2 py-0.5 font-mono text-[10px] text-slate-300">
                {formatCompactNumber(facebook.page_summary.page_likes)} page likes
              </span>
            </div>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Facebook Page &amp; Reels Insights: Views, 3-Second &amp; 1-Minute Retention, Reactions, Distribution &amp; Reels Monetization.
            </p>
          </div>
        </div>

        <SegmentedControl<FbTab>
          kind="tabs"
          size="sm"
          aria-label="Facebook Insights Tabs"
          value={subTab}
          onChange={setSubTab}
          options={[
            { value: 'overview', label: 'Overview' },
            { value: 'reels', label: 'Reels & Content' },
            { value: 'audience', label: 'Audience' },
            { value: 'monetization', label: 'Monetization' },
          ]}
        />
      </div>

      {/* 1. FACEBOOK OVERVIEW */}
      {subTab === 'overview' && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            <KpiStatCard
              title="Views (Total Plays)"
              valueText={formatCompactNumber(facebook.kpis.views.value)}
              deltaPct={facebook.kpis.views.delta_pct}
              subtitle="includes replays"
              active={chartMetric === 'views'}
              onClick={() => setChartMetric('views')}
              accentColor="#3b82f6"
              icon={<Eye className="h-4 w-4 text-blue-400" />}
              sparkValues={facebook.daily_series.map((d) => d.views)}
            />
            <KpiStatCard
              title="Reach"
              valueText={formatCompactNumber(facebook.kpis.reach.value)}
              deltaPct={facebook.kpis.reach.delta_pct}
              subtitle="unique accounts"
              active={chartMetric === 'reach'}
              onClick={() => setChartMetric('reach')}
              accentColor="#818cf8"
              icon={<Users className="h-4 w-4 text-indigo-400" />}
              sparkValues={facebook.daily_series.map((d) => d.reach)}
            />
            <KpiStatCard
              title="3-Second Views"
              valueText={formatCompactNumber(facebook.kpis.three_sec_views.value)}
              deltaPct={facebook.kpis.three_sec_views.delta_pct}
              subtitle={`${facebook.kpis.three_sec_views.rate_pct}% hook rate`}
              active={chartMetric === 'three_sec'}
              onClick={() => setChartMetric('three_sec')}
              accentColor="#06b6d4"
              icon={<Play className="h-4 w-4 text-cyan-400" />}
              sparkValues={facebook.daily_series.map((d) => d.three_sec_views)}
            />
            <KpiStatCard
              title="1-Minute Views"
              valueText={formatCompactNumber(facebook.kpis.one_min_views.value)}
              deltaPct={facebook.kpis.one_min_views.delta_pct}
              subtitle="deep retention"
              icon={<Clock className="h-4 w-4 text-sky-400" />}
            />
            <KpiStatCard
              title="Content Interactions"
              valueText={formatCompactNumber(facebook.kpis.content_interactions.value)}
              deltaPct={facebook.kpis.content_interactions.delta_pct}
              subtitle="reactions, shares, comments"
              active={chartMetric === 'interactions'}
              onClick={() => setChartMetric('interactions')}
              accentColor="#6366f1"
              icon={<Heart className="h-4 w-4 text-rose-400" />}
              sparkValues={facebook.daily_series.map((d) => d.interactions)}
            />
            <KpiStatCard
              title="Net Follows & Clicks"
              valueText={`+${formatCompactNumber(facebook.kpis.net_follows.value)}`}
              deltaPct={facebook.kpis.net_follows.delta_pct}
              subtitle={`${formatCompactNumber(facebook.kpis.link_clicks.value)} link clicks`}
              icon={<UserPlus className="h-4 w-4 text-emerald-400" />}
            />
          </div>

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
            <StudioCard
              className="xl:col-span-8"
              title="Facebook Views, 3-Second Views & Reach"
              description="Compare total plays, 3-second hook retention, and unique Page reach over time."
              badge={snapshot.date_range}
              rightSlot={
                <SegmentedControl<FbChartMetric>
                  size="sm"
                  aria-label="Facebook Chart Metric"
                  value={chartMetric}
                  onChange={setChartMetric}
                  options={[
                    { value: 'views', label: 'All 3' },
                    { value: 'three_sec', label: '3s Views' },
                    { value: 'reach', label: 'Reach' },
                    { value: 'interactions', label: 'Interactions' },
                  ]}
                />
              }
            >
              <TimeSeriesAreaChart
                labels={chartSeries.labels}
                series={chartSeries.series}
                height={245}
              />
            </StudioCard>

            <div className="space-y-5 xl:col-span-4">
              <StudioCard
                title="Distribution & Discovery"
                description="Followers vs Non-Followers (Recommended Reels Feed)."
              >
                <div className="space-y-4">
                  <HorizontalRatioBar
                    heightClass="h-3.5"
                    items={[
                      {
                        label: 'Non-followers (Recommended)',
                        pct: facebook.distribution.non_followers_views_pct,
                        color: '#3b82f6',
                      },
                      {
                        label: 'Page Followers',
                        pct: facebook.distribution.followers_views_pct,
                        color: '#06b6d4',
                      },
                    ]}
                  />
                  <div className="grid grid-cols-3 gap-2 border-t border-border/60 pt-3 text-center text-xs">
                    <div className="rounded-lg bg-muted/40 p-2">
                      <div className="text-[10px] text-muted-foreground">Organic</div>
                      <div className="mt-0.5 font-mono font-bold text-emerald-400">
                        {facebook.distribution.organic_reach_pct}%
                      </div>
                    </div>
                    <div className="rounded-lg bg-muted/40 p-2">
                      <div className="text-[10px] text-muted-foreground">Reels Tab</div>
                      <div className="mt-0.5 font-mono font-bold text-blue-400">
                        {facebook.distribution.recommended_reels_pct}%
                      </div>
                    </div>
                    <div className="rounded-lg bg-muted/40 p-2">
                      <div className="text-[10px] text-muted-foreground">Rewatch</div>
                      <div className="mt-0.5 font-mono font-bold text-foreground">
                        {facebook.distribution.rewatch_ratio}x
                      </div>
                    </div>
                  </div>
                </div>
              </StudioCard>

              <StudioCard
                title="Reactions & Viral Actions"
                description="Facebook 6-reaction breakdown + Comments, Shares & Saves."
              >
                <div className="space-y-2.5">
                  {reactionItems.map((rx) => (
                    <div key={rx.label} className="space-y-1">
                      <div className="flex justify-between text-xs">
                        <span className="text-slate-200">
                          {rx.emoji} {rx.label}
                        </span>
                        <span className="font-mono text-foreground">
                          {formatCompactNumber(rx.value)}
                        </span>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
                        <div
                          className={`h-full rounded-full ${rx.color}`}
                          style={{ width: `${(rx.value / maxReaction) * 100}%` }}
                        />
                      </div>
                    </div>
                  ))}
                  <div className="grid grid-cols-3 gap-2 border-t border-border/60 pt-3 text-center text-xs">
                    <div>
                      <div className="text-[10px] text-muted-foreground">Comments</div>
                      <div className="font-mono font-bold text-foreground">
                        {formatCompactNumber(facebook.reactions_breakdown.comments)}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-muted-foreground">Shares</div>
                      <div className="font-mono font-bold text-blue-400">
                        {formatCompactNumber(facebook.reactions_breakdown.shares)}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-muted-foreground">Saves</div>
                      <div className="font-mono font-bold text-amber-300">
                        {formatCompactNumber(facebook.reactions_breakdown.saves)}
                      </div>
                    </div>
                  </div>
                </div>
              </StudioCard>
            </div>
          </div>
        </div>
      )}

      {/* 2. FACEBOOK REELS & CONTENT TAB */}
      {subTab === 'reels' && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-3 xl:grid-cols-6">
            <KpiStatCard
              title="3-Sec View Rate"
              valueText={`${facebook.reels_metrics.three_sec_rate_pct}%`}
              subtitle="opening hook hold"
              icon={<Sparkles className="h-4 w-4 text-cyan-400" />}
            />
            <KpiStatCard
              title="Minutes Viewed"
              valueText={formatCompactNumber(facebook.reels_metrics.minutes_viewed)}
              subtitle="total watch mins"
              icon={<Clock className="h-4 w-4 text-blue-400" />}
            />
            <KpiStatCard
              title="Avg Watch Time"
              valueText={formatDurationSec(facebook.reels_metrics.avg_watch_time_sec)}
              subtitle="per play"
              icon={<Play className="h-4 w-4 text-sky-400" />}
            />
            <KpiStatCard
              title="Share Rate"
              valueText={`${facebook.reels_metrics.share_rate_pct}%`}
              subtitle="shares / views"
              icon={<Share2 className="h-4 w-4 text-emerald-400" />}
            />
            <KpiStatCard
              title="Reaction Rate"
              valueText={`${facebook.reels_metrics.like_rate_pct}%`}
              subtitle="reactions / views"
              icon={<Heart className="h-4 w-4 text-rose-400" />}
            />
            <KpiStatCard
              title="Comment Rate"
              valueText={`${facebook.reels_metrics.comment_rate_pct}%`}
              subtitle="comments / views"
              icon={<Link2 className="h-4 w-4 text-indigo-400" />}
            />
          </div>

          <StudioCard
            title="Top Performing Facebook Reels"
            description="Click any Reel row to inspect full reactions, watch minutes, and cross-platform comparison."
          >
            <div className="overflow-x-auto">
              <table className="w-full min-w-[740px] text-left text-xs">
                <thead>
                  <tr className="border-b border-border/70 text-[11px] text-muted-foreground">
                    <th className="pb-2.5 font-medium">Facebook Reel</th>
                    <th className="pb-2.5 font-medium text-right">Reach</th>
                    <th className="pb-2.5 font-medium text-right">3s Views</th>
                    <th className="pb-2.5 font-medium text-right">Minutes Viewed</th>
                    <th className="pb-2.5 font-medium text-right">Reactions</th>
                    <th className="pb-2.5 font-medium text-right">Shares</th>
                    <th className="pb-2.5 font-medium text-right">Est. Earnings</th>
                    <th className="pb-2.5 font-medium text-right">Views</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40">
                  {total.top_clips.map((clip) => {
                    const rxSum =
                      clip.facebook.reactions.like +
                      clip.facebook.reactions.love +
                      clip.facebook.reactions.haha +
                      clip.facebook.reactions.wow +
                      clip.facebook.reactions.sad +
                      clip.facebook.reactions.angry;
                    return (
                      <tr
                        key={clip.clip_id}
                        onClick={() => onSelectClip(clip)}
                        className="cursor-pointer transition-colors hover:bg-blue-500/5"
                      >
                        <td className="py-2.5 pr-3">
                          <div className="max-w-[260px] truncate font-semibold text-foreground">
                            {clip.title}
                          </div>
                          <div className="text-[10px] text-muted-foreground">
                            {clip.published_at} • +{clip.facebook.net_follows} follows
                          </div>
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono text-slate-300">
                          {formatCompactNumber(clip.facebook.reach)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono text-cyan-300">
                          {formatCompactNumber(clip.facebook.three_sec_views)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono text-slate-300">
                          {formatWholeNumber(clip.facebook.minutes_viewed)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono text-slate-300">
                          {formatCompactNumber(rxSum)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono text-blue-300">
                          {formatCompactNumber(clip.facebook.shares)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono text-emerald-400">
                          {formatCurrencyUsd(clip.facebook.est_earnings_usd)}
                        </td>
                        <td className="py-2.5 text-right font-mono font-bold text-foreground tabular-nums">
                          {formatCompactNumber(clip.facebook.views)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </StudioCard>
        </div>
      )}

      {/* 3. FACEBOOK AUDIENCE TAB */}
      {subTab === 'audience' && (
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
          <StudioCard
            className="xl:col-span-6"
            title="Age & Gender Breakdown"
            description="Men vs Women distribution across Facebook Page followers."
          >
            <div className="space-y-3">
              {facebook.audience.age_gender.map((ag) => (
                <div key={ag.bracket} className="space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="font-mono text-slate-300">{ag.bracket}</span>
                    <span className="font-mono text-muted-foreground">
                      Men <strong className="text-blue-400">{ag.men_pct}%</strong> • Women{' '}
                      <strong className="text-cyan-300">{ag.women_pct}%</strong>
                    </span>
                  </div>
                  <div className="flex h-2 w-full overflow-hidden rounded-full bg-muted">
                    <div className="h-full bg-blue-500" style={{ width: `${ag.men_pct}%` }} />
                    <div className="h-full bg-cyan-400" style={{ width: `${ag.women_pct}%` }} />
                  </div>
                </div>
              ))}
            </div>
          </StudioCard>

          <StudioCard
            className="xl:col-span-6"
            title="When Your Page Audience Is Online"
            description="7x24 active follower windows for scheduling Facebook Reels drops."
          >
            <ActivityHeatmapGrid matrix={facebook.audience.active_hours_heatmap} color="blue" />
          </StudioCard>

          <StudioCard className="xl:col-span-6" title="Top Cities" description="Page reach concentration">
            <div className="space-y-2.5">
              {facebook.audience.top_cities.map((c) => (
                <div key={c.name} className="flex items-center justify-between text-xs">
                  <span className="text-slate-200">{c.name}</span>
                  <span className="font-mono font-semibold text-foreground">{c.pct}%</span>
                </div>
              ))}
            </div>
          </StudioCard>

          <StudioCard className="xl:col-span-6" title="Top Countries" description="Page follower geography">
            <div className="space-y-2.5">
              {facebook.audience.top_countries.map((c) => (
                <div key={c.code} className="flex items-center justify-between text-xs">
                  <span className="text-slate-200">{c.name}</span>
                  <span className="font-mono font-semibold text-foreground">{c.pct}%</span>
                </div>
              ))}
            </div>
          </StudioCard>
        </div>
      )}

      {/* 4. FACEBOOK MONETIZATION TAB */}
      {subTab === 'monetization' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <StudioCard
            className="lg:col-span-7"
            title="Facebook Reels & Video Earnings Breakdown"
            description="Ads on Reels, In-Stream Ads, Facebook Stars & Performance Bonus."
            badge={formatCurrencyUsd(facebook.monetization.estimated_earnings_usd)}
          >
            <div className="space-y-5">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-xl border border-blue-500/30 bg-blue-500/10 p-3">
                  <div className="text-[11px] text-blue-300">Ads on Reels</div>
                  <div className="mt-1 font-mono text-base font-bold text-foreground">
                    {formatCurrencyUsd(facebook.monetization.ads_on_reels_usd)}
                  </div>
                </div>
                <div className="rounded-xl border border-border/70 bg-background/50 p-3">
                  <div className="text-[11px] text-muted-foreground">In-Stream Ads</div>
                  <div className="mt-1 font-mono text-base font-bold text-foreground">
                    {formatCurrencyUsd(facebook.monetization.in_stream_ads_usd)}
                  </div>
                </div>
                <div className="rounded-xl border border-border/70 bg-background/50 p-3">
                  <div className="text-[11px] text-muted-foreground">Facebook Stars</div>
                  <div className="mt-1 font-mono text-base font-bold text-foreground">
                    {formatCurrencyUsd(facebook.monetization.stars_usd)}
                  </div>
                </div>
                <div className="rounded-xl border border-border/70 bg-background/50 p-3">
                  <div className="text-[11px] text-muted-foreground">Bonus Program</div>
                  <div className="mt-1 font-mono text-base font-bold text-foreground">
                    {formatCurrencyUsd(facebook.monetization.bonus_usd)}
                  </div>
                </div>
              </div>

              <DonutBreakdownChart
                centerTop={formatCurrencyUsd(facebook.monetization.estimated_earnings_usd)}
                centerBottom="Est. Payout"
                segments={[
                  {
                    label: 'Ads on Reels',
                    value: facebook.monetization.ads_on_reels_usd,
                    color: '#3b82f6',
                    displayText: formatCurrencyUsd(facebook.monetization.ads_on_reels_usd),
                  },
                  {
                    label: 'In-Stream Ads',
                    value: facebook.monetization.in_stream_ads_usd,
                    color: '#06b6d4',
                    displayText: formatCurrencyUsd(facebook.monetization.in_stream_ads_usd),
                  },
                  {
                    label: 'Performance Bonus',
                    value: facebook.monetization.bonus_usd,
                    color: '#f5b932',
                    displayText: formatCurrencyUsd(facebook.monetization.bonus_usd),
                  },
                  {
                    label: 'Stars',
                    value: facebook.monetization.stars_usd,
                    color: '#a855f7',
                    displayText: formatCurrencyUsd(facebook.monetization.stars_usd),
                  },
                ]}
              />
            </div>
          </StudioCard>

          <StudioCard
            className="lg:col-span-5"
            title="Meta Content Monetization Eligibility"
            description="Page criteria for Ads on Reels & In-Stream Video Monetization."
            badge="Page Status"
          >
            <div className="space-y-4">
              <div className="space-y-1.5 rounded-xl border border-border/70 bg-background/50 p-3.5 text-xs">
                <div className="flex justify-between">
                  <span className="flex items-center gap-1.5 font-medium text-foreground">
                    <Users className="h-3.5 w-3.5 text-blue-400" />
                    Page Followers
                  </span>
                  <span className="font-mono text-emerald-400">
                    {formatWholeNumber(facebook.monetization.eligibility.followers_current)} /{' '}
                    {formatWholeNumber(facebook.monetization.eligibility.followers_target)}
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                  <div
                    className="h-full rounded-full bg-blue-500"
                    style={{
                      width: `${Math.min(
                        100,
                        (facebook.monetization.eligibility.followers_current /
                          Math.max(1, facebook.monetization.eligibility.followers_target)) *
                          100,
                      )}%`,
                    }}
                  />
                </div>
              </div>

              <div className="space-y-1.5 rounded-xl border border-border/70 bg-background/50 p-3.5 text-xs">
                <div className="flex justify-between">
                  <span className="flex items-center gap-1.5 font-medium text-foreground">
                    <DollarSign className="h-3.5 w-3.5 text-cyan-400" />
                    Eligible Minutes Viewed (60d)
                  </span>
                  <span className="font-mono text-cyan-300">
                    {formatCompactNumber(facebook.monetization.eligibility.minutes_viewed_60d)} /{' '}
                    {formatCompactNumber(facebook.monetization.eligibility.minutes_target)}
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                  <div
                    className="h-full rounded-full bg-cyan-400"
                    style={{
                      width: `${Math.min(
                        100,
                        (facebook.monetization.eligibility.minutes_viewed_60d /
                          Math.max(1, facebook.monetization.eligibility.minutes_target)) *
                          100,
                      )}%`,
                    }}
                  />
                </div>
              </div>

              <div className="flex items-center justify-between rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-xs">
                <span className="flex items-center gap-1.5 font-medium text-emerald-300">
                  <Award className="h-4 w-4" />
                  Active Published Videos
                </span>
                <span className="font-mono font-bold text-emerald-400">
                  {facebook.monetization.eligibility.active_videos} /{' '}
                  {facebook.monetization.eligibility.active_videos_target} met
                </span>
              </div>
            </div>
          </StudioCard>
        </div>
      )}
    </div>
  );
}
