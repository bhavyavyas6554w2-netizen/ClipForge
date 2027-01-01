import type { AnalyticsDateRange } from '../types/analytics';
import {
  loadGitHubConnection,
  validateGitHubConnection,
  type GitHubConnectionConfig,
} from './manualClip';

export type OpsWorkflowFile =
  | 'edit-pipeline.yml'
  | 'upload-scheduler.yml'
  | 'analytics-sync.yml'
  | 'manual-clip.yml'
  | 'backlog-alert.yml'
  | 'sync-from-upstream.yml'
  | 'clipforge-fix.yml';

export type SchedulableWorkflowFile =
  | 'edit-pipeline.yml'
  | 'upload-scheduler.yml'
  | 'analytics-sync.yml'
  | 'backlog-alert.yml'
  | 'sync-from-upstream.yml';

export interface OpsWorkflowSpec {
  filename: OpsWorkflowFile;
  title: string;
  shortTitle: string;
  description: string;
  category: 'pipeline' | 'analytics' | 'manual' | 'maintenance';
  schedulable: boolean;
  toggleable: boolean;
  defaultNyTime?: string;
  defaultIstTime?: string;
  cadenceSlots?: number;
  cadenceGapMinutes?: number;
}

export const OPS_WORKFLOW_SPECS: readonly OpsWorkflowSpec[] = [
  {
    filename: 'edit-pipeline.yml',
    title: 'Daily Edit Window',
    shortTitle: 'Edit Window',
    description:
      'Scans 8 source channels, extracts top moments to Aclips/, and renders 9:16 shorts to Cclips/.',
    category: 'pipeline',
    schedulable: true,
    toggleable: true,
    defaultNyTime: '17:00',
    defaultIstTime: '03:30',
  },
  {
    filename: 'upload-scheduler.yml',
    title: 'Upload Scheduler',
    shortTitle: 'Upload Scheduler',
    description:
      'Publishes 50/50 split (fresh Cclips/ + oldest Pclips/) across Shorts, Reels, and Facebook.',
    category: 'pipeline',
    schedulable: true,
    toggleable: true,
    defaultNyTime: '07:00',
    defaultIstTime: '17:30',
    cadenceSlots: 6,
    cadenceGapMinutes: 10,
  },
  {
    filename: 'analytics-sync.yml',
    title: 'Analytics Sync',
    shortTitle: 'Analytics Sync',
    description:
      'Pulls live YouTube, Instagram, and Facebook metrics into analytics-data and Google Drive.',
    category: 'analytics',
    schedulable: true,
    toggleable: true,
    defaultNyTime: '21:00',
    defaultIstTime: '07:30',
  },
  {
    filename: 'manual-clip.yml',
    title: 'Manual Single-Video Clip',
    shortTitle: 'Manual Clip',
    description: 'Clips and edits a single YouTube or video URL on demand with Studio styling.',
    category: 'manual',
    schedulable: false,
    toggleable: false,
  },
  {
    filename: 'backlog-alert.yml',
    title: '7-Day Backlog Alert',
    shortTitle: 'Backlog Alert',
    description: 'Audits Pclips/ for clips waiting 7+ days and sends Gmail SMTP alerts.',
    category: 'maintenance',
    schedulable: true,
    toggleable: true,
    defaultNyTime: '20:00',
    defaultIstTime: '06:30',
  },
  {
    filename: 'sync-from-upstream.yml',
    title: 'Sync Updates from Upstream',
    shortTitle: 'Upstream Sync',
    description: 'Pulls core code updates and merges new config.json defaults without overwriting settings.',
    category: 'maintenance',
    schedulable: true,
    toggleable: true,
    defaultNyTime: '00:00',
    defaultIstTime: '10:30',
  },
  {
    filename: 'clipforge-fix.yml',
    title: 'ClipForge Fix (Healer)',
    shortTitle: 'ClipForge Fix',
    description: 'Self-healing CI diagnostics and safe patch verification on failed runs.',
    category: 'maintenance',
    schedulable: false,
    toggleable: true,
  },
];

export const ALLOWED_WORKFLOW_SET = new Set<string>(
  OPS_WORKFLOW_SPECS.map((spec) => spec.filename),
);

export const SCHEDULABLE_WORKFLOW_SET = new Set<string>(
  OPS_WORKFLOW_SPECS.filter((s) => s.schedulable).map((s) => s.filename),
);

export type OpsBackendMode = 'cloudflare_proxy' | 'client_pat' | 'disconnected';

export interface OpsBackendInfo {
  mode: OpsBackendMode;
  repo: string;
  branch: string;
  proxyAvailable: boolean;
}

export interface OpsWorkflowState {
  id: number;
  filename: string;
  name: string;
  path: string;
  state: 'active' | 'disabled_manually' | 'disabled_inactivity' | string;
  html_url: string;
  updated_at: string;
}

