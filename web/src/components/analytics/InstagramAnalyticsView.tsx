import { useMemo, useState } from 'react';
import {
  Bookmark,
  Clock,
  Eye,
  Heart,
  Link2,
  MessageCircle,
  Send,
  Sparkles,
  UserPlus,
  Users,
} from 'lucide-react';
import { InstagramBrandIcon } from './PlatformIcons';
import {
  formatCompactNumber,
  formatDurationSec,
  formatPlatformStatusLabel,
  formatWholeNumber,
} from '../../utils/analyticsSnapshot';
import type { AnalyticsSnapshot, CrossPlatformClipMetric } from '../../types/analytics';
import { captureOriginRect, type ModalOriginRect } from '../../utils/motion';
import { CircularSelectButton } from '../ui/CircularSelectButton';
import { SegmentedControl } from '../ui/SegmentedControl';
import { StudioCard } from '../ui/StudioControls';
import {
  DonutBreakdownChart,
  HorizontalRatioBar,
  KpiStatCard,
  MicroBarHistogram,
  TimeSeriesAreaChart,
} from './charts/AnalyticsCharts';

type IgTab = 'overview' | 'reels' | 'audience';
type IgOverviewMetric = 'views' | 'reach' | 'engaged' | 'followers';
type IgLocationMode = 'cities' | 'countries';
type IgAgeFilter = 'all' | 'men' | 'women';

const IG_DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'] as const;
const IG_HOUR_LABELS = ['12a', '3a', '6a', '9a', '12p', '3p', '6p', '9p'];

