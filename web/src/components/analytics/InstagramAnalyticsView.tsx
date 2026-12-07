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
  formatWholeNumber,
} from '../../data/analyticsMock';
import type { AnalyticsSnapshot, CrossPlatformClipMetric } from '../../types/analytics';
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
  onSelectClip: (clip: CrossPlatformClipMetric) => void;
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
            color: '#ec4899',
            values: instagram.daily_series.map((d) => d.reach),
            area: true,
          },
          {
            id: 'ig-visits',
            label: 'Profile Visits',
            color: '#a855f7',
            values: instagram.daily_series.map((d) => d.profile_visits),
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
            color: '#a855f7',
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
            color: '#22c55e',
            values: instagram.daily_series.map((d) => d.follows),
            area: true,
          },
          {
            id: 'ig-unfollows',
            label: 'Unfollows',
            color: '#f43f5e',
            values: instagram.daily_series.map((d) => d.unfollows),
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
          color: '#ec4899',
          values: instagram.daily_series.map((d) => d.views),
          area: true,
        },
        {
          id: 'ig-reach',
          label: 'Accounts Reached',
          color: '#a855f7',
          values: instagram.daily_series.map((d) => d.reach),
          dashed: true,
        },
      ],
    };
  }, [instagram.daily_series, overviewMetric]);

  const activeHoursForDay = instagram.audience.active_hours_by_day[activeDay] ?? [15, 12, 22, 42, 58, 72, 92, 84];

  return (
    <div className="cf-enter-up space-y-5" data-testid="analytics-view-instagram">
      {/* Instagram Insights Header */}
      <div className="studio-surface flex flex-col justify-between gap-4 rounded-xl border border-pink-500/25 p-4 md:flex-row md:items-center">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-pink-500/25 to-purple-500/25 text-pink-400">
            <InstagramBrandIcon className="h-5 w-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-bold text-foreground">
                Instagram Insights — {conn?.account_name || instagram.profile_summary.username}
              </h2>
              <span className="rounded-md bg-muted px-2 py-0.5 font-mono text-[10px] text-slate-300">
                {formatCompactNumber(instagram.profile_summary.followers_count)} followers
              </span>
              <span className="rounded-md bg-muted px-2 py-0.5 font-mono text-[10px] text-slate-300">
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
              accentColor="#ec4899"
              icon={<Eye className="h-4 w-4 text-pink-400" />}
              sparkValues={instagram.daily_series.map((d) => d.views)}
            />
            <KpiStatCard
              title="Accounts Reached"
              valueText={formatCompactNumber(instagram.kpis.accounts_reached.value)}
              deltaPct={instagram.kpis.accounts_reached.delta_pct}
              subtitle="unique accounts"
              active={overviewMetric === 'reach'}
              onClick={() => setOverviewMetric('reach')}
              accentColor="#a855f7"
              icon={<Users className="h-4 w-4 text-purple-400" />}
              sparkValues={instagram.daily_series.map((d) => d.reach)}
            />
            <KpiStatCard
              title="Accounts Engaged"
              valueText={formatCompactNumber(instagram.kpis.accounts_engaged.value)}
              deltaPct={instagram.kpis.accounts_engaged.delta_pct}
              subtitle="unique interactions"
              active={overviewMetric === 'engaged'}
              onClick={() => setOverviewMetric('engaged')}
              accentColor="#c084fc"
              icon={<Heart className="h-4 w-4 text-rose-400" />}
              sparkValues={instagram.daily_series.map((d) => d.accounts_engaged)}
            />
            <KpiStatCard
              title="Profile Activity"
              valueText={formatCompactNumber(instagram.kpis.profile_activity.value)}
              deltaPct={instagram.kpis.profile_activity.delta_pct}
              subtitle={`${formatCompactNumber(instagram.kpis.profile_activity.external_link_taps)} link taps`}
              accentColor="#f472b6"
              icon={<Link2 className="h-4 w-4 text-pink-300" />}
            />
            <KpiStatCard
              title="Net Followers"
              valueText={`+${formatCompactNumber(instagram.kpis.followers_gained.value)}`}
              deltaPct={instagram.kpis.followers_gained.delta_pct}
              subtitle={`+${instagram.kpis.followers_gained.follows} / -${instagram.kpis.followers_gained.unfollows}`}
              active={overviewMetric === 'followers'}
              onClick={() => setOverviewMetric('followers')}
              accentColor="#22c55e"
              icon={<UserPlus className="h-4 w-4 text-emerald-400" />}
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
                        color: '#ec4899',
                      },
                      {
                        label: 'Followers',
                        value: instagram.reach_split.followers_pct,
                        color: '#a855f7',
                      },
                    ]}
                  />
                  <div className="border-t border-border/60 pt-3">
                    <div className="mb-1.5 text-[11px] font-medium text-slate-300">
                      Views by Follower Status
                    </div>
                    <HorizontalRatioBar
                      items={[
                        {
                          label: 'Non-followers',
                          pct: instagram.reach_split.views_non_followers_pct,
                          color: '#ec4899',
                        },
                        {
                          label: 'Followers',
                          pct: instagram.reach_split.views_followers_pct,
                          color: '#a855f7',
                        },
                      ]}
                    />
                  </div>
                </div>
              </StudioCard>

              <StudioCard title="Profile Activity Funnel" description="Reach → Profile → Action">
                <div className="space-y-2.5 text-xs">
                  <div className="flex items-center justify-between rounded-lg bg-muted/40 px-3 py-2">
                    <span className="text-slate-300">Accounts Reached</span>
                    <span className="font-mono font-bold text-foreground">
                      {formatCompactNumber(instagram.profile_funnel.accounts_reached)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between rounded-lg bg-muted/40 px-3 py-2">
                    <span className="text-slate-300">Profile Visits</span>
                    <span className="font-mono font-bold text-pink-300">
                      {formatCompactNumber(instagram.profile_funnel.profile_visits)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between rounded-lg bg-muted/40 px-3 py-2">
                    <span className="text-slate-300">External Link Taps</span>
                    <span className="font-mono font-bold text-purple-300">
                      {formatCompactNumber(instagram.profile_funnel.external_link_taps)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between rounded-lg bg-emerald-500/10 px-3 py-2">
                    <span className="text-emerald-300">New Follows from Content</span>
                    <span className="font-mono font-bold text-emerald-400">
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
              accentColor="#22c55e"
              icon={<Sparkles className="h-4 w-4 text-emerald-400" />}
            />
            <KpiStatCard
              title="Avg Watch Time"
              valueText={formatDurationSec(instagram.reels_metrics.avg_watch_time_sec)}
              subtitle={`${instagram.reels_metrics.total_watch_time_hours} hrs total`}
              icon={<Clock className="h-4 w-4 text-pink-400" />}
            />
            <KpiStatCard
              title="Likes"
              valueText={formatCompactNumber(instagram.reels_metrics.likes)}
              subtitle="heart taps"
              icon={<Heart className="h-4 w-4 text-rose-400" />}
            />
            <KpiStatCard
              title="Comments"
              valueText={formatCompactNumber(instagram.reels_metrics.comments)}
              subtitle="conversations"
              icon={<MessageCircle className="h-4 w-4 text-sky-400" />}
            />
            <KpiStatCard
              title="Sends / Shares"
              valueText={formatCompactNumber(instagram.reels_metrics.shares_sends)}
              subtitle={`${instagram.reels_metrics.sends_per_reach_pct}% per reach`}
              icon={<Send className="h-4 w-4 text-emerald-400" />}
            />
            <KpiStatCard
              title="Saves"
              valueText={formatCompactNumber(instagram.reels_metrics.saves)}
              subtitle={`${instagram.reels_metrics.saves_per_reach_pct}% per reach`}
              icon={<Bookmark className="h-4 w-4 text-amber-400" />}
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
                    color: '#ec4899',
                    displayText: formatCompactNumber(instagram.reels_metrics.initial_plays),
                  },
                  {
                    label: 'Replays (Loops)',
                    value: instagram.reels_metrics.replays,
                    color: '#a855f7',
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
              <div className="space-y-2.5">
                {instagram.placement_breakdown.map((pl) => (
                  <div key={pl.placement} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="text-slate-200">{pl.placement}</span>
                      <span className="font-mono text-slate-300">
                        {formatCompactNumber(pl.views)} ({pl.share_pct}%)
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-pink-500 to-purple-500"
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
                      onClick={() => onSelectClip(clip)}
                      className="cursor-pointer transition-colors hover:bg-pink-500/5"
                    >
                      <td className="py-2.5 pr-3">
                        <div className="max-w-[260px] truncate font-semibold text-foreground">
                          {clip.title}
                        </div>
                        <div className="text-[10px] text-muted-foreground">
                          {clip.published_at} • +{clip.instagram.follows_from_reel} follows
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-emerald-400">
                        {clip.instagram.skip_rate_pct}%
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-slate-300">
                        {formatDurationSec(clip.instagram.avg_watch_sec)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-slate-300">
                        {formatCompactNumber(clip.instagram.reach)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-slate-300">
                        {formatCompactNumber(clip.instagram.likes)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-pink-300">
                        {formatCompactNumber(clip.instagram.shares)}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono text-amber-300">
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
                    color: '#22c55e',
                    values: instagram.daily_series.map((d) => d.follows),
                    area: true,
                  },
                  {
                    id: 'unfollows',
                    label: 'Unfollows',
                    color: '#f43f5e',
                    values: instagram.daily_series.map((d) => d.unfollows),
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
                  {IG_DAYS.map((d) => (
                    <button
                      key={d}
                      type="button"
                      onClick={() => setActiveDay(d)}
                      className={`cursor-pointer rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
                        activeDay === d
                          ? 'bg-pink-500 text-white'
                          : 'bg-muted text-muted-foreground hover:text-foreground'
                      }`}
                    >
                      {d}
                    </button>
                  ))}
                </div>
              }
            >
              <div className="space-y-2">
                <MicroBarHistogram
                  barColor="#ec4899"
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
                  <div key={loc.name} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="text-slate-200">{loc.name}</span>
                      <span className="font-mono text-foreground">{loc.pct}%</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
                      <div className="h-full rounded-full bg-pink-500" style={{ width: `${loc.pct * 3}%` }} />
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
                    <div key={ag.bracket} className="space-y-1">
                      <div className="flex justify-between text-xs">
                        <span className="font-mono text-slate-300">{ag.bracket}</span>
                        <span className="font-mono text-foreground">{val}%</span>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
                        <div className="h-full rounded-full bg-purple-400" style={{ width: `${val}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </StudioCard>

            <StudioCard title="Gender" description="Follower gender distribution">
              <DonutBreakdownChart
                centerTop={`${instagram.audience.gender[0]?.pct ?? 70}%`}
                centerBottom={instagram.audience.gender[0]?.label ?? 'Men'}
                segments={[
                  {
                    label: instagram.audience.gender[0]?.label ?? 'Men',
                    value: instagram.audience.gender[0]?.pct ?? 71.5,
                    color: '#a855f7',
                  },
                  {
                    label: instagram.audience.gender[1]?.label ?? 'Women',
                    value: instagram.audience.gender[1]?.pct ?? 28.5,
                    color: '#ec4899',
                  },
                ]}
              />
            </StudioCard>
          </div>
        </div>
      )}
    </div>
  );
}
