#!/usr/bin/env bash
# ClipForge External VPS Runner
# Usage:
#   bash scripts/vps_runner.sh setup
#   bash scripts/vps_runner.sh edit [--dry-run] [--force-window]
#   bash scripts/vps_runner.sh upload-slot [--dry-run] [--force-window]
#   bash scripts/vps_runner.sh upload-day [--wait-cadence] [--dry-run]
#   bash scripts/vps_runner.sh check-backlog [--dry-run]
#   bash scripts/vps_runner.sh status

set -euo pipefail
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

LOG_DIR="${REPO_ROOT}/temp/logs"
mkdir -p "${LOG_DIR}"

ACTION="${1:-status}"
if [ "$#" -gt 0 ]; then
  shift
fi

if [ -f "${REPO_ROOT}/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  source "${REPO_ROOT}/.env"
  set +a
fi

setup_vps() {
  echo "[ClipForge VPS] Setting up Python 3.12 .venv and dependencies..."
  PYTHON_BIN="${PYTHON_BIN:-python3.12}"
  if ! command -v "${PYTHON_BIN}" >/dev/null 2>&1; then
    PYTHON_BIN="python3"
  fi
  if [ ! -d "${REPO_ROOT}/.venv" ]; then
    "${PYTHON_BIN}" -m venv "${REPO_ROOT}/.venv"
  fi
  # shellcheck disable=SC1091
  source "${REPO_ROOT}/.venv/bin/activate"
  python -m pip install --upgrade pip
  pip install -r "${REPO_ROOT}/requirements.txt"
  pip install -e "${REPO_ROOT}"
  echo "[ClipForge VPS] Setup complete. Verify ffmpeg and node are installed:"
  command -v ffmpeg || echo "WARNING: ffmpeg not found in PATH"
  command -v node || echo "WARNING: node not found in PATH (recommended for yt-dlp)"
}

run_locked_cli() {
  local lock_name="$1"
  local cli_cmd="$2"
  shift 2

  if [ ! -d "${REPO_ROOT}/.venv" ]; then
    echo "ERROR: .venv not found. Run 'bash scripts/vps_runner.sh setup' first." >&2
    exit 1
  fi
  # shellcheck disable=SC1091
  source "${REPO_ROOT}/.venv/bin/activate"

  local log_file="${LOG_DIR}/${lock_name}_$(date -u +%Y%m%d).log"
  local lock_file="${REPO_ROOT}/temp/${lock_name}.lock"

  if command -v flock >/dev/null 2>&1; then
    exec 9>"${lock_file}"
    if ! flock -n 9; then
      echo "[ClipForge VPS] Another '${lock_name}' run is already active; exiting." >&2
      exit 0
    fi
  fi

  echo "=== [$(date -u +%Y-%m-%dT%H:%M:%SZ)] clipforge ${cli_cmd} $* ===" | tee -a "${log_file}"
  python -m clipforge.cli "${cli_cmd}" "$@" 2>&1 | tee -a "${log_file}"
}

case "${ACTION}" in
  setup)
    setup_vps
    ;;
  edit)
    run_locked_cli "edit_window" "run-edit-window" "$@"
    ;;
  upload-slot)
    run_locked_cli "upload_slot" "schedule-slot" --source drive "$@"
    ;;
  upload-day)
    run_locked_cli "upload_day" "schedule-day" --source drive "$@"
    ;;
  check-backlog)
    run_locked_cli "backlog_alert" "check-backlog" --source drive "$@"
    ;;
  status)
    echo "Repo root: ${REPO_ROOT}"
    echo "Python: $(command -v python3.12 || command -v python3 || echo missing)"
    echo "Venv: $([ -d "${REPO_ROOT}/.venv" ] && echo present || echo missing)"
    echo "FFmpeg: $(command -v ffmpeg || echo missing)"
    echo "Node: $(command -v node || echo missing)"
    echo "Recent logs:"
    ls -lh "${LOG_DIR}" 2>/dev/null || true
    ;;
  *)
    echo "Unknown action: ${ACTION}" >&2
    echo "Valid actions: setup | edit | upload-slot | upload-day | check-backlog | status" >&2
    exit 2
    ;;
esac
