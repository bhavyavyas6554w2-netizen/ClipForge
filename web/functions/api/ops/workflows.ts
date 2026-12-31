import {
  ALLOWED_WORKFLOWS,
  extractWorkflowFilename,
  githubFetch,
  jsonResponse,
  resolveProxyConfig,
  safeGitHubErrorMessage,
  type CFPagesContext,
} from './_shared.ts';

export async function onRequestGet(context: CFPagesContext): Promise<Response> {
  const cfg = resolveProxyConfig(context.env);
  if (!cfg) {
    return jsonResponse({ error: 'Cloudflare Ops proxy is not configured.' }, 503);
  }

  const resp = await githubFetch(
    cfg,
    `/repos/${cfg.owner}/${cfg.repo}/actions/workflows?per_page=100`,
  );
  if (!resp.ok) {
    const body = await resp.text();
    return jsonResponse({ error: safeGitHubErrorMessage(resp.status, body, cfg.token) }, resp.status);
  }

  const data = (await resp.json()) as { workflows?: Array<Record<string, unknown>> };
  const rawWorkflows = Array.isArray(data.workflows) ? data.workflows : [];
  const filtered = rawWorkflows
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
    .filter((wf) => ALLOWED_WORKFLOWS.has(wf.filename));

  return jsonResponse({ workflows: filtered });
}
