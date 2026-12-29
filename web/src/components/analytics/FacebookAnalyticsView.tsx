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
  formatPlatformStatusLabel,
  formatWholeNumber,
} from '../../utils/analyticsSnapshot';
import type { AnalyticsSnapshot, CrossPlatformClipMetric } from '../../types/analytics';
import { captureOriginRect, type ModalOriginRect } from '../../utils/motion';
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
  onSelectClip: (clip: CrossPlatformClipMetric, originRect?: ModalOriginRect | null) => void;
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
            color: 'var(--cf-primary)',
            values: facebook.daily_series.map((d) => d.three_sec_views),
            area: true,
          },
          {
            id: 'fb-v',
            label: 'Total Views',
            color: 'var(--cf-text-secondary)',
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
            color: 'var(--cf-primary)',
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
            color: 'var(--cf-primary)',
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
          color: 'var(--cf-primary)',
          values: facebook.daily_series.map((d) => d.views),
          area: true,
        },
        {
          id: 'fb-3s',
          label: '3-Second Views',
          color: 'var(--cf-text-secondary)',
          values: facebook.daily_series.map((d) => d.three_sec_views),
        },
        {
          id: 'fb-reach',
          label: 'Reach',
          color: 'var(--cf-muted)',
          values: facebook.daily_series.map((d) => d.reach),
          dashed: true,
        },
      ],
    };
  }, [chartMetric, facebook.daily_series]);

  const reactionItems = [
    { label: 'Like', emoji: '👍', value: facebook.reactions_breakdown.like, barColor: 'var(--cf-primary)' },
    { label: 'Haha', emoji: '😂', value: facebook.reactions_breakdown.haha, barColor: 'var(--cf-primary)' },
    { label: 'Love', emoji: '❤️', value: facebook.reactions_breakdown.love, barColor: 'var(--cf-text-secondary)' },
    { label: 'Wow', emoji: '😮', value: facebook.reactions_breakdown.wow, barColor: 'var(--cf-text-secondary)' },
    { label: 'Sad', emoji: '😢', value: facebook.reactions_breakdown.sad, barColor: 'var(--cf-muted)' },
    { label: 'Angry', emoji: '😡', value: facebook.reactions_breakdown.angry, barColor: 'var(--cf-outline-strong)' },
  ];
  const maxReaction = Math.max(1, ...reactionItems.map((r) => r.value));

  return (
    <div className="cf-enter-up space-y-5" data-testid="analytics-view-facebook">
      {/* Facebook Meta Business Suite Header */}
      <div className="cf-glass-panel flex flex-col justify-between gap-4 rounded-3xl p-4 sm:p-5 md:flex-row md:items-center">
        <div className="flex items-center gap-3.5">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-border bg-accent text-foreground">
            <FacebookBrandIcon className="h-5 w-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-bold text-foreground">
                Meta Business Suite — {conn?.account_name || facebook.page_summary.page_name || 'Not Connected'}
              </h2>
              <span className="rounded-full border border-border bg-accent px-2.5 py-0.5 font-mono text-[10px] font-medium text-[var(--cf-text-secondary)]">
                {formatPlatformStatusLabel(conn)}
              </span>
              <span className="rounded-full border border-border bg-accent px-2.5 py-0.5 font-mono text-[10px] font-medium text-[var(--cf-text-secondary)]">
                {formatCompactNumber(facebook.page_summary.followers_count)} followers
              </span>
              <span className="rounded-full border border-border bg-accent px-2.5 py-0.5 font-mono text-[10px] font-medium text-[var(--cf-text-secondary)]">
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
              icon={<Eye className="h-4 w-4" />}
              sparkValues={facebook.daily_series.map((d) => d.views)}
            />
            <KpiStatCard
              title="Reach"
              valueText={formatCompactNumber(facebook.kpis.reach.value)}
              deltaPct={facebook.kpis.reach.delta_pct}
              subtitle="unique accounts"
              active={chartMetric === 'reach'}
              onClick={() => setChartMetric('reach')}
              icon={<Users className="h-4 w-4" />}
              sparkValues={facebook.daily_series.map((d) => d.reach)}
            />
            <KpiStatCard
              title="3-Second Views"
              valueText={formatCompactNumber(facebook.kpis.three_sec_views.value)}
              deltaPct={facebook.kpis.three_sec_views.delta_pct}
              subtitle={`${facebook.kpis.three_sec_views.rate_pct}% hook rate`}
              active={chartMetric === 'three_sec'}
              onClick={() => setChartMetric('three_sec')}
              icon={<Play className="h-4 w-4" />}
              sparkValues={facebook.daily_series.map((d) => d.three_sec_views)}
            />
            <KpiStatCard
              title="1-Minute Views"
              valueText={formatCompactNumber(facebook.kpis.one_min_views.value)}
              deltaPct={facebook.kpis.one_min_views.delta_pct}
              subtitle="deep retention"
              icon={<Clock className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Content Interactions"
              valueText={formatCompactNumber(facebook.kpis.content_interactions.value)}
              deltaPct={facebook.kpis.content_interactions.delta_pct}
              subtitle="reactions, shares, comments"
              active={chartMetric === 'interactions'}
              onClick={() => setChartMetric('interactions')}
              icon={<Heart className="h-4 w-4" />}
              sparkValues={facebook.daily_series.map((d) => d.interactions)}
            />
            <KpiStatCard
              title="Net Follows & Clicks"
              valueText={`+${formatCompactNumber(facebook.kpis.net_follows.value)}`}
              deltaPct={facebook.kpis.net_follows.delta_pct}
              subtitle={`${formatCompactNumber(facebook.kpis.link_clicks.value)} link clicks`}
              icon={<UserPlus className="h-4 w-4" />}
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
                        color: 'var(--cf-primary)',
                      },
                      {
                        label: 'Page Followers',
                        pct: facebook.distribution.followers_views_pct,
                        color: 'var(--cf-text-secondary)',
                      },
                    ]}
                  />
                  <div className="grid grid-cols-3 gap-2 border-t border-border/60 pt-3 text-center text-xs">
                    <div className="cf-recessed-surface rounded-2xl p-2.5">
                      <div className="text-[10px] text-muted-foreground">Organic</div>
                      <div className="mt-0.5 font-mono font-bold text-foreground tabular-nums">
                        {facebook.distribution.organic_reach_pct}%
                      </div>
                    </div>
                    <div className="cf-recessed-surface rounded-2xl p-2.5">
                      <div className="text-[10px] text-muted-foreground">Reels Tab</div>
                      <div className="mt-0.5 font-mono font-bold text-foreground tabular-nums">
                        {facebook.distribution.recommended_reels_pct}%
                      </div>
                    </div>
                    <div className="cf-recessed-surface rounded-2xl p-2.5">
                      <div className="text-[10px] text-muted-foreground">Rewatch</div>
                      <div className="mt-0.5 font-mono font-bold text-foreground tabular-nums">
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
                    <div key={rx.label} className="space-y-1.5">
                      <div className="flex justify-between text-xs">
                        <span className="text-foreground">
                          {rx.emoji} {rx.label}
                        </span>
                        <span className="font-mono font-medium text-foreground tabular-nums">
                          {formatCompactNumber(rx.value)}
                        </span>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                        <div
                          className="h-full rounded-full transition-all"
                          style={{
                            width: `${(rx.value / maxReaction) * 100}%`,
                            backgroundColor: rx.barColor,
                          }}
                        />
                      </div>
                    </div>
                  ))}
                  <div className="grid grid-cols-3 gap-2 border-t border-border/60 pt-3 text-center text-xs">
                    <div>
                      <div className="text-[10px] text-muted-foreground">Comments</div>
                      <div className="font-mono font-bold text-foreground tabular-nums">
                        {formatCompactNumber(facebook.reactions_breakdown.comments)}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-muted-foreground">Shares</div>
                      <div className="font-mono font-bold text-foreground tabular-nums">
                        {formatCompactNumber(facebook.reactions_breakdown.shares)}
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-muted-foreground">Saves</div>
                      <div className="font-mono font-bold text-foreground tabular-nums">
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
              icon={<Sparkles className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Minutes Viewed"
              valueText={formatCompactNumber(facebook.reels_metrics.minutes_viewed)}
              subtitle="total watch mins"
              icon={<Clock className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Avg Watch Time"
              valueText={formatDurationSec(facebook.reels_metrics.avg_watch_time_sec)}
              subtitle="per play"
              icon={<Play className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Share Rate"
              valueText={`${facebook.reels_metrics.share_rate_pct}%`}
              subtitle="shares / views"
              icon={<Share2 className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Reaction Rate"
              valueText={`${facebook.reels_metrics.like_rate_pct}%`}
              subtitle="reactions / views"
              icon={<Heart className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Comment Rate"
              valueText={`${facebook.reels_metrics.comment_rate_pct}%`}
              subtitle="comments / views"
              icon={<Link2 className="h-4 w-4" />}
            />
          </div>

          <StudioCard
            title="Top Performing Facebook Reels"
            description="Click any Reel row to inspect full reactions, watch minutes, and cross-platform comparison."
          >
            {total.top_clips.length === 0 ? (
              <div className="cf-recessed-surface flex h-28 items-center justify-center rounded-2xl px-4 text-center text-xs text-muted-foreground">
                No synced Facebook Reels metrics yet.
              </div>
            ) : (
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
                        onClick={(e) => onSelectClip(clip, captureOriginRect(e.currentTarget))}
                        className="cursor-pointer transition-colors hover:bg-accent/50"
                      >
                        <td className="py-2.5 pr-3">
                          <div className="max-w-[260px] truncate font-semibold text-foreground">
                            {clip.title}
                          </div>
                          <div className="text-[10px] text-muted-foreground">
                            {clip.published_at} • +{clip.facebook.net_follows} follows
                          </div>
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                          {formatCompactNumber(clip.facebook.reach)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono font-medium text-foreground tabular-nums">
                          {formatCompactNumber(clip.facebook.three_sec_views)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                          {formatWholeNumber(clip.facebook.minutes_viewed)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                          {formatCompactNumber(rxSum)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono font-medium text-foreground tabular-nums">
                          {formatCompactNumber(clip.facebook.shares)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono font-semibold text-foreground tabular-nums">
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
            )}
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
                <div key={ag.bracket} className="space-y-1.5">
                  <div className="flex justify-between text-xs">
                    <span className="font-mono text-[var(--cf-text-secondary)]">{ag.bracket}</span>
                    <span className="font-mono text-muted-foreground">
                      Men <strong className="text-foreground">{ag.men_pct}%</strong> • Women{' '}
                      <strong className="text-[var(--cf-text-secondary)]">{ag.women_pct}%</strong>
                    </span>
                  </div>
                  <div className="flex h-2 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                    <div className="h-full bg-primary transition-all" style={{ width: `${ag.men_pct}%` }} />
                    <div
                      className="h-full transition-all"
                      style={{ width: `${ag.women_pct}%`, backgroundColor: 'var(--cf-outline-strong)' }}
                    />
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
            <ActivityHeatmapGrid matrix={facebook.audience.active_hours_heatmap} color="monochrome" />
          </StudioCard>

          <StudioCard className="xl:col-span-6" title="Top Cities" description="Page reach concentration">
            <div className="space-y-2.5">
              {facebook.audience.top_cities.map((c) => (
                <div key={c.name} className="flex items-center justify-between text-xs">
                  <span className="text-foreground">{c.name}</span>
                  <span className="font-mono font-semibold text-foreground tabular-nums">{c.pct}%</span>
                </div>
              ))}
            </div>
          </StudioCard>

          <StudioCard className="xl:col-span-6" title="Top Countries" description="Page follower geography">
            <div className="space-y-2.5">
              {facebook.audience.top_countries.map((c) => (
                <div key={c.code} className="flex items-center justify-between text-xs">
                  <span className="text-foreground">{c.name}</span>
                  <span className="font-mono font-semibold text-foreground tabular-nums">{c.pct}%</span>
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
                <div className="rounded-2xl border border-[var(--cf-outline-strong)] bg-accent p-3.5">
                  <div className="text-[11px] font-medium text-[var(--cf-text-secondary)]">Ads on Reels</div>
                  <div className="mt-1 font-mono text-base font-bold text-foreground tabular-nums">
                    {formatCurrencyUsd(facebook.monetization.ads_on_reels_usd)}
                  </div>
                </div>
                <div className="cf-recessed-surface rounded-2xl p-3.5">
                  <div className="text-[11px] text-muted-foreground">In-Stream Ads</div>
                  <div className="mt-1 font-mono text-base font-bold text-foreground tabular-nums">
                    {formatCurrencyUsd(facebook.monetization.in_stream_ads_usd)}
                  </div>
                </div>
                <div className="cf-recessed-surface rounded-2xl p-3.5">
                  <div className="text-[11px] text-muted-foreground">Facebook Stars</div>
                  <div className="mt-1 font-mono text-base font-bold text-foreground tabular-nums">
                    {formatCurrencyUsd(facebook.monetization.stars_usd)}
                  </div>
                </div>
                <div className="cf-recessed-surface rounded-2xl p-3.5">
                  <div className="text-[11px] text-muted-foreground">Bonus Program</div>
                  <div className="mt-1 font-mono text-base font-bold text-foreground tabular-nums">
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
                    value: facebook.monetization.ads_on_reels_usd ?? 0,
                    color: 'var(--cf-primary)',
                    displayText: formatCurrencyUsd(facebook.monetization.ads_on_reels_usd),
                  },
                  {
                    label: 'In-Stream Ads',
                    value: facebook.monetization.in_stream_ads_usd ?? 0,
                    color: 'var(--cf-text-secondary)',
                    displayText: formatCurrencyUsd(facebook.monetization.in_stream_ads_usd),
                  },
                  {
                    label: 'Performance Bonus',
                    value: facebook.monetization.bonus_usd ?? 0,
                    color: 'var(--cf-muted)',
                    displayText: formatCurrencyUsd(facebook.monetization.bonus_usd),
                  },
                  {
                    label: 'Stars',
                    value: facebook.monetization.stars_usd ?? 0,
                    color: 'var(--cf-outline-strong)',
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
              <div className="cf-recessed-surface space-y-2 rounded-2xl p-4 text-xs">
                <div className="flex justify-between">
                  <span className="flex items-center gap-1.5 font-medium text-foreground">
                    <Users className="h-3.5 w-3.5" />
                    Page Followers
                  </span>
                  <span className="font-mono font-semibold text-foreground tabular-nums">
                    {formatWholeNumber(facebook.monetization.eligibility.followers_current)} /{' '}
                    {formatWholeNumber(facebook.monetization.eligibility.followers_target)}
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                  <div
                    className="h-full rounded-full bg-primary transition-all"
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

              <div className="cf-recessed-surface space-y-2 rounded-2xl p-4 text-xs">
                <div className="flex justify-between">
                  <span className="flex items-center gap-1.5 font-medium text-foreground">
                    <DollarSign className="h-3.5 w-3.5" />
                    Eligible Minutes Viewed (60d)
                  </span>
                  <span className="font-mono font-semibold text-foreground tabular-nums">
                    {formatCompactNumber(facebook.monetization.eligibility.minutes_viewed_60d)} /{' '}
                    {formatCompactNumber(facebook.monetization.eligibility.minutes_target)}
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                  <div
                    className="h-full rounded-full bg-primary transition-all"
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

              <div className="flex items-center justify-between rounded-2xl border border-[var(--cf-outline)] bg-accent px-4 py-3 text-xs">
                <span className="flex items-center gap-1.5 font-medium text-foreground">
                  <Award className="h-4 w-4" />
                  Active Published Videos
                </span>
                <span className="font-mono font-bold text-foreground tabular-nums">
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
