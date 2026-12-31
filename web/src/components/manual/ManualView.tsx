import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ClipboardPaste,
  Cloud,
  Copy,
  ExternalLink,
  Eye,
  EyeOff,
  Film,
  FolderSync,
  KeyRound,
  Link2,
  Loader2,
  Play,
  RefreshCw,
  Scissors,
  ShieldCheck,
  Smile,
  Sparkles,
  Subtitles,
  Terminal,
  Trash2,
  Unplug,
  XCircle,
} from 'lucide-react';
import { PLATFORM_OPTIONS } from '../../data/presets';
import type { ClipForgeConfig } from '../../types/config';
import { normalizeCampaignHashtags } from '../../utils/configSchema';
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
import {
  detectOpsBackend,
  dispatchOpsWorkflow,
  fetchOpsRuns,
  type OpsBackendInfo,
} from '../../utils/opsClient';
import {
  PANEL_TRANSITION,
  SOFT_LAYOUT_SPRING,
  TACTILE_PRESS_SPRING,
  captureOriginRect,
  type ModalOriginRect,
} from '../../utils/motion';
import { ShortsPreviewCanvas } from '../ShortsPreviewCanvas';
import { BrandingPanel } from '../panels/BrandingPanel';
import { FacecamPanel } from '../panels/FacecamPanel';
import { SubtitlesPanel } from '../panels/SubtitlesPanel';
import { CircularSelectButton } from '../ui/CircularSelectButton';
import { CopyConfirmIcon, ShakeContainer, TactileButton } from '../ui/MotionPrimitives';
import { SegmentedControl } from '../ui/SegmentedControl';
import { FieldLabel, FrostedModal, SliderField, StudioCard, ToggleSwitch } from '../ui/StudioControls';