export interface OpsWorkflowRun {
  id: number;
  run_number: number;
  name: string;
  workflow_file: string;
  status: string;
  conclusion: string | null;
  event: string;
  html_url: string;
  created_at: string;
  updated_at: string;
  run_started_at: string;
  head_branch: string;
  display_title: string;
  actor_login: string;
}

export interface OpsScheduleEntry {
  workflow: SchedulableWorkflowFile;
  branch: string;
  sha: string | null;
  crons: string[];
  error: string | null;
}

export interface IstCronConversionResult {
  valid: boolean;
  error?: string;
  istTime: string;
  crons: string[];
  istSlots: string[];
  utcSlots: string[];
}

export interface ParsedIstSchedule {
  istTime: string | null;
  istSlots: string[];
  utcSlots: string[];
  isCustomCron: boolean;
  summary: string;
}

const IST_OFFSET_MINUTES = 330; // Asia/Kolkata is fixed UTC+05:30
const EST_OFFSET_MINUTES = -300; // America/New_York standard time (EST = UTC-05:00)
const CRON_FIELD_RE = /^[0-9*,/-]{1,40}$/;

export interface NyCronConversionResult {
  valid: boolean;
  error?: string;
  nyTime: string;
  crons: string[];
  nySlots: string[];
  istSlots: string[];
  utcSlots: string[];
}

export interface ParsedNySchedule {
  nyTime: string | null;
  nySlots: string[];
  istSlots: string[];
  utcSlots: string[];
  isCustomCron: boolean;
  summary: string;
}

function pad2(n: number): string {
  return String(n).padStart(2, '0');
}

export function formatMinutesToHHMM(totalMinutes: number): string {
  const norm = ((totalMinutes % 1440) + 1440) % 1440;
  const h = Math.floor(norm / 60);
  const m = norm % 60;
  return `${pad2(h)}:${pad2(m)}`;
}

export function parseHHMM(raw: string): { hour: number; minute: number } | null {
  const match = /^(\d{1,2}):(\d{2})$/.exec(raw.trim());
  if (!match) return null;
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  if (!Number.isInteger(hour) || !Number.isInteger(minute)) return null;
  if (hour < 0 || hour > 23 || minute < 0 || minute > 59) return null;
  return { hour, minute };
}

export function istTimeToUtcCrons(
  hhmmIst: string,
  options?: { multiSlotCount?: number; slotGapMinutes?: number },
): IstCronConversionResult {
  const parsed = parseHHMM(hhmmIst);
  if (!parsed) {
    return {
      valid: false,
      error: 'Enter a valid 24h IST time in HH:MM format.',
      istTime: hhmmIst,
      crons: [],
      istSlots: [],
      utcSlots: [],
    };
  }

  const slotCount = Math.max(1, Math.min(12, Math.round(options?.multiSlotCount ?? 1)));
  const gapMin = Math.max(1, Math.min(60, Math.round(options?.slotGapMinutes ?? 10)));
  const baseIstMin = parsed.hour * 60 + parsed.minute;

  const istSlots: string[] = [];
  const utcSlots: string[] = [];
  const byUtcHour = new Map<number, number[]>();
  const hourOrder: number[] = [];

  for (let i = 0; i < slotCount; i += 1) {
    const slotIst = (baseIstMin + i * gapMin) % 1440;
    const slotUtc = (slotIst - IST_OFFSET_MINUTES + 1440) % 1440;
    const uHour = Math.floor(slotUtc / 60);
    const uMin = slotUtc % 60;

    istSlots.push(formatMinutesToHHMM(slotIst));
    utcSlots.push(formatMinutesToHHMM(slotUtc));

    if (!byUtcHour.has(uHour)) {
      byUtcHour.set(uHour, []);
      hourOrder.push(uHour);
    }
    byUtcHour.get(uHour)!.push(uMin);
  }

  const crons = hourOrder.map((uHour) => {
    const mins = byUtcHour.get(uHour)!;
    return `${mins.join(',')} ${uHour} * * *`;
  });

  return {
    valid: true,
    istTime: formatMinutesToHHMM(baseIstMin),
    crons,
    istSlots,
    utcSlots,
  };
}

function parseSimpleCronEntry(
  cron: string,
): { minutes: number[]; hour: number } | null {
  const parts = cron.trim().split(/\s+/);
  if (parts.length !== 5) return null;
  const [minPart, hourPart, domPart, monPart, dowPart] = parts;
  if (domPart !== '*' || monPart !== '*' || dowPart !== '*') return null;
  if (!/^\d{1,2}$/.test(hourPart)) return null;
  const hour = Number(hourPart);
  if (hour < 0 || hour > 23) return null;

  const minTokens = minPart.split(',');
  const minutes: number[] = [];
  for (const tok of minTokens) {
    if (!/^\d{1,2}$/.test(tok)) return null;
    const m = Number(tok);
    if (m < 0 || m > 59) return null;
    minutes.push(m);
  }
  if (minutes.length === 0) return null;
  return { minutes, hour };
}

