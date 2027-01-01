import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  BarChart3,
  Bell,
  CalendarClock,
  CheckCircle2,
  Clock,
  Cloud,
  ExternalLink,
  Eye,
  EyeOff,
  GitBranch,
  KeyRound,
  Link2,
  Loader2,
  Play,
  Power,
  RefreshCw,
  RotateCcw,
  Scissors,
  ShieldCheck,
  SlidersHorizontal,
  Square,
  Trash2,
  Unplug,
  Upload,
} from 'lucide-react';
import type { AnalyticsDateRange } from '../../types/analytics';
import { DATE_RANGE_OPTIONS } from '../../utils/analyticsSnapshot';
import {
  clearGitHubToken,
  loadGitHubConnection,
  saveGitHubConnection,
  validateGitHubConnection,
  validateManualVideoUrl,
  type GitHubConnectionConfig,
} from '../../utils/manualClip';
import {
  OPS_WORKFLOW_SPECS,
  detectOpsBackend,
  dispatchOpsWorkflow,
  fetchOpsRuns,
  fetchOpsSchedules,
  fetchOpsWorkflows,
  formatIstTimestamp,
  formatRunDuration,
  istTimeToUtcCrons,
  performOpsRunAction,
  saveOpsSchedule,
  toggleOpsWorkflow,
  utcCronsToIstSchedule,
  utcCronsToNySchedule,
  type OpsBackendInfo,
  type OpsScheduleEntry,
  type OpsWorkflowFile,
  type OpsWorkflowRun,
  type OpsWorkflowState,
  type SchedulableWorkflowFile,
} from '../../utils/opsClient';
import {
  TACTILE_PRESS_SPRING,
  captureOriginRect,
  type ModalOriginRect,
} from '../../utils/motion';
import { ShakeContainer, TactileButton } from '../ui/MotionPrimitives';
import { SegmentedControl } from '../ui/SegmentedControl';
import {
  FieldLabel,
  FrostedModal,
  PanelHeader,
  StudioCard,
  ToggleSwitch,
} from '../ui/StudioControls';
import { StudioSelect } from '../ui/StudioSelect';

interface OperationsViewProps {
  onNotify?: (kind: 'success' | 'warning' | 'error', text: string) => void;
  onNavigateMode?: (mode: 'studio' | 'ops' | 'manual' | 'analytics') => void;
}

const ACTIVE_RUN_STATUSES = new Set(['queued', 'in_progress', 'waiting', 'requested', 'pending']);

const TOGGLED_WORKFLOW_FILES: readonly OpsWorkflowFile[] = [
  'edit-pipeline.yml',
  'upload-scheduler.yml',
  'analytics-sync.yml',
  'backlog-alert.yml',
];

const SCHEDULED_WORKFLOW_FILES: SchedulableWorkflowFile[] = [
  'edit-pipeline.yml',
  'upload-scheduler.yml',
  'analytics-sync.yml',
  'backlog-alert.yml',
  'sync-from-upstream.yml',
];

function getRunBadge(run: OpsWorkflowRun): {
  label: 'Queued' | 'In Progress' | 'Success' | 'Failed' | 'Cancelled';
  tone: 'active' | 'success' | 'error' | 'neutral';
} {
  if (run.status === 'completed') {
    if (run.conclusion === 'success') return { label: 'Success', tone: 'success' };
    if (run.conclusion === 'cancelled') return { label: 'Cancelled', tone: 'neutral' };
    return { label: 'Failed', tone: 'error' };
  }
  if (run.status === 'in_progress') return { label: 'In Progress', tone: 'active' };
  return { label: 'Queued', tone: 'active' };
}

