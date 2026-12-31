import {
  ALLOWED_WORKFLOWS,
  githubFetch,
  jsonResponse,
  readJsonBody,
  requireSameOrigin,
  resolveProxyConfig,
  safeGitHubErrorMessage,
  type CFPagesContext,
} from './_shared.ts';

interface DispatchBody {
  workflow?: unknown;
  ref?: unknown;
  inputs?: unknown;
}

const ALLOWED_INPUT_KEYS: Record<string, Set<string>> = {
  'edit-pipeline.yml': new Set(['dry_run', 'force_window']),
  'upload-scheduler.yml': new Set(['mode', 'dry_run', 'force_window']),
  'analytics-sync.yml': new Set(['range']),
  'manual-clip.yml': new Set([
    'video_url',
    'max_clips',
    'min_duration',
    'max_duration',
    'style_overrides_json',
    'upload_to_drive',
    'auto_upload_youtube',
  ]),
  'backlog-alert.yml': new Set(['dry_run', 'force_window']),
  'sync-from-upstream.yml': new Set(['upstream_repo']),
  'clipforge-fix.yml': new Set(['run_id', 'mode']),
};

const BRANCH_RE = /^[A-Za-z0-9_./-]{1,120}$/;

function sanitizeInputs(
  workflow: string,
  rawInputs: unknown,
): { ok: true; inputs: Record<string, string> } | { ok: false; error: string } {
  if (rawInputs === undefined || rawInputs === null) {
    return { ok: true, inputs: {} };
  }
  if (typeof rawInputs !== 'object' || Array.isArray(rawInputs)) {
    return { ok: false, error: 'inputs must be an object.' };
  }
  const allowed = ALLOWED_INPUT_KEYS[workflow] ?? new Set<string>();
  const clean: Record<string, string> = {};
  for (const [k, v] of Object.entries(rawInputs as Record<string, unknown>)) {
    if (!allowed.has(k)) {
      return { ok: false, error: `Unsupported workflow input "${k}" for ${workflow}.` };
    }
    if (typeof v === 'boolean') {
      clean[k] = v ? 'true' : 'false';
    } else if (typeof v === 'number' && Number.isFinite(v)) {
      clean[k] = String(v);
    } else if (typeof v === 'string') {
      const maxLen = k === 'style_overrides_json' ? 32_768 : 2048;
      if (v.length > maxLen) {
        return { ok: false, error: `Input "${k}" exceeds length limit.` };
      }
      clean[k] = v;
    } else {
      return { ok: false, error: `Input "${k}" must be a string, number, or boolean.` };
    }
  }
  return { ok: true, inputs: clean };
}

export async function onRequestPost(context: CFPagesContext): Promise<Response> {
  const csrfErr = requireSameOrigin(context.request);
  if (csrfErr) return csrfErr;

  const cfg = resolveProxyConfig(context.env);
  if (!cfg) {
    return jsonResponse({ error: 'Cloudflare Ops proxy is not configured.' }, 503);
  }

  const bodyRes = await readJsonBody<DispatchBody>(context.request, 49_152);
  if (!bodyRes.ok) return bodyRes.response;

  const workflow = typeof bodyRes.data.workflow === 'string' ? bodyRes.data.workflow.trim() : '';
  if (!ALLOWED_WORKFLOWS.has(workflow)) {
    return jsonResponse({ error: `Workflow "${workflow}" is not allowlisted.` }, 400);
  }

  const rawRef = typeof bodyRes.data.ref === 'string' ? bodyRes.data.ref.trim() : cfg.branch;
  const ref = rawRef || cfg.branch;
  if (!BRANCH_RE.test(ref) || ref.includes('..')) {
    return jsonResponse({ error: 'Invalid git branch ref.' }, 400);
  }

  const sanitized = sanitizeInputs(workflow, bodyRes.data.inputs);
  if (!sanitized.ok) {
    return jsonResponse({ error: sanitized.error }, 400);
  }

  const resp = await githubFetch(
    cfg,
    `/repos/${cfg.owner}/${cfg.repo}/actions/workflows/${encodeURIComponent(workflow)}/dispatches`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ref,
        inputs: sanitized.inputs,
      }),
    },
  );

  if (!resp.ok) {
    const errText = await resp.text();
    return jsonResponse(
      { error: safeGitHubErrorMessage(resp.status, errText, cfg.token) },
      resp.status,
    );
  }

  return jsonResponse({ ok: true, workflow, ref });
}
