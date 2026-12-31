# Cloudflare Pages Operations Control Center Guide

ClipForge Web Studio (`web/`) includes a full **Operations Control Center** (`Operations` tab) so you can trigger pipelines, monitor live runs in **IST (`Asia/Kolkata`)**, cancel or re-run failed jobs, toggle scheduled workflows, and adjust daily IST schedules without opening GitHub Actions.

---

## 1. Two Operating Modes (Automatic Detection)

1. **Zero-Token Cloudflare Proxy Mode (Recommended for Personal Deployment):**
   - Requests from your browser go to same-origin Pages Functions under `/api/ops/*` (`web/functions/api/ops/`).
   - Your GitHub PAT stays **100% server-side** inside Cloudflare Pages encrypted environment variables and never touches `localStorage` or browser network payloads.
   - Strictly allowlists only ClipForge's 7 workflow files and your configured `owner/repo`.
2. **Client-Side PAT Fallback (Public Template / Local `vite dev`):**
   - If `/api/ops/status` reports `proxy_configured: false` (or is unavailable on static hosting), Web Studio automatically falls back to the browser-only Fine-Grained PAT flow (`Connect GitHub`).

---

## 2. Deploy `web/` to Cloudflare Pages

1. In **Cloudflare Dashboard → Workers & Pages → Create → Pages → Connect to Git**, select your private ClipForge repository.
2. Configure the build settings:
   - **Framework preset:** `Vite` (or `None`)
   - **Root directory (advanced):** `web`
   - **Build command:** `npm run build`
   - **Build output directory:** `dist`
3. Deploy the site once so Cloudflare registers the Pages project and `web/functions/api/ops/` endpoints.

---

## 3. Configure Server-Side Environment Variables

Create a **Fine-Grained Personal Access Token** on GitHub scoped **only** to your private ClipForge repository:
- **Repository access:** Only select repositories → `<your-private-repo>`
- **Repository permissions:**
  - **Actions:** `Read and write` (trigger, monitor, cancel, re-run, enable/disable)
  - **Contents:** `Read and write` (read `analytics-data` snapshots and update `cron:` lines via IST Schedule Manager)
  - **Metadata:** `Read-only` (selected automatically)

In **Cloudflare Dashboard → your Pages project → Settings → Variables and Secrets** (add for **Production**, and Preview if needed):

| Variable Name | Type | Example / Value |
|---|---|---|
| `CF_GITHUB_TOKEN` | **Secret (Encrypted)** | `github_pat_...` |
| `CF_GITHUB_OWNER` | Plaintext | `your-github-username` |
| `CF_GITHUB_REPO` | Plaintext | `ClipForge` |
| `CF_GITHUB_BRANCH` | Plaintext (optional) | `main` |

Trigger a fresh **Retry deployment** in Cloudflare Pages after adding variables so the Pages Functions pick them up. Open the **Operations** tab — the header badge will show **`CF Proxy · owner/repo`**.

---

## 4. Lock Down Access with Free Cloudflare Access (Zero Trust)

> [!IMPORTANT]
> Because `CF_GITHUB_TOKEN` runs server-side in your personal Pages Functions, **always protect your personal Pages URL with Cloudflare Access** before sharing or bookmarking it.

Cloudflare Zero Trust includes up to **50 free users** using **One-Time PIN (Email)** — no credit card or identity provider needed:

1. Open **Cloudflare Zero Trust Dashboard** (`one.dash.cloudflare.com`) → **Access → Applications → Add an application → Self-hosted**.
2. Set **Application domain** to your Pages domain (e.g., `clipforge-studio.pages.dev`, covering both `/` and `/api/ops/*`).
3. Under **Identity providers**, ensure **One-time PIN** is enabled.
4. Create an **Allow** policy (e.g. `Owner Only`):
   - **Include → Emails:** add your personal email address.
5. Save the application.

Now, whenever you open your Web Studio URL on your phone or PC, Cloudflare prompts once for your email + 6-digit OTP before any page asset or `/api/ops/*` function can be reached.
