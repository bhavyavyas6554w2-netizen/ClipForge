#!/usr/bin/env bash
# ClipForge Local 1-Click Installer (macOS / Linux)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

NON_INTERACTIVE=0
for arg in "$@"; do
  case "${arg}" in
    --yes|-y|--silent)
      NON_INTERACTIVE=1
      ;;
  esac
done

if [ -t 1 ]; then
  GREEN=$'\033[92m'
  YELLOW=$'\033[93m'
  RED=$'\033[91m'
  CYAN=$'\033[96m'
  RESET=$'\033[0m'
else
  GREEN=""
  YELLOW=""
  RED=""
  CYAN=""
  RESET=""
fi

echo ""
echo "================================================================"
echo "  ClipForge Local 1-Click Installer (macOS / Linux)"
echo "================================================================"
echo ""

# 1. Verify Python 3.12+
PYTHON_BIN=""
for candidate in python3.12 python3 python; do
  if command -v "${candidate}" >/dev/null 2>&1; then
    if "${candidate}" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >/dev/null 2>&1; then
      PYTHON_BIN="${candidate}"
      break
    fi
  fi
done

if [ -z "${PYTHON_BIN}" ]; then
  echo "${RED}[FAIL]${RESET} Python 3.12+ is required but was not found on PATH."
  echo "       macOS: brew install python@3.12"
  echo "       Ubuntu/Debian: sudo apt update && sudo apt install -y python3.12 python3.12-venv"
  exit 1
fi
PY_VER="$("${PYTHON_BIN}" -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}')")"
echo "${GREEN}[OK]${RESET}   Python ${PY_VER} (${PYTHON_BIN})"

# 2. Verify Node.js & npm
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo "${RED}[FAIL]${RESET} Node.js and npm are required."
  echo "       macOS: brew install node"
  echo "       Linux: https://nodejs.org/en/download"
  exit 1
fi
echo "${GREEN}[OK]${RESET}   Node.js $(node --version) / npm $(npm --version)"

# 3. Verify Git
if command -v git >/dev/null 2>&1; then
  echo "${GREEN}[OK]${RESET}   $(git --version)"
else
  echo "${YELLOW}[WARN]${RESET} Git not found on PATH. Self-updating via launcher will be unavailable."
fi

# 4. Verify FFmpeg & ffprobe
if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
  echo "${YELLOW}[WARN]${RESET} FFmpeg / ffprobe not found on PATH."
  OS_NAME="$(uname -s)"
  if [ "${OS_NAME}" = "Darwin" ] && command -v brew >/dev/null 2>&1; then
    DO_FFMPEG="N"
    if [ "${NON_INTERACTIVE}" = "1" ]; then
      DO_FFMPEG="Y"
    else
      read -r -p "Install FFmpeg automatically via Homebrew? [Y/n]: " DO_FFMPEG
      DO_FFMPEG="${DO_FFMPEG:-Y}"
    fi
    if [[ "${DO_FFMPEG}" =~ ^[Yy]$ ]]; then
      brew install ffmpeg
    fi
  elif [ "${OS_NAME}" = "Linux" ] && command -v apt-get >/dev/null 2>&1; then
    DO_FFMPEG="N"
    if [ "${NON_INTERACTIVE}" = "1" ]; then
      DO_FFMPEG="Y"
    else
      read -r -p "Install FFmpeg automatically via apt-get (may prompt for sudo)? [Y/n]: " DO_FFMPEG
      DO_FFMPEG="${DO_FFMPEG:-Y}"
    fi
    if [[ "${DO_FFMPEG}" =~ ^[Yy]$ ]]; then
      sudo apt-get update && sudo apt-get install -y ffmpeg
    fi
  else
    echo "       Install FFmpeg using your OS package manager before running video pipelines."
  fi
fi

if command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; then
  echo "${GREEN}[OK]${RESET}   FFmpeg and ffprobe detected"
fi

# 5. Create / reuse .venv & install Python dependencies
echo ""
if [ ! -x ".venv/bin/python" ]; then
  echo "${CYAN}[STEP]${RESET} Creating Python virtual environment in .venv..."
  "${PYTHON_BIN}" -m venv .venv
else
  echo "${GREEN}[OK]${RESET}   Reusing existing .venv"
fi

echo "${CYAN}[STEP]${RESET} Upgrading pip and installing Python requirements..."
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -e .

# 6. Install web/ npm dependencies
if [ -f "web/package.json" ]; then
  echo ""
  echo "${CYAN}[STEP]${RESET} Installing Web Studio npm dependencies in web/..."
  (cd web && npm install --no-audit --no-fund)
  echo "${GREEN}[OK]${RESET}   web/node_modules ready"
fi

# 7. Initialize .env safely (never overwrite existing .env)
if [ -f ".env" ]; then
  echo "${GREEN}[OK]${RESET}   Existing .env preserved (not overwritten)"
elif [ -f ".env.example" ]; then
  cp .env.example .env
  chmod 600 .env || true
  echo "${GREEN}[OK]${RESET}   Created .env from .env.example (populate your API keys when ready)"
else
  echo "${YELLOW}[WARN]${RESET} .env.example not found; skipping .env creation."
fi

# 8. Run System Doctor verification
echo ""
echo "${CYAN}[STEP]${RESET} Running ClipForge System Doctor..."
echo ""
if .venv/bin/python scripts/local_doctor.py; then
  echo ""
  echo "${GREEN}================================================================${RESET}"
  echo "${GREEN}  Ready to launch! Run ./start_clipforge.sh to open Studio/CLI. ${RESET}"
  echo "${GREEN}================================================================${RESET}"
  echo ""
else
  RC=$?
  echo ""
  echo "${YELLOW}Setup finished, but System Doctor reported items that need attention.${RESET}"
  exit "${RC}"
fi