export function utcCronsToIstSchedule(crons: string[]): ParsedIstSchedule {
  if (!Array.isArray(crons) || crons.length === 0) {
    return {
      istTime: null,
      istSlots: [],
      utcSlots: [],
      isCustomCron: false,
      summary: 'No cron schedule configured',
    };
  }

  const parsedEntries: Array<{ minutes: number[]; hour: number }> = [];
  for (const c of crons) {
    const p = parseSimpleCronEntry(c);
    if (!p) {
      return {
        istTime: null,
        istSlots: [],
        utcSlots: [],
        isCustomCron: true,
        summary: `Custom cron: ${crons.join(' | ')}`,
      };
    }
    parsedEntries.push(p);
  }

  const utcTotalList: number[] = [];
  for (const entry of parsedEntries) {
    for (const m of entry.minutes) {
      utcTotalList.push(entry.hour * 60 + m);
    }
  }

  const istSlots = utcTotalList.map((u) => formatMinutesToHHMM(u + IST_OFFSET_MINUTES));
  const utcSlots = utcTotalList.map((u) => formatMinutesToHHMM(u));
  const firstIst = istSlots[0] ?? null;

  const summary =
    istSlots.length > 1
      ? `${istSlots[0]}–${istSlots[istSlots.length - 1]} IST (${istSlots.length} slots)`
      : `${firstIst} IST daily`;

  return {
    istTime: firstIst,
    istSlots,
    utcSlots,
    isCustomCron: false,
    summary,
  };
}

export function nyTimeToIstTime(hhmmNy: string): string | null {
  const parsed = parseHHMM(hhmmNy);
  if (!parsed) return null;
  const nyMin = parsed.hour * 60 + parsed.minute;
  const utcMin = (nyMin - EST_OFFSET_MINUTES + 1440) % 1440;
  return formatMinutesToHHMM(utcMin + IST_OFFSET_MINUTES);
}

export function nyTimeToUtcCrons(
  hhmmNy: string,
  options?: { multiSlotCount?: number; slotGapMinutes?: number },
): NyCronConversionResult {
  const parsed = parseHHMM(hhmmNy);
  if (!parsed) {
    return {
      valid: false,
      error: 'Enter a valid 24h New York (EST) time in HH:MM format.',
      nyTime: hhmmNy,
      crons: [],
      nySlots: [],
      istSlots: [],
      utcSlots: [],
    };
  }

  const slotCount = Math.max(1, Math.min(12, Math.round(options?.multiSlotCount ?? 1)));
  const gapMin = Math.max(1, Math.min(60, Math.round(options?.slotGapMinutes ?? 10)));
  const baseNyMin = parsed.hour * 60 + parsed.minute;

  const nySlots: string[] = [];
  const istSlots: string[] = [];
  const utcSlots: string[] = [];
  const byUtcHour = new Map<number, number[]>();
  const hourOrder: number[] = [];

  for (let i = 0; i < slotCount; i += 1) {
    const slotNy = (baseNyMin + i * gapMin) % 1440;
    const slotUtc = (slotNy - EST_OFFSET_MINUTES + 1440) % 1440;
    const slotIst = (slotUtc + IST_OFFSET_MINUTES) % 1440;
    const uHour = Math.floor(slotUtc / 60);
    const uMin = slotUtc % 60;

    nySlots.push(formatMinutesToHHMM(slotNy));
    utcSlots.push(formatMinutesToHHMM(slotUtc));
    istSlots.push(formatMinutesToHHMM(slotIst));

    if (!byUtcHour.has(uHour)) {
      byUtcHour.set(uHour, []);
      hourOrder.push(uHour);
    }
    byUtcHour.get(uHour)!.push(uMin);
  }

  const crons = hourOrder.map((uHour) => {
    const mins = byUtcHour.get(uHour)!;
    return `${mins.join(',')} ${uHour} * * *`;
  });

  return {
    valid: true,
    nyTime: formatMinutesToHHMM(baseNyMin),
    crons,
    nySlots,
    istSlots,
    utcSlots,
  };
}

