import { jsonResponse, resolveProxyConfig, type CFPagesContext } from './_shared.ts';

export async function onRequestGet(context: CFPagesContext): Promise<Response> {
  const cfg = resolveProxyConfig(context.env);
  if (!cfg) {
    return jsonResponse({
      proxy_configured: false,
      mode: 'client_pat',
    });
  }
  return jsonResponse({
    proxy_configured: true,
    mode: 'cloudflare_proxy',
    repo: cfg.repoSlug,
    branch: cfg.branch,
  });
}
