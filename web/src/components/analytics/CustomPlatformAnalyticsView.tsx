import { useState } from 'react';
import {
  Eye,
  Heart,
  Link2,
  MessageCircle,
  Plug,
  Share2,
  TrendingUp,
  Users,
} from 'lucide-react';
import { formatCompactNumber } from '../../data/analyticsMock';
import type { CustomPlatformAnalyticsData } from '../../types/analytics';
import { StudioCard } from '../ui/StudioControls';
import { KpiStatCard, TimeSeriesAreaChart } from './charts/AnalyticsCharts';

interface CustomPlatformAnalyticsViewProps {
  platform: CustomPlatformAnalyticsData;
}

export function CustomPlatformAnalyticsView({ platform }: CustomPlatformAnalyticsViewProps) {
  const [chartMetric, setChartMetric] = useState<'views' | 'interactions'>('views');
  const accent = platform.accent_color || '#38bdf8';

  const seriesValues = platform.daily_series.map((d) =>
    chartMetric === 'views' ? d.views : d.interactions,
  );

  return (
    <div
      className="cf-enter-up space-y-5"
      data-testid={`analytics-view-custom-${platform.id}`}
    >
      {/* Header Banner */}
      <StudioCard
        title={`${platform.name} Analytics`}
        description="Dynamic custom API connector telemetry mapped from configured JSON paths"
        badge={platform.id}
        rightSlot={
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold ${
              platform.connected
                ? 'bg-emerald-500/15 text-emerald-400'
                : 'bg-amber-500/15 text-amber-300'
            }`}
          >
            <span
              className="h-2 w-2 rounded-full"
              style={{ backgroundColor: accent }}
            />
            {platform.connected ? 'Live Custom API' : 'Demo Telemetry'}
          </span>
        }
      >
        <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1.5 rounded-md border border-border/60 bg-background/60 px-2.5 py-1 font-mono text-[11px] text-slate-300">
            <Plug className="h-3.5 w-3.5" style={{ color: accent }} />
            <span>Custom Connector</span>
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-md border border-border/60 bg-background/60 px-2.5 py-1 font-mono text-[11px] text-slate-300">
            <Link2 className="h-3.5 w-3.5 text-sky-400" />
            {platform.endpoint_url || 'No analytics endpoint URL configured'}
          </span>
        </div>
      </StudioCard>

      {/* 6 Custom Platform KPI Cards */}
      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-3">
        <KpiStatCard
          title="Views"
          valueText={formatCompactNumber(platform.kpis.views.value)}
          deltaPct={platform.kpis.views.delta_pct}
          subtitle="vs prev period"
          active={chartMetric === 'views'}
          onClick={() => setChartMetric('views')}
          accentColor={accent}
          icon={<Eye className="h-4 w-4 text-sky-400" />}
          sparkValues={platform.daily_series.map((d) => d.views)}
        />
        <KpiStatCard
          title="Total Interactions"
          valueText={formatCompactNumber(platform.kpis.interactions.value)}
          deltaPct={platform.kpis.interactions.delta_pct}
          subtitle="likes + comments + shares"
          active={chartMetric === 'interactions'}
          onClick={() => setChartMetric('interactions')}
          accentColor="#ec4899"
          icon={<TrendingUp className="h-4 w-4 text-pink-400" />}
          sparkValues={platform.daily_series.map((d) => d.interactions)}
        />
        <KpiStatCard
          title="Likes"
          valueText={formatCompactNumber(platform.kpis.likes.value)}
          deltaPct={platform.kpis.likes.delta_pct}
          subtitle="mapped via likes_path"
          accentColor="#f43f5e"
          icon={<Heart className="h-4 w-4 text-rose-400" />}
        />
        <KpiStatCard
          title="Comments"
          valueText={formatCompactNumber(platform.kpis.comments.value)}
          deltaPct={platform.kpis.comments.delta_pct}
          subtitle="mapped via comments_path"
          accentColor="#a855f7"
          icon={<MessageCircle className="h-4 w-4 text-purple-400" />}
        />
        <KpiStatCard
          title="Shares"
          valueText={formatCompactNumber(platform.kpis.shares.value)}
          deltaPct={platform.kpis.shares.delta_pct}
          subtitle="mapped via shares_path"
          accentColor="#10b981"
          icon={<Share2 className="h-4 w-4 text-emerald-400" />}
        />
        <KpiStatCard
          title="Followers"
          valueText={formatCompactNumber(platform.kpis.followers.value)}
          deltaPct={platform.kpis.followers.delta_pct}
          subtitle="mapped via followers_path"
          accentColor="#f59e0b"
          icon={<Users className="h-4 w-4 text-amber-400" />}
        />
      </div>

      {/* Time-Series Chart + JSON Metrics Mapping */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <StudioCard
          title={`${platform.name} ${chartMetric === 'views' ? 'Views' : 'Interactions'} Trend`}
          description="Click Views or Interactions KPI cards above to switch chart metric"
          className="xl:col-span-2"
        >
          <TimeSeriesAreaChart
            labels={platform.daily_series.map((d) => d.label)}
            series={[
              {
                id: `custom-${platform.id}-${chartMetric}`,
                label: chartMetric === 'views' ? `${platform.name} Views` : 'Interactions',
                color: chartMetric === 'views' ? accent : '#ec4899',
                values: seriesValues,
                area: true,
              },
            ]}
          />
        </StudioCard>

        <StudioCard
          title="JSON Metrics Mapping"
          description="Dot-notation paths extracted from the endpoint response"
        >
          <div className="space-y-2 text-xs">
            {(
              [
                ['Views path', platform.metrics_map?.views_path],
                ['Likes path', platform.metrics_map?.likes_path],
                ['Comments path', platform.metrics_map?.comments_path],
                ['Shares path', platform.metrics_map?.shares_path],
                ['Followers path', platform.metrics_map?.followers_path],
              ] as const
            ).map(([label, pathVal]) => (
              <div
                key={label}
                className="flex items-center justify-between gap-2 rounded-lg border border-border/60 bg-background/50 px-3 py-2"
              >
                <span className="text-muted-foreground">{label}</span>
                <code className="font-mono text-[11px] text-sky-300">
                  {pathVal || '—'}
                </code>
              </div>
            ))}
          </div>
        </StudioCard>
      </div>
    </div>
  );
}
