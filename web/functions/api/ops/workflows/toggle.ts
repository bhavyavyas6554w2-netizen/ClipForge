import {
  TOGGLEABLE_WORKFLOWS,
  githubFetch,
  jsonResponse,
  readJsonBody,
  requireSameOrigin,
  resolveProxyConfig,
  safeGitHubErrorMessage,
  type CFPagesContext,
} from '../_shared.ts';

interface ToggleBody {
  workflow?: unknown;
  action?: unknown;
}

export async function onRequestPost(context: CFPagesContext): Promise<Response> {
  const csrfErr = requireSameOrigin(context.request);
  if (csrfErr) return csrfErr;

  const cfg = resolveProxyConfig(context.env);
  if (!cfg) {
    return jsonResponse({ error: 'Cloudflare Ops proxy is not configured.' }, 503);
  }

  const bodyRes = await readJsonBody<ToggleBody>(context.request, 4096);
  if (!bodyRes.ok) return bodyRes.response;

  const workflow = typeof bodyRes.data.workflow === 'string' ? bodyRes.data.workflow.trim() : '';
  const action = typeof bodyRes.data.action === 'string' ? bodyRes.data.action.trim() : '';

  if (!TOGGLEABLE_WORKFLOWS.has(workflow)) {
    return jsonResponse({ error: `Workflow "${workflow}" is not allowlisted for toggling.` }, 400);
  }
  if (action !== 'enable' && action !== 'disable') {
    return jsonResponse({ error: 'Action must be "enable" or "disable".' }, 400);
  }

  const resp = await githubFetch(
    cfg,
    `/repos/${cfg.owner}/${cfg.repo}/actions/workflows/${encodeURIComponent(workflow)}/${action}`,
    { method: 'PUT' },
  );

  if (!resp.ok) {
    const errText = await resp.text();
    return jsonResponse(
      { error: safeGitHubErrorMessage(resp.status, errText, cfg.token) },
      resp.status,
    );
  }

  return jsonResponse({ ok: true, workflow, action });
}
