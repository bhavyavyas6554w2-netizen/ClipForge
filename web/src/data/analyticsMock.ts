import type {
  AnalyticsDateRange,
  AnalyticsSnapshot,
  ConnectedSourceStatus,
  CrossPlatformClipMetric,
  CustomPlatformAnalyticsData,
  CustomPlatformDailyPoint,
  PlatformShareCard,
  SlotPerformanceMetric,
  SourceChannelAttribution,
  TotalDailyPoint,
} from '../types/analytics';
import type { ClipForgeConfig, SocialPlatform } from '../types/config';

export const DATE_RANGE_OPTIONS: Array<{ value: AnalyticsDateRange; label: string; days: number }> = [
  { value: '24h', label: 'First 24 hours', days: 1 },
  { value: '7d', label: '7 days', days: 7 },
  { value: '28d', label: '28 days', days: 28 },
  { value: '90d', label: '90 days', days: 90 },
  { value: '365d', label: '365 days', days: 365 },
  { value: 'since_published', label: 'Since published', days: 180 },
];

export function formatCompactNumber(value: number): string {
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(2)}B`;
  if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (abs >= 10_000) return `${(value / 1_000).toFixed(1)}K`;
  if (abs >= 1_000) return `${(value / 1_000).toFixed(2)}K`;
  return Math.round(value).toLocaleString('en-US');
}

export function formatWholeNumber(value: number): string {
  return Math.round(value).toLocaleString('en-US');
}

export function formatDurationSec(seconds: number): string {
  const safe = Math.max(0, Math.round(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${mins}:${String(secs).padStart(2, '0')}`;
}

