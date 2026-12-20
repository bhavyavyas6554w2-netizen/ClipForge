import { useCallback, useEffect, useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ClipboardPaste,
  Cloud,
  Copy,
  ExternalLink,
  Eye,
  EyeOff,
  Film,
  KeyRound,
  Link2,
  Loader2,
  Play,
  RefreshCw,
  Scissors,
  ShieldCheck,
  Smartphone,
  Smile,
  Sparkles,
  Subtitles,
  Terminal,
  Trash2,
  Unplug,
  XCircle,
} from 'lucide-react';
import type { ClipForgeConfig } from '../../types/config';
import {
  buildCompactStyleOverrides,
  buildManualCliCommand,
  clearGitHubToken,
  dispatchManualClipWorkflow,
  fetchManualWorkflowRuns,
  loadGitHubConnection,
  saveGitHubConnection,
  validateGitHubConnection,
  validateManualVideoUrl,
  type GitHubConnectionConfig,
  type ManualWorkflowRun,
} from '../../utils/manualClip';
import { PANEL_SWITCH_TRANSITION, SOFT_LAYOUT_SPRING, TACTILE_TAP } from '../../utils/motion';
import { ShortsPreviewCanvas } from '../ShortsPreviewCanvas';
import { BrandingPanel } from '../panels/BrandingPanel';
import { FacecamPanel } from '../panels/FacecamPanel';
import { SubtitlesPanel } from '../panels/SubtitlesPanel';
import { SegmentedControl } from '../ui/SegmentedControl';
import { FieldLabel, FrostedModal, SliderField, StudioCard, ToggleSwitch } from '../ui/StudioControls';

interface ManualViewProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
  onNotify?: (kind: 'success' | 'warning' | 'error', text: string) => void;
}

type ManualStyleTab = 'subtitles' | 'facecam' | 'branding';

const ACTIVE_RUN_STATUSES = new Set(['queued', 'in_progress', 'waiting', 'requested', 'pending']);

function formatRunStatus(run: ManualWorkflowRun): {
  label: string;
  tone: 'active' | 'success' | 'error' | 'neutral';
} {
  if (run.status === 'completed') {
    if (run.conclusion === 'success') return { label: 'Completed', tone: 'success' };
    if (run.conclusion === 'cancelled') return { label: 'Cancelled', tone: 'neutral' };
    return { label: run.conclusion ? `Failed (${run.conclusion})` : 'Failed', tone: 'error' };
  }
  if (run.status === 'in_progress') return { label: 'In Progress', tone: 'active' };
  if (run.status === 'queued' || run.status === 'waiting' || run.status === 'pending' || run.status === 'requested') {
    return { label: 'Queued', tone: 'active' };
  }
  return { label: run.status || 'Unknown', tone: 'neutral' };
}