export function utcCronsToNySchedule(crons: string[]): ParsedNySchedule {
  if (!Array.isArray(crons) || crons.length === 0) {
    return {
      nyTime: null,
      nySlots: [],
      istSlots: [],
      utcSlots: [],
      isCustomCron: false,
      summary: 'No cron schedule configured',
    };
  }

  const parsedEntries: Array<{ minutes: number[]; hour: number }> = [];
  for (const c of crons) {
    const p = parseSimpleCronEntry(c);
    if (!p) {
      return {
        nyTime: null,
        nySlots: [],
        istSlots: [],
        utcSlots: [],
        isCustomCron: true,
        summary: `Custom cron: ${crons.join(' | ')}`,
      };
    }
    parsedEntries.push(p);
  }

  const utcTotalList: number[] = [];
  for (const entry of parsedEntries) {
    for (const m of entry.minutes) {
      utcTotalList.push(entry.hour * 60 + m);
    }
  }

  const nySlots = utcTotalList.map((u) => formatMinutesToHHMM(u + EST_OFFSET_MINUTES));
  const istSlots = utcTotalList.map((u) => formatMinutesToHHMM(u + IST_OFFSET_MINUTES));
  const utcSlots = utcTotalList.map((u) => formatMinutesToHHMM(u));
  const firstNy = nySlots[0] ?? null;

  const summary =
    nySlots.length > 1
      ? `${nySlots[0]}–${nySlots[nySlots.length - 1]} EST (${nySlots.length} slots)`
      : `${firstNy} EST daily`;

  return {
    nyTime: firstNy,
    nySlots,
    istSlots,
    utcSlots,
    isCustomCron: false,
    summary,
  };
}

export function formatIstTimestamp(iso: string): string {
  if (!iso) return '—';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '—';
  try {
    const formatted = new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: true,
    }).format(dt);
    return `${formatted} IST`;
  } catch {
    const utcMs = dt.getTime() + IST_OFFSET_MINUTES * 60_000;
    const istDt = new Date(utcMs);
    return `${pad2(istDt.getUTCHours())}:${pad2(istDt.getUTCMinutes())}:${pad2(istDt.getUTCSeconds())} IST`;
  }
}

export function formatRunDuration(
  startedIso: string,
  updatedIso: string,
  status: string,
  nowMs: number = Date.now(),
): string {
  const startMs = Date.parse(startedIso);
  if (!Number.isFinite(startMs)) return '—';
  const isCompleted = status === 'completed';
  const endMs = isCompleted ? Date.parse(updatedIso) : nowMs;
  if (!Number.isFinite(endMs)) return '—';
  const totalSec = Math.max(0, Math.floor((endMs - startMs) / 1000));
  const hours = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  if (hours > 0) return `${hours}h ${pad2(mins)}m`;
  if (mins > 0) return `${mins}m ${pad2(secs)}s`;
  return `${secs}s`;
}

export function isValidFiveFieldCron(cron: string): boolean {
  const parts = cron.trim().split(/\s+/);
  if (parts.length !== 5) return false;
  return parts.every((part) => CRON_FIELD_RE.test(part));
}

function collectCronLines(
  lines: string[],
  scheduleIdx: number,
  blockEndIdx: number,
): { cronLineIndices: number[]; crons: string[]; indent: string } {
  const cronLineIndices: number[] = [];
  const crons: string[] = [];
  let indent = '    ';

  for (let i = scheduleIdx + 1; i < blockEndIdx; i += 1) {
    const line = lines[i];
    const match = /^(\s*)-\s*cron\s*:\s*(.+?)\s*$/.exec(line);
    if (!match) continue;
    indent = match[1] || indent;
    let rawVal = match[2].trim();
    if (
      (rawVal.startsWith('"') && rawVal.includes('"', 1)) ||
      (rawVal.startsWith("'") && rawVal.includes("'", 1))
    ) {
      const q = rawVal[0];
      const endQ = rawVal.indexOf(q, 1);
      rawVal = rawVal.slice(1, endQ).trim();
    } else {
      rawVal = rawVal.split('#')[0].trim();
    }
    cronLineIndices.push(i);
    crons.push(rawVal);
  }

  return { cronLineIndices, crons, indent };
}

function locateOnScheduleBlock(lines: string[]): {
  cronLineIndices: number[];
  crons: string[];
  indent: string;
} | null {
  let inOn = false;
  let onIndent = 0;
  let scheduleIdx = -1;
  let scheduleIndent = 0;

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const indent = line.length - line.trimStart().length;

    if (!inOn) {
      if (indent === 0 && /^on\s*:/.test(trimmed)) {
        inOn = true;
        onIndent = indent;
      }
      continue;
    }

    if (indent <= onIndent) break;

    if (scheduleIdx === -1) {
      if (/^schedule\s*:/.test(trimmed)) {
        scheduleIdx = i;
        scheduleIndent = indent;
      }
      continue;
    }

    if (indent <= scheduleIndent) {
      return collectCronLines(lines, scheduleIdx, i);
    }
  }

  if (scheduleIdx !== -1) {
    return collectCronLines(lines, scheduleIdx, lines.length);
  }
  return null;
}

