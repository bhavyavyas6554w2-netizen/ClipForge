import {
  ALLOWED_WORKFLOWS,
  extractWorkflowFilename,
  githubFetch,
  jsonResponse,
  readJsonBody,
  requireSameOrigin,
  resolveProxyConfig,
  safeGitHubErrorMessage,
  type CFPagesContext,
} from '../_shared.ts';

interface RunActionBody {
  run_id?: unknown;
  action?: unknown;
}

export async function onRequestPost(context: CFPagesContext): Promise<Response> {
  const csrfErr = requireSameOrigin(context.request);
  if (csrfErr) return csrfErr;

  const cfg = resolveProxyConfig(context.env);
  if (!cfg) {
    return jsonResponse({ error: 'Cloudflare Ops proxy is not configured.' }, 503);
  }

  const bodyRes = await readJsonBody<RunActionBody>(context.request, 4096);
  if (!bodyRes.ok) return bodyRes.response;

  const runId = Number(bodyRes.data.run_id);
  const action = typeof bodyRes.data.action === 'string' ? bodyRes.data.action.trim() : '';

  if (!Number.isSafeInteger(runId) || runId <= 0) {
    return jsonResponse({ error: 'run_id must be a positive integer.' }, 400);
  }
  if (action !== 'cancel' && action !== 'rerun-failed-jobs') {
    return jsonResponse({ error: 'action must be "cancel" or "rerun-failed-jobs".' }, 400);
  }

  // Verify the run belongs to an allowlisted ClipForge workflow in the configured repository.
  const inspectResp = await githubFetch(
    cfg,
    `/repos/${cfg.owner}/${cfg.repo}/actions/runs/${runId}`,
  );
  if (!inspectResp.ok) {
    const errText = await inspectResp.text();
    return jsonResponse(
      { error: safeGitHubErrorMessage(inspectResp.status, errText, cfg.token) },
      inspectResp.status,
    );
  }
  const runMeta = (await inspectResp.json()) as { path?: string };
  const wfFile = extractWorkflowFilename(String(runMeta.path ?? ''));
  if (wfFile && !ALLOWED_WORKFLOWS.has(wfFile)) {
    return jsonResponse(
      { error: `Run #${runId} belongs to non-allowlisted workflow "${wfFile}".` },
      403,
    );
  }

  const resp = await githubFetch(
    cfg,
    `/repos/${cfg.owner}/${cfg.repo}/actions/runs/${runId}/${action}`,
    { method: 'POST' },
  );
  if (!resp.ok) {
    const errText = await resp.text();
    return jsonResponse(
      { error: safeGitHubErrorMessage(resp.status, errText, cfg.token) },
      resp.status,
    );
  }

  return jsonResponse({ ok: true, run_id: runId, action });
}