export function formatCurrencyUsd(value: number): string {
  return `$${value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function buildHeatmap(): number[][] {
  const matrix: number[][] = [];
  for (let dayIdx = 0; dayIdx < 7; dayIdx++) {
    const weekendBoost = dayIdx >= 4 ? 1.15 : 1.0;
    const row: number[] = [];
    for (let hr = 0; hr < 24; hr++) {
      const evening = Math.exp(-((hr - 19.5) ** 2) / 14.0) * 78.0;
      const lunch = Math.exp(-((hr - 13.0) ** 2) / 6.0) * 38.0;
      const val = Math.min(100, Math.max(6, Math.round((12 + evening + lunch) * weekendBoost)));
      row.push(val);
    }
    matrix.push(row);
  }
  return matrix;
}

function formatDayLabel(daysAgo: number): { date: string; label: string } {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() - daysAgo);
  const iso = d.toISOString().slice(0, 10);
  const monthNames = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const label = `${monthNames[d.getUTCMonth()]} ${d.getUTCDate()}`;
  return { date: iso, label };
}

function buildAxisPoints(dateRange: AnalyticsDateRange, days: number): Array<{ date: string; label: string }> {
  if (dateRange === '24h') {
    const now = new Date();
    return Array.from({ length: 24 }, (_, idx) => {
      const dt = new Date(now.getTime() - (23 - idx) * 3600 * 1000);
      return {
        date: `${dt.toISOString().slice(0, 13)}:00Z`,
        label: `${String(dt.getUTCHours()).padStart(2, '0')}:00`,
      };
    });
  }
  return Array.from({ length: days }, (_, idx) => formatDayLabel(days - 1 - idx));
}

export function generateDemoAnalyticsSnapshot(
  config: ClipForgeConfig,
  dateRange: AnalyticsDateRange = '28d',
): AnalyticsSnapshot {
  const rangeMeta = DATE_RANGE_OPTIONS.find((r) => r.value === dateRange) ?? DATE_RANGE_OPTIONS[2];
  const days = rangeMeta.days;
  const axisPoints = buildAxisPoints(dateRange, days);
  const pointCount = axisPoints.length;
  const brand = config.brand_name.trim() || 'ClipForge';
  const enabledChannels = config.channels.filter((c) => c.enabled);
  const channels = enabledChannels.length > 0 ? enabledChannels : config.channels;
  const dailyCap = Math.max(1, config.schedule.daily_upload_cap);
  const intervalMin = Math.max(5, config.schedule.upload_interval_minutes);
  const uploadStart = config.schedule.upload_start_time || '07:00';
  const facecamLayout = config.editor.facecam.layout;
  const subtitleFont = config.editor.subtitles.font;
  const activePlatforms = config.schedule.platforms;

  const ytDaily: AnalyticsSnapshot['youtube']['daily_series'] = [];
  const igDaily: AnalyticsSnapshot['instagram']['daily_series'] = [];
  const fbDaily: AnalyticsSnapshot['facebook']['daily_series'] = [];
  const totalDaily: TotalDailyPoint[] = [];

  for (let idx = 0; idx < pointCount; idx++) {
    const { date, label } = axisPoints[idx];
    const phase = idx / Math.max(1, pointCount - 1);
    const waveA = Math.sin(idx * 0.55) * 0.14 + Math.cos(idx * 0.23) * 0.08;
    const waveB = Math.cos(idx * 0.48) * 0.16 + Math.sin(idx * 0.31) * 0.09;
    const spike = idx % 7 === 5 ? 1.42 : idx % 5 === 3 ? 1.22 : 1.0;
    const trend = 0.85 + 0.32 * phase;

    const ytViews = Math.max(1200, Math.round(24800 * trend * (1 + waveA) * spike));
    const ytTypLow = Math.round(17500 * trend);
    const ytTypHigh = Math.round(31000 * trend);
    const ytEngaged = Math.round(ytViews * 0.742);
    const ytWatchHrs = Number(((ytViews * 26.8) / 3600).toFixed(1));
    const ytSubs = Math.max(12, Math.round(ytViews * 0.0058));
    const ytImpressions = Math.round(ytViews * 1.48);
    const ytCtr = Number((5.6 + Math.sin(idx * 0.4) * 0.9).toFixed(1));
    const ytRev = Number(((ytEngaged / 1000) * 0.14).toFixed(2));
    const ytReach = Math.round(ytViews * 0.83);
    const ytInteractions = Math.round(ytViews * 0.056);

    const igViews = Math.max(
      900,
      Math.round(18900 * trend * (1 + waveB) * (idx % 6 === 4 ? 1.3 : 1.0)),
    );
    const igReach = Math.round(igViews * 0.76);
    const igEngaged = Math.round(igReach * 0.118);
    const igFollows = Math.max(8, Math.round(igReach * 0.0065));
    const igUnfollows = Math.max(2, Math.round(igFollows * 0.16));
    const igNetFollows = igFollows - igUnfollows;
    const igProfileVisits = Math.round(igReach * 0.031);
    const igWatchHrs = Number(((igViews * 24.4) / 3600).toFixed(1));

    const fbViews = Math.max(
      750,
      Math.round(14200 * trend * (1 - waveA * 0.6) * (idx % 7 === 6 ? 1.35 : 1.0)),
    );
    const fb3s = Math.round(fbViews * 0.695);
    const fbReach = Math.round(fbViews * 0.81);
    const fbInteractions = Math.round(fbViews * 0.062);
    const fbNetFollows = Math.max(5, Math.round(fbReach * 0.0044));
    const fbWatchHrs = Number(((fbViews * 21.8) / 3600).toFixed(1));

    ytDaily.push({
      date,
      label,
      views: ytViews,
      typical_low: ytTypLow,
      typical_high: ytTypHigh,
      watch_time_hours: ytWatchHrs,
      subscribers_net: ytSubs,
      estimated_revenue_usd: ytRev,
      impressions: ytImpressions,
      ctr_pct: ytCtr,
      engaged_views: ytEngaged,
      uploads_count: activePlatforms.includes('youtube') ? dailyCap : 0,
    });
    igDaily.push({
      date,
      label,
      views: igViews,
      reach: igReach,
      accounts_engaged: igEngaged,
      follows: igFollows,
      unfollows: igUnfollows,
      net_follows: igNetFollows,
      profile_visits: igProfileVisits,
    });
    fbDaily.push({
      date,
      label,
      views: fbViews,
      three_sec_views: fb3s,
      reach: fbReach,
      interactions: fbInteractions,
      net_follows: fbNetFollows,
    });
    totalDaily.push({
      date,
      label,
      total_views: ytViews + igViews + fbViews,
      youtube_views: ytViews,
      instagram_views: igViews,
      facebook_views: fbViews,
      total_reach: ytReach + igReach + fbReach,
      youtube_reach: ytReach,
      instagram_reach: igReach,
      facebook_reach: fbReach,
      total_watch_hours: Number((ytWatchHrs + igWatchHrs + fbWatchHrs).toFixed(1)),
      youtube_watch_hours: ytWatchHrs,
      instagram_watch_hours: igWatchHrs,
      facebook_watch_hours: fbWatchHrs,
      total_interactions: ytInteractions + igEngaged + fbInteractions,
      youtube_interactions: ytInteractions,
      instagram_interactions: igEngaged,
      facebook_interactions: fbInteractions,
      total_followers_gained: ytSubs + igNetFollows + fbNetFollows,
      youtube_subs_gained: ytSubs,
      instagram_followers_gained: igNetFollows,
      facebook_followers_gained: fbNetFollows,
    });
  }

  const ytViewsSum = ytDaily.reduce((s, d) => s + d.views, 0);
  const ytEngagedSum = ytDaily.reduce((s, d) => s + d.engaged_views, 0);
  const ytWatchSum = Number(ytDaily.reduce((s, d) => s + d.watch_time_hours, 0).toFixed(1));
  const ytSubsSum = ytDaily.reduce((s, d) => s + d.subscribers_net, 0);
  const ytImprSum = ytDaily.reduce((s, d) => s + d.impressions, 0);
  const ytRevSum = Number(ytDaily.reduce((s, d) => s + d.estimated_revenue_usd, 0).toFixed(2));
  const ytReachSum = totalDaily.reduce((s, d) => s + d.youtube_reach, 0);
  const ytInterSum = totalDaily.reduce((s, d) => s + d.youtube_interactions, 0);

  const igViewsSum = igDaily.reduce((s, d) => s + d.views, 0);
  const igReachSum = igDaily.reduce((s, d) => s + d.reach, 0);
  const igEngagedSum = igDaily.reduce((s, d) => s + d.accounts_engaged, 0);
  const igFollowsSum = igDaily.reduce((s, d) => s + d.follows, 0);
  const igUnfollowsSum = igDaily.reduce((s, d) => s + d.unfollows, 0);
  const igNetSum = igDaily.reduce((s, d) => s + d.net_follows, 0);
  const igVisitsSum = igDaily.reduce((s, d) => s + d.profile_visits, 0);
  const igWatchSum = Number(totalDaily.reduce((s, d) => s + d.instagram_watch_hours, 0).toFixed(1));

  const fbViewsSum = fbDaily.reduce((s, d) => s + d.views, 0);
  const fb3sSum = fbDaily.reduce((s, d) => s + d.three_sec_views, 0);
  const fbReachSum = fbDaily.reduce((s, d) => s + d.reach, 0);
  const fbInterSum = fbDaily.reduce((s, d) => s + d.interactions, 0);
  const fbNetSum = fbDaily.reduce((s, d) => s + d.net_follows, 0);
  const fbWatchSum = Number(totalDaily.reduce((s, d) => s + d.facebook_watch_hours, 0).toFixed(1));
  const fb1mSum = Math.round(fb3sSum * 0.19);
  const fbEstRev = Number(((fbViewsSum / 1000) * 0.09).toFixed(2));

  const customEnabled = (config.custom_platforms ?? []).filter((cp) => cp.enabled);
  const customPlatformsData: CustomPlatformAnalyticsData[] = customEnabled.map((cp, cpIdx) => {
    const cpScale = 0.42 + (cpIdx % 3) * 0.14;
    const cpDaily: CustomPlatformDailyPoint[] = axisPoints.map(({ date, label }, idx) => {
      const phase = idx / Math.max(1, pointCount - 1);
      const wave = Math.sin(idx * 0.49 + cpIdx) * 0.15;
      const v = Math.max(400, Math.round(9200 * (0.85 + 0.3 * phase) * (1 + wave) * cpScale));
      return { date, label, views: v, interactions: Math.round(v * 0.068) };
    });
    const cpViews = cpDaily.reduce((s, d) => s + d.views, 0);
    const cpLikes = Math.round(cpViews * 0.052);
    const cpComments = Math.round(cpViews * 0.004);
    const cpShares = Math.round(cpViews * 0.012);
    const cpInter = cpLikes + cpComments + cpShares;
    const cpFollowers = Math.round(8400 + cpViews * 0.0045);
    const cpFolGain = Math.max(5, Math.round(cpViews * 0.0045));
    return {
      id: cp.id,
      name: cp.name,
      accent_color: cp.accent_color || '#38bdf8',
      connected: false,
      status: 'demo_telemetry',
      endpoint_url: cp.analytics.endpoint_url,
      metrics_map: { ...cp.analytics.metrics_map },
      followers_gained: cpFolGain,
      kpis: {
        views: { value: cpViews, previous: Math.round(cpViews * 0.85), delta_pct: 17.6 },
        likes: { value: cpLikes, previous: Math.round(cpLikes * 0.84), delta_pct: 19.0 },
        comments: { value: cpComments, previous: Math.round(cpComments * 0.86), delta_pct: 16.3 },
        shares: { value: cpShares, previous: Math.round(cpShares * 0.82), delta_pct: 22.0 },
        followers: {
          value: cpFollowers,
          previous: Math.max(0, cpFollowers - cpFolGain),
          delta_pct: 14.2,
        },
        interactions: { value: cpInter, previous: Math.round(cpInter * 0.84), delta_pct: 19.0 },
      },
      daily_series: cpDaily,
    };
  });

  const customViewsSum = customPlatformsData.reduce((s, c) => s + c.kpis.views.value, 0);
  const customReachSum = customPlatformsData.reduce(
    (s, c) => s + Math.round(c.kpis.views.value * 0.8),
    0,
  );
  const customInterSum = customPlatformsData.reduce((s, c) => s + c.kpis.interactions.value, 0);
  const customFolGainSum = customPlatformsData.reduce(
    (s, c) => s + (c.followers_gained ?? 0),
    0,
  );

  const totViews = ytViewsSum + igViewsSum + fbViewsSum + customViewsSum;
  const totReach = ytReachSum + igReachSum + fbReachSum + customReachSum;
  const totWatch = Number((ytWatchSum + igWatchSum + fbWatchSum).toFixed(1));
  const totInter = ytInterSum + igEngagedSum + fbInterSum + customInterSum;
  const totFolGain = ytSubsSum + igNetSum + fbNetSum + customFolGainSum;
  const totRev = Number((ytRevSum + fbEstRev).toFixed(2));

  const hooks = [
    'Wait till the 0.01s clutch reaction',
    'He actually broke the world record live!',
    'No way this happened at 3 AM',
    '1v4 endgame nobody thought possible',
    'The rage reaction broke his mic',
    'Secret trick every pro uses now',
    'Instant karma in 15 seconds flat',
    'Chat dared him and he actually did it',
  ];

  const [startH, startM] = uploadStart.split(':').map((n) => Number(n) || 0);
  const scaleFactor = days / 28;
  const safeChannels =
    channels.length > 0
      ? channels
      : [{ name: 'IShowSpeed', channel_id: 'UCWsDFcIhY2DBi3GB5uykGXA', handle: '@IShowSpeed', enabled: true }];

  const topClips: CrossPlatformClipMetric[] = Array.from({ length: 10 }, (_, i) => {
    const ch = safeChannels[i % safeChannels.length];
    const hook = hooks[i % hooks.length];
    const slotMins = startH * 60 + startM + (i % dailyCap) * intervalMin;
    const slotStr = `${String(Math.floor(slotMins / 60) % 24).padStart(2, '0')}:${String(slotMins % 60).padStart(2, '0')}`;
    const pool = i % 2 === 0 ? 'Cclips' : 'Pclips';
    const weight = Math.max(0.32, 1.35 - i * 0.11) * scaleFactor;

    const cYtViews = Math.max(850, Math.round(68000 * weight));
    const cIgViews = Math.max(650, Math.round(51000 * weight * (i % 3 === 1 ? 1.12 : 0.92)));
    const cFbViews = Math.max(450, Math.round(39000 * weight * (i % 4 === 2 ? 1.25 : 0.88)));

    const cYtReach = Math.round(cYtViews * 0.82);
    const cIgReach = Math.round(cIgViews * 0.77);
    const cFbReach = Math.round(cFbViews * 0.81);

    const cYtLikes = Math.round(cYtViews * 0.049);
    const cYtComments = Math.round(cYtViews * 0.0032);
    const cYtShares = Math.round(cYtViews * 0.0068);

    const cIgLikes = Math.round(cIgViews * 0.064);
    const cIgComments = Math.round(cIgViews * 0.0041);
    const cIgShares = Math.round(cIgViews * 0.0155);
    const cIgSaves = Math.round(cIgViews * 0.0112);

    const cFbLike = Math.round(cFbViews * 0.029);
    const cFbLove = Math.round(cFbViews * 0.011);
    const cFbHaha = Math.round(cFbViews * 0.016);
    const cFbWow = Math.round(cFbViews * 0.006);
    const cFbSad = Math.round(cFbViews * 0.001);
    const cFbAngry = Math.round(cFbViews * 0.0005);
    const cFbComments = Math.round(cFbViews * 0.0045);
    const cFbShares = Math.round(cFbViews * 0.0128);
    const cFbSaves = Math.round(cFbViews * 0.0048);

    const cTotInter =
      cYtLikes +
      cYtComments +
      cYtShares +
      cIgLikes +
      cIgComments +
      cIgShares +
      cIgSaves +
      cFbLike +
      cFbLove +
      cFbHaha +
      cFbWow +
      cFbSad +
      cFbAngry +
      cFbComments +
      cFbShares +
      cFbSaves;

    const bestPlatform: SocialPlatform =
      cYtViews >= Math.max(cIgViews, cFbViews)
        ? 'youtube'
        : cIgViews >= cFbViews
          ? 'instagram'
          : 'facebook';

    const dur = 28 + (i % 5) * 6;
    const viewedPct = Number(Math.min(84, Math.max(58, 77.5 - i * 1.4)).toFixed(1));
    const { date: pubDate } = formatDayLabel(Math.min(days - 1, i * 2));

    return {
      clip_id: `${ch.name.toLowerCase().replace(/\s+/g, '_')}_m${String(i + 1).padStart(2, '0')}`,
      title: `${ch.name}: ${hook}`,
      description: `${ch.name} epic highlight clipped & edited by ${brand} with ${facecamLayout} facecam & ${subtitleFont} captions. #shorts #gaming`,
      visibility: i === 9 ? 'unlisted' : 'public',
      playlists: i % 2 === 0 ? ['Best Gaming Clutches', 'Daily Viral Shorts'] : ['Top Reactions'],
      source_channel: ch.name,
      published_at: `${pubDate} ${slotStr}`,
      duration_seconds: dur,
      upload_slot: slotStr,
      source_pool: pool,
      facecam_layout: facecamLayout,
      subtitle_font: subtitleFont,
      total_views: cYtViews + cIgViews + cFbViews,
      total_reach: cYtReach + cIgReach + cFbReach,
      total_interactions: cTotInter,
      best_platform: bestPlatform,
      youtube: {
        views: cYtViews,
        engaged_views: Math.round(cYtViews * 0.74),
        watch_time_hours: Number(((cYtViews * dur * 0.94) / 3600).toFixed(1)),
        avg_view_duration_sec: Number((dur * 0.94).toFixed(1)),
        avg_pct_viewed: Number((94 + (i % 3) * 6.5).toFixed(1)),
        viewed_pct: viewedPct,
        swiped_away_pct: Number((100 - viewedPct).toFixed(1)),
        impressions: Math.round(cYtViews * 1.44),
        ctr_pct: Number((6.1 - i * 0.18).toFixed(1)),
        likes: cYtLikes,
        dislikes: Math.max(1, Math.round(cYtLikes * 0.032)),
        comments: cYtComments,
        shares: cYtShares,
        subs_gained: Math.round(cYtViews * 0.0056),
        remixes: Math.max(2, Math.round(cYtViews * 0.0004)),
        retention_curve: [100, 88, 82, 79, 77, 81, 76, 73, 70, 66, 61],
      },
      instagram: {
        views: cIgViews,
        initial_plays: Math.round(cIgViews * 0.81),
        replays: Math.round(cIgViews * 0.19),
        reach: cIgReach,
        accounts_engaged: Math.round(cIgReach * 0.125),
        followers_pct: 18.4,
        non_followers_pct: 81.6,
        avg_watch_sec: Number((dur * 0.89).toFixed(1)),
        watch_time_hours: Number(((cIgViews * dur * 0.89) / 3600).toFixed(1)),
        skip_rate_pct: Number((24.5 + i * 1.2).toFixed(1)),
        likes: cIgLikes,
        comments: cIgComments,
        shares: cIgShares,
        saves: cIgSaves,
        profile_visits: Math.round(cIgReach * 0.032),
        follows_from_reel: Math.round(cIgReach * 0.0068),
      },
      facebook: {
        views: cFbViews,
        three_sec_views: Math.round(cFbViews * 0.71),
        one_min_views: Math.round(cFbViews * 0.12),
        reach: cFbReach,
        followers_reach_pct: 14.2,
        non_followers_reach_pct: 85.8,
        avg_watch_sec: Number((dur * 0.78).toFixed(1)),
        minutes_viewed: Number(((cFbViews * dur * 0.78) / 60).toFixed(1)),
        reactions: {
          like: cFbLike,
          love: cFbLove,
          haha: cFbHaha,
          wow: cFbWow,
          sad: cFbSad,
          angry: cFbAngry,
        },
        comments: cFbComments,
        shares: cFbShares,
        saves: cFbSaves,
        net_follows: Math.round(cFbReach * 0.0046),
        est_earnings_usd: Number(((cFbViews / 1000) * 0.09).toFixed(2)),
      },
    };
  });

  const sourceChannels: SourceChannelAttribution[] = safeChannels.map((ch, idx) => {
    const chWeight = Math.max(0.45, 1.3 - idx * 0.1) * scaleFactor;
    const chYt = Math.round(92000 * chWeight);
    const chIg = Math.round(71000 * chWeight * (idx % 2 === 1 ? 1.1 : 0.95));
    const chFb = Math.round(54000 * chWeight * (idx % 3 === 2 ? 1.15 : 0.9));
    const best: SocialPlatform =
      chYt >= Math.max(chIg, chFb) ? 'youtube' : chIg >= chFb ? 'instagram' : 'facebook';
    return {
      channel_name: ch.name,
      channel_id: ch.channel_id,
      handle: ch.handle,
      clips_published: Math.max(2, Math.round(12 * scaleFactor) - idx),
      total_views: chYt + chIg + chFb,
      youtube_views: chYt,
      instagram_views: chIg,
      facebook_views: chFb,
      avg_score: Number((0.92 - idx * 0.03).toFixed(2)),
      avg_retention_pct: Number((96 - idx * 2.2).toFixed(1)),
      engagement_rate_pct: Number((7.9 - idx * 0.35).toFixed(1)),
      best_platform: best,
    };
  });

  const slotPerformance: SlotPerformanceMetric[] = Array.from(
    { length: Math.min(8, dailyCap) },
    (_, sIdx) => {
      const mins = startH * 60 + startM + sIdx * intervalMin;
      const slotTime = `${String(Math.floor(mins / 60) % 24).padStart(2, '0')}:${String(mins % 60).padStart(2, '0')}`;
      return {
        slot_time: slotTime,
        pool: sIdx % 2 === 0 ? 'Cclips' : 'Pclips',
        uploads: days,
        avg_views: Math.round(46500 + (5 - Math.abs(2 - sIdx)) * 4100),
        avg_hook_pct: Number((71.5 + (sIdx % 3) * 2.1).toFixed(1)),
        avg_shares: Math.round(480 + (4 - Math.abs(2 - sIdx)) * 65),
      };
    },
  );

  const hourly48h = Array.from({ length: 48 }, (_, hIdx) => {
    const hrsAgo = 47 - hIdx;
    return {
      hour_label: hrsAgo > 0 ? `-${hrsAgo}h` : 'Now',
      views: Math.max(180, Math.round(640 + 420 * Math.sin(hIdx * 0.42) + (hIdx > 34 ? 380 : 0))),
    };
  });
  const minute60m = Array.from({ length: 12 }, (_, mIdx) => ({
    minute_label: mIdx < 11 ? `-${(11 - mIdx) * 5}m` : 'Now',
    views: Math.max(24, Math.round(68 + 38 * Math.cos(mIdx * 0.6))),
  }));

  const heatmap = buildHeatmap();
  const dayNames = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  const igActiveDays: Record<string, number[]> = {};
  dayNames.forEach((dName, dIdx) => {
    igActiveDays[dName] = Array.from({ length: 8 }, (_, b) => heatmap[dIdx][b * 3 + 1]);
  });

  const ytSharePct = Number(((ytViewsSum / Math.max(1, totViews)) * 100).toFixed(1));
  const igSharePct = Number(((igViewsSum / Math.max(1, totViews)) * 100).toFixed(1));
  const fbSharePct =
    customPlatformsData.length > 0
      ? Number(((fbViewsSum / Math.max(1, totViews)) * 100).toFixed(1))
      : Number(Math.max(0, 100 - ytSharePct - igSharePct).toFixed(1));

  const connectedSources: Record<string, ConnectedSourceStatus> = {
    youtube: {
      connected: false,
      status: 'demo_telemetry',
      account_name: `${brand} Shorts`,
    },
    instagram: {
      connected: false,
      status: 'demo_telemetry',
      account_name: `@${brand.toLowerCase().replace(/\s+/g, '')}`,
    },
    facebook: {
      connected: false,
      status: 'demo_telemetry',
      account_name: `${brand} Gaming`,
    },
  };
  for (const cp of customPlatformsData) {
    connectedSources[cp.id] = {
      connected: cp.connected,
      status: cp.status,
      account_name: cp.name,
      account_id: cp.id,
    };
  }

  const platformShare: PlatformShareCard[] = [
    {
      platform: 'youtube',
      label: 'YouTube Shorts',
      views: ytViewsSum,
      views_share_pct: ytSharePct,
      reach: ytReachSum,
      watch_time_hours: ytWatchSum,
      interactions: ytInterSum,
      followers_total: 42800 + ytSubsSum,
      followers_gained: ytSubsSum,
      engagement_rate_pct: Number(((ytInterSum / Math.max(1, ytViewsSum)) * 100).toFixed(2)),
      avg_watch_seconds: 26.8,
      hook_hold_pct: 74.2,
      shares_per_1k: 6.8,
      estimated_revenue_usd: ytRevSum,
    },
    {
      platform: 'instagram',
      label: 'Instagram Reels',
      views: igViewsSum,
      views_share_pct: igSharePct,
      reach: igReachSum,
      watch_time_hours: igWatchSum,
      interactions: igEngagedSum,
      followers_total: 31400 + igNetSum,
      followers_gained: igNetSum,
      engagement_rate_pct: Number(((igEngagedSum / Math.max(1, igReachSum)) * 100).toFixed(2)),
      avg_watch_seconds: 24.4,
      hook_hold_pct: 72.8,
      shares_per_1k: 15.5,
      estimated_revenue_usd: 0,
    },
    {
      platform: 'facebook',
      label: 'Facebook Reels',
      views: fbViewsSum,
      views_share_pct: fbSharePct,
      reach: fbReachSum,
      watch_time_hours: fbWatchSum,
      interactions: fbInterSum,
      followers_total: 26900 + fbNetSum,
      followers_gained: fbNetSum,
      engagement_rate_pct: Number(((fbInterSum / Math.max(1, fbViewsSum)) * 100).toFixed(2)),
      avg_watch_seconds: 21.8,
      hook_hold_pct: 69.5,
      shares_per_1k: 12.8,
      estimated_revenue_usd: fbEstRev,
    },
    ...customPlatformsData.map((cp) => {
      const cv = cp.kpis.views.value;
      const ci = cp.kpis.interactions.value;
      const cs = cp.kpis.shares.value;
      return {
        platform: cp.id,
        label: cp.name,
        views: cv,
        views_share_pct: Number(((cv / Math.max(1, totViews)) * 100).toFixed(1)),
        reach: Math.round(cv * 0.8),
        watch_time_hours: 0,
        interactions: ci,
        followers_total: cp.kpis.followers.value,
        followers_gained: cp.followers_gained ?? 0,
        engagement_rate_pct: Number(((ci / Math.max(1, cv)) * 100).toFixed(2)),
        avg_watch_seconds: 22.0,
        hook_hold_pct: 70.0,
        shares_per_1k: Number(((cs / Math.max(1, cv)) * 1000).toFixed(1)),
        estimated_revenue_usd: 0,
      };
    }),
  ];

  return {
    schema_version: '1.0',
    generated_at: new Date().toISOString(),
    date_range: dateRange,
    days,
    data_mode: 'demo',
    brand_name: brand,
    connected_sources: connectedSources,
    scheduler_state: {
      found: false,
      total_logged_uploads: days * dailyCap,
      last_upload_date: totalDaily[totalDaily.length - 1]?.date ?? null,
      platforms_active: [...activePlatforms, ...customPlatformsData.map((c) => c.id)],
    },
    total: {
      kpis: {
        views: { value: totViews, previous: Math.round(totViews * 0.84), delta_pct: 19.0 },
        reach: { value: totReach, previous: Math.round(totReach * 0.86), delta_pct: 16.3 },
        watch_time_hours: {
          value: totWatch,
          previous: Number((totWatch * 0.88).toFixed(1)),
          delta_pct: 13.6,
        },
        interactions: { value: totInter, previous: Math.round(totInter * 0.81), delta_pct: 23.5 },
        followers_gained: {
          value: totFolGain,
          previous: Math.round(totFolGain * 0.85),
          delta_pct: 17.6,
        },
        engagement_rate_pct: {
          value: Number(((totInter / Math.max(1, totViews)) * 100).toFixed(2)),
          previous: 6.45,
          delta_pct: 11.2,
        },
        estimated_revenue_usd: {
          value: totRev,
          previous: Number((totRev * 0.83).toFixed(2)),
          delta_pct: 20.5,
        },
      },
      daily_series: totalDaily,
      platform_share: platformShare,
      source_channels: sourceChannels,
      slot_performance: slotPerformance,
      top_clips: topClips,
    },
    custom_platforms: customPlatformsData,
    youtube: {
      channel_summary: {
        subscriber_count: 42800 + ytSubsSum,
        total_channel_views: 4820000 + ytViewsSum,
        video_count: 184 + days * dailyCap,
      },
      kpis: {
        views: {
          value: ytViewsSum,
          previous: Math.round(ytViewsSum * 0.83),
          delta_pct: 20.5,
          typical_low: ytDaily.reduce((s, d) => s + d.typical_low, 0),
          typical_high: ytDaily.reduce((s, d) => s + d.typical_high, 0),
        },
        watch_time_hours: {
          value: ytWatchSum,
          previous: Number((ytWatchSum * 0.86).toFixed(1)),
          delta_pct: 16.3,
          typical_low: Number((ytWatchSum * 0.78).toFixed(1)),
          typical_high: Number((ytWatchSum * 1.15).toFixed(1)),
        },
        subscribers_gained: {
          value: ytSubsSum,
          previous: Math.round(ytSubsSum * 0.84),
          delta_pct: 19.0,
          gained: Math.round(ytSubsSum * 1.12),
          lost: Math.round(ytSubsSum * 0.12),
          typical_low: Math.round(ytSubsSum * 0.76),
          typical_high: Math.round(ytSubsSum * 1.18),
        },
        estimated_revenue_usd: {
          value: ytRevSum,
          previous: Number((ytRevSum * 0.81).toFixed(2)),
          delta_pct: 23.5,
          rpm_usd: 0.14,
          cpm_usd: 2.42,
        },
        impressions: {
          value: ytImprSum,
          previous: Math.round(ytImprSum * 0.85),
          delta_pct: 17.6,
        },
        ctr_pct: { value: 5.8, previous: 5.3, delta_pct: 9.4 },
      },
      daily_series: ytDaily,
      realtime: {
        live_subscribers: 42800 + ytSubsSum,
        views_48h_total: hourly48h.reduce((s, h) => s + h.views, 0),
        views_60m_total: minute60m.reduce((s, m) => s + m.views, 0),
        hourly_48h: hourly48h,
        minute_60m: minute60m,
        top_48h_content: topClips.slice(0, 3).map((c) => ({
          clip_id: c.clip_id,
          title: c.title,
          views_48h: Math.round(c.youtube.views * 0.24),
          views_60m: Math.round(c.youtube.views * 0.012),
          duration_seconds: c.duration_seconds,
        })),
      },
      shorts_metrics: {
        shown_in_feed: Math.round(ytViewsSum * 1.35),
        viewed_pct: 74.2,
        swiped_away_pct: 25.8,
        engaged_views: ytEngagedSum,
        avg_view_duration_sec: 26.8,
        avg_percentage_viewed: 96.4,
        likes: Math.round(ytViewsSum * 0.047),
        dislikes: Math.round(ytViewsSum * 0.0016),
        like_vs_dislike_pct: 96.7,
        comments: Math.round(ytViewsSum * 0.0031),
        shares: Math.round(ytViewsSum * 0.0068),
        remixes: Math.round(ytViewsSum * 0.0004),
      },
      reach_funnel: {
        impressions: ytImprSum,
        ctr_pct: 5.8,
        views_from_impressions: Math.round(ytImprSum * 0.058),
        engaged_views: ytEngagedSum,
        unique_viewers: ytReachSum,
        avg_views_per_viewer: 1.21,
      },
      traffic_sources: [
        {
          source: 'Shorts feed',
          views: Math.round(ytViewsSum * 0.792),
          share_pct: 79.2,
          avg_duration_sec: 27.1,
        },
        {
          source: 'YouTube search',
          views: Math.round(ytViewsSum * 0.084),
          share_pct: 8.4,
          avg_duration_sec: 29.4,
        },
        {
          source: 'Browse features',
          views: Math.round(ytViewsSum * 0.056),
          share_pct: 5.6,
          avg_duration_sec: 25.8,
        },
        {
          source: 'Channel pages',
          views: Math.round(ytViewsSum * 0.038),
          share_pct: 3.8,
          avg_duration_sec: 24.5,
        },
        {
          source: 'Suggested videos',
          views: Math.round(ytViewsSum * 0.019),
          share_pct: 1.9,
          avg_duration_sec: 26.2,
        },
        {
          source: 'External',
          views: Math.round(ytViewsSum * 0.011),
          share_pct: 1.1,
          avg_duration_sec: 23.0,
        },
      ],
      search_terms: [
        { term: 'ishowspeed funny moments', views: Math.round(ytViewsSum * 0.028), share_pct: 33.4 },
        {
          term: 'mrbeast gaming challenge shorts',
          views: Math.round(ytViewsSum * 0.021),
          share_pct: 25.1,
        },
        { term: 'mikecrack trolling clips', views: Math.round(ytViewsSum * 0.014), share_pct: 16.7 },
        {
          term: 'juegagerman best reactions',
          views: Math.round(ytViewsSum * 0.011),
          share_pct: 13.1,
        },
        { term: 'gaming rage clutch shorts', views: Math.round(ytViewsSum * 0.009), share_pct: 11.7 },
      ],
      external_sources: [
        { app: 'WhatsApp', views: Math.round(ytViewsSum * 0.0046), share_pct: 42.0 },
        { app: 'Discord', views: Math.round(ytViewsSum * 0.0028), share_pct: 25.5 },
        { app: 'Google Search', views: Math.round(ytViewsSum * 0.0019), share_pct: 17.3 },
        { app: 'Instagram', views: Math.round(ytViewsSum * 0.0017), share_pct: 15.2 },
      ],
      playlists_featuring: [
        { title: 'Best Gaming Clutches', views: Math.round(ytViewsSum * 0.024), share_pct: 54.0 },
        { title: 'Daily Viral Shorts', views: Math.round(ytViewsSum * 0.015), share_pct: 34.0 },
        { title: 'Top Reactions', views: Math.round(ytViewsSum * 0.005), share_pct: 12.0 },
      ],
      content_suggesting: [
        {
          title: 'IShowSpeed Reacts to Crazy GTA Mod',
          views: Math.round(ytViewsSum * 0.011),
          share_pct: 41.2,
        },
        {
          title: 'MrBeast Gaming $100,000 Challenge',
          views: Math.round(ytViewsSum * 0.008),
          share_pct: 31.8,
        },
        {
          title: 'Top 10 Streamer Rage Moments 2026',
          views: Math.round(ytViewsSum * 0.007),
          share_pct: 27.0,
        },
      ],
      subscriber_notifications: {
        bell_enabled_pct: 28.4,
        notification_ctr_pct: 4.9,
        views_from_notifications: Math.round(ytViewsSum * 0.016),
      },
      top_remixed: topClips.slice(0, 4).map((c) => ({
        clip_id: c.clip_id,
        title: c.title,
        remixes: c.youtube.remixes,
        views_from_remixes: Math.round(c.youtube.remixes * 420),
      })),
      device_types: [
        { device: 'Mobile phone', watch_time_pct: 86.4, views: Math.round(ytViewsSum * 0.89) },
        { device: 'Computer', watch_time_pct: 8.8, views: Math.round(ytViewsSum * 0.07) },
        { device: 'TV', watch_time_pct: 3.6, views: Math.round(ytViewsSum * 0.03) },
        { device: 'Tablet', watch_time_pct: 1.2, views: Math.round(ytViewsSum * 0.01) },
      ],
      comments: [
        {
          id: 'c_1',
          author: '@speedy_clips99',
          video_title: topClips[0]?.title ?? 'Viral Short #1',
          text: 'That 0.01s timing edit with the subtitles hit so hard!',
          published_at: '2 hours ago',
          likes: 142,
          responded: false,
        },
        {
          id: 'c_2',
          author: '@gaming_central',
          video_title: topClips[1]?.title ?? 'Viral Short #2',
          text: 'Cleanest facecam layout on Shorts right now',
          published_at: '5 hours ago',
          likes: 89,
          responded: true,
        },
        {
          id: 'c_3',
          author: '@lukas_xd',
          video_title: topClips[2]?.title ?? 'Viral Short #3',
          text: 'Watched this 5 times on loop',
          published_at: '1 day ago',
          likes: 64,
          responded: false,
        },
        {
          id: 'c_4',
          author: '@mr_clutcher',
          video_title: topClips[0]?.title ?? 'Viral Short #1',
          text: 'Drop part 2 tomorrow at 7 AM!',
          published_at: '1 day ago',
          likes: 37,
          responded: false,
        },
      ],
      retention_curve: [
        { pct_progress: 0, retention_pct: 100, typical_low: 95, typical_high: 100 },
        { pct_progress: 10, retention_pct: 89, typical_low: 78, typical_high: 88 },
        { pct_progress: 20, retention_pct: 84, typical_low: 70, typical_high: 82 },
        { pct_progress: 30, retention_pct: 81, typical_low: 66, typical_high: 79 },
        { pct_progress: 40, retention_pct: 78, typical_low: 63, typical_high: 76 },
        { pct_progress: 50, retention_pct: 82, typical_low: 60, typical_high: 75 },
        { pct_progress: 60, retention_pct: 79, typical_low: 57, typical_high: 73 },
        { pct_progress: 70, retention_pct: 75, typical_low: 54, typical_high: 70 },
        { pct_progress: 80, retention_pct: 72, typical_low: 50, typical_high: 68 },
        { pct_progress: 90, retention_pct: 68, typical_low: 46, typical_high: 64 },
        { pct_progress: 100, retention_pct: 63, typical_low: 40, typical_high: 60 },
      ],
      retention_highlights: {
        intro_3s_pct: 89.0,
        top_moment_pct: 82.0,
        top_moment_label: '0:14 Replay Spike (Climax Drop)',
        drop_point_pct: 63.0,
      },
      audience: {
        unique_viewers: ytReachSum,
        returning_viewers: Math.round(ytReachSum * 0.29),
        new_viewers: Math.round(ytReachSum * 0.71),
        returning_vs_new_series: ytDaily.map((d) => ({
          label: d.label,
          returning: Math.round(d.views * 0.24),
          new_viewers: Math.round(d.views * 0.59),
        })),
        watch_time_subscription: { subscribed_pct: 16.4, not_subscribed_pct: 83.6 },
        watch_behavior_tiers: [
          {
            tier: 'New viewers',
            pct: 71.0,
            description: 'Discovered your Shorts for the first time',
          },
          {
            tier: 'Casual viewers',
            pct: 19.5,
            description: 'Watched 1–4 Shorts over the last few months',
          },
          {
            tier: 'Regular viewers',
            pct: 9.5,
            description: 'Consistently return for daily ClipForge drops',
          },
        ],
        what_audience_watches: [
          {
            title: 'IShowSpeed Plays Early GTA 6 Leak Mod',
            channel: 'IShowSpeed',
            format: 'Video',
            affinity: 'High overlap',
          },
          {
            title: '100 Days in Hardcore Minecraft Chaos',
            channel: 'MrBeast Gaming',
            format: 'Video',
            affinity: 'High overlap',
          },
          {
            title: 'Mikecrack & Compas Giant Secret Base',
            channel: 'Mikecrack',
            format: 'Shorts',
            affinity: 'Rising',
          },
        ],
        channels_audience_watches: safeChannels.slice(0, 6).map((ch, idx) => ({
          channel_name: ch.name,
          handle: ch.handle || `@${ch.name.toLowerCase().replace(/\s+/g, '')}`,
          overlap_pct: Math.max(18, 72 - idx * 7),
        })),
        active_hours_heatmap: heatmap,
        peak_window_label: 'Fri–Sun • 18:00–22:00 UTC',
        age_groups: [
          { bracket: '13–17', pct: 18.4 },
          { bracket: '18–24', pct: 44.6 },
          { bracket: '25–34', pct: 24.8 },
          { bracket: '35–44', pct: 8.5 },
          { bracket: '45–54', pct: 2.6 },
          { bracket: '55+', pct: 1.1 },
        ],
        gender: [
          { label: 'Male', pct: 74.2 },
          { label: 'Female', pct: 24.1 },
          { label: 'User-specified', pct: 1.7 },
        ],
        top_geographies: [
          { country: 'United States', code: 'US', views_pct: 26.4, watch_time_pct: 28.1 },
          { country: 'India', code: 'IN', views_pct: 19.8, watch_time_pct: 18.2 },
          { country: 'Indonesia', code: 'ID', views_pct: 13.5, watch_time_pct: 12.9 },
          { country: 'Mexico', code: 'MX', views_pct: 10.6, watch_time_pct: 10.8 },
          { country: 'Brazil', code: 'BR', views_pct: 8.4, watch_time_pct: 8.2 },
        ],
        subtitle_languages: [
          { language: 'Burned-in Captions (No CC)', pct: 72.5 },
          { language: 'English', pct: 14.2 },
          { language: 'Spanish', pct: 8.6 },
          { language: 'Indonesian', pct: 4.7 },
        ],
      },
      research_trends: [
        {
          topic: 'IShowSpeed IRL Stream Clutches',
          niche_tag: 'Live Highlights',
          search_volume: 'High',
          growth_label: '+184% breakout',
          opportunity_note: 'High replay velocity with top-half facecam + karaoke subtitles.',
        },
        {
          topic: 'MrBeast Gaming 100-Player Challenges',
          niche_tag: 'Gaming Challenge',
          search_volume: 'High',
          growth_label: '+92% rising',
          opportunity_note: 'Best CTR when hook question appears in frame 1.',
        },
        {
          topic: 'Spanish Creator Troll Moments',
          niche_tag: 'LATAM Gaming',
          search_volume: 'Medium',
          growth_label: '+64% steady',
          opportunity_note: 'Strong cross-platform shares on Facebook Reels & IG.',
        },
      ],
      revenue: {
        monetization_enabled: true,
        estimated_revenue_usd: ytRevSum,
        shorts_feed_ads_usd: Number((ytRevSum * 0.78).toFixed(2)),
        youtube_premium_usd: Number((ytRevSum * 0.16).toFixed(2)),
        watch_page_ads_usd: Number((ytRevSum * 0.04).toFixed(2)),
        fan_funding_usd: Number((ytRevSum * 0.02).toFixed(2)),
        rpm_usd: 0.14,
        playback_cpm_usd: 2.42,
        ypp_progress: {
          subscribers_current: 42800 + ytSubsSum,
          subscribers_target: 1000,
          shorts_views_90d: Math.round(ytViewsSum * (90 / Math.max(1, days))),
          shorts_views_target: 10_000_000,
        },
      },
      content_breakdown: {
        all: {
          count: days * dailyCap,
          views: ytViewsSum,
          watch_time_hours: ytWatchSum,
          subs_gained: ytSubsSum,
        },
        shorts: {
          count: Math.max(1, days * dailyCap - 2),
          views: Math.round(ytViewsSum * 0.96),
          watch_time_hours: Number((ytWatchSum * 0.92).toFixed(1)),
          subs_gained: Math.round(ytSubsSum * 0.95),
        },
        videos: {
          count: 2,
          views: Math.round(ytViewsSum * 0.04),
          watch_time_hours: Number((ytWatchSum * 0.08).toFixed(1)),
          subs_gained: Math.round(ytSubsSum * 0.05),
        },
      },
    },
    instagram: {
      profile_summary: {
        username: `@${brand.toLowerCase().replace(/\s+/g, '')}`,
        followers_count: 31400 + igNetSum,
        media_count: 212 + days * dailyCap,
      },
      kpis: {
        views: { value: igViewsSum, previous: Math.round(igViewsSum * 0.85), delta_pct: 17.6 },
        accounts_reached: {
          value: igReachSum,
          previous: Math.round(igReachSum * 0.84),
          delta_pct: 19.0,
        },
        accounts_engaged: {
          value: igEngagedSum,
          previous: Math.round(igEngagedSum * 0.8),
          delta_pct: 25.0,
        },
        profile_activity: {
          value: igVisitsSum + Math.round(igVisitsSum * 0.18),
          previous: Math.round((igVisitsSum + Math.round(igVisitsSum * 0.18)) * 0.86),
          delta_pct: 16.3,
          profile_visits: igVisitsSum,
          external_link_taps: Math.round(igVisitsSum * 0.18),
        },
        followers_gained: {
          value: igNetSum,
          previous: Math.round(igNetSum * 0.82),
          delta_pct: 22.0,
          follows: igFollowsSum,
          unfollows: igUnfollowsSum,
        },
      },
      daily_series: igDaily,
      reach_split: {
        followers_pct: 18.8,
        non_followers_pct: 81.2,
        views_followers_pct: 22.4,
        views_non_followers_pct: 77.6,
      },
      placement_breakdown: [
        { placement: 'Reels Tab', views: Math.round(igViewsSum * 0.56), share_pct: 56.0 },
        { placement: 'Explore', views: Math.round(igViewsSum * 0.21), share_pct: 21.0 },
        { placement: 'Feed', views: Math.round(igViewsSum * 0.12), share_pct: 12.0 },
        { placement: 'Stories Reshares', views: Math.round(igViewsSum * 0.06), share_pct: 6.0 },
        { placement: 'Profile', views: Math.round(igViewsSum * 0.03), share_pct: 3.0 },
        { placement: 'Audio Page', views: Math.round(igViewsSum * 0.02), share_pct: 2.0 },
      ],
      reels_metrics: {
        initial_plays: Math.round(igViewsSum * 0.81),
        replays: Math.round(igViewsSum * 0.19),
        total_views: igViewsSum,
        avg_watch_time_sec: 24.4,
        total_watch_time_hours: igWatchSum,
        reels_skip_rate_pct: 27.2,
        likes: Math.round(igViewsSum * 0.062),
        comments: Math.round(igViewsSum * 0.004),
        shares_sends: Math.round(igViewsSum * 0.0155),
        saves: Math.round(igViewsSum * 0.0112),
        sends_per_reach_pct: 2.04,
        saves_per_reach_pct: 1.47,
      },
      profile_funnel: {
        accounts_reached: igReachSum,
        profile_visits: igVisitsSum,
        external_link_taps: Math.round(igVisitsSum * 0.18),
        follows_from_content: igFollowsSum,
      },
      audience: {
        total_followers: 31400 + igNetSum,
        top_cities: [
          { name: 'Jakarta, Indonesia', pct: 11.4 },
          { name: 'Mumbai, India', pct: 9.8 },
          { name: 'Mexico City, Mexico', pct: 8.2 },
          { name: 'São Paulo, Brazil', pct: 7.1 },
          { name: 'Los Angeles, USA', pct: 6.4 },
        ],
        top_countries: [
          { name: 'United States', code: 'US', pct: 23.5 },
          { name: 'India', code: 'IN', pct: 21.2 },
          { name: 'Indonesia', code: 'ID', pct: 15.6 },
          { name: 'Mexico', code: 'MX', pct: 11.4 },
          { name: 'Brazil', code: 'BR', pct: 9.3 },
        ],
        age_ranges: [
          { bracket: '13–17', all_pct: 19.2, men_pct: 20.5, women_pct: 16.1 },
          { bracket: '18–24', all_pct: 46.8, men_pct: 47.4, women_pct: 45.2 },
          { bracket: '25–34', all_pct: 23.4, men_pct: 22.1, women_pct: 26.8 },
          { bracket: '35–44', all_pct: 7.6, men_pct: 7.1, women_pct: 8.9 },
          { bracket: '45+', all_pct: 3.0, men_pct: 2.9, women_pct: 3.0 },
        ],
        gender: [
          { label: 'Men', pct: 71.5 },
          { label: 'Women', pct: 28.5 },
        ],
        active_hours_by_day: igActiveDays,
      },
    },
    facebook: {
      page_summary: {
        page_name: `${brand} Gaming`,
        followers_count: 26900 + fbNetSum,
        page_likes: 22100 + Math.round(fbNetSum * 0.8),
      },
      kpis: {
        views: { value: fbViewsSum, previous: Math.round(fbViewsSum * 0.87), delta_pct: 14.9 },
        reach: { value: fbReachSum, previous: Math.round(fbReachSum * 0.86), delta_pct: 16.3 },
        three_sec_views: {
          value: fb3sSum,
          previous: Math.round(fb3sSum * 0.85),
          delta_pct: 17.6,
          rate_pct: 69.5,
        },
        one_min_views: {
          value: fb1mSum,
          previous: Math.round(fb1mSum * 0.88),
          delta_pct: 13.6,
        },
        content_interactions: {
          value: fbInterSum,
          previous: Math.round(fbInterSum * 0.82),
          delta_pct: 22.0,
        },
        net_follows: {
          value: fbNetSum,
          previous: Math.round(fbNetSum * 0.84),
          delta_pct: 19.0,
          follows: Math.round(fbNetSum * 1.14),
          unfollows: Math.round(fbNetSum * 0.14),
        },
        link_clicks: {
          value: Math.round(fbReachSum * 0.012),
          previous: Math.round(fbReachSum * 0.01),
          delta_pct: 20.0,
        },
      },
      daily_series: fbDaily,
      distribution: {
        followers_views_pct: 14.5,
        non_followers_views_pct: 85.5,
        organic_reach_pct: 94.2,
        recommended_reels_pct: 78.6,
        rewatch_ratio: 1.23,
      },
      reactions_breakdown: {
        like: Math.round(fbInterSum * 0.36),
        love: Math.round(fbInterSum * 0.14),
        haha: Math.round(fbInterSum * 0.21),
        wow: Math.round(fbInterSum * 0.08),
        sad: Math.round(fbInterSum * 0.015),
        angry: Math.round(fbInterSum * 0.005),
        comments: Math.round(fbInterSum * 0.055),
        shares: Math.round(fbInterSum * 0.135),
        saves: Math.round(fbInterSum * 0.045),
      },
      reels_metrics: {
        total_views: fbViewsSum,
        three_sec_views: fb3sSum,
        three_sec_rate_pct: 69.5,
        one_min_views: fb1mSum,
        minutes_viewed: Number((fbWatchSum * 60).toFixed(1)),
        avg_watch_time_sec: 21.8,
        share_rate_pct: 1.28,
        like_rate_pct: 4.9,
        comment_rate_pct: 0.45,
      },
      audience: {
        age_gender: [
          { bracket: '13–17', men_pct: 10.2, women_pct: 4.1, total_pct: 14.3 },
          { bracket: '18–24', men_pct: 26.8, women_pct: 11.4, total_pct: 38.2 },
          { bracket: '25–34', men_pct: 19.5, women_pct: 9.8, total_pct: 29.3 },
          { bracket: '35–44', men_pct: 8.4, women_pct: 4.5, total_pct: 12.9 },
          { bracket: '45–54', men_pct: 2.4, women_pct: 1.4, total_pct: 3.8 },
          { bracket: '55+', men_pct: 0.9, women_pct: 0.6, total_pct: 1.5 },
        ],
        top_cities: [
          { name: 'Manila, Philippines', pct: 10.2 },
          { name: 'Jakarta, Indonesia', pct: 9.6 },
          { name: 'Mexico City, Mexico', pct: 8.8 },
          { name: 'Lima, Peru', pct: 6.2 },
          { name: 'Bangkok, Thailand', pct: 5.4 },
        ],
        top_countries: [
          { name: 'Indonesia', code: 'ID', pct: 22.4 },
          { name: 'Mexico', code: 'MX', pct: 17.8 },
          { name: 'Philippines', code: 'PH', pct: 15.1 },
          { name: 'India', code: 'IN', pct: 13.6 },
          { name: 'United States', code: 'US', pct: 11.4 },
        ],
        active_hours_heatmap: heatmap,
      },
      monetization: {
        estimated_earnings_usd: fbEstRev,
        ads_on_reels_usd: Number((fbEstRev * 0.68).toFixed(2)),
        in_stream_ads_usd: Number((fbEstRev * 0.14).toFixed(2)),
        stars_usd: Number((fbEstRev * 0.08).toFixed(2)),
        bonus_usd: Number((fbEstRev * 0.1).toFixed(2)),
        eligibility: {
          followers_current: 26900 + fbNetSum,
          followers_target: 10000,
          minutes_viewed_60d: Math.round(fbWatchSum * 60 * (60 / Math.max(1, days))),
          minutes_target: 600000,
          active_videos: 48,
          active_videos_target: 5,
        },
      },
    },
  };
}

export function validateAndParseAnalyticsSnapshot(raw: unknown): AnalyticsSnapshot {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    throw new Error('Analytics JSON must be an object.');
  }
  const obj = raw as Partial<AnalyticsSnapshot>;
  if (!obj.total || !obj.youtube || !obj.instagram || !obj.facebook) {
    throw new Error(
      'Invalid analytics.json: missing one of required sections (total, youtube, instagram, facebook).',
    );
  }
  if (!obj.total.kpis || !Array.isArray(obj.total.daily_series)) {
    throw new Error('Invalid analytics.json: total section is missing kpis or daily_series.');
  }
  return {
    ...(obj as AnalyticsSnapshot),
    custom_platforms: Array.isArray(obj.custom_platforms) ? obj.custom_platforms : [],
  };
}