export function extractScheduleCronsFromYaml(yamlText: string): string[] {
  const block = locateOnScheduleBlock(yamlText.split(/\r?\n/));
  return block ? block.crons : [];
}

export function updateScheduleCronInWorkflowYaml(
  yamlText: string,
  newCrons: string[],
): { updatedYaml: string; previousCrons: string[]; appliedCrons: string[] } {
  const cleanCrons = newCrons.map((c) => c.trim()).filter(Boolean);
  if (cleanCrons.length === 0 || cleanCrons.length > 4) {
    throw new Error('Provide between 1 and 4 valid 5-field cron expressions.');
  }
  for (const c of cleanCrons) {
    if (!isValidFiveFieldCron(c)) {
      throw new Error(`Invalid 5-field cron expression: "${c}"`);
    }
  }

  const eol = yamlText.includes('\r\n') ? '\r\n' : '\n';
  const lines = yamlText.split(/\r?\n/);
  const block = locateOnScheduleBlock(lines);
  if (!block || block.cronLineIndices.length === 0) {
    throw new Error('Could not locate an existing on.schedule cron line in workflow YAML.');
  }

  const replacementLines = cleanCrons.map((cron) => `${block.indent}- cron: "${cron}"`);
  const firstCronIdx = block.cronLineIndices[0];
  const cronIndexSet = new Set(block.cronLineIndices);

  const nextLines: string[] = [];
  for (let i = 0; i < lines.length; i += 1) {
    if (i === firstCronIdx) {
      nextLines.push(...replacementLines);
      continue;
    }
    if (cronIndexSet.has(i)) continue;
    nextLines.push(lines[i]);
  }

  return {
    updatedYaml: nextLines.join(eol),
    previousCrons: block.crons,
    appliedCrons: cleanCrons,
  };
}

function decodeBase64Utf8(b64: string): string {
  const binary = atob(b64.replace(/\s+/g, ''));
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new TextDecoder('utf-8').decode(bytes);
}

function encodeUtf8Base64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = '';
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

function extractWorkflowFilename(pathOrName: string): string {
  const parts = pathOrName.split('/');
  return parts[parts.length - 1] || '';
}

function mapClientGitHubError(status: number, bodyText: string, repo: string): string {
  let msg = '';
  try {
    const parsed = JSON.parse(bodyText) as { message?: string };
    if (typeof parsed?.message === 'string') msg = parsed.message;
  } catch {
    msg = bodyText.slice(0, 160);
  }
  if (status === 401) {
    return 'GitHub rejected the PAT (401 Unauthorized). Check or regenerate your Fine-Grained PAT.';
  }
  if (status === 403) {
    return `Permission denied (403) for ${repo}. Ensure PAT grants Actions (Read/write) and Contents (Read/write for schedule updates).`;
  }
  if (status === 404) {
    return `Not found (404) on ${repo}. Verify owner/repo, branch, and workflow files.`;
  }
  if (status === 422) {
    return `GitHub rejected request (422): ${msg || 'Check branch and inputs.'}`;
  }
  return `GitHub API error (${status}): ${msg || 'Request failed.'}`;
}

async function parseProxyError(resp: Response): Promise<string> {
  try {
    const body = (await resp.json()) as { error?: string };
    if (typeof body?.error === 'string' && body.error.trim()) {
      return body.error;
    }
  } catch {
    // ignore parse failures
  }
  return `Ops proxy returned HTTP ${resp.status}.`;
}

export async function detectOpsBackend(signal?: AbortSignal): Promise<OpsBackendInfo> {
  const localConn = loadGitHubConnection();
  const localValid = validateGitHubConnection(localConn) === null;

  if (typeof window !== 'undefined' && window.location?.protocol?.startsWith('http')) {
    try {
      const resp = await fetch('/api/ops/status', {
        method: 'GET',
        cache: 'no-store',
        signal,
      });
      if (resp.ok) {
        const contentType = resp.headers.get('Content-Type') ?? '';
        if (contentType.includes('application/json')) {
          const data = (await resp.json()) as {
            proxy_configured?: boolean;
            repo?: string;
            branch?: string;
          };
          if (data.proxy_configured && typeof data.repo === 'string' && data.repo) {
            return {
              mode: 'cloudflare_proxy',
              repo: data.repo,
              branch: data.branch || 'main',
              proxyAvailable: true,
            };
          }
        }
      }
    } catch {
      // Static hosting / vite dev without Pages Functions -> seamless PAT fallback
    }
  }

  if (localValid) {
    return {
      mode: 'client_pat',
      repo: localConn.repo.trim(),
      branch: localConn.branch.trim() || 'main',
      proxyAvailable: false,
    };
  }

  return {
    mode: 'disconnected',
    repo: localConn.repo.trim(),
    branch: localConn.branch.trim() || 'main',
    proxyAvailable: false,
  };
}

