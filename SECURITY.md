# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 3.0.x   | :white_check_mark: |
| 1.0.x – 2.0.x | :white_check_mark: |
| < 1.0.0 | :x:                |

## Private Deployment & Secrets Hygiene

ClipForge is distributed as a **public GitHub template repository**. Whenever you deploy your own automation pipeline:

1. **Always create a private repository** when clicking **"Use this template"**. Never run your live automation workflows, logs, or account configurations from a public fork or public repo.
2. **Never commit secrets or session artifacts** to Git, issues, PRs, or `VITE_*` frontend variables:
   - `.env`, `.env.*`, `web/.env*`, `landing/.env*` (only `.env.example` belongs in Git)
   - `credentials.json`, `credentials*.json`, `client_secret*.json`, `*service_account*.json`
   - `token.json`, `token*.json`, `youtube_token.json`
   - `cookies.txt`, `*.cookies.txt`
   - `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.jks`, `id_rsa*`, `id_ed25519*`
   - `temp/` working state, rendered `.mp4` outputs, or local media/logs

### Repository Files vs. GitHub Actions Secrets / Variables

| Configuration Item | Safe in Repo (`config.json` / `.env.example`)? | Must Stay in `.env` / GitHub Secrets? |
| --- | --- | --- |
| Public source YouTube handles / IDs, UI presets, fonts, schedule hours | Yes (`config.json`) | No |
| Env variable **names** (`api_key_env_var`, `discovery_api_key_env_var`) | Yes (identifier only) | **Raw token value** stays in Secrets |
| Google OAuth JSON & Tokens (`GOOGLE_DRIVE_CREDENTIALS`, `GOOGLE_TOKEN_JSON`, `YOUTUBE_CLIENT_SECRETS`, `YOUTUBE_TOKEN_JSON`) | Never | **Yes (GitHub Secrets / `chmod 600`)** |
| Meta Graph API Tokens & IDs (`INSTAGRAM_ACCESS_TOKEN`, `FACEBOOK_ACCESS_TOKEN`) | Never | **Yes (GitHub Secrets)** |
| Cloud AI Provider Keys (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`, `NVIDIA_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `LLM_API_KEY`) & Campaign API Keys (`CAMPAIGN_DISCOVERY_API_KEY`) | Never | **Yes (GitHub Secrets)** *(Note: `FREELLM_API_KEY` is local `.env` only)* |
| Gmail SMTP (`GMAIL_ALERT_EMAIL`, `GMAIL_APP_PASSWORD`, `GMAIL_ALERT_TO`) | Never | **Yes (GitHub Secrets)** |
| YouTube Cookies (`YT_COOKIES_TXT` / `cookies.txt`) | Never | **Yes (GitHub Secrets / `chmod 600`)** |
| VPS SSH Key & Host (`VPS_SSH_KEY`, `VPS_KNOWN_HOSTS`, `VPS_HOST`, `VPS_USER`, `VPS_WORK_DIR`) | Never | **Yes (GitHub Secrets)** |
| Non-secret feature toggles (`CLIPFORGE_USE_VPS`, `CLIPFORGE_TIMEZONE`) | GitHub Actions Variables (`vars.*`) | No |

3. **VPS & Local Hardening Guidelines:**
   - Restrict local credential and `.env` file permissions (`chmod 600 .env credentials.json token.json youtube_token.json cookies.txt`). ClipForge automatically sets `0600` on generated token and temporary cookie files on POSIX systems.
   - Pin your VPS host fingerprint in `secrets.VPS_KNOWN_HOSTS` (generated via `ssh-keyscan -H <host>`) to enforce strict host-key verification on GitHub-to-VPS SSH jobs.
   - Keep `clipforge analytics-serve` bound strictly to `127.0.0.1` (default). Never expose the local Studio HTTP bridge directly to the public internet without a reverse proxy and authentication; CORS is restricted to loopback origins (`localhost` / `127.0.0.1`).
   - Do **not** set `VITE_*` secrets in `web/` or `landing/` — Vite bundles `VITE_*` variables statically into client-side JavaScript.

## Automated CI Guardrails

ClipForge runs `scripts/secret_scan.py` in `.github/workflows/ci.yml` on every push and pull request to fail builds automatically if any API key, OAuth token, private key, local user path, or credential file is tracked or introduced. Enable **GitHub Secret Scanning** and **Push Protection** in repository security settings as an additional layer of defense.

## Incident Response & Git History Scrubbing

If any credential is ever committed (even briefly):
1. **Revoke & rotate the credential immediately** at the provider (Google Cloud Console, YouTube/Meta Developer Portal, Gmail App Passwords, LLM provider, or regenerate VPS SSH keys).
2. **Purge it from Git history** (note: force-push rewrites commit SHAs for all collaborators):
   ```bash
   pip install git-filter-repo
   git filter-repo --invert-paths --path <leaked-file>
   # or replace leaked literal strings:
   # git filter-repo --replace-text expressions.txt
   git push --force --all
   ```

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities, credential leaks, or sensitive workflow exposures.

Report security issues privately via **GitHub Security Advisories**:
- https://github.com/bhavyavyas6554w2-netizen/ClipForge/security/advisories/new

When reporting, please include:
- A clear description of the vulnerability and affected component (e.g., CLI, uploaders, analytics bridge, `web/`, `landing/`, or GitHub Actions workflows)
- Steps to reproduce or a minimal proof of concept
- Potential impact and any suggested remediation

You can expect an initial acknowledgment within 72 hours and coordinated disclosure once a fix is ready.
