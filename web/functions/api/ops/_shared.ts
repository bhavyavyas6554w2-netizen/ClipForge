export interface CFPagesEnv {
  CF_GITHUB_TOKEN?: string;
  CF_GITHUB_OWNER?: string;
  CF_GITHUB_REPO?: string;
  CF_GITHUB_BRANCH?: string;
}

export interface CFPagesContext {
  request: Request;
  env: CFPagesEnv;
}

export interface ResolvedProxyConfig {
  token: string;
  owner: string;
  repo: string;
  repoSlug: string;
  branch: string;
}

export const ALLOWED_WORKFLOWS = new Set<string>([
  'edit-pipeline.yml',
  'upload-scheduler.yml',
  'analytics-sync.yml',
  'manual-clip.yml',
  'backlog-alert.yml',
  'sync-from-upstream.yml',
  'clipforge-fix.yml',
]);

export const TOGGLEABLE_WORKFLOWS = new Set<string>([
  'edit-pipeline.yml',
  'upload-scheduler.yml',
  'analytics-sync.yml',
  'backlog-alert.yml',
  'sync-from-upstream.yml',
  'clipforge-fix.yml',
]);

export const SCHEDULABLE_WORKFLOWS = new Set<string>([
  'edit-pipeline.yml',
  'upload-scheduler.yml',
  'analytics-sync.yml',
  'backlog-alert.yml',
  'sync-from-upstream.yml',
]);

const OWNER_OR_REPO_RE = /^[A-Za-z0-9_.-]{1,100}$/;
const BRANCH_RE = /^[A-Za-z0-9_./-]{1,120}$/;
const CRON_FIELD_RE = /^[0-9*,/-]{1,40}$/;

export function jsonResponse(
  payload: unknown,
  status = 200,
  extraHeaders: Record<string, string> = {},
): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff',
      ...extraHeaders,
    },
  });
}

export function resolveProxyConfig(env: CFPagesEnv): ResolvedProxyConfig | null {
  const token = typeof env.CF_GITHUB_TOKEN === 'string' ? env.CF_GITHUB_TOKEN.trim() : '';
  const owner = typeof env.CF_GITHUB_OWNER === 'string' ? env.CF_GITHUB_OWNER.trim() : '';
  const repo = typeof env.CF_GITHUB_REPO === 'string' ? env.CF_GITHUB_REPO.trim() : '';
  const rawBranch = typeof env.CF_GITHUB_BRANCH === 'string' ? env.CF_GITHUB_BRANCH.trim() : 'main';
  const branch = rawBranch || 'main';

  if (!token || /\s/.test(token)) return null;
  if (!OWNER_OR_REPO_RE.test(owner) || owner === '.' || owner === '..' || owner.includes('..')) {
    return null;
  }
  if (!OWNER_OR_REPO_RE.test(repo) || repo === '.' || repo === '..' || repo.includes('..')) {
    return null;
  }
  if (!BRANCH_RE.test(branch) || branch.includes('..')) {
    return null;
  }

  return {
    token,
    owner,
    repo,
    repoSlug: `${owner}/${repo}`,
    branch,
  };
}

export function requireSameOrigin(request: Request): Response | null {
  const origin = request.headers.get('Origin');
  if (!origin) return null;
  try {
    const reqUrl = new URL(request.url);
    if (origin !== reqUrl.origin) {
      return jsonResponse({ error: 'Cross-origin request blocked by Ops proxy.' }, 403);
    }
  } catch {
    return jsonResponse({ error: 'Invalid request origin.' }, 403);
  }
  return null;
}

export async function readJsonBody<T = Record<string, unknown>>(
  request: Request,
  maxBytes = 65_536,
): Promise<{ ok: true; data: T } | { ok: false; response: Response }> {
  const contentType = request.headers.get('Content-Type') ?? '';
  if (!contentType.toLowerCase().includes('application/json')) {
    return {
      ok: false,
      response: jsonResponse({ error: 'Content-Type must be application/json.' }, 415),
    };
  }
  const raw = await request.text();
  if (raw.length > maxBytes) {
    return {
      ok: false,
      response: jsonResponse({ error: 'Request payload exceeds size limit.' }, 413),
    };
  }
  try {
    const parsed = JSON.parse(raw) as T;
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return {
        ok: false,
        response: jsonResponse({ error: 'JSON body must be an object.' }, 400),
      };
    }
    return { ok: true, data: parsed };
  } catch {
    return {
      ok: false,
      response: jsonResponse({ error: 'Invalid JSON request body.' }, 400),
    };
  }
}