function getClientGitHubHeaders(token: string, hasBody = false): Record<string, string> {
  return {
    Accept: 'application/vnd.github+json',
    Authorization: `Bearer ${token.trim()}`,
    'X-GitHub-Api-Version': '2022-11-28',
    ...(hasBody ? { 'Content-Type': 'application/json' } : {}),
  };
}

function assertClientConn(conn?: GitHubConnectionConfig): GitHubConnectionConfig {
  const target = conn ?? loadGitHubConnection();
  const err = validateGitHubConnection(target);
  if (err) throw new Error(err);
  return {
    repo: target.repo.trim(),
    branch: target.branch.trim() || 'main',
    token: target.token.trim(),
  };
}

export async function fetchOpsWorkflows(
  mode: OpsBackendMode,
  conn?: GitHubConnectionConfig,
  signal?: AbortSignal,
): Promise<OpsWorkflowState[]> {
  if (mode === 'cloudflare_proxy') {
    const resp = await fetch('/api/ops/workflows', { cache: 'no-store', signal });
    if (!resp.ok) throw new Error(await parseProxyError(resp));
    const data = (await resp.json()) as { workflows?: OpsWorkflowState[] };
    return Array.isArray(data.workflows) ? data.workflows : [];
  }

  const c = assertClientConn(conn);
  const resp = await fetch(
    `https://api.github.com/repos/${c.repo}/actions/workflows?per_page=100`,
    {
      cache: 'no-store',
      signal,
      headers: getClientGitHubHeaders(c.token),
    },
  );
  if (!resp.ok) {
    throw new Error(mapClientGitHubError(resp.status, await resp.text(), c.repo));
  }
  const data = (await resp.json()) as { workflows?: Array<Record<string, unknown>> };
  const rows = Array.isArray(data.workflows) ? data.workflows : [];
  return rows
    .map((wf) => {
      const path = String(wf.path ?? '');
      const filename = extractWorkflowFilename(path);
      return {
        id: Number(wf.id ?? 0),
        filename,
        name: String(wf.name ?? filename),
        path,
        state: String(wf.state ?? 'unknown'),
        html_url: String(wf.html_url ?? ''),
        updated_at: String(wf.updated_at ?? ''),
      };
    })
    .filter((wf) => ALLOWED_WORKFLOW_SET.has(wf.filename));
}

export async function toggleOpsWorkflow(
  mode: OpsBackendMode,
  workflow: OpsWorkflowFile,
  action: 'enable' | 'disable',
  conn?: GitHubConnectionConfig,
  signal?: AbortSignal,
): Promise<void> {
  if (mode === 'cloudflare_proxy') {
    const resp = await fetch('/api/ops/workflows/toggle', {
      method: 'POST',
      signal,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ workflow, action }),
    });
    if (!resp.ok) throw new Error(await parseProxyError(resp));
    return;
  }

  const c = assertClientConn(conn);
  const resp = await fetch(
    `https://api.github.com/repos/${c.repo}/actions/workflows/${encodeURIComponent(workflow)}/${action}`,
    {
      method: 'PUT',
      signal,
      headers: getClientGitHubHeaders(c.token),
    },
  );
  if (!resp.ok) {
    throw new Error(mapClientGitHubError(resp.status, await resp.text(), c.repo));
  }
}

export async function dispatchOpsWorkflow(
  mode: OpsBackendMode,
  workflow: OpsWorkflowFile,
  inputs: Record<string, string | boolean> = {},
  conn?: GitHubConnectionConfig,
  signal?: AbortSignal,
): Promise<void> {
  if (!ALLOWED_WORKFLOW_SET.has(workflow)) {
    throw new Error(`Unsupported workflow: ${workflow}`);
  }

  const normalizedInputs: Record<string, string> = {};
  for (const [k, v] of Object.entries(inputs)) {
    normalizedInputs[k] = typeof v === 'boolean' ? (v ? 'true' : 'false') : String(v);
  }

  if (mode === 'cloudflare_proxy') {
    const resp = await fetch('/api/ops/dispatch', {
      method: 'POST',
      signal,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ workflow, inputs: normalizedInputs }),
    });
    if (!resp.ok) throw new Error(await parseProxyError(resp));
    return;
  }

  const c = assertClientConn(conn);
  const resp = await fetch(
    `https://api.github.com/repos/${c.repo}/actions/workflows/${encodeURIComponent(workflow)}/dispatches`,
    {
      method: 'POST',
      signal,
      headers: getClientGitHubHeaders(c.token, true),
      body: JSON.stringify({
        ref: c.branch,
        inputs: normalizedInputs,
      }),
    },
  );
  if (!resp.ok) {
    throw new Error(mapClientGitHubError(resp.status, await resp.text(), c.repo));
  }
}

