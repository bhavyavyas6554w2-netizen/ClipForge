# syntax=docker/dockerfile:1

# --- Stage 1: Build ClipForge Web Studio (React 19 + Vite) ---
FROM node:22-slim AS web-builder

WORKDIR /build/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build


# --- Stage 2: Production Python 3.12 Runtime (Web Studio + Local API + Pipeline) ---
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# System dependencies: FFmpeg + OpenCV/MediaPipe/librosa shared libraries + TLS certs
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    ffmpeg \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    libsm6 \
    libsndfile1 \
    libxext6 \
    libxrender1 \
    && rm -rf /var/lib/apt/lists/*

# Create dedicated non-root user
RUN groupadd --gid 10001 clipforge \
    && useradd --uid 10001 --gid clipforge --create-home --shell /bin/bash clipforge

WORKDIR /app

# Install Python dependencies first for clean Docker layer caching
COPY pyproject.toml requirements.txt ./
RUN python -m pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Copy application source and pre-built Web Studio static bundle
COPY clipforge ./clipforge
COPY scripts ./scripts
COPY config.json .env.example README.md ./
COPY --from=web-builder /build/web/dist ./web/dist

# Editable install keeps PROJECT_ROOT=/app aligned with mounted config.json, temp/, and assets/
RUN pip install --no-cache-dir --no-deps -e . \
    && mkdir -p /app/temp /app/assets/fonts /app/assets/models /app/assets/music \
    && chown -R clipforge:clipforge /app

USER clipforge

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=3)"]

CMD ["clipforge", "analytics-serve", "--host", "0.0.0.0", "--port", "8765"]