function formatRunTimestamp(iso: string): string {
  if (!iso) return '';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '';
  return dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

export function ManualView({ config, onChange, onNotify }: ManualViewProps) {
  const [videoUrl, setVideoUrl] = useState('');
  const [thumbFailedUrl, setThumbFailedUrl] = useState<string | null>(null);
  const [maxClips, setMaxClips] = useState(3);
  const [minDuration, setMinDuration] = useState(25);
  const [maxDuration, setMaxDuration] = useState(60);
  const [uploadToDrive, setUploadToDrive] = useState(true);
  const [autoUploadYouTube, setAutoUploadYouTube] = useState(false);
  const [styleTab, setStyleTab] = useState<ManualStyleTab>('subtitles');
  const [mobilePreviewOpen, setMobilePreviewOpen] = useState(false);
  const [showCliPreview, setShowCliPreview] = useState(false);
  const [copiedCli, setCopiedCli] = useState(false);

  const [ghConn, setGhConn] = useState<GitHubConnectionConfig>(loadGitHubConnection);
  const [ghModalOpen, setGhModalOpen] = useState(false);
  const [draftRepo, setDraftRepo] = useState('');
  const [draftBranch, setDraftBranch] = useState('main');
  const [draftToken, setDraftToken] = useState('');
  const [showToken, setShowToken] = useState(false);
  const [ghModalError, setGhModalError] = useState<string | null>(null);

  const [dispatching, setDispatching] = useState(false);
  const [runs, setRuns] = useState<ManualWorkflowRun[]>([]);
  const [runsLoading, setRunsLoading] = useState(false);
  const [runsError, setRunsError] = useState<string | null>(null);

  const urlCheck = useMemo(() => validateManualVideoUrl(videoUrl), [videoUrl]);
  const thumbFailed = Boolean(urlCheck.thumbnailUrl && thumbFailedUrl === urlCheck.thumbnailUrl);

  const compactOverridesJson = useMemo(
    () => JSON.stringify(buildCompactStyleOverrides(config)),
    [config],
  );

  const cliCommand = useMemo(
    () =>
      buildManualCliCommand({
        url: urlCheck.valid ? urlCheck.normalizedUrl : 'https://www.youtube.com/watch?v=VIDEO_ID',
        maxClips,
        minDuration,
        maxDuration,
        uploadDrive: uploadToDrive,
        autoUpload: autoUploadYouTube,
        styleOverridesJson: compactOverridesJson,
      }),
    [
      autoUploadYouTube,
      compactOverridesJson,
      maxClips,
      maxDuration,
      minDuration,
      uploadToDrive,
      urlCheck.normalizedUrl,
      urlCheck.valid,
    ],
  );

  const isGitHubConnected = useMemo(() => validateGitHubConnection(ghConn) === null, [ghConn]);
  const hasActiveRun = useMemo(
    () => runs.some((r) => ACTIVE_RUN_STATUSES.has(r.status)),
    [runs],
  );

  const previewLabel = urlCheck.videoId
    ? `YT · ${urlCheck.videoId}`
    : urlCheck.hostname
      ? urlCheck.hostname.replace(/^www\./, '')
      : 'Manual Clip';

  const refreshRuns = useCallback(
    async (connToUse: GitHubConnectionConfig, silent = false) => {
      if (validateGitHubConnection(connToUse) !== null) return;
      if (!silent) setRunsLoading(true);
      try {
        const list = await fetchManualWorkflowRuns(connToUse, 5);
        setRuns(list);
        setRunsError(null);
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Unable to fetch workflow runs.';
        setRunsError(msg);
      } finally {
        if (!silent) setRunsLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    if (!isGitHubConnected) return;
    let cancelled = false;
    void fetchManualWorkflowRuns(ghConn, 5)
      .then((list) => {
        if (!cancelled) {
          setRuns(list);
          setRunsError(null);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          const msg = err instanceof Error ? err.message : 'Unable to fetch workflow runs.';
          setRunsError(msg);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [ghConn, isGitHubConnected]);

  useEffect(() => {
    if (!isGitHubConnected || !hasActiveRun) return;
    const id = window.setInterval(() => {
      void refreshRuns(ghConn, true);
    }, 5000);
    return () => window.clearInterval(id);
  }, [ghConn, hasActiveRun, isGitHubConnected, refreshRuns]);

  const openGitHubModal = () => {
    setDraftRepo(ghConn.repo);
    setDraftBranch(ghConn.branch || 'main');
    setDraftToken(ghConn.token);
    setShowToken(false);
    setGhModalError(null);
    setGhModalOpen(true);
  };

  const handleSaveGitHub = () => {
    const next: GitHubConnectionConfig = {
      repo: draftRepo.trim(),
      branch: draftBranch.trim() || 'main',
      token: draftToken.trim(),
    };
    const err = validateGitHubConnection(next);
    if (err) {
      setGhModalError(err);
      return;
    }
    saveGitHubConnection(next);
    setGhConn(next);
    setGhModalError(null);
    setGhModalOpen(false);
    onNotify?.('success', `Connected GitHub Cloud runner (${next.repo} @ ${next.branch}).`);
  };

  const handleDisconnectToken = () => {
    const cleared = clearGitHubToken(draftRepo || ghConn.repo, draftBranch || ghConn.branch);
    setGhConn(cleared);
    setDraftToken('');
    setRuns([]);
    setRunsError(null);
    setGhModalError(null);
    onNotify?.('warning', 'GitHub PAT cleared from browser localStorage.');
  };

  const handlePasteFromClipboard = async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        setVideoUrl(text.trim());
      }
    } catch {
      onNotify?.('warning', 'Clipboard access unavailable; paste directly into the URL box.');
    }
  };

  const handleCopyCli = async () => {
    if (!urlCheck.valid) {
      onNotify?.('warning', 'Paste a valid http:// or https:// video URL first.');
      return;
    }
    try {
      await navigator.clipboard.writeText(cliCommand);
      setCopiedCli(true);
      onNotify?.('success', 'Copied manual CLI command to clipboard.');
      window.setTimeout(() => setCopiedCli(false), 2000);
    } catch {
      setShowCliPreview(true);
      onNotify?.('warning', 'Clipboard blocked; copy the CLI command from the preview box.');
    }
  };

  const handleGenerateCloud = async () => {
    if (!urlCheck.valid) {
      onNotify?.('error', urlCheck.error || 'Enter a valid http:// or https:// video URL.');
      return;
    }
    if (!isGitHubConnected) {
      openGitHubModal();
      onNotify?.('warning', 'Connect your GitHub repository & Fine-Grained PAT to run in the cloud.');
      return;
    }
    setDispatching(true);
    try {
      await dispatchManualClipWorkflow({
        conn: ghConn,
        videoUrl: urlCheck.normalizedUrl,
        maxClips,
        minDuration,
        maxDuration,
        styleOverridesJson: compactOverridesJson,
        uploadToDrive,
        autoUploadYouTube,
      });
      onNotify?.(
        'success',
        `Dispatched manual-clip.yml on ${ghConn.repo} (${ghConn.branch}). Polling run status...`,
      );
      window.setTimeout(() => {
        void refreshRuns(ghConn);
      }, 1600);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to dispatch workflow.';
      setRunsError(msg);
      onNotify?.('error', msg);
    } finally {
      setDispatching(false);
    }
  };

  const styleTabLabel =
    styleTab === 'subtitles' ? 'Subtitles' : styleTab === 'facecam' ? 'Facecam' : 'Branding';

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 lg:grid lg:grid-cols-[minmax(0,1fr)_360px] lg:items-start lg:gap-6 lg:overflow-hidden">
      {/* Mobile Sticky 9:16 Live Preview Drawer (< lg) */}
      <div className="sticky top-[62px] z-30 w-full shrink-0 lg:hidden">
        <div className="cf-glass-panel overflow-hidden rounded-[22px]">
          <div className="flex items-center justify-between gap-2 px-3.5 py-2.5">
            <div className="flex min-w-0 items-center gap-2.5">
              <span className="cf-recessed-surface flex h-8 w-6 shrink-0 items-center justify-center rounded-md font-mono text-[9px] font-bold text-foreground">
                9:16
              </span>
              <div className="min-w-0">
                <div className="truncate text-xs font-semibold text-foreground">
                  {config.editor.subtitles.font} · {styleTabLabel}
                </div>
                <div className="truncate font-mono text-[10px] text-muted-foreground tabular-nums">
                  {maxClips} clip{maxClips === 1 ? '' : 's'} · {minDuration}–{maxDuration}s · No Music
                </div>
              </div>
            </div>

            <motion.button
              type="button"
              data-testid="manual-mobile-preview-toggle"
              whileTap={TACTILE_TAP}
              onClick={() => setMobilePreviewOpen((o) => !o)}
              className={`inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors ${
                mobilePreviewOpen
                  ? 'border-transparent bg-primary text-primary-foreground'
                  : 'border-border bg-accent text-foreground'
              }`}
            >
              <Smartphone className="h-3.5 w-3.5" />
              <span>{mobilePreviewOpen ? 'Hide Preview' : 'Preview 9:16'}</span>
              {mobilePreviewOpen ? (
                <ChevronUp className="h-3.5 w-3.5" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5" />
              )}
            </motion.button>
          </div>

          <AnimatePresence initial={false}>
            {mobilePreviewOpen && (
              <motion.div
                key="manual-mobile-preview-drawer"
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: 'auto' }}
                exit={{ opacity: 0, height: 0 }}
                transition={SOFT_LAYOUT_SPRING}
                className="overflow-hidden border-t border-border/60"
              >
                <div className="cf-scroll flex max-h-[68dvh] justify-center overflow-y-auto px-3 py-4">
                  <ShortsPreviewCanvas
                    config={config}
                    onChange={onChange}
                    hideMusicBadge
                    sourceLabelOverride={previewLabel}
                  />
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>

      {/* Left/Center Scrollable Workspace (Source URL, Clip Controls, Streamlined Style Panels) */}
      <section className="cf-scroll min-h-0 w-full flex-1 lg:h-full lg:overflow-y-auto lg:pr-2">
        <div className="mx-auto w-full max-w-3xl space-y-5 pb-6 lg:pb-10">
          {/* Manual Header */}
          <div className="flex flex-wrap items-start justify-between gap-3 px-1">
            <div className="min-w-0 space-y-1">
              <div className="flex items-center gap-2">
                <Scissors className="h-5 w-5 text-foreground" />
                <h1 className="text-[26px] leading-[32px] font-semibold tracking-[-0.025em] text-foreground sm:text-[28px]">
                  Manual Single-Video Mode
                </h1>
              </div>
              <p className="text-[13.5px] leading-[20px] text-muted-foreground">
                Paste any single video URL, tune captions/facecam/branding, and clip on demand without channels, schedules, or background music.
              </p>
            </div>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-accent/70 px-3 py-1 font-mono text-[11px] font-medium text-foreground">
              <ShieldCheck className="h-3.5 w-3.5" />
              No Music · Isolated Run
            </span>
          </div>

          {/* 1. Video Source Card */}
          <StudioCard
            title="Video Source"
            badge={
              urlCheck.valid
                ? urlCheck.videoId
                  ? `YouTube · ${urlCheck.videoId}`
                  : urlCheck.hostname || 'Ready'
                : 'Paste Link'
            }
          >
            <div className="space-y-4">
              <div className="flex flex-col gap-2 sm:flex-row">
                <div className="relative flex-1">
                  <Link2 className="pointer-events-none absolute top-1/2 left-4 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                  <input
                    id="manual-video-url"
                    data-testid="manual-video-url-input"
                    type="url"
                    value={videoUrl}
                    onChange={(e) => setVideoUrl(e.target.value)}
                    placeholder="Paste YouTube / video link..."
                    aria-label="Single video URL"
                    className="w-full rounded-full border border-border bg-accent py-2.5 pr-10 pl-11 text-xs font-medium text-foreground placeholder:text-muted-foreground outline-none transition-colors focus:border-[var(--cf-outline-strong)] sm:text-[13px]"
                  />
                  {videoUrl && (
                    <button
                      type="button"
                      onClick={() => setVideoUrl('')}
                      aria-label="Clear video URL"
                      className="absolute top-1/2 right-3 inline-flex h-6 w-6 -translate-y-1/2 cursor-pointer items-center justify-center rounded-full text-muted-foreground hover:bg-background/70 hover:text-foreground"
                    >
                      <XCircle className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>

                <motion.button
                  type="button"
                  whileTap={TACTILE_TAP}
                  onClick={handlePasteFromClipboard}
                  className="inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-full border border-border bg-accent px-4 py-2.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                >
                  <ClipboardPaste className="h-3.5 w-3.5" />
                  <span>Paste</span>
                </motion.button>
              </div>

              {urlCheck.error && (
                <div
                  role="alert"
                  data-testid="manual-url-error"
                  className="cf-recessed-surface flex items-center gap-2 rounded-2xl border-[var(--cf-outline-strong)]/40 px-4 py-3 text-xs text-foreground"
                >
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  <span>{urlCheck.error}</span>
                </div>
              )}

              {urlCheck.valid && (
                <div
                  data-testid="manual-source-preview"
                  className="cf-recessed-surface overflow-hidden rounded-2xl p-3"
                >
                  {urlCheck.thumbnailUrl && !thumbFailed ? (
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                      <div className="relative aspect-video w-full shrink-0 overflow-hidden rounded-xl border border-border bg-black sm:w-44">
                        <img
                          src={urlCheck.thumbnailUrl}
                          alt={`Thumbnail preview for YouTube video ${urlCheck.videoId}`}
                          onError={() => setThumbFailedUrl(urlCheck.thumbnailUrl)}
                          className="h-full w-full object-cover"
                        />
                        <span className="absolute right-2 bottom-2 rounded-full bg-black/75 px-2 py-0.5 font-mono text-[10px] font-semibold text-white">
                          {urlCheck.videoId}
                        </span>
                      </div>
                      <div className="min-w-0 space-y-1">
                        <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
                          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                          <span>YouTube Video Detected</span>
                        </div>
                        <p className="truncate font-mono text-[11px] text-muted-foreground">
                          {urlCheck.normalizedUrl}
                        </p>
                        <p className="text-[11px] text-muted-foreground">
                          Uses cookie-less PO-Token downloader + audio/AI moment scoring.
                        </p>
                      </div>
                    </div>
                  ) : (
                    <div className="flex items-center gap-3">
                      <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-border bg-accent text-foreground">
                        <Film className="h-5 w-5" />
                      </div>
                      <div className="min-w-0 space-y-0.5">
                        <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
                          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                          <span>Video URL Ready ({urlCheck.hostname})</span>
                        </div>
                        <p className="truncate font-mono text-[11px] text-muted-foreground">
                          {urlCheck.normalizedUrl}
                        </p>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          </StudioCard>

          {/* 2. Clip Controls Card */}
          <StudioCard
            title="Clip Controls"
            badge={`${maxClips} clips · ${minDuration}–${maxDuration}s`}
          >
            <div className="space-y-5">
              <div className="grid grid-cols-1 gap-5 sm:grid-cols-3">
                <SliderField
                  id="manual-max-clips"
                  label="Max Clips"
                  value={maxClips}
                  min={1}
                  max={10}
                  step={1}
                  displayValue={`${maxClips} clip${maxClips === 1 ? '' : 's'}`}
                  onChange={(val) => setMaxClips(Math.max(1, Math.min(10, Math.round(val))))}
                />
                <SliderField
                  id="manual-min-duration"
                  label="Min Duration"
                  value={minDuration}
                  min={10}
                  max={120}
                  step={5}
                  displayValue={`${minDuration}s`}
                  onChange={(val) => {
                    const nextMin = Math.max(10, Math.min(120, Math.round(val)));
                    setMinDuration(nextMin);
                    if (nextMin > maxDuration) setMaxDuration(nextMin);
                  }}
                />
                <SliderField
                  id="manual-max-duration"
                  label="Max Duration"
                  value={maxDuration}
                  min={15}
                  max={180}
                  step={5}
                  displayValue={`${maxDuration}s`}
                  onChange={(val) => {
                    const nextMax = Math.max(15, Math.min(180, Math.round(val)));
                    setMaxDuration(nextMax);
                    if (nextMax < minDuration) setMinDuration(nextMax);
                  }}
                />
              </div>

              <div className="grid grid-cols-1 gap-4 border-t border-border pt-4 sm:grid-cols-2">
                <div className="cf-recessed-surface rounded-2xl p-3.5">
                  <ToggleSwitch
                    id="manual-upload-drive"
                    checked={uploadToDrive}
                    onChange={setUploadToDrive}
                    label="Upload to Google Drive"
                    description="Saves to Drive Cclips/ if configured; falls back locally otherwise."
                  />
                </div>
                <div className="cf-recessed-surface rounded-2xl p-3.5">
                  <ToggleSwitch
                    id="manual-auto-upload"
                    checked={autoUploadYouTube}
                    onChange={setAutoUploadYouTube}
                    label="Auto-Upload to YouTube"
                    description="Off by default. Publishes Shorts only if YouTube OAuth secrets exist."
                  />
                </div>
              </div>
            </div>
          </StudioCard>

          {/* 3. Streamlined Edit Panels (Subtitles | Facecam | Branding) */}
          <div className="space-y-4">
            <div className="cf-glass-panel flex flex-wrap items-center justify-between gap-3 rounded-[22px] px-4 py-3">
              <SegmentedControl<ManualStyleTab>
                aria-label="Manual style panel"
                size="sm"
                value={styleTab}
                onChange={setStyleTab}
                options={[
                  {
                    value: 'subtitles',
                    label: 'Subtitles',
                    icon: <Subtitles className="h-3.5 w-3.5" />,
                    testId: 'manual-style-subtitles',
                  },
                  {
                    value: 'facecam',
                    label: 'Facecam / Layout',
                    icon: <Smile className="h-3.5 w-3.5" />,
                    testId: 'manual-style-facecam',
                  },
                  {
                    value: 'branding',
                    label: 'Branding / Watermark',
                    icon: <Sparkles className="h-3.5 w-3.5" />,
                    testId: 'manual-style-branding',
                  },
                ]}
              />
              <span className="font-mono text-[11px] text-muted-foreground">
                Synced with 9:16 Preview
              </span>
            </div>

            <AnimatePresence mode="wait" initial={false}>
              <motion.div
                key={styleTab}
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -6 }}
                transition={PANEL_SWITCH_TRANSITION}
              >
                {styleTab === 'subtitles' && <SubtitlesPanel config={config} onChange={onChange} />}
                {styleTab === 'facecam' && <FacecamPanel config={config} onChange={onChange} />}
                {styleTab === 'branding' && <BrandingPanel config={config} onChange={onChange} />}
              </motion.div>
            </AnimatePresence>
          </div>
        </div>
      </section>

      {/* Right Rail: Live 9:16 Preview (Desktop) + Cloud Run & Action Bar + Live Status Tracker */}
      <aside className="cf-scroll flex w-full shrink-0 flex-col gap-4 pb-6 lg:h-full lg:overflow-y-auto lg:pr-1 lg:pb-8">
        <div className="hidden justify-center lg:flex">
          <ShortsPreviewCanvas
            config={config}
            onChange={onChange}
            hideMusicBadge
            sourceLabelOverride={previewLabel}
          />
        </div>

        {/* Cloud Run & Action Bar */}
        <StudioCard
          title="Cloud Run & Export"
          badge={isGitHubConnected ? ghConn.repo : 'Local / CLI'}
          rightSlot={
            <motion.button
              type="button"
              data-testid="manual-github-connect-btn"
              whileTap={TACTILE_TAP}
              onClick={openGitHubModal}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1 text-[11px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
            >
              <KeyRound className="h-3 w-3" />
              <span>{isGitHubConnected ? 'GitHub Settings' : 'Connect GitHub'}</span>
            </motion.button>
          }
        >
          <div className="space-y-3">
            <motion.button
              type="button"
              data-testid="manual-generate-cloud-btn"
              whileTap={TACTILE_TAP}
              disabled={!urlCheck.valid || dispatching}
              onClick={() => void handleGenerateCloud()}
              style={urlCheck.valid ? { boxShadow: 'var(--cf-active-glow)' } : undefined}
              className={`inline-flex w-full items-center justify-center gap-2 rounded-full px-4 py-2.5 text-xs font-semibold transition-all sm:text-[13px] ${
                urlCheck.valid && !dispatching
                  ? 'cursor-pointer bg-primary text-primary-foreground hover:opacity-90'
                  : 'cursor-not-allowed border border-border bg-accent text-muted-foreground opacity-60'
              }`}
            >
              {dispatching ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              <span>
                {dispatching
                  ? 'Dispatching Workflow...'
                  : isGitHubConnected
                    ? 'Generate Clips (Cloud)'
                    : 'Connect GitHub & Generate'}
              </span>
            </motion.button>

            <div className="flex items-center gap-2">
              <motion.button
                type="button"
                data-testid="manual-copy-cli-btn"
                whileTap={TACTILE_TAP}
                onClick={() => void handleCopyCli()}
                className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-full border border-border bg-accent/80 px-3.5 py-2 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
              >
                {copiedCli ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                <span>{copiedCli ? 'Copied CLI' : 'Copy CLI Command'}</span>
              </motion.button>

              <button
                type="button"
                onClick={() => setShowCliPreview((s) => !s)}
                aria-label="Toggle CLI command preview"
                title="Inspect local CLI command"
                className="inline-flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-full border border-border bg-accent/80 text-muted-foreground transition-colors hover:border-[var(--cf-outline-strong)] hover:text-foreground"
              >
                <Terminal className="h-3.5 w-3.5" />
              </button>
            </div>

            {showCliPreview && (
              <pre className="cf-recessed-surface cf-scroll max-h-28 overflow-x-auto rounded-2xl p-3 font-mono text-[10.5px] leading-relaxed text-[var(--cf-text-secondary)]">
                {cliCommand}
              </pre>
            )}

            <p className="text-[11px] leading-[15px] text-muted-foreground">
              {isGitHubConnected
                ? `Dispatches manual-clip.yml on ${ghConn.repo} (${ghConn.branch}). Artifacts kept 3 days.`
                : 'No GitHub token needed for local CLI runs. Connect a Fine-Grained PAT for 1-click cloud runs.'}
            </p>
          </div>
        </StudioCard>

        {/* Live Run Status Tracker */}
        <StudioCard
          title="Live Run Tracker"
          badge={hasActiveRun ? 'Running' : runs.length > 0 ? `${runs.length} recent` : undefined}
          rightSlot={
            isGitHubConnected ? (
              <button
                type="button"
                data-testid="manual-refresh-runs-btn"
                onClick={() => void refreshRuns(ghConn)}
                disabled={runsLoading}
                aria-label="Refresh workflow runs"
                className="inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-full border border-border bg-accent text-foreground transition-colors hover:border-[var(--cf-outline-strong)] disabled:opacity-50"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${runsLoading ? 'animate-spin' : ''}`} />
              </button>
            ) : undefined
          }
        >
          {!isGitHubConnected ? (
            <div className="cf-recessed-surface flex items-center gap-2.5 rounded-2xl p-3.5 text-xs text-muted-foreground">
              <Cloud className="h-4 w-4 shrink-0 text-foreground" />
              <span>
                Connect your private GitHub repo to track live Queued → In Progress → Completed runs and download clip artifacts here.
              </span>
            </div>
          ) : runsError ? (
            <div className="cf-recessed-surface flex items-start gap-2 rounded-2xl border-[var(--cf-outline-strong)]/40 p-3 text-xs text-foreground">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{runsError}</span>
            </div>
          ) : runs.length === 0 ? (
            <div className="cf-recessed-surface rounded-2xl p-3.5 text-xs text-muted-foreground">
              {runsLoading
                ? 'Loading recent manual-clip.yml runs...'
                : 'No manual-clip.yml runs found yet for this repository.'}
            </div>
          ) : (
            <div className="space-y-2.5" data-testid="manual-runs-list">
              {runs.map((run) => {
                const badge = formatRunStatus(run);
                return (
                  <div
                    key={run.id}
                    className="cf-recessed-surface flex items-center justify-between gap-2.5 rounded-2xl px-3.5 py-2.5"
                  >
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[11px] font-semibold text-foreground tabular-nums">
                          #{run.run_number || run.id}
                        </span>
                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-mono text-[10px] font-medium ${
                            badge.tone === 'active'
                              ? 'bg-primary text-primary-foreground'
                              : badge.tone === 'success'
                                ? 'border border-[var(--cf-outline-strong)] bg-accent text-foreground'
                                : 'border border-border bg-background text-muted-foreground'
                          }`}
                        >
                          {badge.tone === 'active' && (
                            <Loader2 className="h-2.5 w-2.5 animate-spin" />
                          )}
                          {badge.label}
                        </span>
                      </div>
                      <div className="truncate font-mono text-[10px] text-muted-foreground">
                        {run.head_branch} · {formatRunTimestamp(run.created_at)}
                      </div>
                    </div>

                    {run.html_url && (
                      <a
                        href={run.html_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex shrink-0 items-center gap-1 rounded-full border border-border bg-accent px-2.5 py-1 text-[11px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                      >
                        <span>Artifacts</span>
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </StudioCard>
      </aside>

      {/* Client-Side GitHub Cloud Connection Modal */}
      <FrostedModal
        open={ghModalOpen}
        onClose={() => setGhModalOpen(false)}
        title="GitHub Cloud Connection"
        subtitle="Trigger manual-clip.yml directly from your browser using a Fine-Grained PAT."
        maxWidthClass="max-w-[540px]"
      >
        <div className="space-y-4">
          <div className="cf-recessed-surface space-y-2 rounded-2xl p-4 text-xs leading-relaxed text-[var(--cf-text-secondary)]">
            <div className="flex items-center gap-2 font-semibold text-foreground">
              <ShieldCheck className="h-4 w-4 shrink-0" />
              <span>Browser-Only Token Storage</span>
            </div>
            <p>
              Your token is stored <strong>only</strong> in this browser&apos;s{' '}
              <code className="font-mono text-foreground">localStorage</code>, is{' '}
              <strong>never</strong> exported into <code className="font-mono text-foreground">config.json</code>, and never leaves your browser except direct HTTPS calls to{' '}
              <code className="font-mono text-foreground">api.github.com</code>.
            </p>
            <p className="text-[11px] text-muted-foreground">
              Required Fine-Grained PAT scope on your private repo:{' '}
              <strong className="text-foreground">Actions: Read and write</strong> (plus{' '}
              <code className="font-mono">Metadata: Read-only</code>).
            </p>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div className="sm:col-span-2">
              <FieldLabel htmlFor="gh-repo-input">Repository (owner/repo)</FieldLabel>
              <input
                id="gh-repo-input"
                data-testid="gh-repo-input"
                type="text"
                value={draftRepo}
                onChange={(e) => setDraftRepo(e.target.value)}
                placeholder="username/ClipForge"
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>

            <div>
              <FieldLabel htmlFor="gh-branch-input">Branch</FieldLabel>
              <input
                id="gh-branch-input"
                data-testid="gh-branch-input"
                type="text"
                value={draftBranch}
                onChange={(e) => setDraftBranch(e.target.value)}
                placeholder="main"
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
          </div>

          <div>
            <FieldLabel htmlFor="gh-pat-input" hint="Masked · localStorage only">
              Fine-Grained PAT
            </FieldLabel>
            <div className="relative">
              <input
                id="gh-pat-input"
                data-testid="gh-pat-input"
                type={showToken ? 'text' : 'password'}
                autoComplete="off"
                spellCheck={false}
                value={draftToken}
                onChange={(e) => setDraftToken(e.target.value)}
                placeholder="github_pat_..."
                className="w-full rounded-full border border-border bg-accent py-2 pr-11 pl-4 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
              <button
                type="button"
                onClick={() => setShowToken((s) => !s)}
                aria-label={showToken ? 'Hide GitHub token' : 'Show GitHub token'}
                className="absolute top-1/2 right-2.5 inline-flex h-7 w-7 -translate-y-1/2 cursor-pointer items-center justify-center rounded-full text-muted-foreground hover:bg-background/60 hover:text-foreground"
              >
                {showToken ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              </button>
            </div>
          </div>

          {ghModalError && (
            <div className="cf-recessed-surface flex items-center gap-2 rounded-2xl border-[var(--cf-outline-strong)]/40 px-3.5 py-2.5 text-xs text-foreground">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{ghModalError}</span>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-4">
            <motion.button
              type="button"
              data-testid="gh-disconnect-btn"
              whileTap={TACTILE_TAP}
              onClick={handleDisconnectToken}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3.5 py-2 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
            >
              {ghConn.token || draftToken ? (
                <Unplug className="h-3.5 w-3.5" />
              ) : (
                <Trash2 className="h-3.5 w-3.5" />
              )}
              <span>Disconnect / Clear Token</span>
            </motion.button>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setGhModalOpen(false)}
                className="cursor-pointer rounded-full border border-border bg-accent px-4 py-2 text-xs font-medium text-[var(--cf-text-secondary)] hover:text-foreground"
              >
                Cancel
              </button>
              <motion.button
                type="button"
                data-testid="gh-save-btn"
                whileTap={TACTILE_TAP}
                onClick={handleSaveGitHub}
                className="cursor-pointer rounded-full bg-primary px-5 py-2 text-xs font-semibold text-primary-foreground shadow-sm hover:opacity-90"
              >
                Save Connection
              </motion.button>
            </div>
          </div>
        </div>
      </FrostedModal>
    </div>
  );
}
