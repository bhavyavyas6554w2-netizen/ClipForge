import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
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
} from '../../utils/analyticsSnapshot';
import type { CrossPlatformClipMetric } from '../../types/analytics';
import {
  MODAL_GENIE_ENTER_TRANSITION,
  MODAL_GENIE_EXIT_TRANSITION,
  MODAL_SPRING,
  TACTILE_PRESS_SPRING,
  computeModalGenieDelta,
  useIsMobileSheet,
  type ModalOriginRect,
} from '../../utils/motion';
import { RollingNumber } from '../ui/MotionPrimitives';
import { SegmentedControl } from '../ui/SegmentedControl';
import { FacebookBrandIcon, InstagramBrandIcon, YouTubeBrandIcon } from './PlatformIcons';
import { HorizontalRatioBar, RetentionCurveChart } from './charts/AnalyticsCharts';

type ModalTab = 'cross_platform' | 'video_details' | 'yt_insights';

export function ClipDetailModal({
  clip,
  originRect = null,
  onClose,
}: {
  clip: CrossPlatformClipMetric | null;
  originRect?: ModalOriginRect | null;
  onClose: () => void;
}) {
  const [modalTab, setModalTab] = useState<ModalTab>('cross_platform');
  const isMobileSheet = useIsMobileSheet();
  const prefersReduced = useReducedMotion();
  const { hasOrigin, dx, dy } = computeModalGenieDelta(originRect, isMobileSheet);

  useEffect(() => {
    if (!clip) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [clip, onClose]);

  if (typeof document === 'undefined') return null;

  const ytRetentionPoints = clip
    ? clip.youtube.retention_curve.map((val, idx, arr) => ({
        pct_progress:
          arr.length <= 1
            ? 0
            : arr.length <= 11
              ? Math.min(100, idx * 10)
              : Math.round((idx / (arr.length - 1)) * 100),
        retention_pct: val,
      }))
    : [];

  const fbTotalReactions = clip
    ? clip.facebook.reactions.like +
      clip.facebook.reactions.love +
      clip.facebook.reactions.haha +
      clip.facebook.reactions.wow +
      clip.facebook.reactions.sad +
      clip.facebook.reactions.angry
    : 0;

  return createPortal(
    <AnimatePresence>
      {clip && (
        <motion.div
          key="clip-modal-backdrop"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1, transition: { duration: 0.22 } }}
          exit={{ opacity: 0, transition: { duration: 0.24 } }}
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/65 p-0 backdrop-blur-md md:items-center md:p-4"
          onClick={onClose}
        >
          <motion.div
            key={clip.clip_id}
            role="dialog"
            aria-modal="true"
            aria-label={`Clip details: ${clip.title}`}
            style={{ transformOrigin: 'center center' }}
            initial={
              prefersReduced
                ? { opacity: 0 }
                : hasOrigin
                  ? { x: dx, y: dy, scaleX: 0.12, scaleY: 0.08, opacity: 0, filter: 'blur(6px)' }
                  : isMobileSheet
                    ? { y: 48, opacity: 0 }
                    : { scale: 0.88, opacity: 0 }
            }
            animate={
              prefersReduced
                ? { opacity: 1, transition: { duration: 0.12 } }
                : hasOrigin
                  ? {
                      x: 0,
                      y: 0,
                      scaleX: 1,
                      scaleY: 1,
                      opacity: 1,
                      filter: 'blur(0px)',
                      transition: MODAL_GENIE_ENTER_TRANSITION,
                    }
                  : { x: 0, y: 0, scale: 1, opacity: 1, transition: MODAL_SPRING }
            }
            exit={
              prefersReduced
                ? { opacity: 0, transition: { duration: 0.12 } }
                : hasOrigin
                  ? {
                      x: dx,
                      y: dy,
                      scaleX: 0.08,
                      scaleY: 0.05,
                      opacity: 0,
                      filter: 'blur(4px)',
                      transition: MODAL_GENIE_EXIT_TRANSITION,
                    }
                  : isMobileSheet
                    ? { y: 40, opacity: 0, transition: { duration: 0.18 } }
                    : { scale: 0.88, opacity: 0, transition: { duration: 0.18 } }
            }
            className="cf-glass-modal cf-scroll max-h-[88dvh] w-full max-w-4xl overflow-y-auto rounded-t-[28px] rounded-b-none shadow-2xl md:max-h-[88vh] md:rounded-3xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="sticky top-0 z-10 flex flex-col gap-3 border-b border-border/70 bg-card/90 px-4 pt-3 pb-3.5 backdrop-blur-md sm:px-6 sm:py-4">
              <div
                aria-hidden="true"
                className="mx-auto mb-0.5 h-1 w-10 shrink-0 rounded-full bg-[var(--cf-outline-strong)] md:hidden"
              />
              <div className="flex items-start justify-between gap-4">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2 text-[11px]">
                    <span className="rounded-full border border-[var(--cf-outline-strong)] bg-primary px-2.5 py-0.5 font-mono font-semibold text-primary-foreground">
                      {clip.source_channel}
                    </span>
                    <span className="cf-recessed-surface rounded-full px-2.5 py-0.5 font-mono text-[var(--cf-text-secondary)]">
                      {clip.source_pool} • Slot {clip.upload_slot}
                    </span>
                    <span className="cf-recessed-surface rounded-full px-2.5 py-0.5 font-mono text-[var(--cf-text-secondary)]">
                      {clip.duration_seconds}s • {clip.facecam_layout} • {clip.subtitle_font}
                    </span>
                  </div>
                  <h3 className="mt-1.5 truncate text-base font-bold text-foreground">{clip.title}</h3>
                  <p className="text-xs text-muted-foreground">
                    Published {clip.published_at} • Best Platform:{' '}
                    <span className="font-semibold text-foreground uppercase">{clip.best_platform}</span>
                  </p>
                </div>
                <motion.button
                  type="button"
                  whileTap={!prefersReduced ? { scale: 0.92 } : undefined}
                  whileHover={!prefersReduced ? { rotate: 90 } : undefined}
                  transition={TACTILE_PRESS_SPRING}
                  onClick={onClose}
                  aria-label="Close clip details"
                  className="inline-flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-full border border-border bg-accent text-muted-foreground transition-colors hover:border-[var(--cf-outline-strong)] hover:text-foreground"
                >
                  <X className="h-4 w-4" />
                </motion.button>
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
                <div className="cf-recessed-surface rounded-2xl p-3.5">
                  <div className="text-[11px] text-muted-foreground">Combined Views</div>
                  <div className="mt-1 text-lg font-bold text-foreground tabular-nums">
                    <RollingNumber value={formatCompactNumber(clip.total_views)} />
                  </div>
                </div>
                <div className="cf-recessed-surface rounded-2xl p-3.5">
                  <div className="text-[11px] text-muted-foreground">Combined Reach</div>
                  <div className="mt-1 text-lg font-bold text-foreground tabular-nums">
                    <RollingNumber value={formatCompactNumber(clip.total_reach)} />
                  </div>
                </div>
                <div className="cf-recessed-surface rounded-2xl p-3.5">
                  <div className="text-[11px] text-muted-foreground">Total Interactions</div>
                  <div className="mt-1 text-lg font-bold text-foreground tabular-nums">
                    <RollingNumber value={formatCompactNumber(clip.total_interactions)} />
                  </div>
                </div>
                <div className="cf-recessed-surface rounded-2xl p-3.5">
                  <div className="text-[11px] text-muted-foreground">Clip Duration</div>
                  <div className="mt-1 text-lg font-bold text-foreground tabular-nums">
                    <RollingNumber value={formatDurationSec(clip.duration_seconds)} />
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                <div className="cf-recessed-surface space-y-3 rounded-2xl p-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 text-xs font-bold text-foreground">
                      <YouTubeBrandIcon className="h-4 w-4" />
                      YouTube Shorts
                    </div>
                    <span className="font-mono text-xs font-bold text-foreground tabular-nums">
                      {formatCompactNumber(clip.youtube.views)}
                    </span>
                  </div>
                  <div className="space-y-1.5 text-xs">
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Stayed vs Swiped</span>
                      <span className="font-mono font-medium text-foreground tabular-nums">
                        {clip.youtube.viewed_pct}% / {clip.youtube.swiped_away_pct}%
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Avg View Duration</span>
                      <span className="font-mono text-foreground tabular-nums">
                        {formatDurationSec(clip.youtube.avg_view_duration_sec)} ({clip.youtube.avg_pct_viewed}%)
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Impressions / CTR</span>
                      <span className="font-mono text-foreground tabular-nums">
                        {formatCompactNumber(clip.youtube.impressions)} • {clip.youtube.ctr_pct}%
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Likes / Shares / Subs</span>
                      <span className="font-mono text-foreground tabular-nums">
                        {formatCompactNumber(clip.youtube.likes)} / {clip.youtube.shares} / +
                        {clip.youtube.subs_gained}
                      </span>
                    </div>
                  </div>
                </div>

                <div className="cf-recessed-surface space-y-3 rounded-2xl p-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 text-xs font-bold text-foreground">
                      <InstagramBrandIcon className="h-4 w-4" />
                      Instagram Reels
                    </div>
                    <span className="font-mono text-xs font-bold text-foreground tabular-nums">
                      {formatCompactNumber(clip.instagram.views)}
                    </span>
                  </div>
                  <div className="space-y-1.5 text-xs">
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Accounts Reached</span>
                      <span className="font-mono text-foreground tabular-nums">
                        {formatCompactNumber(clip.instagram.reach)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Non-Followers Reach</span>
                      <span className="font-mono font-medium text-foreground tabular-nums">
                        {clip.instagram.non_followers_pct}%
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Reels Skip Rate</span>
                      <span className="font-mono font-medium text-foreground tabular-nums">
                        {clip.instagram.skip_rate_pct}%
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Sends / Saves / Follows</span>
                      <span className="font-mono text-foreground tabular-nums">
                        {clip.instagram.shares} / {clip.instagram.saves} / +
                        {clip.instagram.follows_from_reel}
                      </span>
                    </div>
                  </div>
                </div>

                <div className="cf-recessed-surface space-y-3 rounded-2xl p-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 text-xs font-bold text-foreground">
                      <FacebookBrandIcon className="h-4 w-4" />
                      Facebook Reels
                    </div>
                    <span className="font-mono text-xs font-bold text-foreground tabular-nums">
                      {formatCompactNumber(clip.facebook.views)}
                    </span>
                  </div>
                  <div className="space-y-1.5 text-xs">
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">3-Second Views</span>
                      <span className="font-mono text-foreground tabular-nums">
                        {formatCompactNumber(clip.facebook.three_sec_views)}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Minutes Viewed</span>
                      <span className="font-mono text-foreground tabular-nums">
                        {formatWholeNumber(clip.facebook.minutes_viewed)} min
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Reactions / Shares</span>
                      <span className="font-mono text-foreground tabular-nums">
                        {formatCompactNumber(fbTotalReactions)} / {clip.facebook.shares}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Est. Reels Earnings</span>
                      <span className="font-mono font-medium text-foreground tabular-nums">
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
              <div className="cf-recessed-surface rounded-2xl p-4">
                <div className="mb-3 flex items-center gap-2 text-xs font-semibold text-foreground">
                  <Timer className="h-3.5 w-3.5 text-foreground" />
                  Audience retention (0% – 100%)
                </div>
                <RetentionCurveChart points={ytRetentionPoints} accentColor="var(--cf-primary)" />
              </div>

              <div className="cf-recessed-surface space-y-4 rounded-2xl p-4">
                <div>
                  <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-foreground">
                    <Eye className="h-3.5 w-3.5 text-foreground" />
                    How viewers engaged (Stayed to watch vs. Swiped away)
                  </div>
                  <HorizontalRatioBar
                    items={[
                      { label: 'Stayed to watch', pct: clip.youtube.viewed_pct, color: 'var(--cf-primary)' },
                      { label: 'Swiped away', pct: clip.youtube.swiped_away_pct, color: 'var(--cf-outline-strong)' },
                    ]}
                  />
                </div>

                <div>
                  <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-foreground">
                    <Heart className="h-3.5 w-3.5 text-foreground" />
                    Cross-Platform Engagement Breakdown
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-center sm:grid-cols-4">
                    <div className="cf-glass-panel rounded-2xl p-2.5">
                      <Heart className="mx-auto h-3.5 w-3.5 text-foreground" />
                      <div className="mt-1 font-mono text-xs font-bold text-foreground tabular-nums">
                        {formatCompactNumber(clip.instagram.likes)}
                      </div>
                      <div className="text-[10px] text-muted-foreground">IG Likes</div>
                    </div>
                    <div className="cf-glass-panel rounded-2xl p-2.5">
                      <MessageCircle className="mx-auto h-3.5 w-3.5 text-foreground" />
                      <div className="mt-1 font-mono text-xs font-bold text-foreground tabular-nums">
                        {formatCompactNumber(clip.youtube.comments)}
                      </div>
                      <div className="text-[10px] text-muted-foreground">YT Comments</div>
                    </div>
                    <div className="cf-glass-panel rounded-2xl p-2.5">
                      <Share2 className="mx-auto h-3.5 w-3.5 text-foreground" />
                      <div className="mt-1 font-mono text-xs font-bold text-foreground tabular-nums">
                        {formatCompactNumber(clip.instagram.shares)}
                      </div>
                      <div className="text-[10px] text-muted-foreground">IG Sends</div>
                    </div>
                    <div className="cf-glass-panel rounded-2xl p-2.5">
                      <Bookmark className="mx-auto h-3.5 w-3.5 text-foreground" />
                      <div className="mt-1 font-mono text-xs font-bold text-foreground tabular-nums">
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
            <div className="cf-recessed-surface space-y-4 rounded-2xl p-5 text-xs">
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div>
                  <div className="text-[11px] font-medium text-muted-foreground">Title</div>
                  <div className="cf-glass-panel mt-1 rounded-2xl p-3 font-medium text-foreground">
                    {clip.title}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] font-medium text-muted-foreground">Visibility &amp; Schedule</div>
                  <div className="cf-glass-panel mt-1 flex items-center justify-between rounded-2xl p-3">
                    <span className="inline-flex items-center gap-1.5 font-medium text-foreground capitalize">
                      <Globe className="h-3.5 w-3.5" />
                      {clip.visibility || 'Unknown'}
                    </span>
                    <span className="font-mono text-[var(--cf-text-secondary)]">
                      {clip.source_pool} • {clip.upload_slot}
                    </span>
                  </div>
                </div>
              </div>
              <div>
                <div className="text-[11px] font-medium text-muted-foreground">Description</div>
                <div className="cf-glass-panel mt-1 rounded-2xl p-3.5 leading-relaxed text-[var(--cf-text-secondary)]">
                  {clip.description !== undefined
                    ? clip.description || 'Empty description.'
                    : 'Not available.'}
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                {clip.playlists && clip.playlists.length > 0 ? (
                  clip.playlists.map((pl) => (
                    <span
                      key={pl}
                      className="rounded-full border border-border bg-accent px-3 py-1 font-mono text-[11px] text-foreground"
                    >
                      Playlist: {pl}
                    </span>
                  ))
                ) : (
                  <span className="text-[11px] text-muted-foreground">
                    {clip.playlists ? 'No playlists assigned.' : 'Playlists unavailable.'}
                  </span>
                )}
              </div>
            </div>
          )}
        </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body,
  );
}