export function OperationsView({ onNotify, onNavigateMode }: OperationsViewProps) {
  const prefersReduced = useReducedMotion();

  const [ghConn, setGhConn] = useState<GitHubConnectionConfig>(loadGitHubConnection);
  const [backend, setBackend] = useState<OpsBackendInfo>(() => ({
    mode: validateGitHubConnection(loadGitHubConnection()) === null ? 'client_pat' : 'disconnected',
    repo: loadGitHubConnection().repo.trim(),
    branch: loadGitHubConnection().branch.trim() || 'main',
    proxyAvailable: false,
  }));
  const [backendChecked, setBackendChecked] = useState(false);

  // Connection modal state (used when proxy is not configured)
  const [ghModalOpen, setGhModalOpen] = useState(false);
  const [ghModalOrigin, setGhModalOrigin] = useState<ModalOriginRect | null>(null);
  const [draftRepo, setDraftRepo] = useState('');
  const [draftBranch, setDraftBranch] = useState('main');
  const [draftToken, setDraftToken] = useState('');
  const [showToken, setShowToken] = useState(false);
  const [ghModalError, setGhModalError] = useState<string | null>(null);
  const [ghShakeSeq, setGhShakeSeq] = useState(0);

  // Action card controls
  const [editDryRun, setEditDryRun] = useState(false);
  const [editForceWindow, setEditForceWindow] = useState(true);
  const [uploadMode, setUploadMode] = useState<'slot' | 'day'>('slot');
  const [uploadDryRun, setUploadDryRun] = useState(true);
  const [uploadForceWindow, setUploadForceWindow] = useState(true);
  const [analyticsRange, setAnalyticsRange] = useState<AnalyticsDateRange>('28d');
  const [manualUrl, setManualUrl] = useState('');
  const [manualMaxClips, setManualMaxClips] = useState(3);
  const [manualUploadDrive, setManualUploadDrive] = useState(true);
  const [backlogDryRun, setBacklogDryRun] = useState(true);
  const [upstreamRepo, setUpstreamRepo] = useState('bhavyavyas6554w2-netizen/ClipForge');

  const [dispatchingWorkflow, setDispatchingWorkflow] = useState<OpsWorkflowFile | null>(null);

  // Live workflows, runs, schedules
  const [workflows, setWorkflows] = useState<OpsWorkflowState[]>([]);
  const [togglingWorkflow, setTogglingWorkflow] = useState<string | null>(null);

  const [runs, setRuns] = useState<OpsWorkflowRun[]>([]);
  const [runFilter, setRunFilter] = useState<OpsWorkflowFile | ''>('');
  const [runsLoading, setRunsLoading] = useState(false);
  const [runsError, setRunsError] = useState<string | null>(null);
  const [runActionId, setRunActionId] = useState<number | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const [schedules, setSchedules] = useState<OpsScheduleEntry[]>([]);
  const [schedulesLoading, setSchedulesLoading] = useState(false);
  const [istDrafts, setIstDrafts] = useState<Record<string, string>>({});
  const [savingScheduleWf, setSavingScheduleWf] = useState<string | null>(null);

  const mountedRef = useRef(true);
  const loadSeqRef = useRef(0);
  const activeAbortRef = useRef<AbortController | null>(null);
  const followUpTimerRef = useRef<number | null>(null);

  const manualUrlCheck = useMemo(() => validateManualVideoUrl(manualUrl), [manualUrl]);
  const isConnected = backend.mode === 'cloudflare_proxy' || backend.mode === 'client_pat';
  const hasActiveRun = useMemo(
    () => runs.some((r) => ACTIVE_RUN_STATUSES.has(r.status)),
    [runs],
  );

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      activeAbortRef.current?.abort();
      if (followUpTimerRef.current !== null) window.clearTimeout(followUpTimerRef.current);
    };
  }, []);

  const refreshRunsOnly = useCallback(
    async (targetBackend: OpsBackendInfo, conn: GitHubConnectionConfig, filterWf: OpsWorkflowFile | '', silent = false) => {
      if (targetBackend.mode === 'disconnected') return;
      if (!silent) setRunsLoading(true);
      try {
        const nextRuns = await fetchOpsRuns(targetBackend.mode, {
          workflow: filterWf,
          perPage: 25,
          conn,
        });
        if (!mountedRef.current) return;
        setRuns(nextRuns);
        setRunsError(null);
      } catch (err) {
        if (!mountedRef.current) return;
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setRunsError(err instanceof Error ? err.message : 'Unable to fetch workflow runs.');
      } finally {
        if (!silent && mountedRef.current) setRunsLoading(false);
      }
    },
    [],
  );

  const refreshAll = useCallback(
    async (targetBackend: OpsBackendInfo, conn: GitHubConnectionConfig, filterWf: OpsWorkflowFile | '') => {
      if (targetBackend.mode === 'disconnected') {
        setWorkflows([]);
        setRuns([]);
        setSchedules([]);
        setRunsError(null);
        return;
      }

      const seq = ++loadSeqRef.current;
      activeAbortRef.current?.abort();
      const controller = new AbortController();
      activeAbortRef.current = controller;

      setRunsLoading(true);
      setSchedulesLoading(true);

      const [wfRes, runsRes, schedRes] = await Promise.allSettled([
        fetchOpsWorkflows(targetBackend.mode, conn, controller.signal),
        fetchOpsRuns(targetBackend.mode, {
          workflow: filterWf,
          perPage: 25,
          conn,
          signal: controller.signal,
        }),
        fetchOpsSchedules(targetBackend.mode, SCHEDULED_WORKFLOW_FILES, conn, controller.signal),
      ]);

      if (!mountedRef.current || seq !== loadSeqRef.current) return;

      if (wfRes.status === 'fulfilled') {
        setWorkflows(wfRes.value);
      }

      if (runsRes.status === 'fulfilled') {
        setRuns(runsRes.value);
        setRunsError(null);
      } else if (!(runsRes.reason instanceof DOMException && runsRes.reason.name === 'AbortError')) {
        setRunsError(
          runsRes.reason instanceof Error ? runsRes.reason.message : 'Unable to load workflow runs.',
        );
      }

      if (schedRes.status === 'fulfilled') {
        setSchedules(schedRes.value);
        setIstDrafts((prev) => {
          const next = { ...prev };
          for (const entry of schedRes.value) {
            const parsed = utcCronsToIstSchedule(entry.crons);
            const spec = OPS_WORKFLOW_SPECS.find((s) => s.filename === entry.workflow);
            if (!next[entry.workflow]) {
              next[entry.workflow] = parsed.istTime ?? spec?.defaultIstTime ?? '05:00';
            }
          }
          return next;
        });
      }

      setRunsLoading(false);
      setSchedulesLoading(false);
    },
    [],
  );

  // Detect Cloudflare proxy vs client-side PAT on mount
  useEffect(() => {
    const controller = new AbortController();
    void detectOpsBackend(controller.signal).then((detected) => {
      if (!mountedRef.current) return;
      setBackend(detected);
      setBackendChecked(true);
      if (detected.mode !== 'disconnected') {
        void refreshAll(detected, loadGitHubConnection(), '');
      }
    });
    return () => controller.abort();
  }, [refreshAll]);

  // Auto-poll every 5s while any run is queued/in_progress
  useEffect(() => {
    if (!isConnected || !hasActiveRun) return;
    const pollId = window.setInterval(() => {
      setNowMs(Date.now());
      void refreshRunsOnly(backend, ghConn, runFilter, true);
    }, 5000);
    return () => window.clearInterval(pollId);
  }, [backend, ghConn, hasActiveRun, isConnected, refreshRunsOnly, runFilter]);

  // Live duration tick while active runs exist
  useEffect(() => {
    if (!hasActiveRun) return;
    const tickId = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(tickId);
  }, [hasActiveRun]);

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
      setGhModalError('Unable to save GitHub connection in browser storage.');
      setGhShakeSeq((s) => s + 1);
      return;
    }
    setGhConn(next);
    const nextBackend: OpsBackendInfo = {
      mode: 'client_pat',
      repo: next.repo,
      branch: next.branch,
      proxyAvailable: backend.proxyAvailable,
    };
    setBackend(nextBackend);
    setGhModalOpen(false);
    onNotify?.('success', `Connected GitHub Operations (${next.repo} @ ${next.branch}).`);
    void refreshAll(nextBackend, next, runFilter);
  };

  const handleDisconnectToken = () => {
    const { connection: cleared, persisted } = clearGitHubToken(
      draftRepo || ghConn.repo,
      draftBranch || ghConn.branch,
    );
    if (!persisted) {
      setGhModalError('Failed clearing stored PAT from localStorage.');
      return;
    }
    setGhConn(cleared);
    setDraftToken('');
    if (!backend.proxyAvailable) {
      setBackend({
        mode: 'disconnected',
        repo: cleared.repo,
        branch: cleared.branch,
        proxyAvailable: false,
      });
      setWorkflows([]);
      setRuns([]);
      setSchedules([]);
    }
    onNotify?.('warning', 'GitHub PAT cleared from browser localStorage.');
  };

  const handleDispatch = async (
    workflow: OpsWorkflowFile,
    inputs: Record<string, string | boolean>,
    label: string,
    originRect?: ModalOriginRect | null,
  ) => {
    if (!isConnected) {
      openGitHubModal(originRect ?? null);
      onNotify?.('warning', 'Connect your private GitHub repository first.');
      return;
    }
    if (dispatchingWorkflow) return;
    setDispatchingWorkflow(workflow);
    const priorTopId = runs[0]?.id ?? null;
    try {
      await dispatchOpsWorkflow(backend.mode, workflow, inputs, ghConn);
      if (!mountedRef.current) return;
      onNotify?.('success', `Triggered ${label} (${workflow}). Monitoring run status...`);
      if (followUpTimerRef.current !== null) window.clearTimeout(followUpTimerRef.current);

      const pollAfterDispatch = (attempt: number) => {
        if (!mountedRef.current) return;
        void fetchOpsRuns(backend.mode, {
          workflow: runFilter,
          perPage: 25,
          conn: ghConn,
        })
          .then((list) => {
            if (!mountedRef.current) return;
            setRuns(list);
            setRunsError(null);
            const sawNew =
              list.length > 0 &&
              (list[0].id !== priorTopId || list.some((r) => ACTIVE_RUN_STATUSES.has(r.status)));
            if (!sawNew && attempt < 6) {
              followUpTimerRef.current = window.setTimeout(() => pollAfterDispatch(attempt + 1), 2200);
            }
          })
          .catch(() => {
            // silent retry fallback
          });
      };
      followUpTimerRef.current = window.setTimeout(() => pollAfterDispatch(0), 1600);
    } catch (err) {
      if (!mountedRef.current) return;
      onNotify?.('error', err instanceof Error ? err.message : `Failed to trigger ${workflow}.`);
    } finally {
      if (mountedRef.current) setDispatchingWorkflow(null);
    }
  };

  const handleToggleWorkflow = async (wfFile: OpsWorkflowFile, currentlyActive: boolean) => {
    if (!isConnected || togglingWorkflow) return;
    const action = currentlyActive ? 'disable' : 'enable';
    setTogglingWorkflow(wfFile);
    try {
      await toggleOpsWorkflow(backend.mode, wfFile, action, ghConn);
      if (!mountedRef.current) return;
      setWorkflows((prev) =>
        prev.map((w) =>
          w.filename === wfFile
            ? { ...w, state: action === 'enable' ? 'active' : 'disabled_manually' }
            : w,
        ),
      );
      onNotify?.(
        'success',
        `${action === 'enable' ? 'Enabled' : 'Disabled'} scheduled workflow ${wfFile}.`,
      );
    } catch (err) {
      if (!mountedRef.current) return;
      onNotify?.(
        'error',
        err instanceof Error ? err.message : `Failed to ${action} ${wfFile}.`,
      );
    } finally {
      if (mountedRef.current) setTogglingWorkflow(null);
    }
  };

  const handleRunAction = async (runId: number, action: 'cancel' | 'rerun-failed-jobs') => {
    if (!isConnected || runActionId !== null) return;
    setRunActionId(runId);
    try {
      await performOpsRunAction(backend.mode, runId, action, ghConn);
      if (!mountedRef.current) return;
      onNotify?.(
        'success',
        action === 'cancel'
          ? `Requested cancellation for run #${runId}.`
          : `Requested re-run of failed jobs for run #${runId}.`,
      );
      window.setTimeout(() => {
        if (mountedRef.current) {
          void refreshRunsOnly(backend, ghConn, runFilter, true);
        }
      }, 1500);
    } catch (err) {
      if (!mountedRef.current) return;
      onNotify?.(
        'error',
        err instanceof Error ? err.message : `Failed to ${action} run #${runId}.`,
      );
    } finally {
      if (mountedRef.current) setRunActionId(null);
    }
  };

  const handleSaveSchedule = async (
    wfFile: SchedulableWorkflowFile,
    crons: string[],
    istSummary: string,
  ) => {
    if (!isConnected || savingScheduleWf) return;
    setSavingScheduleWf(wfFile);
    try {
      const saved = await saveOpsSchedule(backend.mode, wfFile, crons, ghConn);
      if (!mountedRef.current) return;
      setSchedules((prev) =>
        prev.map((s) =>
          s.workflow === wfFile
            ? { ...s, crons: saved.crons, sha: saved.sha, error: null }
            : s,
        ),
      );
      onNotify?.(
        'success',
        `Updated ${wfFile} schedule to ${istSummary} (UTC cron: ${saved.crons.join(' | ')}).`,
      );
    } catch (err) {
      if (!mountedRef.current) return;
      onNotify?.(
        'error',
        err instanceof Error ? err.message : `Failed to update schedule for ${wfFile}.`,
      );
    } finally {
      if (mountedRef.current) setSavingScheduleWf(null);
    }
  };

  const workflowByFile = useMemo(() => {
    const map = new Map<string, OpsWorkflowState>();
    for (const w of workflows) {
      map.set(w.filename, w);
    }
    return map;
  }, [workflows]);

  const scheduleByFile = useMemo(() => {
    const map = new Map<string, OpsScheduleEntry>();
    for (const s of schedules) {
      map.set(s.workflow, s);
    }
    return map;
  }, [schedules]);

  const filteredRuns = useMemo(() => {
    if (!runFilter) return runs;
    return runs.filter((r) => r.workflow_file === runFilter);
  }, [runFilter, runs]);

  return (
    <div className="space-y-5" data-testid="operations-control-center">
      <PanelHeader
        title="Operations Control Center"
        description="Run pipelines, monitor live IST logs, toggle scheduled workflows, and update UTC crons directly from Cloudflare."
        rightSlot={
          <div className="flex flex-wrap items-center gap-2">
            <span
              data-testid="ops-connection-badge"
              className="inline-flex items-center gap-1.5 rounded-full border border-border bg-accent/80 px-3 py-1 font-mono text-[11px] font-medium text-foreground"
            >
              {backend.mode === 'cloudflare_proxy' ? (
                <>
                  <ShieldCheck className="h-3.5 w-3.5" />
                  <span>CF Proxy · {backend.repo}</span>
                </>
              ) : backend.mode === 'client_pat' ? (
                <>
                  <Cloud className="h-3.5 w-3.5" />
                  <span>PAT · {backend.repo}</span>
                </>
              ) : (
                <>
                  <Unplug className="h-3.5 w-3.5 text-muted-foreground" />
                  <span>Not Connected</span>
                </>
              )}
            </span>

            {backend.mode !== 'cloudflare_proxy' && (
              <TactileButton
                type="button"
                data-testid="ops-connect-github-btn"
                spotlight
                onClick={(e) => openGitHubModal(captureOriginRect(e.currentTarget))}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
              >
                <KeyRound className="h-3.5 w-3.5" />
                <span>{backend.mode === 'client_pat' ? 'GitHub Settings' : 'Connect GitHub'}</span>
              </TactileButton>
            )}

            {isConnected && (
              <TactileButton
                type="button"
                data-testid="ops-refresh-all-btn"
                spotlight
                disabled={runsLoading || schedulesLoading}
                onClick={() => void refreshAll(backend, ghConn, runFilter)}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-primary px-3.5 py-1.5 text-xs font-semibold text-primary-foreground shadow-sm transition-opacity hover:opacity-90 disabled:opacity-60"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${runsLoading ? 'animate-spin' : ''}`} />
                <span>{hasActiveRun ? 'Polling (5s)' : 'Refresh'}</span>
              </TactileButton>
            )}
          </div>
        }
      />

      {/* Connection Setup Callout when Disconnected */}
      {backendChecked && !isConnected && (
        <div
          data-testid="ops-disconnected-banner"
          className="cf-glass-panel flex flex-wrap items-center justify-between gap-4 rounded-[24px] border-[var(--cf-outline-strong)]/50 p-5"
        >
          <div className="min-w-0 max-w-2xl space-y-1">
            <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <ShieldCheck className="h-4 w-4 shrink-0" />
              <span>Connect Your Private ClipForge Repository</span>
            </div>
            <p className="text-xs leading-relaxed text-muted-foreground">
              Either configure server-side Cloudflare Pages env vars (<code className="font-mono text-foreground">CF_GITHUB_TOKEN</code>,{' '}
              <code className="font-mono text-foreground">CF_GITHUB_OWNER</code>,{' '}
              <code className="font-mono text-foreground">CF_GITHUB_REPO</code>) for zero-browser-token access, or connect your Fine-Grained PAT locally with{' '}
              <strong className="text-foreground">Actions: Read &amp; write</strong> +{' '}
              <strong className="text-foreground">Contents: Read &amp; write</strong>.
            </p>
          </div>
          <TactileButton
            type="button"
            spotlight
            onClick={(e) => openGitHubModal(captureOriginRect(e.currentTarget))}
            style={{ boxShadow: 'var(--cf-active-glow)' }}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground hover:opacity-90"
          >
            <KeyRound className="h-3.5 w-3.5" />
            <span>Connect GitHub PAT</span>
          </TactileButton>
        </div>
      )}

      {/* 1. 1-Click Action Cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {/* Card 1: Daily Edit Window */}
        <StudioCard
          title="Daily Edit Window"
          badge="edit-pipeline.yml"
          description="Scan 8 channels, extract top moments to Aclips/, and render 9:16 shorts."
          rightSlot={<SlidersHorizontal className="h-4 w-4 text-muted-foreground" />}
        >
          <div className="space-y-4">
            <div className="cf-recessed-surface space-y-3 rounded-2xl p-3.5">
              <ToggleSwitch
                id="ops-edit-dry-run"
                checked={editDryRun}
                onChange={setEditDryRun}
                label="Dry Run (dry_run)"
                description="Scan only without downloading, editing, or uploading."
              />
              <div className="border-t border-border/60 pt-3">
                <ToggleSwitch
                  id="ops-edit-force-window"
                  checked={editForceWindow}
                  onChange={setEditForceWindow}
                  label="Force Window (force_window)"
                  description="Bypass the 17:00 NY start window time check."
                />
              </div>
            </div>
            <TactileButton
              type="button"
              data-testid="ops-dispatch-edit-btn"
              spotlight
              disabled={dispatchingWorkflow !== null}
              onClick={(e) =>
                void handleDispatch(
                  'edit-pipeline.yml',
                  { dry_run: editDryRun, force_window: editForceWindow },
                  'Daily Edit Window',
                  captureOriginRect(e.currentTarget),
                )
              }
              style={{ boxShadow: 'var(--cf-active-glow)' }}
              className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-full bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
            >
              {dispatchingWorkflow === 'edit-pipeline.yml' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              <span>
                {dispatchingWorkflow === 'edit-pipeline.yml'
                  ? 'Dispatching...'
                  : editDryRun
                    ? 'Run Edit Window (Dry Run)'
                    : 'Run Daily Edit Window'}
              </span>
            </TactileButton>
          </div>
        </StudioCard>

        {/* Card 2: Upload Scheduler */}
        <StudioCard
          title="Upload Scheduler"
          badge="upload-scheduler.yml"
          description="Publish 50/50 split from Cclips/ and Pclips/ across configured platforms."
          rightSlot={<Upload className="h-4 w-4 text-muted-foreground" />}
        >
          <div className="space-y-4">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-muted-foreground">Execution Mode</span>
              <SegmentedControl<'slot' | 'day'>
                aria-label="Upload scheduler mode"
                size="sm"
                value={uploadMode}
                onChange={setUploadMode}
                options={[
                  { value: 'slot', label: 'Single Slot' },
                  { value: 'day', label: 'Full Day (6)' },
                ]}
              />
            </div>

            <div className="cf-recessed-surface space-y-3 rounded-2xl p-3.5">
              <ToggleSwitch
                id="ops-upload-dry-run"
                checked={uploadDryRun}
                onChange={setUploadDryRun}
                label="Dry Run (dry_run)"
                description="Simulate uploads without calling YouTube/IG/FB APIs."
              />
              <div className="border-t border-border/60 pt-3">
                <ToggleSwitch
                  id="ops-upload-force-window"
                  checked={uploadForceWindow}
                  onChange={setUploadForceWindow}
                  label="Force Window (force_window)"
                  description="Bypass the 07:00 upload start window check."
                />
              </div>
            </div>

            <TactileButton
              type="button"
              data-testid="ops-dispatch-upload-btn"
              spotlight
              disabled={dispatchingWorkflow !== null}
              onClick={(e) =>
                void handleDispatch(
                  'upload-scheduler.yml',
                  {
                    mode: uploadMode,
                    dry_run: uploadDryRun,
                    force_window: uploadForceWindow,
                  },
                  `Upload Scheduler (${uploadMode})`,
                  captureOriginRect(e.currentTarget),
                )
              }
              style={{ boxShadow: 'var(--cf-active-glow)' }}
              className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-full bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
            >
              {dispatchingWorkflow === 'upload-scheduler.yml' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Upload className="h-3.5 w-3.5" />
              )}
              <span>
                {dispatchingWorkflow === 'upload-scheduler.yml'
                  ? 'Dispatching...'
                  : `Run Upload (${uploadMode === 'day' ? '6-Clip Batch' : '1 Slot'}${uploadDryRun ? ' · Dry' : ''})`}
              </span>
            </TactileButton>
          </div>
        </StudioCard>

        {/* Card 3: Analytics Sync */}
        <StudioCard
          title="Analytics Sync"
          badge="analytics-sync.yml"
          description="Refresh live YouTube, Instagram, and Facebook telemetry into analytics-data."
          rightSlot={<BarChart3 className="h-4 w-4 text-muted-foreground" />}
        >
          <div className="flex h-full flex-col justify-between space-y-4">
            <div className="cf-recessed-surface space-y-3 rounded-2xl p-3.5">
              <div>
                <FieldLabel htmlFor="ops-analytics-range" hint="Workflow input: range">
                  Reporting Window
                </FieldLabel>
                <StudioSelect<AnalyticsDateRange>
                  id="ops-analytics-range"
                  aria-label="Analytics reporting window"
                  value={analyticsRange}
                  onChange={setAnalyticsRange}
                  options={DATE_RANGE_OPTIONS.map((opt) => ({
                    value: opt.value,
                    label: opt.label,
                  }))}
                />
              </div>
              <p className="text-[11px] leading-relaxed text-muted-foreground">
                Publishes <code className="font-mono text-foreground">analytics_snapshot.json</code> to{' '}
                <code className="font-mono text-foreground">analytics-data</code> branch &amp; Drive state.
              </p>
            </div>

            <div className="flex items-center gap-2">
              <TactileButton
                type="button"
                data-testid="ops-dispatch-analytics-btn"
                spotlight
                disabled={dispatchingWorkflow !== null}
                onClick={(e) =>
                  void handleDispatch(
                    'analytics-sync.yml',
                    { range: analyticsRange },
                    `Analytics Sync (${analyticsRange})`,
                    captureOriginRect(e.currentTarget),
                  )
                }
                style={{ boxShadow: 'var(--cf-active-glow)' }}
                className="inline-flex flex-1 cursor-pointer items-center justify-center gap-2 rounded-full bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
              >
                {dispatchingWorkflow === 'analytics-sync.yml' ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <RefreshCw className="h-3.5 w-3.5" />
                )}
                <span>Sync Analytics ({analyticsRange})</span>
              </TactileButton>

              {onNavigateMode && (
                <TactileButton
                  type="button"
                  onClick={() => onNavigateMode('analytics')}
                  title="Open Analytics Dashboard"
                  className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-full border border-border bg-accent px-3 py-2 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                >
                  <span>View</span>
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </TactileButton>
              )}
            </div>
          </div>
        </StudioCard>

        {/* Card 4: Manual Single-Video Clip */}
        <StudioCard
          title="Manual Single-Video Clip"
          badge="manual-clip.yml"
          description="Quick-clip any YouTube/video URL or jump to Manual Studio for style overrides."
          rightSlot={<Scissors className="h-4 w-4 text-muted-foreground" />}
        >
          <div className="space-y-3.5">
            <div className="relative">
              <Link2 className="pointer-events-none absolute top-1/2 left-3.5 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
              <input
                type="url"
                data-testid="ops-manual-url-input"
                value={manualUrl}
                onChange={(e) => setManualUrl(e.target.value)}
                placeholder="https://www.youtube.com/watch?v=..."
                aria-label="Manual clip video URL"
                className="w-full rounded-full border border-border bg-accent py-2 pr-3.5 pl-9 text-xs text-foreground placeholder:text-muted-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>

            {manualUrlCheck.error && (
              <p className="text-[11px] text-foreground">
                <AlertTriangle className="mr-1 inline h-3 w-3" />
                {manualUrlCheck.error}
              </p>
            )}

            <div className="cf-recessed-surface flex flex-wrap items-center justify-between gap-3 rounded-2xl p-3">
              <div className="flex items-center gap-2">
                <label htmlFor="ops-manual-max-clips" className="text-[11.5px] font-medium text-muted-foreground">
                  Max Clips
                </label>
                <input
                  id="ops-manual-max-clips"
                  type="number"
                  min={1}
                  max={10}
                  value={manualMaxClips}
                  onChange={(e) =>
                    setManualMaxClips(Math.min(10, Math.max(1, Number(e.target.value) || 3)))
                  }
                  className="w-14 rounded-full border border-border bg-accent px-2.5 py-1 text-center font-mono text-xs text-foreground outline-none"
                />
              </div>
              <ToggleSwitch
                id="ops-manual-drive"
                checked={manualUploadDrive}
                onChange={setManualUploadDrive}
                label="Drive Cclips/"
              />
            </div>

            <div className="flex items-center gap-2">
              <TactileButton
                type="button"
                data-testid="ops-dispatch-manual-btn"
                spotlight
                disabled={!manualUrlCheck.valid || dispatchingWorkflow !== null}
                onClick={(e) =>
                  void handleDispatch(
                    'manual-clip.yml',
                    {
                      video_url: manualUrlCheck.normalizedUrl,
                      max_clips: String(manualMaxClips),
                      min_duration: '25',
                      max_duration: '60',
                      style_overrides_json: '',
                      upload_to_drive: manualUploadDrive,
                      auto_upload_youtube: false,
                    },
                    'Manual Single-Video Clip',
                    captureOriginRect(e.currentTarget),
                  )
                }
                style={manualUrlCheck.valid ? { boxShadow: 'var(--cf-active-glow)' } : undefined}
                className={`inline-flex flex-1 items-center justify-center gap-1.5 rounded-full px-3.5 py-2 text-xs font-semibold transition-all ${
                  manualUrlCheck.valid && dispatchingWorkflow === null
                    ? 'cursor-pointer bg-primary text-primary-foreground hover:opacity-90'
                    : 'cursor-not-allowed border border-border bg-accent text-muted-foreground opacity-60'
                }`}
              >
                {dispatchingWorkflow === 'manual-clip.yml' ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Play className="h-3.5 w-3.5" />
                )}
                <span>Clip URL</span>
              </TactileButton>

              {onNavigateMode && (
                <TactileButton
                  type="button"
                  onClick={() => onNavigateMode('manual')}
                  className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-full border border-border bg-accent px-3 py-2 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                >
                  <span>Full Studio</span>
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </TactileButton>
              )}
            </div>
          </div>
        </StudioCard>

        {/* Card 5: 7-Day Backlog Alert */}
        <StudioCard
          title="7-Day Backlog Alert"
          badge="backlog-alert.yml"
          description="Scan Pclips/ for clips waiting >= 7 days and send Gmail SMTP warning."
          rightSlot={<Bell className="h-4 w-4 text-muted-foreground" />}
        >
          <div className="flex h-full flex-col justify-between space-y-4">
            <div className="cf-recessed-surface rounded-2xl p-3.5">
              <ToggleSwitch
                id="ops-backlog-dry-run"
                checked={backlogDryRun}
                onChange={setBacklogDryRun}
                label="Dry Run (dry_run)"
                description="Inspect backlog aging without sending an email alert."
              />
            </div>

            <TactileButton
              type="button"
              data-testid="ops-dispatch-backlog-btn"
              spotlight
              disabled={dispatchingWorkflow !== null}
              onClick={(e) =>
                void handleDispatch(
                  'backlog-alert.yml',
                  { dry_run: backlogDryRun, force_window: true },
                  '7-Day Backlog Alert',
                  captureOriginRect(e.currentTarget),
                )
              }
              className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-full border border-[var(--cf-outline-strong)] bg-accent px-4 py-2 text-xs font-semibold text-foreground transition-colors hover:bg-primary hover:text-primary-foreground disabled:opacity-50"
            >
              {dispatchingWorkflow === 'backlog-alert.yml' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Bell className="h-3.5 w-3.5" />
              )}
              <span>
                {backlogDryRun ? 'Check Backlog (Dry Run)' : 'Check Backlog & Alert'}
              </span>
            </TactileButton>
          </div>
        </StudioCard>

        {/* Card 6: Sync Updates from Upstream */}
        <StudioCard
          title="Sync Updates from Upstream"
          badge="sync-from-upstream.yml"
          description="Pull core ClipForge code updates and merge new config defaults safely."
          rightSlot={<GitBranch className="h-4 w-4 text-muted-foreground" />}
        >
          <div className="flex h-full flex-col justify-between space-y-4">
            <div>
              <FieldLabel htmlFor="ops-upstream-repo" hint="owner/repo">
                Upstream Repository
              </FieldLabel>
              <input
                id="ops-upstream-repo"
                type="text"
                value={upstreamRepo}
                onChange={(e) => setUpstreamRepo(e.target.value)}
                placeholder="bhavyavyas6554w2-netizen/ClipForge"
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>

            <TactileButton
              type="button"
              data-testid="ops-dispatch-sync-btn"
              spotlight
              disabled={dispatchingWorkflow !== null}
              onClick={(e) =>
                void handleDispatch(
                  'sync-from-upstream.yml',
                  {
                    upstream_repo:
                      upstreamRepo.trim() || 'bhavyavyas6554w2-netizen/ClipForge',
                  },
                  'Upstream Sync',
                  captureOriginRect(e.currentTarget),
                )
              }
              className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-full border border-[var(--cf-outline-strong)] bg-accent px-4 py-2 text-xs font-semibold text-foreground transition-colors hover:bg-primary hover:text-primary-foreground disabled:opacity-50"
            >
              {dispatchingWorkflow === 'sync-from-upstream.yml' ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <GitBranch className="h-3.5 w-3.5" />
              )}
              <span>Sync Upstream Now</span>
            </TactileButton>
          </div>
        </StudioCard>
      </div>

      {/* 2. Live Workflow Run Monitor */}
      <StudioCard
        title="Live Workflow Run Monitor"
        badge={hasActiveRun ? 'Active Polling · 5s' : `${filteredRuns.length} runs`}
        description="Real-time status across all ClipForge workflows in Asia/Kolkata (IST) with Cancel, Re-run Failed Jobs, and full GitHub log links."
        rightSlot={
          isConnected ? (
            <TactileButton
              type="button"
              onClick={() => void refreshRunsOnly(backend, ghConn, runFilter, false)}
              disabled={runsLoading}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-accent px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${runsLoading ? 'animate-spin' : ''}`} />
              <span>Refresh Runs</span>
            </TactileButton>
          ) : undefined
        }
      >
        <div className="space-y-4">
          {/* Workflow filter pills */}
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => {
                setRunFilter('');
                if (isConnected) void refreshRunsOnly(backend, ghConn, '', false);
              }}
              className={`cursor-pointer rounded-full border px-3 py-1 text-[11px] font-medium transition-colors ${
                runFilter === ''
                  ? 'border-primary bg-primary text-primary-foreground'
                  : 'border-border bg-accent text-[var(--cf-text-secondary)] hover:text-foreground'
              }`}
            >
              All Workflows
            </button>
            {OPS_WORKFLOW_SPECS.map((spec) => (
              <button
                key={spec.filename}
                type="button"
                onClick={() => {
                  setRunFilter(spec.filename);
                  if (isConnected) void refreshRunsOnly(backend, ghConn, spec.filename, false);
                }}
                className={`cursor-pointer rounded-full border px-3 py-1 text-[11px] font-medium transition-colors ${
                  runFilter === spec.filename
                    ? 'border-primary bg-primary text-primary-foreground'
                    : 'border-border bg-accent text-[var(--cf-text-secondary)] hover:text-foreground'
                }`}
              >
                {spec.shortTitle}
              </button>
            ))}
          </div>

          {!isConnected ? (
            <div className="cf-recessed-surface flex items-center gap-2 rounded-2xl p-4 text-xs text-muted-foreground">
              <Activity className="h-4 w-4 shrink-0 text-foreground" />
              <span>Connect your GitHub repository or configure Cloudflare Ops Proxy to view live workflow runs.</span>
            </div>
          ) : runsError ? (
            <div className="cf-recessed-surface flex items-center gap-2 rounded-2xl border-[var(--cf-outline-strong)]/40 p-4 text-xs text-foreground">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{runsError}</span>
            </div>
          ) : filteredRuns.length === 0 ? (
            <div className="cf-recessed-surface rounded-2xl p-4 text-xs text-muted-foreground">
              {runsLoading ? 'Loading workflow runs...' : 'No workflow runs found for the selected filter.'}
            </div>
          ) : (
            <div className="space-y-2.5" data-testid="ops-runs-list">
              {filteredRuns.map((run) => {
                const badge = getRunBadge(run);
                const isActive = ACTIVE_RUN_STATUSES.has(run.status);
                const canRerunFailed = run.status === 'completed' && run.conclusion !== 'success';
                const busy = runActionId === run.id;
                const duration = formatRunDuration(
                  run.run_started_at || run.created_at,
                  run.updated_at,
                  run.status,
                  nowMs,
                );

                return (
                  <div
                    key={run.id}
                    data-testid={`ops-run-row-${run.id}`}
                    className="cf-recessed-surface flex flex-col justify-between gap-3 rounded-2xl px-4 py-3 sm:flex-row sm:items-center"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 font-mono text-[10.5px] font-semibold ${
                            badge.tone === 'active'
                              ? 'bg-primary text-primary-foreground'
                              : badge.tone === 'success'
                                ? 'border border-[var(--cf-outline-strong)] bg-accent text-foreground'
                                : badge.tone === 'error'
                                  ? 'border border-red-500/50 bg-red-500/15 text-red-400'
                                  : 'border border-border bg-background text-muted-foreground'
                          }`}
                        >
                          {badge.tone === 'active' && (
                            <Loader2 className="h-3 w-3 animate-spin" />
                          )}
                          {badge.tone === 'success' && <CheckCircle2 className="h-3 w-3" />}
                          {badge.tone === 'error' && <AlertTriangle className="h-3 w-3" />}
                          {badge.label}
                        </span>

                        <span className="truncate text-xs font-semibold text-foreground">
                          {run.name}
                        </span>

                        <span className="font-mono text-[11px] text-muted-foreground tabular-nums">
                          #{run.run_number || run.id}
                        </span>

                        {run.event && (
                          <span className="rounded-full border border-border bg-accent px-2 py-0.5 font-mono text-[10px] text-muted-foreground">
                            {run.event}
                          </span>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px] text-muted-foreground">
                        <span>{formatIstTimestamp(run.created_at)}</span>
                        <span>Duration: {duration}</span>
                        {run.head_branch && <span>Branch: {run.head_branch}</span>}
                        {run.workflow_file && <span>{run.workflow_file}</span>}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      {isActive && (
                        <TactileButton
                          type="button"
                          disabled={busy}
                          onClick={() => void handleRunAction(run.id, 'cancel')}
                          className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-border bg-accent px-3 py-1 text-[11px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] disabled:opacity-50"
                        >
                          {busy ? (
                            <Loader2 className="h-3 w-3 animate-spin" />
                          ) : (
                            <Square className="h-3 w-3" />
                          )}
                          <span>Cancel Run</span>
                        </TactileButton>
                      )}

                      {canRerunFailed && (
                        <TactileButton
                          type="button"
                          disabled={busy}
                          onClick={() => void handleRunAction(run.id, 'rerun-failed-jobs')}
                          className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-border bg-accent px-3 py-1 text-[11px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)] disabled:opacity-50"
                        >
                          {busy ? (
                            <Loader2 className="h-3 w-3 animate-spin" />
                          ) : (
                            <RotateCcw className="h-3 w-3" />
                          )}
                          <span>Re-run Failed Jobs</span>
                        </TactileButton>
                      )}

                      {run.html_url && (
                        <a
                          href={run.html_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 rounded-full border border-border bg-accent px-3 py-1 text-[11px] font-medium text-foreground transition-colors hover:border-[var(--cf-outline-strong)]"
                        >
                          <span>Inspect Full Log on GitHub</span>
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </StudioCard>

      {/* 3. Workflow Enable / Disable Toggles + 4. IST Schedule Manager */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Workflow Enable / Disable Toggles */}
        <StudioCard
          title="Scheduled Workflow Toggles"
          badge="Active / Disabled"
          description="Pause or resume GitHub Actions cron schedules without editing YAML files."
          className="lg:col-span-5"
          rightSlot={<Power className="h-4 w-4 text-muted-foreground" />}
        >
          {!isConnected ? (
            <div className="cf-recessed-surface rounded-2xl p-4 text-xs text-muted-foreground">
              Connect GitHub to inspect and toggle live workflow states.
            </div>
          ) : (
            <div className="space-y-3" data-testid="ops-workflow-toggles">
              {TOGGLED_WORKFLOW_FILES.map((wfFile) => {
                const spec = OPS_WORKFLOW_SPECS.find((s) => s.filename === wfFile)!;
                const live = workflowByFile.get(wfFile);
                const state = live?.state ?? 'unknown';
                const isActive = state === 'active';
                const isLoading = togglingWorkflow === wfFile;

                return (
                  <div
                    key={wfFile}
                    className="cf-recessed-surface flex items-center justify-between gap-3 rounded-2xl p-3.5"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs font-semibold text-foreground">{spec.title}</span>
                        <span
                          className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-medium ${
                            isActive
                              ? 'border-[var(--cf-outline-strong)] bg-accent text-foreground'
                              : 'border-border bg-background text-muted-foreground'
                          }`}
                        >
                          {state}
                        </span>
                      </div>
                      <p className="truncate font-mono text-[10.5px] text-muted-foreground">
                        {wfFile}
                      </p>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      {isLoading && <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />}
                      <ToggleSwitch
                        id={`ops-toggle-${wfFile}`}
                        checked={isActive}
                        disabled={!live || isLoading}
                        onChange={() => void handleToggleWorkflow(wfFile, isActive)}
                        label=""
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </StudioCard>

        {/* IST Schedule Manager */}
        <StudioCard
          title="IST Schedule Manager (Asia/Kolkata)"
          badge="IST → UTC Cron"
          description="Edit daily run times in IST; safely previews and commits only the cron line(s) in workflow YAML."
          className="lg:col-span-7"
          rightSlot={<CalendarClock className="h-4 w-4 text-muted-foreground" />}
        >
          {!isConnected ? (
            <div className="cf-recessed-surface rounded-2xl p-4 text-xs text-muted-foreground">
              Connect GitHub (with Contents: Read &amp; write or Cloudflare Proxy) to edit IST schedules.
            </div>
          ) : (
            <div className="space-y-3" data-testid="ops-ist-schedule-manager">
              {SCHEDULED_WORKFLOW_FILES.map((wfFile) => {
                const spec = OPS_WORKFLOW_SPECS.find((s) => s.filename === wfFile)!;
                const entry = scheduleByFile.get(wfFile);
                const parsedCurrent = utcCronsToIstSchedule(entry?.crons ?? []);
                const parsedNy = utcCronsToNySchedule(entry?.crons ?? []);
                const draftIst =
                  istDrafts[wfFile] ?? parsedCurrent.istTime ?? spec.defaultIstTime ?? '03:30';
                const conversion = istTimeToUtcCrons(
                  draftIst,
                  spec.cadenceSlots
                    ? {
                        multiSlotCount: spec.cadenceSlots,
                        slotGapMinutes: spec.cadenceGapMinutes ?? 10,
                      }
                    : undefined,
                );
                const currentJoined = (entry?.crons ?? []).join(' | ');
                const nextJoined = conversion.crons.join(' | ');
                const hasChanges = Boolean(
                  conversion.valid && entry && !entry.error && currentJoined !== nextJoined,
                );
                const isSaving = savingScheduleWf === wfFile;

                return (
                  <div
                    key={wfFile}
                    data-testid={`ops-schedule-row-${wfFile}`}
                    className="cf-recessed-surface space-y-2.5 rounded-2xl p-3.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-xs font-semibold text-foreground">{spec.title}</span>
                          <span className="font-mono text-[10.5px] text-muted-foreground">
                            {wfFile}
                          </span>
                        </div>
                        <p className="text-[11px] text-muted-foreground">
                          Live YAML:{' '}
                          <span className="font-mono text-foreground">
                            {entry?.error
                              ? entry.error
                              : entry
                                ? `${parsedCurrent.summary}${parsedNy.nyTime ? ` (${parsedNy.summary})` : ''} · ${entry.crons.join(' | ')}`
                                : schedulesLoading
                                  ? 'Loading...'
                                  : '—'}
                          </span>
                        </p>
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        <div className="relative">
                          <Clock className="pointer-events-none absolute top-2 left-3 h-3.5 w-3.5 text-muted-foreground" />
                          <input
                            type="time"
                            aria-label={`${spec.title} IST time`}
                            data-testid={`ops-ist-input-${wfFile}`}
                            value={draftIst}
                            onChange={(e) =>
                              setIstDrafts((prev) => ({ ...prev, [wfFile]: e.target.value }))
                            }
                            className="rounded-full border border-border bg-accent py-1.5 pr-3 pl-8 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
                          />
                        </div>

                        <TactileButton
                          type="button"
                          data-testid={`ops-save-cron-${wfFile}`}
                          spotlight
                          disabled={!conversion.valid || !entry || Boolean(entry.error) || isSaving || !hasChanges}
                          onClick={() =>
                            void handleSaveSchedule(
                              wfFile,
                              conversion.crons,
                              conversion.istSlots.length > 1
                                ? `${conversion.istSlots[0]}–${conversion.istSlots[conversion.istSlots.length - 1]} IST`
                                : `${conversion.istTime} IST`,
                            )
                          }
                          className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-semibold transition-all ${
                            hasChanges && !isSaving
                              ? 'cursor-pointer bg-primary text-primary-foreground hover:opacity-90'
                              : 'cursor-not-allowed border border-border bg-accent text-muted-foreground opacity-60'
                          }`}
                        >
                          {isSaving && <Loader2 className="h-3 w-3 animate-spin" />}
                          <span>{isSaving ? 'Saving...' : 'Save UTC Cron'}</span>
                        </TactileButton>
                      </div>
                    </div>

                    {/* Live UTC Cron Preview */}
                    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/50 pt-2 text-[11px]">
                      {conversion.valid ? (
                        <>
                          <span className="text-muted-foreground">
                            Preview:{' '}
                            <span className="font-mono text-foreground">
                              {conversion.istSlots.length > 1
                                ? `${conversion.istSlots.join(', ')} IST`
                                : `${conversion.istTime} IST`}
                            </span>{' '}
                            → UTC cron{' '}
                            <code className="rounded bg-accent px-1.5 py-0.5 font-mono text-foreground">
                              {conversion.crons.join(' | ')}
                            </code>
                          </span>
                          {hasChanges && (
                            <span className="font-mono text-[10px] font-semibold text-foreground">
                              Unsaved change
                            </span>
                          )}
                        </>
                      ) : (
                        <span className="text-foreground">{conversion.error}</span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </StudioCard>
      </div>

      {/* Client-Side GitHub Connection Modal (Public / Local Fallback) */}
      <FrostedModal
        open={ghModalOpen}
        onClose={() => setGhModalOpen(false)}
        originRect={ghModalOrigin}
        title="GitHub Operations Connection"
        subtitle="Connect your private ClipForge repository directly from your browser when Cloudflare Proxy env vars aren't set."
        maxWidthClass="max-w-[540px]"
      >
        <div className="space-y-4">
          <div className="cf-recessed-surface space-y-2 rounded-2xl p-4 text-xs leading-relaxed text-[var(--cf-text-secondary)]">
            <div className="flex items-center gap-2 font-semibold text-foreground">
              <ShieldCheck className="h-4 w-4 shrink-0" />
              <span>Browser-Only PAT Scope</span>
            </div>
            <p>
              Fine-Grained PAT is stored only in <code className="font-mono text-foreground">localStorage</code>{' '}
              and shared with Manual &amp; Analytics tabs. Required scopes on your private repo:
            </p>
            <ul className="list-disc space-y-1 pl-5 text-[11px] text-muted-foreground">
              <li>
                <strong className="text-foreground">Actions: Read and write</strong> (dispatch, monitor, cancel, re-run, enable/disable)
              </li>
              <li>
                <strong className="text-foreground">Contents: Read and write</strong> (only needed for editing workflow cron schedules &amp; reading analytics-data)
              </li>
            </ul>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div className="sm:col-span-2">
              <FieldLabel htmlFor="ops-gh-repo-input">Repository (owner/repo)</FieldLabel>
              <input
                id="ops-gh-repo-input"
                type="text"
                value={draftRepo}
                onChange={(e) => setDraftRepo(e.target.value)}
                placeholder="username/ClipForge"
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>

            <div>
              <FieldLabel htmlFor="ops-gh-branch-input">Branch</FieldLabel>
              <input
                id="ops-gh-branch-input"
                type="text"
                value={draftBranch}
                onChange={(e) => setDraftBranch(e.target.value)}
                placeholder="main"
                className="w-full rounded-full border border-border bg-accent px-4 py-2 font-mono text-xs text-foreground outline-none focus:border-[var(--cf-outline-strong)]"
              />
            </div>
          </div>

          <div>
            <FieldLabel htmlFor="ops-gh-pat-input" hint="Masked · localStorage only">
              Fine-Grained PAT
            </FieldLabel>
            <div className="relative">
              <input
                id="ops-gh-pat-input"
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
                  {showToken ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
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
