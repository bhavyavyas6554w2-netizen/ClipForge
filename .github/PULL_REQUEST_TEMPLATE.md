## Summary

<!-- Describe what this pull request changes and why. -->

## Type of Change

- [ ] Bug fix (non-breaking change that fixes an issue)
- [ ] New feature (non-breaking change that adds functionality)
- [ ] Breaking change (fix or feature that would cause existing config/behavior to change)
- [ ] Documentation / Community / CI update

## Verification Checklist

Run the applicable checks locally before requesting review:

- [ ] Python test suite & secret scan pass (`pytest -v` and `python scripts/secret_scan.py`)
- [ ] Companion Studio Web App lint, build & tests pass (`cd web && npm run lint && npm run build && npm test`)
- [ ] Public Landing Page lint & build pass (`cd landing && npm run lint && npm run build`)
- [ ] Updated documentation / `config.json` schema parity if configuration options changed

## Security & Hygiene Checklist

- [ ] No `.env`, `credentials.json`, `token.json`, `youtube_token.json`, `cookies.txt`, API keys, or Gmail App Passwords are included
- [ ] No temporary media files, rendered videos, or raw downloads (`temp/`, `*.mp4`, `*.mkv`, `*.wav`) are included
