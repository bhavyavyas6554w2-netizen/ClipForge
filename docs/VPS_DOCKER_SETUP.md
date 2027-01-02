# ClipForge 24/7 VPS & Home Server Setup (Docker + Compose)

Deploy ClipForge's **Web Studio + Local API (`:8765`)** and optional **24/7 automated clipping/upload scheduler** in under 5 minutes on any Ubuntu VPS (Oracle Cloud Free Tier, GCP, Hetzner, DigitalOcean) or Linux Home Server.

---

## 1. Prerequisites (Ubuntu / Debian)

Install Docker Engine and the Docker Compose plugin:

```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker "$USER"
newgrp docker
docker --version && docker compose version
```

---

## 2. 5-Minute Setup

```bash
# 1. Clone your private ClipForge repository
git clone <your-private-repo-url> ~/ClipForge
cd ~/ClipForge

# 2. Create .env and set permissions (never commit .env)
cp .env.example .env
chmod 600 .env
nano .env   # Add your AI provider key(s), Drive/YouTube, IG/FB, Gmail alert settings

# 3. Ensure mounted host folders exist (owned by your user; UID 10001 container writes to temp/assets)
mkdir -p temp assets/fonts assets/models assets/music

# 4. Build & start Web Studio + Local API on port 8765
docker compose up -d --build
```

Open **`http://<your-vps-ip>:8765`** (or `http://localhost:8765` on a home server) to access ClipForge Web Studio + live Analytics/Campaigns API in one container.

> [!TIP]
> **Reverse Proxy / HTTPS:** When exposing port `8765` over the public internet, put **Caddy**, **Nginx**, or a **Cloudflare Tunnel (`cloudflared`)** with Cloudflare Access OTP in front of `127.0.0.1:8765` instead of opening `8765` directly in your cloud firewall.

---

## 3. Enable the 24/7 Background Scheduler (`scheduler` profile)

To run the daily edit window, 10-minute upload cadence, and 7-day `Pclips/` backlog check automatically 24/7:

```bash
docker compose --profile scheduler up -d
```

Check container status and live logs anytime:

```bash
docker compose ps
docker compose logs -f clipforge-studio
docker compose logs -f clipforge-scheduler
```

### Credentials & Optional `cookies.txt` inside Docker

Place `credentials.json`, `token.json`, `youtube_token.json`, or `cookies.txt` inside `./assets/` (already mounted at `/app/assets`) and point `.env` to them so you never hit missing-file directory mounts:

```dotenv
GOOGLE_DRIVE_CREDENTIALS_FILE=/app/assets/credentials.json
GOOGLE_TOKEN_FILE=/app/assets/token.json
YOUTUBE_CLIENT_SECRETS_FILE=/app/assets/credentials.json
YOUTUBE_TOKEN_FILE=/app/assets/token.json
YT_COOKIES_FILE=/app/assets/cookies.txt
```

---

## 4. Optional: NVIDIA GPU Acceleration (VPS / Home Server)

If your VPS or home server has an NVIDIA GPU with [`nvidia-container-toolkit`](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) installed:

1. In `config.json`, set `"whisper_device": "cuda"` and `"whisper_compute_type": "float16"` under both `"moments"` and `"editor.subtitles"`.
2. Start with the GPU Compose override:

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile scheduler up -d --build
```

---

## 5. Updating ClipForge

```bash
cd ~/ClipForge
git pull --ff-only
docker compose build
docker compose --profile scheduler up -d
```

---

## 6. Alternative: Bare-Metal Host Cron / Systemd (`scripts/vps_runner.sh`)

Prefer running directly on Ubuntu without Docker? Use the built-in `scripts/vps_runner.sh` helper (`.venv` + `flock` concurrency locks + `temp/logs/`):

```bash
bash scripts/vps_runner.sh setup
bash scripts/vps_runner.sh status
```

Add to `crontab -e` (adjust hours for your local timezone, or keep UTC aligned with `CLIPFORGE_TIMEZONE`):

```cron
0 5 * * * cd ~/ClipForge && bash scripts/vps_runner.sh edit
0,10,20,30,40,50 7 * * * cd ~/ClipForge && bash scripts/vps_runner.sh upload-slot
0 8 * * * cd ~/ClipForge && bash scripts/vps_runner.sh check-backlog
```

Or run as a persistent `systemd` service for Web Studio + API (`/etc/systemd/system/clipforge-studio.service`):

```ini
[Unit]
Description=ClipForge Web Studio & Local API
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/ClipForge
EnvironmentFile=/home/ubuntu/ClipForge/.env
ExecStart=/home/ubuntu/ClipForge/.venv/bin/clipforge analytics-serve --host 127.0.0.1 --port 8765
Restart=unless-stopped

[Install]
WantedBy=multi-user.target
```