export async function fetchOpsRuns(
  mode: OpsBackendMode,
  options?: {
    workflow?: OpsWorkflowFile | '';
    perPage?: number;
    conn?: GitHubConnectionConfig;
    signal?: AbortSignal;
  },
): Promise<OpsWorkflowRun[]> {
  const perPage = Math.min(50, Math.max(1, Math.round(options?.perPage ?? 20)));
  const wf = options?.workflow ?? '';

  if (mode === 'cloudflare_proxy') {
    const qs = new URLSearchParams({ per_page: String(perPage) });
    if (wf) qs.set('workflow', wf);
    const resp = await fetch(`/api/ops/runs?${qs.toString()}`, {
      cache: 'no-store',
      signal: options?.signal,
    });
    if (!resp.ok) throw new Error(await parseProxyError(resp));
    const data = (await resp.json()) as { runs?: OpsWorkflowRun[] };
    return Array.isArray(data.runs) ? data.runs : [];
  }

  const c = assertClientConn(options?.conn);
  const endpoint = wf
    ? `https://api.github.com/repos/${c.repo}/actions/workflows/${encodeURIComponent(wf)}/runs?per_page=${perPage}`
    : `https://api.github.com/repos/${c.repo}/actions/runs?per_page=${perPage}`;
  const resp = await fetch(endpoint, {
    cache: 'no-store',
    signal: options?.signal,
    headers: getClientGitHubHeaders(c.token),
  });
  if (!resp.ok) {
    throw new Error(mapClientGitHubError(resp.status, await resp.text(), c.repo));
  }
  const data = (await resp.json()) as { workflow_runs?: Array<Record<string, unknown>> };
  const rows = Array.isArray(data.workflow_runs) ? data.workflow_runs : [];
  return rows
    .map((run) => {
      const wfPath = String(run.path ?? '');
      const wfFile = wf || extractWorkflowFilename(wfPath);
      const actor =
        run.triggering_actor && typeof run.triggering_actor === 'object'
          ? (run.triggering_actor as Record<string, unknown>)
          : run.actor && typeof run.actor === 'object'
            ? (run.actor as Record<string, unknown>)
            : null;
      return {
        id: Number(run.id ?? 0),
        run_number: Number(run.run_number ?? 0),
        name: String(run.name ?? wfFile),
        workflow_file: wfFile,
        status: String(run.status ?? 'unknown'),
        conclusion: run.conclusion != null ? String(run.conclusion) : null,
        event: String(run.event ?? ''),
        html_url: String(run.html_url ?? ''),
        created_at: String(run.created_at ?? ''),
        updated_at: String(run.updated_at ?? ''),
        run_started_at: String(run.run_started_at ?? run.created_at ?? ''),
        head_branch: String(run.head_branch ?? ''),
        display_title: String(run.display_title ?? run.name ?? wfFile),
        actor_login: actor && typeof actor.login === 'string' ? actor.login : '',
      };
    })
    .filter((run) => !run.workflow_file || ALLOWED_WORKFLOW_SET.has(run.workflow_file));
}

export async function performOpsRunAction(
  mode: OpsBackendMode,
  runId: number,
  action: 'cancel' | 'rerun-failed-jobs',
  conn?: GitHubConnectionConfig,
  signal?: AbortSignal,
): Promise<void> {
  if (mode === 'cloudflare_proxy') {
    const resp = await fetch('/api/ops/runs/action', {
      method: 'POST',
      signal,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ run_id: runId, action }),
    });
    if (!resp.ok) throw new Error(await parseProxyError(resp));
    return;
  }

  const c = assertClientConn(conn);
  const resp = await fetch(
    `https://api.github.com/repos/${c.repo}/actions/runs/${runId}/${action}`,
    {
      method: 'POST',
      signal,
      headers: getClientGitHubHeaders(c.token),
    },
  );
  if (!resp.ok) {
    throw new Error(mapClientGitHubError(resp.status, await resp.text(), c.repo));
  }
}