export function InstagramAnalyticsView({
  snapshot,
  onSelectClip,
}: {
  snapshot: AnalyticsSnapshot;
  onSelectClip: (clip: CrossPlatformClipMetric, originRect?: ModalOriginRect | null) => void;
}) {
  const { instagram, total } = snapshot;
  const conn = snapshot.connected_sources.instagram;
  const [subTab, setSubTab] = useState<IgTab>('overview');
  const [overviewMetric, setOverviewMetric] = useState<IgOverviewMetric>('views');
  const [locMode, setLocMode] = useState<IgLocationMode>('cities');
  const [ageFilter, setAgeFilter] = useState<IgAgeFilter>('all');
  const [activeDay, setActiveDay] = useState<string>('Fri');

  const chartSeries = useMemo(() => {
    const labels = instagram.daily_series.map((d) => d.label);
    if (overviewMetric === 'reach') {
      return {
        labels,
        series: [
          {
            id: 'ig-reach',
            label: 'Accounts Reached',
            color: 'var(--cf-primary)',
            values: instagram.daily_series.map((d) => d.reach),
            area: true,
          },
          {
            id: 'ig-visits',
            label: 'Profile Visits',
            color: 'var(--cf-text-secondary)',
            values: instagram.daily_series.map((d) => d.profile_visits),
            dashed: true,
          },
        ],
      };
    }
    if (overviewMetric === 'engaged') {
      return {
        labels,
        series: [
          {
            id: 'ig-eng',
            label: 'Accounts Engaged',
            color: 'var(--cf-primary)',
            values: instagram.daily_series.map((d) => d.accounts_engaged),
            area: true,
          },
        ],
      };
    }
    if (overviewMetric === 'followers') {
      return {
        labels,
        series: [
          {
            id: 'ig-follows',
            label: 'New Follows',
            color: 'var(--cf-primary)',
            values: instagram.daily_series.map((d) => d.follows),
            area: true,
          },
          {
            id: 'ig-unfollows',
            label: 'Unfollows',
            color: 'var(--cf-muted)',
            values: instagram.daily_series.map((d) => d.unfollows),
            dashed: true,
          },
        ],
      };
    }
    return {
      labels,
      series: [
        {
          id: 'ig-views',
          label: 'Reels Views',
          color: 'var(--cf-primary)',
          values: instagram.daily_series.map((d) => d.views),
          area: true,
        },
        {
          id: 'ig-reach',
          label: 'Accounts Reached',
          color: 'var(--cf-text-secondary)',
          values: instagram.daily_series.map((d) => d.reach),
          dashed: true,
        },
      ],
    };
  }, [instagram.daily_series, overviewMetric]);

  const activeHoursForDay = instagram.audience.active_hours_by_day[activeDay] ?? [];

  return (
    <div className="cf-enter-up space-y-5" data-testid="analytics-view-instagram">
      {/* Instagram Insights Header */}
      <div className="cf-glass-panel flex flex-col justify-between gap-4 rounded-3xl p-4 sm:p-5 md:flex-row md:items-center">
        <div className="flex items-center gap-3.5">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-border bg-accent text-foreground">
            <InstagramBrandIcon className="h-5 w-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-bold text-foreground">
                Instagram Insights — {conn?.account_name || instagram.profile_summary.username || 'Not Connected'}
              </h2>
              <span className="rounded-full border border-border bg-accent px-2.5 py-0.5 font-mono text-[10px] font-medium text-[var(--cf-text-secondary)]">
                {formatPlatformStatusLabel(conn)}
              </span>
              <span className="rounded-full border border-border bg-accent px-2.5 py-0.5 font-mono text-[10px] font-medium text-[var(--cf-text-secondary)]">
                {formatCompactNumber(instagram.profile_summary.followers_count)} followers
              </span>
              <span className="rounded-full border border-border bg-accent px-2.5 py-0.5 font-mono text-[10px] font-medium text-[var(--cf-text-secondary)]">
                {instagram.profile_summary.media_count} posts
              </span>
            </div>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Professional Dashboard mirror: Unified Views, Followers vs Non-Followers Reach, Reels Skip Rate, Sends &amp; Saves.
            </p>
          </div>
        </div>

        <SegmentedControl<IgTab>
          kind="tabs"
          size="sm"
          aria-label="Instagram Insights Tabs"
          value={subTab}
          onChange={setSubTab}
          options={[
            { value: 'overview', label: 'Overview' },
            { value: 'reels', label: 'Reels & Content' },
            { value: 'audience', label: 'Audience' },
          ]}
        />
      </div>

      {/* 1. INSTAGRAM OVERVIEW */}
      {subTab === 'overview' && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-5">
            <KpiStatCard
              title="Views (Unified)"
              valueText={formatCompactNumber(instagram.kpis.views.value)}
              deltaPct={instagram.kpis.views.delta_pct}
              subtitle="plays + replays"
              active={overviewMetric === 'views'}
              onClick={() => setOverviewMetric('views')}
              icon={<Eye className="h-4 w-4" />}
              sparkValues={instagram.daily_series.map((d) => d.views)}
            />
            <KpiStatCard
              title="Accounts Reached"
              valueText={formatCompactNumber(instagram.kpis.accounts_reached.value)}
              deltaPct={instagram.kpis.accounts_reached.delta_pct}
              subtitle="unique accounts"
              active={overviewMetric === 'reach'}
              onClick={() => setOverviewMetric('reach')}
              icon={<Users className="h-4 w-4" />}
              sparkValues={instagram.daily_series.map((d) => d.reach)}
            />
            <KpiStatCard
              title="Accounts Engaged"
              valueText={formatCompactNumber(instagram.kpis.accounts_engaged.value)}
              deltaPct={instagram.kpis.accounts_engaged.delta_pct}
              subtitle="unique interactions"
              active={overviewMetric === 'engaged'}
              onClick={() => setOverviewMetric('engaged')}
              icon={<Heart className="h-4 w-4" />}
              sparkValues={instagram.daily_series.map((d) => d.accounts_engaged)}
            />
            <KpiStatCard
              title="Profile Activity"
              valueText={formatCompactNumber(instagram.kpis.profile_activity.value)}
              deltaPct={instagram.kpis.profile_activity.delta_pct}
              subtitle={`${formatCompactNumber(instagram.kpis.profile_activity.external_link_taps)} link taps`}
              icon={<Link2 className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Net Followers"
              valueText={`+${formatCompactNumber(instagram.kpis.followers_gained.value)}`}
              deltaPct={instagram.kpis.followers_gained.delta_pct}
              subtitle={`+${instagram.kpis.followers_gained.follows} / -${instagram.kpis.followers_gained.unfollows}`}
              active={overviewMetric === 'followers'}
              onClick={() => setOverviewMetric('followers')}
              icon={<UserPlus className="h-4 w-4" />}
              sparkValues={instagram.daily_series.map((d) => d.net_follows)}
            />
          </div>

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
            <StudioCard
              className="xl:col-span-8"
              title="Instagram Views & Reach Trend"
              description="Daily Reels views, unique accounts reached, engagement, and follower velocity."
              badge={snapshot.date_range}
            >
              <TimeSeriesAreaChart
                labels={chartSeries.labels}
                series={chartSeries.series}
                height={245}
              />
            </StudioCard>

            <div className="space-y-5 xl:col-span-4">
              <StudioCard
                title="Followers vs. Non-Followers"
                description="Discovery power across Explore and the Reels Tab."
              >
                <div className="space-y-4">
                  <DonutBreakdownChart
                    centerTop={`${instagram.reach_split.non_followers_pct}%`}
                    centerBottom="Non-followers"
                    segments={[
                      {
                        label: 'Non-followers (Discovery)',
                        value: instagram.reach_split.non_followers_pct,
                        color: 'var(--cf-primary)',
                      },
                      {
                        label: 'Followers',
                        value: instagram.reach_split.followers_pct,
                        color: 'var(--cf-text-secondary)',
                      },
                    ]}
                  />
                  <div className="border-t border-border/60 pt-3">
                    <div className="mb-1.5 text-[11px] font-medium text-[var(--cf-text-secondary)]">
                      Views by Follower Status
                    </div>
                    <HorizontalRatioBar
                      items={[
                        {
                          label: 'Non-followers',
                          pct: instagram.reach_split.views_non_followers_pct,
                          color: 'var(--cf-primary)',
                        },
                        {
                          label: 'Followers',
                          pct: instagram.reach_split.views_followers_pct,
                          color: 'var(--cf-text-secondary)',
                        },
                      ]}
                    />
                  </div>
                </div>
              </StudioCard>

              <StudioCard title="Profile Activity Funnel" description="Reach → Profile → Action">
                <div className="space-y-2.5 text-xs">
                  <div className="cf-recessed-surface flex items-center justify-between rounded-2xl px-3.5 py-2.5">
                    <span className="text-[var(--cf-text-secondary)]">Accounts Reached</span>
                    <span className="font-mono font-bold text-foreground tabular-nums">
                      {formatCompactNumber(instagram.profile_funnel.accounts_reached)}
                    </span>
                  </div>
                  <div className="cf-recessed-surface flex items-center justify-between rounded-2xl px-3.5 py-2.5">
                    <span className="text-[var(--cf-text-secondary)]">Profile Visits</span>
                    <span className="font-mono font-bold text-foreground tabular-nums">
                      {formatCompactNumber(instagram.profile_funnel.profile_visits)}
                    </span>
                  </div>
                  <div className="cf-recessed-surface flex items-center justify-between rounded-2xl px-3.5 py-2.5">
                    <span className="text-[var(--cf-text-secondary)]">External Link Taps</span>
                    <span className="font-mono font-bold text-foreground tabular-nums">
                      {formatCompactNumber(instagram.profile_funnel.external_link_taps)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between rounded-2xl border border-[var(--cf-outline)] bg-accent px-3.5 py-2.5">
                    <span className="font-medium text-foreground">New Follows from Content</span>
                    <span className="font-mono font-bold text-foreground tabular-nums">
                      +{formatCompactNumber(instagram.profile_funnel.follows_from_content)}
                    </span>
                  </div>
                </div>
              </StudioCard>
            </div>
          </div>
        </div>
      )}

      {/* 2. INSTAGRAM REELS & CONTENT TAB */}
      {subTab === 'reels' && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-4 xl:grid-cols-6">
            <KpiStatCard
              title="Reels Skip Rate"
              valueText={`${instagram.reels_metrics.reels_skip_rate_pct}%`}
              subtitle="3s swipe-away rate"
              icon={<Sparkles className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Avg Watch Time"
              valueText={formatDurationSec(instagram.reels_metrics.avg_watch_time_sec)}
              subtitle={`${instagram.reels_metrics.total_watch_time_hours} hrs total`}
              icon={<Clock className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Likes"
              valueText={formatCompactNumber(instagram.reels_metrics.likes)}
              subtitle="heart taps"
              icon={<Heart className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Comments"
              valueText={formatCompactNumber(instagram.reels_metrics.comments)}
              subtitle="conversations"
              icon={<MessageCircle className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Sends / Shares"
              valueText={formatCompactNumber(instagram.reels_metrics.shares_sends)}
              subtitle={`${instagram.reels_metrics.sends_per_reach_pct}% per reach`}
              icon={<Send className="h-4 w-4" />}
            />
            <KpiStatCard
              title="Saves"
              valueText={formatCompactNumber(instagram.reels_metrics.saves)}
              subtitle={`${instagram.reels_metrics.saves_per_reach_pct}% per reach`}
              icon={<Bookmark className="h-4 w-4" />}
            />
          </div>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <StudioCard
              className="lg:col-span-5"
              title="Initial Plays vs. Replays"
              description="Repeat watches signal high loopability in the Instagram Reels algorithm."
            >
              <DonutBreakdownChart
                centerTop={formatCompactNumber(instagram.reels_metrics.total_views)}
                centerBottom="Total Views"
                segments={[
                  {
                    label: 'Initial Plays',
                    value: instagram.reels_metrics.initial_plays,
                    color: 'var(--cf-primary)',
                    displayText: formatCompactNumber(instagram.reels_metrics.initial_plays),
                  },
                  {
                    label: 'Replays (Loops)',
                    value: instagram.reels_metrics.replays,
                    color: 'var(--cf-text-secondary)',
                    displayText: formatCompactNumber(instagram.reels_metrics.replays),
                  },
                ]}
              />
            </StudioCard>

            <StudioCard
              className="lg:col-span-7"
              title="Where Views Come From (Placements)"
              description="Breakdown across Reels Tab, Explore, Main Feed, Stories Reshares, Profile & Audio."
            >
              <div className="space-y-3">
                {instagram.placement_breakdown.map((pl) => (
                  <div key={pl.placement} className="space-y-1.5">
                    <div className="flex justify-between text-xs">
                      <span className="text-foreground">{pl.placement}</span>
                      <span className="font-mono text-[var(--cf-text-secondary)] tabular-nums">
                        {formatCompactNumber(pl.views)} ({pl.share_pct}%)
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                      <div
                        className="h-full rounded-full bg-primary transition-all"
                        style={{ width: `${pl.share_pct}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </StudioCard>
          </div>

          <StudioCard
            title="Top Performing Instagram Reels"
            description="Sends (DM shares) and Saves are Instagram's highest-weighted virality signals. Click any Reel to inspect."
          >
            {total.top_clips.length === 0 ? (
              <div className="cf-recessed-surface flex h-28 items-center justify-center rounded-2xl px-4 text-center text-xs text-muted-foreground">
                No synced Instagram Reels metrics yet.
              </div>
            ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[740px] text-left text-xs">
                <thead>
                  <tr className="border-b border-border/70 text-[11px] text-muted-foreground">
                    <th className="pb-2.5 font-medium">Reel</th>
                    <th className="pb-2.5 font-medium text-right">Skip Rate</th>
                    <th className="pb-2.5 font-medium text-right">Avg Watch</th>
                    <th className="pb-2.5 font-medium text-right">Reach</th>
                    <th className="pb-2.5 font-medium text-right">Likes</th>
                    <th className="pb-2.5 font-medium text-right">Sends</th>
                    <th className="pb-2.5 font-medium text-right">Saves</th>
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
                        <div className="max-w-[260px] truncate font-semibold text-foreground">
                          {clip.title}
                        </div>
                        <div className="text-[10px] text-muted-foreground">
                          {clip.published_at} • +{clip.instagram.follows_from_reel} follows
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono font-semibold text-foreground tabular-nums">
                        {clip.instagram.skip_rate_pct}%
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                        {formatDurationSec(clip.instagram.avg_watch_sec)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                        {formatCompactNumber(clip.instagram.reach)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-[var(--cf-text-secondary)] tabular-nums">
                        {formatCompactNumber(clip.instagram.likes)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono font-medium text-foreground tabular-nums">
                        {formatCompactNumber(clip.instagram.shares)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono font-medium text-foreground tabular-nums">
                        {formatCompactNumber(clip.instagram.saves)}
                      </td>
                      <td className="py-2.5 text-right font-mono font-bold text-foreground tabular-nums">
                        {formatCompactNumber(clip.instagram.views)}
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

      {/* 3. INSTAGRAM AUDIENCE TAB */}
      {subTab === 'audience' && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
            <StudioCard
              className="xl:col-span-7"
              title="Follower Growth (Follows vs. Unfollows)"
              description="Daily net growth velocity across your Instagram Reels account."
              badge={`${formatWholeNumber(instagram.audience.total_followers)} total`}
            >
              <TimeSeriesAreaChart
                labels={instagram.daily_series.map((d) => d.label)}
                series={[
                  {
                    id: 'follows',
                    label: 'Follows',
                    color: 'var(--cf-primary)',
                    values: instagram.daily_series.map((d) => d.follows),
                    area: true,
                  },
                  {
                    id: 'unfollows',
                    label: 'Unfollows',
                    color: 'var(--cf-muted)',
                    values: instagram.daily_series.map((d) => d.unfollows),
                    dashed: true,
                  },
                ]}
                height={220}
              />
            </StudioCard>

            <StudioCard
              className="xl:col-span-5"
              title="Most Active Times"
              description="When your Instagram followers are most active by day and 3-hour window."
              rightSlot={
                <div className="flex flex-wrap gap-1">
                  {IG_DAYS.map((d) => {
                    const active = activeDay === d;
                    return (
                      <CircularSelectButton
                        key={d}
                        selected={active}
                        onClick={() => setActiveDay(d)}
                        className={`cursor-pointer rounded-full border px-2.5 py-1 text-[11px] font-medium transition-[border-color,box-shadow,color] duration-200 ${
                          active
                            ? 'border-[var(--cf-outline-strong)] font-semibold text-primary-foreground'
                            : 'border-border bg-accent text-muted-foreground hover:text-foreground'
                        }`}
                      >
                        {d}
                      </CircularSelectButton>
                    );
                  })}
                </div>
              }
            >
              <div className="space-y-2">
                <MicroBarHistogram
                  barColor="var(--cf-primary)"
                  height={136}
                  valueFormatter={(v) => `${v}% active`}
                  items={activeHoursForDay.map((val, idx) => ({
                    label: `${activeDay} ${IG_HOUR_LABELS[idx] ?? ''}`,
                    value: val,
                  }))}
                />
                <div className="flex justify-between px-2 font-mono text-[10px] text-muted-foreground">
                  {IG_HOUR_LABELS.map((lbl) => (
                    <span key={lbl}>{lbl}</span>
                  ))}
                </div>
              </div>
            </StudioCard>
          </div>

          <div className="grid grid-cols-1 gap-5 md:grid-cols-3">
            <StudioCard
              title="Top Locations"
              description="Follower geographic concentration"
              rightSlot={
                <SegmentedControl<IgLocationMode>
                  size="sm"
                  aria-label="Instagram Locations Mode"
                  value={locMode}
                  onChange={setLocMode}
                  options={[
                    { value: 'cities', label: 'Cities' },
                    { value: 'countries', label: 'Countries' },
                  ]}
                />
              }
            >
              <div className="space-y-2.5">
                {(locMode === 'cities'
                  ? instagram.audience.top_cities
                  : instagram.audience.top_countries
                ).map((loc) => (
                  <div key={loc.name} className="space-y-1.5">
                    <div className="flex justify-between text-xs">
                      <span className="text-foreground">{loc.name}</span>
                      <span className="font-mono font-medium text-foreground tabular-nums">{loc.pct}%</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                      <div
                        className="h-full rounded-full bg-primary transition-all"
                        style={{ width: `${Math.min(100, loc.pct * 3)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </StudioCard>

            <StudioCard
              title="Age Range"
              description="Filter All, Men, or Women"
              rightSlot={
                <SegmentedControl<IgAgeFilter>
                  size="sm"
                  aria-label="Instagram Age Filter"
                  value={ageFilter}
                  onChange={setAgeFilter}
                  options={[
                    { value: 'all', label: 'All' },
                    { value: 'men', label: 'Men' },
                    { value: 'women', label: 'Women' },
                  ]}
                />
              }
            >
              <div className="space-y-2.5">
                {instagram.audience.age_ranges.map((ag) => {
                  const val =
                    ageFilter === 'men'
                      ? ag.men_pct
                      : ageFilter === 'women'
                        ? ag.women_pct
                        : ag.all_pct;
                  return (
                    <div key={ag.bracket} className="space-y-1.5">
                      <div className="flex justify-between text-xs">
                        <span className="font-mono text-[var(--cf-text-secondary)]">{ag.bracket}</span>
                        <span className="font-mono font-medium text-foreground tabular-nums">{val}%</span>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--cf-surface-elevated)]">
                        <div
                          className="h-full rounded-full bg-primary transition-all"
                          style={{ width: `${val}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </StudioCard>

            <StudioCard title="Gender" description="Follower gender distribution">
              {instagram.audience.gender.length === 0 ? (
                <div className="cf-recessed-surface flex h-32 items-center justify-center rounded-2xl px-4 text-center text-xs text-muted-foreground">
                  No demographic breakdown returned by Instagram Graph API yet.
                </div>
              ) : (
                <DonutBreakdownChart
                  centerTop={`${instagram.audience.gender[0]?.pct ?? 0}%`}
                  centerBottom={instagram.audience.gender[0]?.label ?? '—'}
                  segments={instagram.audience.gender.map((g, i) => ({
                    label: g.label,
                    value: g.pct,
                    color: i === 0 ? 'var(--cf-primary)' : 'var(--cf-text-secondary)',
                  }))}
                />
              )}
            </StudioCard>
          </div>
        </div>
      )}
    </div>
  );
}
