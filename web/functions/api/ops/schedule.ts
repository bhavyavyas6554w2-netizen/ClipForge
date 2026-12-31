import {
  SCHEDULABLE_WORKFLOWS,
  decodeBase64Utf8,
  encodeUtf8Base64,
  extractScheduleCronsFromYaml,
  githubFetch,
  isValidFiveFieldCron,
  jsonResponse,
  readJsonBody,
  requireSameOrigin,
  resolveProxyConfig,
  safeGitHubErrorMessage,
  updateWorkflowScheduleCronInYaml,
  type CFPagesContext,
  type ResolvedProxyConfig,
} from './_shared.ts';

interface ScheduleUpdateBody {
  workflow?: unknown;
  crons?: unknown;
  branch?: unknown;
}

const BRANCH_RE = /^[A-Za-z0-9_./-]{1,120}$/;

async function readWorkflowFile(
  cfg: ResolvedProxyConfig,
  workflow: string,
  branch: string,
): Promise<
  | { ok: true; sha: string; text: string; crons: string[] }
  | { ok: false; status: number; error: string }
> {
  const path = `.github/workflows/${encodeURIComponent(workflow)}`;
  const resp = await githubFetch(
    cfg,
    `/repos/${cfg.owner}/${cfg.repo}/contents/${path}?ref=${encodeURIComponent(branch)}`,
  );
  if (!resp.ok) {
    const errText = await resp.text();
    return {
      ok: false,
      status: resp.status,
      error: safeGitHubErrorMessage(resp.status, errText, cfg.token),
    };
  }
  const data = (await resp.json()) as {
    sha?: string;
    content?: string;
    encoding?: string;
  };
  if (!data.sha || !data.content || data.encoding !== 'base64') {
    return {
      ok: false,
      status: 502,
      error: `Unexpected GitHub Contents response for ${workflow}.`,
    };
  }
  const text = decodeBase64Utf8(data.content);
  return {
    ok: true,
    sha: data.sha,
    text,
    crons: extractScheduleCronsFromYaml(text),
  };
}

export async function onRequestGet(context: CFPagesContext): Promise<Response> {
  const cfg = resolveProxyConfig(context.env);
  if (!cfg) {
    return jsonResponse({ error: 'Cloudflare Ops proxy is not configured.' }, 503);
  }

  const url = new URL(context.request.url);
  const singleWorkflow = (url.searchParams.get('workflow') ?? '').trim();
  const rawBranch = (url.searchParams.get('branch') ?? cfg.branch).trim() || cfg.branch;
  if (!BRANCH_RE.test(rawBranch) || rawBranch.includes('..')) {
    return jsonResponse({ error: 'Invalid branch name.' }, 400);
  }

  if (singleWorkflow) {
    if (!SCHEDULABLE_WORKFLOWS.has(singleWorkflow)) {
      return jsonResponse({ error: `Workflow "${singleWorkflow}" is not schedulable.` }, 400);
    }
    const res = await readWorkflowFile(cfg, singleWorkflow, rawBranch);
    if (!res.ok) {
      return jsonResponse({ error: res.error }, res.status);
    }
    return jsonResponse({
      schedules: [
        {
          workflow: singleWorkflow,
          branch: rawBranch,
          sha: res.sha,
          crons: res.crons,
        },
      ],
    });
  }

  const targets = Array.from(SCHEDULABLE_WORKFLOWS);
  const results = await Promise.all(
    targets.map(async (wf) => {
      const res = await readWorkflowFile(cfg, wf, rawBranch);
      if (!res.ok) {
        return {
          workflow: wf,
          branch: rawBranch,
          sha: null,
          crons: [] as string[],
          error: res.error,
        };
      }
      return {
        workflow: wf,
        branch: rawBranch,
        sha: res.sha,
        crons: res.crons,
        error: null,
      };
    }),
  );

  return jsonResponse({ schedules: results });
}

export async function onRequestPost(context: CFPagesContext): Promise<Response> {
  const csrfErr = requireSameOrigin(context.request);
  if (csrfErr) return csrfErr;

  const cfg = resolveProxyConfig(context.env);
  if (!cfg) {
    return jsonResponse({ error: 'Cloudflare Ops proxy is not configured.' }, 503);
  }

  const bodyRes = await readJsonBody<ScheduleUpdateBody>(context.request, 8192);
  if (!bodyRes.ok) return bodyRes.response;

  const workflow = typeof bodyRes.data.workflow === 'string' ? bodyRes.data.workflow.trim() : '';
  if (!SCHEDULABLE_WORKFLOWS.has(workflow)) {
    return jsonResponse({ error: `Workflow "${workflow}" is not allowlisted for scheduling.` }, 400);
  }

  const rawBranch =
    typeof bodyRes.data.branch === 'string' ? bodyRes.data.branch.trim() : cfg.branch;
  const branch = rawBranch || cfg.branch;
  if (!BRANCH_RE.test(branch) || branch.includes('..')) {
    return jsonResponse({ error: 'Invalid branch name.' }, 400);
  }

  if (!Array.isArray(bodyRes.data.crons)) {
    return jsonResponse({ error: 'crons must be a non-empty array of cron strings.' }, 400);
  }
  const crons = bodyRes.data.crons
    .map((c) => (typeof c === 'string' ? c.trim() : ''))
    .filter(Boolean);
  if (crons.length === 0 || crons.length > 4 || !crons.every(isValidFiveFieldCron)) {
    return jsonResponse({ error: 'Every cron entry must be a valid 5-field UTC cron string.' }, 400);
  }

  const current = await readWorkflowFile(cfg, workflow, branch);
  if (!current.ok) {
    return jsonResponse({ error: current.error }, current.status);
  }

  let updatedYaml: string;
  let appliedCrons: string[];
  try {
    const res = updateWorkflowScheduleCronInYaml(current.text, crons);
    updatedYaml = res.updatedYaml;
    appliedCrons = res.appliedCrons;
  } catch (err) {
    return jsonResponse(
      { error: err instanceof Error ? err.message : 'Failed to update workflow cron.' },
      400,
    );
  }

  const path = `.github/workflows/${encodeURIComponent(workflow)}`;
  const commitResp = await githubFetch(
    cfg,
    `/repos/${cfg.owner}/${cfg.repo}/contents/${path}`,
    {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: `chore(schedule): update ${workflow} UTC cron via ClipForge Studio`,
        content: encodeUtf8Base64(updatedYaml),
        sha: current.sha,
        branch,
      }),
    },
  );

  if (!commitResp.ok) {
    const errText = await commitResp.text();
    return jsonResponse(
      { error: safeGitHubErrorMessage(commitResp.status, errText, cfg.token) },
      commitResp.status,
    );
  }

  const commitData = (await commitResp.json()) as {
    content?: { sha?: string };
    commit?: { sha?: string };
  };

  return jsonResponse({
    ok: true,
    workflow,
    branch,
    crons: appliedCrons,
    sha: commitData.content?.sha ?? current.sha,
    commit_sha: commitData.commit?.sha ?? null,
  });
}