interface ManualViewProps {
  config: ClipForgeConfig;
  onChange: (updater: (prev: ClipForgeConfig) => ClipForgeConfig) => void;
  onNotify?: (kind: 'success' | 'warning' | 'error', text: string) => void;
  onPreviewLabelChange?: (label: string) => void;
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

export function ManualView({ config, onChange, onNotify, onPreviewLabelChange }: ManualViewProps) {
  const [videoUrl, setVideoUrl] = useState('');
  const [thumbFailedUrl, setThumbFailedUrl] = useState<string | null>(null);
  const [maxClips, setMaxClips] = useState(3);
  const [minDuration, setMinDuration] = useState(25);
  const [maxDuration, setMaxDuration] = useState(60);
  const [uploadToDrive, setUploadToDrive] = useState(true);
  const [autoUploadYouTube, setAutoUploadYouTube] = useState(false);
  const [styleTab, setStyleTab] = useState<ManualStyleTab>('subtitles');
  const [showCliPreview, setShowCliPreview] = useState(false);
  const [copiedCli, setCopiedCli] = useState(false);

  const [ghConn, setGhConn] = useState<GitHubConnectionConfig>(loadGitHubConnection);
  const [opsBackend, setOpsBackend] = useState<OpsBackendInfo>(() => ({
    mode: validateGitHubConnection(loadGitHubConnection()) === null ? 'client_pat' : 'disconnected',
    repo: loadGitHubConnection().repo.trim(),
    branch: loadGitHubConnection().branch.trim() || 'main',
    proxyAvailable: false,
  }));
  const [ghModalOpen, setGhModalOpen] = useState(false);
  const [ghModalOrigin, setGhModalOrigin] = useState<ModalOriginRect | null>(null);
  const [draftRepo, setDraftRepo] = useState('');
  const [draftBranch, setDraftBranch] = useState('main');
  const [draftToken, setDraftToken] = useState('');
  const [showToken, setShowToken] = useState(false);
  const [ghModalError, setGhModalError] = useState<string | null>(null);
  const [ghShakeSeq, setGhShakeSeq] = useState(0);
  const [urlShakeSeq, setUrlShakeSeq] = useState(0);
  const prefersReduced = useReducedMotion();

  const [dispatching, setDispatching] = useState(false);
  const [runs, setRuns] = useState<ManualWorkflowRun[]>([]);
  const [runsLoading, setRunsLoading] = useState(false);
  const [runsError, setRunsError] = useState<string | null>(null);
  const [trackerOpen, setTrackerOpen] = useState(false);
  const [hashtagsDraft, setHashtagsDraft] = useState<string | null>(null);

  const mountedRef = useRef(true);
  const dispatchLockRef = useRef(false);
  const connGenRef = useRef(0);
  const manualPendingRef = useRef(false);
  const runsSeqRef = useRef(0);
  const runsAbortRef = useRef<AbortController | null>(null);
  const copyTimerRef = useRef<number | null>(null);
  const followUpTimerRef = useRef<number | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      runsAbortRef.current?.abort();
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      if (followUpTimerRef.current !== null) window.clearTimeout(followUpTimerRef.current);
    };
  }, []);

  const du = config.direct_upload;
  const displayHashtags = hashtagsDraft ?? (du.default_hashtags ?? []).join(' ');
  const updateDirectUpload = (patch: Partial<typeof du>) => {
    onChange((prev) => ({
      ...prev,
      direct_upload: { ...prev.direct_upload, ...patch },
    }));
  };

  const availableDirectPlatforms = useMemo(() => {
    const base = PLATFORM_OPTIONS.map((p) => ({ id: p.id as string, label: p.label }));
    for (const cp of config.custom_platforms ?? []) {
      if (cp.enabled && cp.upload.enabled) {
        base.push({ id: cp.id, label: cp.name });
      }
    }
    return base;
  }, [config.custom_platforms]);

  const toggleDirectPlatform = (platformId: string) => {
    const current = du.platforms ?? [];
    const next = current.includes(platformId)
      ? current.filter((p) => p !== platformId)
      : [...current, platformId];
    updateDirectUpload({ platforms: next });
  };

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

  const isProxyConnected = opsBackend.mode === 'cloudflare_proxy';
  const isGitHubConnected = useMemo(
    () => isProxyConnected || validateGitHubConnection(ghConn) === null,
    [ghConn, isProxyConnected],
  );
  const hasActiveRun = useMemo(
    () => runs.some((r) => ACTIVE_RUN_STATUSES.has(r.status)),
    [runs],
  );

  const previewLabel = urlCheck.videoId
    ? `YT · ${urlCheck.videoId}`
    : urlCheck.hostname
      ? urlCheck.hostname.replace(/^www\./, '')
      : 'Manual Clip';

  useEffect(() => {
    onPreviewLabelChange?.(previewLabel);
  }, [onPreviewLabelChange, previewLabel]);

  const refreshRuns = useCallback(
    async (
      connToUse: GitHubConnectionConfig,
      silent = false,
      proxyMode = false,
    ): Promise<ManualWorkflowRun[] | null> => {
      if (!proxyMode && validateGitHubConnection(connToUse) !== null) return null;
      if (silent && manualPendingRef.current) return null;
      const myConnGen = connGenRef.current;
      const seq = ++runsSeqRef.current;
      runsAbortRef.current?.abort();
      const controller = new AbortController();
      runsAbortRef.current = controller;
      if (!silent) {
        manualPendingRef.current = true;
        setRunsLoading(true);
      }
      try {
        const list = proxyMode
          ? await fetchOpsRuns('cloudflare_proxy', {
              workflow: 'manual-clip.yml',
              perPage: 5,
              signal: controller.signal,
            })
          : await fetchManualWorkflowRuns(connToUse, 5, controller.signal);
        if (!mountedRef.current || myConnGen !== connGenRef.current || seq !== runsSeqRef.current) {
          return null;
        }
        setRuns(list);
        setRunsError(null);
        return list;
      } catch (err) {
        if (
          (err instanceof DOMException && err.name === 'AbortError') ||
          !mountedRef.current ||
          myConnGen !== connGenRef.current ||
          seq !== runsSeqRef.current
        ) {
          return null;
        }
        const msg = err instanceof Error ? err.message : 'Unable to fetch workflow runs.';
        setRunsError(msg);
        return null;
      } finally {
        if (!silent && seq === runsSeqRef.current) {
          manualPendingRef.current = false;
          if (mountedRef.current) setRunsLoading(false);
        }
      }
    },
    [],
  );

  useEffect(() => {
    const controller = new AbortController();
    void detectOpsBackend(controller.signal).then((detected) => {
      if (!mountedRef.current) return;
      setOpsBackend(detected);
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!isGitHubConnected) return;
    const timer = window.setTimeout(() => {
      if (mountedRef.current) {
        void refreshRuns(ghConn, true, isProxyConnected);
      }
    }, 0);
    return () => {
      window.clearTimeout(timer);
      runsAbortRef.current?.abort();
    };
  }, [ghConn, isGitHubConnected, isProxyConnected, refreshRuns]);

  useEffect(() => {
    if (!isGitHubConnected || !hasActiveRun) return;
    const id = window.setInterval(() => {
      void refreshRuns(ghConn, true, isProxyConnected);
    }, 5000);
    return () => window.clearInterval(id);
  }, [ghConn, hasActiveRun, isGitHubConnected, isProxyConnected, refreshRuns]);

  const openGitHubModal = (originRect: ModalOriginRect | null = null) => {
    setDraftRepo(ghConn.repo);
    setDraftBranch(ghConn.branch || 'main');
    setDraftToken(ghConn.token);
    setShowToken(false);
    setGhModalError(null);
    setGhModalOrigin(originRect);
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
      setGhShakeSeq((s) => s + 1);
      return;
    }
    if (!saveGitHubConnection(next)) {
      setGhModalError('Unable to save GitHub connection in browser storage (check privacy mode or quota).');
      setGhShakeSeq((s) => s + 1);
      return;
    }
    connGenRef.current += 1;
    runsSeqRef.current += 1;
    runsAbortRef.current?.abort();
    if (followUpTimerRef.current !== null) {
      window.clearTimeout(followUpTimerRef.current);
      followUpTimerRef.current = null;
    }
    manualPendingRef.current = false;
    setRunsLoading(false);
    setRuns([]);
    setRunsError(null);
    setGhConn(next);
    setGhModalError(null);
    setGhModalOpen(false);
    onNotify?.('success', `Connected GitHub Cloud runner (${next.repo} @ ${next.branch}).`);
  };

  const handleDisconnectToken = () => {
    const { connection: cleared, persisted } = clearGitHubToken(
      draftRepo || ghConn.repo,
      draftBranch || ghConn.branch,
    );
    if (!persisted) {
      setGhModalError('Failed clearing stored PAT from browser localStorage.');
      onNotify?.('error', 'Failed clearing GitHub PAT from browser localStorage.');
      return;
    }
    connGenRef.current += 1;
    runsSeqRef.current += 1;
    runsAbortRef.current?.abort();
    if (followUpTimerRef.current !== null) {
      window.clearTimeout(followUpTimerRef.current);
      followUpTimerRef.current = null;
    }
    manualPendingRef.current = false;
    setRunsLoading(false);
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
      if (!mountedRef.current) return;
      if (text) {
        const trimmed = text.trim();
        setVideoUrl(trimmed);
        if (!validateManualVideoUrl(trimmed).valid) {
          setUrlShakeSeq((s) => s + 1);
        }
      }
    } catch {
      if (mountedRef.current) {
        onNotify?.('warning', 'Clipboard access unavailable; paste directly into the URL box.');
      }
    }
  };

  const handleCopyCli = async () => {
    if (!urlCheck.valid) {
      setUrlShakeSeq((s) => s + 1);
      onNotify?.('warning', 'Paste a valid http:// or https:// video URL first.');
      return;
    }
    try {
      await navigator.clipboard.writeText(cliCommand);
      if (!mountedRef.current) return;
      setCopiedCli(true);
      onNotify?.('success', 'Copied manual CLI command to clipboard.');
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => {
        if (mountedRef.current) setCopiedCli(false);
      }, 2000);
    } catch {
      if (!mountedRef.current) return;
      setShowCliPreview(true);
      onNotify?.('warning', 'Clipboard blocked; copy the CLI command from the preview box.');
    }
  };

  const handleGenerateCloud = async (originRect: ModalOriginRect | null = null) => {
    if (dispatchLockRef.current) return;
    if (!urlCheck.valid) {
      setUrlShakeSeq((s) => s + 1);
      onNotify?.('error', urlCheck.error || 'Enter a valid http:// or https:// video URL.');
      return;
    }
    if (!isGitHubConnected) {
      openGitHubModal(originRect);
      onNotify?.('warning', 'Connect your GitHub repository & Fine-Grained PAT to run in the cloud.');
      return;
    }
    dispatchLockRef.current = true;
    setDispatching(true);
    const dispatchConnGen = connGenRef.current;
    const priorTopRunId = runs[0]?.id ?? null;
    try {
      if (isProxyConnected) {
        await dispatchOpsWorkflow('cloudflare_proxy', 'manual-clip.yml', {
          video_url: urlCheck.normalizedUrl,
          max_clips: String(Math.min(500, Math.max(1, Math.round(maxClips || 1)))),
          min_duration: String(Math.min(600, Math.max(5, Math.round(minDuration || 25)))),
          max_duration: String(Math.min(600, Math.max(5, Math.round(maxDuration || 60)))),
          style_overrides_json: compactOverridesJson,
          upload_to_drive: uploadToDrive,
          auto_upload_youtube: autoUploadYouTube,
        });
      } else {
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
      }
      if (!mountedRef.current || dispatchConnGen !== connGenRef.current) return;
      const targetRepo = isProxyConnected ? opsBackend.repo : ghConn.repo;
      const targetBranch = isProxyConnected ? opsBackend.branch : ghConn.branch;
      onNotify?.(
        'success',
        `Dispatched manual-clip.yml on ${targetRepo} (${targetBranch}). Polling run status...`,
      );
      setTrackerOpen(true);
      if (followUpTimerRef.current !== null) window.clearTimeout(followUpTimerRef.current);

      const pollForNewRun = (attempt: number) => {
        if (!mountedRef.current || dispatchConnGen !== connGenRef.current) return;
        void refreshRuns(ghConn, attempt > 0, isProxyConnected).then((list) => {
          if (!mountedRef.current || dispatchConnGen !== connGenRef.current) return;
          const foundNew =
            Array.isArray(list) &&
            list.length > 0 &&
            (list[0].id !== priorTopRunId || list.some((r) => ACTIVE_RUN_STATUSES.has(r.status)));
          if (!foundNew && attempt < 7) {
            followUpTimerRef.current = window.setTimeout(() => pollForNewRun(attempt + 1), 2200);
          }
        });
      };
      followUpTimerRef.current = window.setTimeout(() => pollForNewRun(0), 1600);
    } catch (err) {
      if (!mountedRef.current) return;
      const msg = err instanceof Error ? err.message : 'Failed to dispatch workflow.';
      setRunsError(msg);
      onNotify?.('error', msg);
    } finally {
      dispatchLockRef.current = false;
      if (mountedRef.current) {
        setDispatching(false);
      }
    }
  };

  return (
    <div className="mx-auto flex min-h-0 w-full max-w-[1680px] flex-1 flex-col gap-4 lg:grid lg:grid-cols-[minmax(0,1fr)_344px] xl:grid-cols-[minmax(0,1fr)_364px] lg:items-stretch lg:gap-5 lg:overflow-hidden lg:px-3 lg:pt-2 lg:pb-1">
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
              <ShakeContainer shakeKey={urlShakeSeq} className="space-y-4">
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
                    <motion.button
                      type="button"
                      whileTap={!prefersReduced ? { scale: 0.88 } : undefined}
                      transition={TACTILE_PRESS_SPRING}
                      onClick={() => setVideoUrl('')}
                      aria-label="Clear video URL"
                      className="absolute top-1/2 right-3 inline-flex h-6 w-6 -translate-y-1/2 cursor-pointer items-center justify-center rounded-full text-muted-foreground hover:bg-background/70 hover:text-foreground"
                    >
                      <XCircle className="h-3.5 w-3.5" />
                    </motion.button>
                  )}
                </div>

                <TactileButton
                  type="button"
                  spotlight
                  onClick={handlePasteFromClipboard}
                  className="inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-full border border-border bg-accent px-4 py-2.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                >
                  <ClipboardPaste className="h-3.5 w-3.5" />
                  <span>Paste</span>
                </TactileButton>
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
              </ShakeContainer>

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

          {/* 2b. Direct Upload (No-Clipping Drive Sync) Card */}
          <StudioCard
            title="Direct Upload (No-Clipping Drive Sync)"
            description="Upload ready-made videos from a customizable Google Drive folder directly to enabled platforms with persistent anti-repeat history."
            badge={
              du.enabled
                ? `${du.drive_folder || 'CVideo'} · ${du.skip_clipping_pipeline ? 'Direct Only' : 'Hybrid'}`
                : 'Off'
            }
            rightSlot={
              <ToggleSwitch
                id="direct-upload-enabled"
                checked={du.enabled}
                onChange={(enabled) => updateDirectUpload({ enabled })}
                label="Enable Direct Upload"
              />
            }
          >
            <div className={`space-y-5 ${!du.enabled ? 'opacity-65' : ''}`}>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <FieldLabel
                    htmlFor="direct-upload-folder"
                    hint={`Drive: ${config.brand_name || 'ClipForge'} / ${du.drive_folder || 'CVideo'}`}
                  >
                    Google Drive Folder Name
                  </FieldLabel>
                  <div className="relative">
                    <FolderSync className="pointer-events-none absolute top-1/2 left-4 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
                    <input
                      id="direct-upload-folder"
                      data-testid="direct-upload-folder-input"
                      type="text"
                      value={du.drive_folder}
                      onChange={(e) => updateDirectUpload({ drive_folder: e.target.value })}
                      placeholder="CVideo"
                      className="w-full rounded-full border border-border bg-accent py-2 pr-4 pl-10 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                    />
                  </div>
                  <p className="mt-1.5 text-[11px] text-muted-foreground">
                    Anti-repeat history stored at{' '}
                    <code className="font-mono text-foreground">
                      {config.drive.state_folder_name || '_clipforge_state'}/
                      {du.history_filename || 'direct_upload_history.json'}
                    </code>
                  </p>
                </div>

                <div className="cf-recessed-surface flex flex-col justify-center rounded-2xl p-3.5">
                  <ToggleSwitch
                    id="direct-upload-skip-clipping"
                    checked={du.skip_clipping_pipeline}
                    onChange={(skip_clipping_pipeline) =>
                      updateDirectUpload({ skip_clipping_pipeline })
                    }
                    label="Direct-Upload Only (Skip Auto-Clipping)"
                    description="Make stage1-ingest exit cleanly so runner minutes aren't spent clipping."
                  />
                </div>
              </div>

              <div className="space-y-2 border-t border-border pt-4">
                <FieldLabel
                  hint={
                    du.platforms.length === 0
                      ? 'Inheriting global Schedule platforms'
                      : `${du.platforms.length} selected`
                  }
                >
                  Target Platforms
                </FieldLabel>
                <div className="flex flex-wrap gap-2">
                  <CircularSelectButton
                    selected={du.platforms.length === 0}
                    data-testid="direct-upload-platforms-inherit"
                    onClick={() => updateDirectUpload({ platforms: [] })}
                    className={`cursor-pointer rounded-full border px-3.5 py-1.5 text-xs font-medium transition-[border-color,box-shadow,color] duration-200 ${
                      du.platforms.length === 0
                        ? 'border-primary text-primary-foreground shadow-[0_0_16px_rgba(255,255,255,0.14)]'
                        : 'border-border bg-accent text-[var(--cf-text-secondary)] hover:border-[var(--cf-outline-strong)] hover:text-foreground'
                    }`}
                  >
                    Inherit Global ({config.schedule.platforms.join(', ') || 'none'})
                  </CircularSelectButton>
                  {availableDirectPlatforms.map((plat) => {
                    const selected = du.platforms.includes(plat.id);
                    return (
                      <CircularSelectButton
                        key={plat.id}
                        selected={selected}
                        data-testid={`direct-upload-platform-${plat.id}`}
                        onClick={() => toggleDirectPlatform(plat.id)}
                        className={`cursor-pointer rounded-full border px-3.5 py-1.5 text-xs font-medium transition-[border-color,box-shadow,color] duration-200 ${
                          selected
                            ? 'border-primary text-primary-foreground shadow-[0_0_16px_rgba(255,255,255,0.14)]'
                            : 'border-border bg-accent text-[var(--cf-text-secondary)] hover:border-[var(--cf-outline-strong)] hover:text-foreground'
                        }`}
                      >
                        {plat.label}
                      </CircularSelectButton>
                    );
                  })}
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 border-t border-border pt-4 sm:grid-cols-2">
                <div className="cf-recessed-surface rounded-2xl p-3.5">
                  <ToggleSwitch
                    id="direct-upload-delete-after"
                    checked={du.delete_after_upload}
                    onChange={(delete_after_upload) =>
                      updateDirectUpload({ delete_after_upload })
                    }
                    label="Auto-Delete from Drive After Upload"
                    description={
                      du.delete_after_upload
                        ? 'Deletes file from Drive once all target platforms succeed.'
                        : 'Keep in Drive (anti-repeat MD5/ID history prevents duplicates).'
                    }
                  />
                </div>

                <div className="cf-recessed-surface rounded-2xl p-3.5">
                  <ToggleSwitch
                    id="direct-upload-ai-metadata"
                    checked={du.use_ai_metadata}
                    onChange={(use_ai_metadata) => updateDirectUpload({ use_ai_metadata })}
                    label="AI Metadata Polish"
                    description="Enhance filename title & caption via UniversalLLMClient with safe fallback."
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 border-t border-border pt-4 sm:grid-cols-2">
                <div>
                  <FieldLabel htmlFor="direct-upload-title-tpl" hint="Supports {filename}">
                    Title Template
                  </FieldLabel>
                  <input
                    id="direct-upload-title-tpl"
                    type="text"
                    value={du.title_template}
                    onChange={(e) => updateDirectUpload({ title_template: e.target.value })}
                    placeholder="{filename}"
                    className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                  />
                </div>

                <SliderField
                  id="direct-upload-max-per-run"
                  label="Max Uploads per Run"
                  value={du.max_uploads_per_run}
                  min={1}
                  max={6}
                  step={1}
                  displayValue={`${du.max_uploads_per_run} / run`}
                  onChange={(val) =>
                    updateDirectUpload({
                      max_uploads_per_run: Math.max(1, Math.min(6, Math.round(val))),
                    })
                  }
                />
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <FieldLabel htmlFor="direct-upload-desc-tpl" hint="Optional caption prefix">
                    Description Template
                  </FieldLabel>
                  <input
                    id="direct-upload-desc-tpl"
                    type="text"
                    value={du.description_template}
                    onChange={(e) => updateDirectUpload({ description_template: e.target.value })}
                    placeholder="Watch till the end! {filename}"
                    className="w-full rounded-full border border-border bg-accent px-4 py-2 text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                  />
                </div>

                <div>
                  <FieldLabel htmlFor="direct-upload-hashtags" hint="Space or comma separated">
                    Default Hashtags
                  </FieldLabel>
                  <input
                    id="direct-upload-hashtags"
                    type="text"
                    value={displayHashtags}
                    onChange={(e) => {
                      const raw = e.target.value;
                      setHashtagsDraft(raw);
                      updateDirectUpload({
                        default_hashtags: normalizeCampaignHashtags(raw),
                      });
                    }}
                    onBlur={() => setHashtagsDraft(null)}
                    placeholder="#shorts #viral"
                    className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                  />
                </div>
              </div>

              <p className="text-[11px] text-muted-foreground">
                Export or download <code className="font-mono text-foreground">config.json</code> from the header and commit it to your private repository to apply Direct-Upload settings in scheduled runs.
              </p>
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
                initial={prefersReduced ? { opacity: 0 } : { opacity: 0, y: 6, filter: 'blur(4px)' }}
                animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
                exit={prefersReduced ? { opacity: 0 } : { opacity: 0, y: -6, filter: 'blur(3px)' }}
                transition={PANEL_TRANSITION}
              >
                {styleTab === 'subtitles' && <SubtitlesPanel config={config} onChange={onChange} />}
                {styleTab === 'facecam' && <FacecamPanel config={config} onChange={onChange} />}
                {styleTab === 'branding' && <BrandingPanel config={config} onChange={onChange} />}
              </motion.div>
            </AnimatePresence>
          </div>
        </div>
      </section>

      {/* Right Rail: Height-Adaptive 9:16 Preview (Desktop) + Compact Cloud Run & Collapsible Live Tracker */}
      <aside
        data-testid="manual-right-rail"
        className={`flex w-full shrink-0 flex-col gap-3 pb-6 lg:h-full lg:min-h-0 lg:gap-2 lg:pb-0 ${
          trackerOpen || showCliPreview ? 'cf-scroll lg:overflow-y-auto lg:pr-1' : 'lg:overflow-hidden'
        }`}
      >
        <div
          className={`hidden min-h-0 w-full flex-1 justify-center lg:flex ${
            trackerOpen || showCliPreview ? 'lg:min-h-[340px]' : ''
          }`}
        >
          <ShortsPreviewCanvas
            config={config}
            onChange={onChange}
            hideMusicBadge
            sourceLabelOverride={previewLabel}
          />
        </div>

        {/* Compact Cloud Run & Export Card */}
        <section
          data-testid="manual-cloud-card"
          className="cf-glass-panel shrink-0 rounded-[20px] p-3"
        >
          <div className="mb-2 flex items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2">
              <h2 className="truncate text-[13.5px] font-semibold tracking-[-0.01em] text-foreground">
                Cloud Run &amp; Export
              </h2>
              <span className="hidden items-center rounded-full border border-border bg-accent/80 px-2 py-0.5 font-mono text-[10px] font-medium text-foreground xl:inline-flex">
                {isProxyConnected
                  ? `CF Proxy · ${opsBackend.repo}`
                  : isGitHubConnected
                    ? ghConn.repo
                    : 'Local / CLI'}
              </span>
            </div>
            {!isProxyConnected && (
              <TactileButton
                type="button"
                data-testid="manual-github-connect-btn"
                spotlight
                onClick={(e) => openGitHubModal(captureOriginRect(e.currentTarget))}
                className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-full border border-border bg-accent px-2.5 py-1 text-[10.5px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
              >
                <KeyRound className="h-3 w-3" />
                <span>{isGitHubConnected ? 'GitHub Settings' : 'Connect GitHub'}</span>
              </TactileButton>
            )}
          </div>

          <div className="space-y-1.5">
            <TactileButton
              type="button"
              data-testid="manual-generate-cloud-btn"
              spotlight
              disabled={!urlCheck.valid || dispatching}
              onClick={(e) => void handleGenerateCloud(captureOriginRect(e.currentTarget))}
              style={urlCheck.valid ? { boxShadow: 'var(--cf-active-glow)' } : undefined}
              className={`inline-flex w-full items-center justify-center gap-1.5 rounded-full px-3.5 py-2 text-xs font-semibold transition-all ${
                urlCheck.valid && !dispatching
                  ? 'cursor-pointer bg-primary text-primary-foreground hover:opacity-90'
                  : 'cursor-not-allowed border border-border bg-accent text-muted-foreground opacity-60'
              }`}
            >
              {dispatching ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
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
            </TactileButton>

            <div className="flex items-center gap-1.5">
              <TactileButton
                type="button"
                data-testid="manual-copy-cli-btn"
                spotlight
                confirmed={copiedCli}
                onClick={() => void handleCopyCli()}
                className="inline-flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-full border border-border bg-accent/80 px-3 py-1.5 text-[11.5px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
              >
                <CopyConfirmIcon
                  confirmed={copiedCli}
                  idleIcon={<Copy className="h-3.5 w-3.5" />}
                  className="h-3.5 w-3.5"
                />
                <span>{copiedCli ? 'Copied CLI' : 'Copy CLI Command'}</span>
              </TactileButton>

              <TactileButton
                type="button"
                onClick={() => setShowCliPreview((s) => !s)}
                aria-label="Toggle CLI command preview"
                title="Inspect local CLI command"
                className="inline-flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-full border border-border bg-accent/80 text-muted-foreground transition-colors hover:border-[var(--cf-outline-strong)] hover:text-foreground"
              >
                <Terminal className="h-3.5 w-3.5" />
              </TactileButton>
            </div>

            <AnimatePresence initial={false}>
              {showCliPreview && (
                <motion.div
                  key="manual-cli-preview"
                  initial={prefersReduced ? { opacity: 0 } : { opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: 'auto' }}
                  exit={prefersReduced ? { opacity: 0 } : { opacity: 0, height: 0 }}
                  transition={SOFT_LAYOUT_SPRING}
                  className="overflow-hidden"
                >
                  <pre className="cf-recessed-surface cf-scroll max-h-24 overflow-x-auto rounded-xl p-2.5 font-mono text-[10px] leading-relaxed text-[var(--cf-text-secondary)]">
                    {cliCommand}
                  </pre>
                </motion.div>
              )}
            </AnimatePresence>

            <p className="truncate text-[10.5px] leading-[14px] text-muted-foreground">
              {isProxyConnected
                ? `Cloudflare Ops Proxy active (${opsBackend.repo} @ ${opsBackend.branch}).`
                : isGitHubConnected
                  ? `Dispatches manual-clip.yml on ${ghConn.repo} (${ghConn.branch}). Artifacts kept 3d.`
                  : 'No GitHub token needed for CLI. Connect Fine-Grained PAT for cloud runs.'}
            </p>
          </div>
        </section>

        {/* Collapsible Live Run Tracker Drawer */}
        <section
          data-testid="manual-tracker-card"
          className="cf-glass-panel shrink-0 rounded-[18px] px-3 py-2"
        >
          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              data-testid="manual-tracker-toggle"
              aria-expanded={trackerOpen}
              onClick={() => setTrackerOpen((o) => !o)}
              className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 text-left"
            >
              <span className="truncate text-[12.5px] font-semibold text-foreground">
                Live Run Tracker
              </span>
              <span className="inline-flex shrink-0 items-center rounded-full border border-border bg-accent/80 px-2 py-0.5 font-mono text-[10px] font-medium text-foreground">
                {hasActiveRun
                  ? 'Running'
                  : runs.length > 0
                    ? `${runs.length} recent`
                    : isGitHubConnected
                      ? 'Ready'
                      : 'Local'}
              </span>
              <motion.span
                animate={{ rotate: trackerOpen ? 180 : 0 }}
                transition={prefersReduced ? { duration: 0.01 } : TACTILE_PRESS_SPRING}
                className="ml-auto inline-flex shrink-0 items-center text-muted-foreground"
              >
                <ChevronDown className="h-3.5 w-3.5" />
              </motion.span>
            </button>

            {isGitHubConnected && (
              <motion.button
                type="button"
                data-testid="manual-refresh-runs-btn"
                whileTap={!prefersReduced ? { scale: 0.9 } : undefined}
                transition={TACTILE_PRESS_SPRING}
                onClick={() => {
                  setTrackerOpen(true);
                  void refreshRuns(ghConn, false, isProxyConnected);
                }}
                disabled={runsLoading}
                aria-label="Refresh workflow runs"
                className="inline-flex h-6 w-6 shrink-0 cursor-pointer items-center justify-center rounded-full border border-border bg-accent text-foreground transition-colors hover:border-[var(--cf-outline-strong)] disabled:opacity-50"
              >
                <RefreshCw className={`h-3 w-3 ${runsLoading ? 'animate-spin' : ''}`} />
              </motion.button>
            )}
          </div>

          <AnimatePresence initial={false}>
          {trackerOpen && (
            <motion.div
              key="manual-tracker-drawer"
              initial={prefersReduced ? { opacity: 0 } : { opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: 'auto' }}
              exit={prefersReduced ? { opacity: 0 } : { opacity: 0, height: 0 }}
              transition={SOFT_LAYOUT_SPRING}
              className="overflow-hidden"
            >
            <div className="mt-2 border-t border-border/60 pt-2">
              {!isGitHubConnected ? (
                <div className="cf-recessed-surface flex items-center gap-2 rounded-xl p-2.5 text-[11px] text-muted-foreground">
                  <Cloud className="h-3.5 w-3.5 shrink-0 text-foreground" />
                  <span>
                    Connect your private GitHub repo to track live runs and download clip artifacts here.
                  </span>
                </div>
              ) : runsError ? (
                <div className="cf-recessed-surface flex items-start gap-2 rounded-xl border-[var(--cf-outline-strong)]/40 p-2.5 text-[11px] text-foreground">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>{runsError}</span>
                </div>
              ) : runs.length === 0 ? (
                <div className="cf-recessed-surface rounded-xl p-2.5 text-[11px] text-muted-foreground">
                  {runsLoading
                    ? 'Loading recent manual-clip.yml runs...'
                    : 'No manual-clip.yml runs found yet for this repository.'}
                </div>
              ) : (
                <div
                  className="cf-scroll max-h-36 space-y-2 overflow-y-auto pr-0.5"
                  data-testid="manual-runs-list"
                >
                  {runs.map((run) => {
                    const badge = formatRunStatus(run);
                    return (
                      <div
                        key={run.id}
                        className="cf-recessed-surface flex items-center justify-between gap-2 rounded-xl px-3 py-2"
                      >
                        <div className="min-w-0 space-y-0.5">
                          <div className="flex items-center gap-1.5">
                            <span className="font-mono text-[10.5px] font-semibold text-foreground tabular-nums">
                              #{run.run_number || run.id}
                            </span>
                            <span
                              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-mono text-[9.5px] font-medium ${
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
                          <div className="truncate font-mono text-[9.5px] text-muted-foreground">
                            {run.head_branch} · {formatRunTimestamp(run.created_at)}
                          </div>
                        </div>

                        {run.html_url && (
                          <a
                            href={run.html_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex shrink-0 items-center gap-1 rounded-full border border-border bg-accent px-2 py-0.5 text-[10.5px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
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
            </div>
            </motion.div>
          )}
          </AnimatePresence>
        </section>
      </aside>

      {/* Client-Side GitHub Cloud Connection Modal */}
      <FrostedModal
        open={ghModalOpen}
        onClose={() => setGhModalOpen(false)}
        originRect={ghModalOrigin}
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
              <motion.button
                type="button"
                whileTap={!prefersReduced ? { scale: 0.9 } : undefined}
                transition={TACTILE_PRESS_SPRING}
                onClick={() => setShowToken((s) => !s)}
                aria-label={showToken ? 'Hide GitHub token' : 'Show GitHub token'}
                className="absolute top-1/2 right-2.5 inline-flex h-7 w-7 -translate-y-1/2 cursor-pointer items-center justify-center rounded-full text-muted-foreground hover:bg-background/60 hover:text-foreground"
              >
                <AnimatePresence mode="wait" initial={false}>
                  {showToken ? (
                    <motion.span
                      key="eye-off"
                      initial={prefersReduced ? { opacity: 0 } : { opacity: 0, scale: 0.7 }}
                      animate={{ opacity: 1, scale: 1 }}
                      exit={prefersReduced ? { opacity: 0 } : { opacity: 0, scale: 0.7 }}
                      transition={{ duration: 0.12 }}
                      className="inline-flex items-center justify-center"
                    >
                      <EyeOff className="h-3.5 w-3.5" />
                    </motion.span>
                  ) : (
                    <motion.span
                      key="eye-on"
                      initial={prefersReduced ? { opacity: 0 } : { opacity: 0, scale: 0.7 }}
                      animate={{ opacity: 1, scale: 1 }}
                      exit={prefersReduced ? { opacity: 0 } : { opacity: 0, scale: 0.7 }}
                      transition={{ duration: 0.12 }}
                      className="inline-flex items-center justify-center"
                    >
                      <Eye className="h-3.5 w-3.5" />
                    </motion.span>
                  )}
                </AnimatePresence>
              </motion.button>
            </div>
          </div>

          {ghModalError && (
            <ShakeContainer shakeKey={ghShakeSeq}>
              <div className="cf-recessed-surface flex items-center gap-2 rounded-2xl border-[var(--cf-outline-strong)]/40 px-3.5 py-2.5 text-xs text-foreground">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span>{ghModalError}</span>
              </div>
            </ShakeContainer>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-4">
            <TactileButton
              type="button"
              data-testid="gh-disconnect-btn"
              onClick={handleDisconnectToken}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3.5 py-2 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
            >
              {ghConn.token || draftToken ? (
                <Unplug className="h-3.5 w-3.5" />
              ) : (
                <Trash2 className="h-3.5 w-3.5" />
              )}
              <span>Disconnect / Clear Token</span>
            </TactileButton>

            <div className="flex items-center gap-2">
              <TactileButton
                type="button"
                onClick={() => setGhModalOpen(false)}
                className="cursor-pointer rounded-full border border-border bg-accent px-4 py-2 text-xs font-medium text-[var(--cf-text-secondary)] hover:text-foreground"
              >
                Cancel
              </TactileButton>
              <TactileButton
                type="button"
                data-testid="gh-save-btn"
                spotlight
                onClick={handleSaveGitHub}
                className="cursor-pointer rounded-full bg-primary px-5 py-2 text-xs font-semibold text-primary-foreground shadow-sm hover:opacity-90"
              >
                Save Connection
              </TactileButton>
            </div>
          </div>
        </div>
      </FrostedModal>
    </div>
  );
}
