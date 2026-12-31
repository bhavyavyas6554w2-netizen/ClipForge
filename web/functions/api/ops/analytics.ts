import {
  decodeBase64Utf8,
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

  const candidates: Array<{ ref: string; path: string }> = [
    { ref: 'analytics-data', path: 'analytics_snapshot.json' },
    { ref: cfg.branch, path: 'analytics_snapshot.json' },
    { ref: cfg.branch, path: 'temp/analytics_snapshot.json' },
  ];

  for (const candidate of candidates) {
    const resp = await githubFetch(
      cfg,
      `/repos/${cfg.owner}/${cfg.repo}/contents/${candidate.path}?ref=${encodeURIComponent(candidate.ref)}`,
    );
    if (resp.ok) {
      const meta = (await resp.json()) as {
        content?: string;
        encoding?: string;
        download_url?: string;
      };
      if (meta.content && meta.encoding === 'base64') {
        const decoded = decodeBase64Utf8(meta.content);
        try {
          return jsonResponse(JSON.parse(decoded));
        } catch {
          return jsonResponse({ error: 'Invalid analytics_snapshot.json in repository.' }, 502);
        }
      }
      if (meta.download_url) {
        const rawResp = await fetch(meta.download_url);
        if (rawResp.ok) {
          return jsonResponse(await rawResp.json());
        }
      }
    } else if (resp.status === 401 || resp.status === 403) {
      const errText = await resp.text();
      return jsonResponse(
        { error: safeGitHubErrorMessage(resp.status, errText, cfg.token) },
        resp.status,
      );
    }
  }

  return jsonResponse(
    {
      error:
        'No cloud analytics snapshot found yet. Dispatch analytics-sync.yml from Operations or Analytics first.',
    },
    404,
  );
}