export function redactPotentialSecrets(text: string, tokenToStrip?: string): string {
  let clean = text;
  if (tokenToStrip) {
    clean = clean.split(tokenToStrip).join('[REDACTED]');
  }
  return clean
    .replace(/\b(gh[pousr]_[A-Za-z0-9_]{12,}|github_pat_[A-Za-z0-9_]{12,})\b/g, '[REDACTED]')
    .replace(/Bearer\s+[A-Za-z0-9._-]+/gi, 'Bearer [REDACTED]');
}

export function safeGitHubErrorMessage(
  status: number,
  bodyText: string,
  tokenToStrip?: string,
): string {
  let apiMessage = '';
  try {
    const parsed = JSON.parse(bodyText) as { message?: string };
    if (typeof parsed?.message === 'string') {
      apiMessage = parsed.message;
    }
  } catch {
    apiMessage = bodyText.slice(0, 180);
  }
  const cleanMsg = redactPotentialSecrets(apiMessage, tokenToStrip).trim();
  if (status === 401) {
    return 'GitHub rejected the server proxy token (401 Unauthorized). Rotate CF_GITHUB_TOKEN in Cloudflare Pages settings.';
  }
  if (status === 403) {
    return `GitHub permission denied (403). Ensure CF_GITHUB_TOKEN grants Actions (Read/write) and Contents (Read/write for schedule updates).${cleanMsg ? ` (${cleanMsg})` : ''}`;
  }
  if (status === 404) {
    return `GitHub resource not found (404). Verify CF_GITHUB_OWNER, CF_GITHUB_REPO, branch, and workflow filename.`;
  }
  if (status === 422) {
    return `GitHub rejected the workflow request (422): ${cleanMsg || 'Check branch and inputs.'}`;
  }
  return `GitHub API error (${status}): ${cleanMsg || 'Request failed.'}`;
}

export async function githubFetch(
  cfg: ResolvedProxyConfig,
  apiPath: string,
  init: RequestInit = {},
): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set('Accept', 'application/vnd.github+json');
  headers.set('Authorization', `Bearer ${cfg.token}`);
  headers.set('X-GitHub-Api-Version', '2022-11-28');
  headers.set('User-Agent', 'ClipForge-Cloudflare-Ops');
  return fetch(`https://api.github.com${apiPath}`, {
    ...init,
    headers,
  });
}

export function decodeBase64Utf8(b64: string): string {
  const binary = atob(b64.replace(/\s+/g, ''));
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new TextDecoder('utf-8').decode(bytes);
}

export function encodeUtf8Base64(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = '';
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

export function isValidFiveFieldCron(cron: string): boolean {
  const parts = cron.trim().split(/\s+/);
  if (parts.length !== 5) return false;
  return parts.every((part) => CRON_FIELD_RE.test(part));
}

function locateOnScheduleBlock(lines: string[]): {
  scheduleIdx: number;
  blockEndIdx: number;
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

    if (indent <= onIndent) {
      break;
    }

    if (scheduleIdx === -1) {
      if (/^schedule\s*:/.test(trimmed)) {
        scheduleIdx = i;
        scheduleIndent = indent;
      }
      continue;
    }

    if (indent <= scheduleIndent) {
      return {
        ...collectCronLines(lines, scheduleIdx, i),
        scheduleIdx,
        blockEndIdx: i,
      };
    }
  }

  if (scheduleIdx !== -1) {
    return {
      ...collectCronLines(lines, scheduleIdx, lines.length),
      scheduleIdx,
      blockEndIdx: lines.length,
    };
  }
  return null;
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
    // Strip trailing inline YAML comment if outside quotes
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

export function extractScheduleCronsFromYaml(yamlText: string): string[] {
  const lines = yamlText.split(/\r?\n/);
  const block = locateOnScheduleBlock(lines);
  return block ? block.crons : [];
}

export function updateWorkflowScheduleCronInYaml(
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
    if (cronIndexSet.has(i)) {
      continue;
    }
    nextLines.push(lines[i]);
  }

  return {
    updatedYaml: nextLines.join(eol),
    previousCrons: block.crons,
    appliedCrons: cleanCrons,
  };
}

export function extractWorkflowFilename(pathOrName: string): string {
  const parts = pathOrName.split('/');
  return parts[parts.length - 1] || '';
}
