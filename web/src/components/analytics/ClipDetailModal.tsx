import { useState } from 'react';
import { createPortal } from 'react-dom';
import {
  Bookmark,
  Eye,
  Globe,
  Heart,
  MessageCircle,
  Share2,
  Timer,
  X,
} from 'lucide-react';
import {
  formatCompactNumber,
  formatCurrencyUsd,
  formatDurationSec,
  formatWholeNumber,
} from '../../data/analyticsMock';
import type { CrossPlatformClipMetric } from '../../types/analytics';
import { SegmentedControl } from '../ui/SegmentedControl';
import { FacebookBrandIcon, InstagramBrandIcon, YouTubeBrandIcon } from './PlatformIcons';
import { HorizontalRatioBar, RetentionCurveChart } from './charts/AnalyticsCharts';

type ModalTab = 'cross_platform' | 'video_details' | 'yt_insights';

export function ClipDetailModal({
  clip,
  onClose,
}: {
  clip: CrossPlatformClipMetric | null;
  onClose: () => void;
}) {
  const [modalTab, setModalTab] = useState<ModalTab>('cross_platform');

  if (!clip) return null;

  const ytRetentionPoints = clip.youtube.retention_curve.map((val, idx) => ({
    pct_progress: idx * 10,
    retention_pct: val,
    typical_low: Math.max(30, val - 12),
    typical_high: Math.min(100, val + 6),
  }));

  const fbTotalReactions =
    clip.facebook.reactions.like +
    clip.facebook.reactions.love +
    clip.facebook.reactions.haha +
    clip.facebook.reactions.wow +
    clip.facebook.reactions.sad +
    clip.facebook.reactions.angry;

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label={`Clip details: ${clip.title}`}
      onClick={onClose}
    >
      <div
        className="cf-modal-enter max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-white/15 bg-[#0a0a0e] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="sticky top-0 z-10 flex flex-col gap-3 border-b border-white/[0.08] bg-[#0a0a0e]/95 px-6 py-4 backdrop-blur-md">
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2 text-[11px]">
                <span className="rounded-md border border-white/10 bg-white/[0.06] px-2 py-0.5 font-mono font-semibold text-white">
                  {clip.source_channel}
                </span>
                <span className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-zinc-300">
                  {clip.source_pool} • Slot {clip.upload_slot}
                </span>
                <span className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-zinc-300">
                  {clip.duration_seconds}s • {clip.facecam_layout} • {clip.subtitle_font}
                </span>
              </div>
              <h3 className="mt-1.5 truncate text-base font-bold text-foreground">{clip.title}</h3>
              <p className="text-xs text-muted-foreground">
                Published {clip.published_at} • Best Platform:{' '}
                <span className="font-semibold text-foreground uppercase">{clip.best_platform}</span>
              </p>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close clip details"
              className="cursor-pointer rounded-lg border border-white/10 bg-white/[0.05] p-2 text-zinc-300 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <SegmentedControl<ModalTab>
            size="sm"
            aria-label="Clip Inspector Tabs"
            value={modalTab}
            onChange={setModalTab}
            options={[
              { value: 'cross_platform', label: 'Cross-Platform Compare' },
              { value: 'yt_insights', label: 'YouTube Video Insights' },
              { value: 'video_details', label: 'Video Details' },
            ]}
          />
        </div>

        <div className="space-y-5 p-6">
          {modalTab === 'cross_platform' && (
            <>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-3">
                  <div className="text-[11px] text-muted-foreground">Combined Views</div>
                  <div className="mt-1 text-lg font-bold text-foreground tabular-nums">
                    {formatCompactNumber(clip.total_views)}
                  </div>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-3">
                  <div className="text-[11px] text-muted-foreground">Combined Reach</div>
                  <div className="mt-1 text-lg font-bold text-foreground tabular-nums">
                    {formatCompactNumber(clip.total_reach)}
                  </div>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-3">
                  <div className="text-[11px] text-muted-foreground">Total Interactions</div>
                  <div className="mt-1 text-lg font-bold text-foreground tabular-nums">
                    {formatCompactNumber(clip.total_interactions)}
                  </div>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-3">
                  <div className="text-[11px] text-muted-foreground">Clip Duration</div>
                  <div className="mt-1 text-lg font-bold text-foreground tabular-nums">
                    {formatDurationSec(clip.duration_seconds)}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                <div className="space-y-3 rounded-xl border border-red-500/30 bg-red-500/5 p-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 text-xs font-bold text-red-400">
                      <YouTubeBrandIcon className="h-4 w-4" />
                      YouTube Shorts
                    </div>
                    <span className="font-mono text-xs font-bold text-foreground">
                      {formatCompactNumber(clip.youtube.views)}
                    </span>
                  </div>
                  <div className="space-y-1.5 text-xs">
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Stayed vs Swiped</span>
                      <span className="font-mono text-emerald-400">
                        {clip.youtube.viewed_pct}% / {clip.youtube.swiped_away_pct}%
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Avg View Duration</span>
                      <span className="font-mono text-foreground">
                        {formatDurationSec(clip.youtube.avg_view_duration_sec)} ({clip.youtube.avg_pct_viewed}%)
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Impressions / CTR</span>
                      <span className="font-mono text-foreground">
                        {formatCompactNumber(clip.youtube.impressions)} • {clip.youtube.ctr_pct}%
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Likes / Shares / Subs</span>
                      <span className="font-mono text-foreground">
                        {formatCompactNumber(clip.youtube.likes)} / {clip.youtube.shares} / +
                        {clip.youtube.subs_gained}
                      </span>
                    </div>
                  </div>
                </div>

                <div className="space-y-3 rounded-xl border border-pink-500/30 bg-pink-500/5 p-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 text-xs font-bold text-pink-400">
                      <InstagramBrandIcon className="h-4 w-4" />
                      Instagram Reels
                    </div>
                    <span className="font-mono text-xs font-bold text-foreground">
                      {formatCompactNumber(clip.instagram.views)}
                    </span>
                  </div>
                  <div className="space-y-1.5 text-xs">
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Accounts Reached</span>
                      <span className="font-mono text-foreground">
                        {formatCompactNumber(clip.instagram.reach)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Non-Followers Reach</span>
                      <span className="font-mono text-pink-300">{clip.instagram.non_followers_pct}%</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Reels Skip Rate</span>
                      <span className="font-mono text-emerald-400">{clip.instagram.skip_rate_pct}%</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Sends / Saves / Follows</span>
                      <span className="font-mono text-foreground">
                        {clip.instagram.shares} / {clip.instagram.saves} / +
                        {clip.instagram.follows_from_reel}
                      </span>
                    </div>
                  </div>
                </div>

                <div className="space-y-3 rounded-xl border border-blue-500/30 bg-blue-500/5 p-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 text-xs font-bold text-blue-400">
                      <FacebookBrandIcon className="h-4 w-4" />
                      Facebook Reels
                    </div>
                    <span className="font-mono text-xs font-bold text-foreground">
                      {formatCompactNumber(clip.facebook.views)}
                    </span>
                  </div>
                  <div className="space-y-1.5 text-xs">
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">3-Second Views</span>
                      <span className="font-mono text-foreground">
                        {formatCompactNumber(clip.facebook.three_sec_views)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Minutes Viewed</span>
                      <span className="font-mono text-foreground">
                        {formatWholeNumber(clip.facebook.minutes_viewed)} min
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Reactions / Shares</span>
                      <span className="font-mono text-foreground">
                        {formatCompactNumber(fbTotalReactions)} / {clip.facebook.shares}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Est. Reels Earnings</span>
                      <span className="font-mono text-emerald-400">
                        {formatCurrencyUsd(clip.facebook.est_earnings_usd)}
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            </>
          )}

          {modalTab === 'yt_insights' && (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="rounded-xl border border-white/[0.08] bg-black/40 p-4">
                <div className="mb-3 flex items-center gap-2 text-xs font-semibold text-foreground">
                  <Timer className="h-3.5 w-3.5 text-sky-400" />
                  Audience retention (0% – 100%)
                </div>
                <RetentionCurveChart points={ytRetentionPoints} accentColor="#3ea6ff" />
              </div>

              <div className="space-y-4 rounded-xl border border-white/[0.08] bg-black/40 p-4">
                <div>
                  <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-foreground">
                    <Eye className="h-3.5 w-3.5 text-sky-400" />
                    How viewers engaged (Stayed to watch vs. Swiped away)
                  </div>
                  <HorizontalRatioBar
                    items={[
                      { label: 'Stayed to watch', pct: clip.youtube.viewed_pct, color: '#3ea6ff' },
                      { label: 'Swiped away', pct: clip.youtube.swiped_away_pct, color: '#52525b' },
                    ]}
                  />
                </div>

                <div>
                  <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-foreground">
                    <Heart className="h-3.5 w-3.5 text-pink-400" />
                    Cross-Platform Engagement Breakdown
                  </div>
                  <div className="grid grid-cols-4 gap-2 text-center">
                    <div className="rounded-lg border border-white/[0.07] bg-white/[0.03] p-2">
                      <Heart className="mx-auto h-3.5 w-3.5 text-rose-400" />
                      <div className="mt-1 font-mono text-xs font-bold text-foreground">
                        {formatCompactNumber(clip.instagram.likes)}
                      </div>
                      <div className="text-[10px] text-muted-foreground">IG Likes</div>
                    </div>
                    <div className="rounded-lg border border-white/[0.07] bg-white/[0.03] p-2">
                      <MessageCircle className="mx-auto h-3.5 w-3.5 text-sky-400" />
                      <div className="mt-1 font-mono text-xs font-bold text-foreground">
                        {formatCompactNumber(clip.youtube.comments)}
                      </div>
                      <div className="text-[10px] text-muted-foreground">YT Comments</div>
                    </div>
                    <div className="rounded-lg border border-white/[0.07] bg-white/[0.03] p-2">
                      <Share2 className="mx-auto h-3.5 w-3.5 text-emerald-400" />
                      <div className="mt-1 font-mono text-xs font-bold text-foreground">
                        {formatCompactNumber(clip.instagram.shares)}
                      </div>
                      <div className="text-[10px] text-muted-foreground">IG Sends</div>
                    </div>
                    <div className="rounded-lg border border-white/[0.07] bg-white/[0.03] p-2">
                      <Bookmark className="mx-auto h-3.5 w-3.5 text-amber-400" />
                      <div className="mt-1 font-mono text-xs font-bold text-foreground">
                        {formatCompactNumber(clip.instagram.saves)}
                      </div>
                      <div className="text-[10px] text-muted-foreground">IG Saves</div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}

          {modalTab === 'video_details' && (
            <div className="space-y-4 rounded-xl border border-white/[0.08] bg-black/40 p-5 text-xs">
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div>
                  <div className="text-[11px] font-medium text-muted-foreground">Title</div>
                  <div className="mt-1 rounded-lg border border-white/[0.08] bg-white/[0.03] p-2.5 font-medium text-foreground">
                    {clip.title}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] font-medium text-muted-foreground">Visibility &amp; Schedule</div>
                  <div className="mt-1 flex items-center justify-between rounded-lg border border-white/[0.08] bg-white/[0.03] p-2.5">
                    <span className="inline-flex items-center gap-1.5 font-medium text-emerald-400 capitalize">
                      <Globe className="h-3.5 w-3.5" />
                      {clip.visibility ?? 'public'}
                    </span>
                    <span className="font-mono text-zinc-300">
                      {clip.source_pool} • {clip.upload_slot}
                    </span>
                  </div>
                </div>
              </div>
              <div>
                <div className="text-[11px] font-medium text-muted-foreground">Description</div>
                <div className="mt-1 rounded-lg border border-white/[0.08] bg-white/[0.03] p-3 leading-relaxed text-zinc-200">
                  {clip.description ||
                    `${clip.title} — edited by ClipForge (${clip.facecam_layout} facecam + ${clip.subtitle_font} captions).`}
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                {(clip.playlists ?? ['Daily Viral Shorts']).map((pl) => (
                  <span
                    key={pl}
                    className="rounded-md border border-white/10 bg-white/[0.05] px-2.5 py-1 font-mono text-[11px] text-zinc-200"
                  >
                    Playlist: {pl}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
