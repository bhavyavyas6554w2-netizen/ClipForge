#!/usr/bin/env bash
# ClipForge 1-Click Boot Launcher (macOS / Linux)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

MODE=""
case "${1:-}" in
  --studio) MODE="STUDIO" ;;
  --cli)    MODE="CLI" ;;
  --doctor) MODE="DOCTOR" ;;
  --update) MODE="UPDATE" ;;
esac

if [ -t 1 ]; then
  GREEN=$'\033[92m'
  YELLOW=$'\033[93m'
  RED=$'\033[91m'
  CYAN=$'\033[96m'
  BOLD=$'\033[1m'
  RESET=$'\033[0m'
else
  GREEN=""
  YELLOW=""
  RED=""
  CYAN=""
  BOLD=""
  RESET=""
fi

# Auto-bootstrap if .venv or web/node_modules is missing
NEEDS_INSTALL=0
if [ ! -x ".venv/bin/python" ]; then
  NEEDS_INSTALL=1
fi
if [ -f "web/package.json" ] && [ ! -d "web/node_modules" ]; then
  NEEDS_INSTALL=1
fi

if [ "${NEEDS_INSTALL}" = "1" ]; then
  echo ""
  echo "${YELLOW}[SETUP]${RESET} ClipForge local environment is not initialized (.venv or web/node_modules missing)."
  if [ -n "${MODE}" ]; then
    echo "${CYAN}[INFO]${RESET}  Running ./install.sh --yes automatically..."
    bash "${SCRIPT_DIR}/install.sh" --yes
  else
    read -r -p "Run 1-click installer (./install.sh) now? [Y/n]: " RUN_INST
    RUN_INST="${RUN_INST:-Y}"
    if [[ ! "${RUN_INST}" =~ ^[Yy]$ ]]; then
      echo "Cannot launch ClipForge until dependencies are installed."
      exit 1
    fi
    bash "${SCRIPT_DIR}/install.sh" --yes
  fi
fi

launch_studio() {
  .venv/bin/python "${SCRIPT_DIR}/scripts/launch_studio.py" --root "${SCRIPT_DIR}"
}

run_cli_session() {
  echo ""
  echo "${CYAN}ClipForge Pipeline & Manual CLI${RESET}"
  echo "Examples:"
  echo "  clipforge manual --url \"https://www.youtube.com/watch?v=VIDEO_ID\""
  echo "  clipforge scan --channel IShowSpeed"
  echo "  clipforge analytics-sync --range 28d --dry-run"
  echo "  clipforge doctor"
  echo ""
  read -r -p "Enter a YouTube URL (manual clip), a clipforge command, or press Enter for activated shell: " CLI_INPUT
  if [ -z "${CLI_INPUT}" ]; then
    echo ""
    echo "${GREEN}Opening activated ClipForge shell. Type 'exit' to return.${RESET}"
    # shellcheck disable=SC1091
    source "${SCRIPT_DIR}/.venv/bin/activate"
    "${SHELL:-/bin/bash}" -i
    return 0
  fi
  if [[ "${CLI_INPUT}" =~ ^https?:// ]]; then
    .venv/bin/python -m clipforge.cli manual --url "${CLI_INPUT}"
    return $?
  fi
  read -r -a PARTS <<< "${CLI_INPUT}"
  if [ "${PARTS[0]:-}" = "clipforge" ]; then
    .venv/bin/python -m clipforge.cli "${PARTS[@]:1}"
  else
    .venv/bin/python -m clipforge.cli "${PARTS[@]}"
  fi
}

run_doctor() {
  echo ""
  .venv/bin/python "${SCRIPT_DIR}/scripts/local_doctor.py" --root "${SCRIPT_DIR}"
}

do_update() {
  echo ""
  echo "${CYAN}[UPDATE]${RESET} Checking repository state..."
  if ! command -v git >/dev/null 2>&1; then
    echo "${RED}[FAIL]${RESET} Git is required to update ClipForge."
    return 1
  fi
  if [ -n "$(git status --porcelain)" ]; then
    echo "${YELLOW}[ABORT]${RESET} Local repository has uncommitted changes:"
    git status --short
    echo ""
    echo "Commit or stash your local changes before updating ClipForge."
    return 1
  fi
  echo "${CYAN}[STEP]${RESET} Pulling latest main (fast-forward only)..."
  git pull --ff-only origin main
  echo "${CYAN}[STEP]${RESET} Syncing Python dependencies..."
  .venv/bin/python -m pip install -r requirements.txt
  .venv/bin/python -m pip install -e .
  if [ -f "web/package.json" ]; then
    echo "${CYAN}[STEP]${RESET} Syncing Web Studio npm dependencies..."
    (cd web && npm install --no-audit --no-fund)
  fi
  echo "${CYAN}[STEP]${RESET} Verifying environment with System Doctor..."
  .venv/bin/python "${SCRIPT_DIR}/scripts/local_doctor.py" --root "${SCRIPT_DIR}"
}

case "${MODE}" in
  STUDIO) launch_studio; exit $? ;;
  CLI)    run_cli_session; exit $? ;;
  DOCTOR) run_doctor; exit $? ;;
  UPDATE) do_update; exit $? ;;
esac

while true; do
  echo ""
  echo "================================================================"
  echo "  ${BOLD}ClipForge Launcher${RESET}"
  echo "  Workspace: ${SCRIPT_DIR}"
  echo "================================================================"
  echo ""
  echo "  [1] Launch ClipForge Web Studio + Local API"
  echo "  [2] Run Manual / Pipeline CLI"
  echo "  [3] Run System Doctor"
  echo "  [4] Update ClipForge (git pull + sync dependencies)"
  echo "  [0] Exit"
  echo ""
  read -r -p "Select an option [1-4, 0]: " CHOICE
  case "${CHOICE}" in
    1) launch_studio || true ;;
    2) run_cli_session || true ;;
    3) run_doctor || true ;;
    4) do_update || true ;;
    0) exit 0 ;;
    *) echo "${YELLOW}Invalid selection.${RESET}" ;;
  esac
done
