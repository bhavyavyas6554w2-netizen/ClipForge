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

  const url = new URL(context.request.url);
  const workflow = (url.searchParams.get('workflow') ?? '').trim();
  const rawPerPage = Number(url.searchParams.get('per_page') ?? '20');
  const perPage = Number.isFinite(rawPerPage)
    ? Math.min(50, Math.max(1, Math.round(rawPerPage)))
    : 20;

  if (workflow && !ALLOWED_WORKFLOWS.has(workflow)) {
    return jsonResponse({ error: `Workflow "${workflow}" is not allowlisted.` }, 400);
  }

  const endpoint = workflow
    ? `/repos/${cfg.owner}/${cfg.repo}/actions/workflows/${encodeURIComponent(workflow)}/runs?per_page=${perPage}`
    : `/repos/${cfg.owner}/${cfg.repo}/actions/runs?per_page=${perPage}`;

  const resp = await githubFetch(cfg, endpoint);
  if (!resp.ok) {
    const errText = await resp.text();
    return jsonResponse(
      { error: safeGitHubErrorMessage(resp.status, errText, cfg.token) },
      resp.status,
    );
  }

  const data = (await resp.json()) as { workflow_runs?: Array<Record<string, unknown>> };
  const rawRuns = Array.isArray(data.workflow_runs) ? data.workflow_runs : [];
  const runs = rawRuns
    .map((run) => {
      const wfPath = String(run.path ?? '');
      const wfFile = workflow || extractWorkflowFilename(wfPath);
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
    .filter((run) => !run.workflow_file || ALLOWED_WORKFLOWS.has(run.workflow_file));

  return jsonResponse({ runs });
}