export async function fetchOpsSchedules(
  mode: OpsBackendMode,
  workflows: SchedulableWorkflowFile[],
  conn?: GitHubConnectionConfig,
  signal?: AbortSignal,
): Promise<OpsScheduleEntry[]> {
  if (mode === 'cloudflare_proxy') {
    const resp = await fetch('/api/ops/schedule', { cache: 'no-store', signal });
    if (!resp.ok) throw new Error(await parseProxyError(resp));
    const data = (await resp.json()) as { schedules?: OpsScheduleEntry[] };
    return Array.isArray(data.schedules) ? data.schedules : [];
  }

  const c = assertClientConn(conn);
  return Promise.all(
    workflows.map(async (wf): Promise<OpsScheduleEntry> => {
      try {
        const resp = await fetch(
          `https://api.github.com/repos/${c.repo}/contents/.github/workflows/${encodeURIComponent(wf)}?ref=${encodeURIComponent(c.branch)}`,
          {
            cache: 'no-store',
            signal,
            headers: getClientGitHubHeaders(c.token),
          },
        );
        if (!resp.ok) {
          return {
            workflow: wf,
            branch: c.branch,
            sha: null,
            crons: [],
            error: mapClientGitHubError(resp.status, await resp.text(), c.repo),
          };
        }
        const meta = (await resp.json()) as { sha?: string; content?: string; encoding?: string };
        if (!meta.sha || !meta.content || meta.encoding !== 'base64') {
          return {
            workflow: wf,
            branch: c.branch,
            sha: null,
            crons: [],
            error: `Unexpected Contents API payload for ${wf}.`,
          };
        }
        const text = decodeBase64Utf8(meta.content);
        return {
          workflow: wf,
          branch: c.branch,
          sha: meta.sha,
          crons: extractScheduleCronsFromYaml(text),
          error: null,
        };
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') throw err;
        return {
          workflow: wf,
          branch: c.branch,
          sha: null,
          crons: [],
          error: err instanceof Error ? err.message : `Failed to load ${wf}`,
        };
      }
    }),
  );
}

export async function saveOpsSchedule(
  mode: OpsBackendMode,
  workflow: SchedulableWorkflowFile,
  crons: string[],
  conn?: GitHubConnectionConfig,
  signal?: AbortSignal,
): Promise<{ crons: string[]; sha: string | null }> {
  if (!SCHEDULABLE_WORKFLOW_SET.has(workflow)) {
    throw new Error(`Workflow "${workflow}" does not support schedule updates.`);
  }
  const cleanCrons = crons.map((c) => c.trim()).filter(Boolean);
  if (cleanCrons.length === 0 || !cleanCrons.every(isValidFiveFieldCron)) {
    throw new Error('Every cron entry must be a valid 5-field UTC cron string.');
  }

  if (mode === 'cloudflare_proxy') {
    const resp = await fetch('/api/ops/schedule', {
      method: 'POST',
      signal,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ workflow, crons: cleanCrons }),
    });
    if (!resp.ok) throw new Error(await parseProxyError(resp));
    const data = (await resp.json()) as { crons?: string[]; sha?: string | null };
    return {
      crons: Array.isArray(data.crons) ? data.crons : cleanCrons,
      sha: data.sha ?? null,
    };
  }

  const c = assertClientConn(conn);
  const path = `.github/workflows/${encodeURIComponent(workflow)}`;
  const readResp = await fetch(
    `https://api.github.com/repos/${c.repo}/contents/${path}?ref=${encodeURIComponent(c.branch)}`,
    {
      cache: 'no-store',
      signal,
      headers: getClientGitHubHeaders(c.token),
    },
  );
  if (!readResp.ok) {
    throw new Error(mapClientGitHubError(readResp.status, await readResp.text(), c.repo));
  }
  const meta = (await readResp.json()) as { sha?: string; content?: string; encoding?: string };
  if (!meta.sha || !meta.content || meta.encoding !== 'base64') {
    throw new Error(`Unexpected Contents API response for ${workflow}.`);
  }

  const decoded = decodeBase64Utf8(meta.content);
  const { updatedYaml, appliedCrons } = updateScheduleCronInWorkflowYaml(decoded, cleanCrons);

  const putResp = await fetch(`https://api.github.com/repos/${c.repo}/contents/${path}`, {
    method: 'PUT',
    signal,
    headers: getClientGitHubHeaders(c.token, true),
    body: JSON.stringify({
      message: `chore(schedule): update ${workflow} UTC cron via ClipForge Studio`,
      content: encodeUtf8Base64(updatedYaml),
      sha: meta.sha,
      branch: c.branch,
    }),
  });
  if (!putResp.ok) {
    throw new Error(mapClientGitHubError(putResp.status, await putResp.text(), c.repo));
  }
  const putData = (await putResp.json()) as { content?: { sha?: string } };
  return {
    crons: appliedCrons,
    sha: putData.content?.sha ?? meta.sha,
  };
}

export async function dispatchAnalyticsSyncViaOps(
  mode: OpsBackendMode,
  dateRange: AnalyticsDateRange,
  conn?: GitHubConnectionConfig,
  signal?: AbortSignal,
): Promise<void> {
  return dispatchOpsWorkflow(mode, 'analytics-sync.yml', { range: dateRange }, conn, signal);
}
