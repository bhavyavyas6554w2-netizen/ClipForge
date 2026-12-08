# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 1.0.x   | :white_check_mark: |
| < 1.0.0 | :x:                |

## Private Deployment & Secrets Hygiene

ClipForge is distributed as a **public GitHub template repository**. Whenever you deploy your own automation pipeline:

1. **Always create a private repository** when clicking **"Use this template"**. Never run your live automation workflows, logs, or account configurations from a public fork or public repo.
2. **Never commit secrets or session artifacts** to Git, issues, or pull requests:
   - `.env` (or `.env.*` other than `.env.example`)
   - `credentials.json` (Google Drive / YouTube OAuth client secrets or Service Account JSON)
   - `token.json` and `youtube_token.json` (OAuth refresh/access tokens)
   - `cookies.txt` (Netscape browser cookies for `yt-dlp`)
   - `*.pem`, `*.key` (SSH keys for VPS offload)
3. **Store credentials only in secure secret stores**:
   - **GitHub Actions:** Store OAuth JSON (`GOOGLE_DRIVE_CREDENTIALS`, `GOOGLE_TOKEN_JSON`), Gmail App Passwords (`GMAIL_APP_PASSWORD`), Meta Graph API tokens (`INSTAGRAM_ACCESS_TOKEN`, `FACEBOOK_ACCESS_TOKEN`), LLM keys (`FREELLM_API_KEY`), and VPS SSH keys (`VPS_SSH_KEY`) strictly in **Settings → Secrets and variables → Actions**.
   - **External VPS:** Store secrets only in a restricted `.env` file (e.g., `chmod 600 .env`) and secure OAuth JSON files outside public web roots.
4. **Rotate leaked credentials immediately:** If an OAuth token, Gmail App Password, Meta access token, or `cookies.txt` is ever exposed, revoke and regenerate it at the provider immediately.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities, credential leaks, or sensitive workflow exposures.

Report security issues privately via **GitHub Security Advisories**:
- https://github.com/bhavyavyas6554w2-netizen/ClipForge/security/advisories/new

When reporting, please include:
- A clear description of the vulnerability and affected component (e.g., CLI, uploaders, analytics bridge, `web/`, `landing/`, or GitHub Actions workflows)
- Steps to reproduce or a minimal proof of concept
- Potential impact and any suggested remediation

You can expect an initial acknowledgment within 72 hours and coordinated disclosure once a fix is ready.
