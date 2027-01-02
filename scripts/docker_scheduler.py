"""24/7 container scheduler loop for ClipForge Docker deployments."""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from clipforge.config import DEFAULT_CONFIG_PATH, load_config  # noqa: E402
from clipforge.scheduler import (  # noqa: E402
    check_backlog_and_alert,
    get_timezone,
    is_after_start_time,
    run_edit_window,
    run_next_upload_slot,
)
from clipforge.security import redact_secrets  # noqa: E402

logger = logging.getLogger("clipforge.docker_scheduler")
DEFAULT_DAEMON_STATE_PATH = _REPO_ROOT / "temp" / "docker_scheduler_state.json"


def _load_daemon_state(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}


def _save_daemon_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.replace(tmp_path, path)


def run_scheduler_tick(
    config_path: Path,
    state_path: Path = DEFAULT_DAEMON_STATE_PATH,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Evaluate edit window, 10-minute upload slot cadence, and daily backlog check once."""
    cfg = load_config(config_path)
    assert cfg.schedule is not None

    tz = get_timezone(cfg.schedule.timezone)
    now_local = datetime.now(tz)
    today_str = now_local.date().isoformat()
    state = _load_daemon_state(state_path)
    actions: list[str] = []

    if (
        is_after_start_time(now_local, cfg.schedule.edit_start_time)
        and state.get("last_edit_date") != today_str
    ):
        logger.info("Starting scheduled edit window for %s (%s)", today_str, cfg.schedule.timezone)
        try:
            edit_report = run_edit_window(cfg, now=now_local, upload_drive=True, dry_run=dry_run)
            state["last_edit_date"] = today_str
            state["last_edit_status"] = "ok" if edit_report.get("executed", True) else "skipped"
            _save_daemon_state(state_path, state)
            actions.append("edit_window")
        except Exception as exc:
            logger.error("Edit window failed: %s", redact_secrets(str(exc)))
            actions.append("edit_window_error")

    if is_after_start_time(now_local, cfg.schedule.upload_start_time):
        interval_sec = max(60, int(cfg.schedule.upload_interval_minutes) * 60)
        last_iso = str(state.get("last_upload_attempt_at") or "").strip()
        due_for_slot = True
        if last_iso:
            try:
                last_dt = datetime.fromisoformat(last_iso)
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=tz)
                due_for_slot = (now_local - last_dt).total_seconds() >= interval_sec
            except ValueError:
                due_for_slot = True

        if due_for_slot:
            try:
                slot_report = run_next_upload_slot(
                    cfg,
                    source="drive",
                    now=now_local,
                    dry_run=dry_run,
                )
                state["last_upload_attempt_at"] = now_local.isoformat()
                _save_daemon_state(state_path, state)
                logger.info(
                    "Upload slot tick: executed=%s reason=%s clip=%s",
                    slot_report.executed,
                    slot_report.reason,
                    slot_report.clip_id or "none",
                )
                actions.append("upload_slot")
            except Exception as exc:
                state["last_upload_attempt_at"] = now_local.isoformat()
                _save_daemon_state(state_path, state)
                logger.error("Upload slot failed: %s", redact_secrets(str(exc)))
                actions.append("upload_slot_error")

        if state.get("last_backlog_date") != today_str:
            try:
                aged, _ = check_backlog_and_alert(cfg, source="drive", dry_run=dry_run)
                state["last_backlog_date"] = today_str
                _save_daemon_state(state_path, state)
                logger.info("Backlog check completed: aged_count=%d", len(aged))
                actions.append("backlog_check")
            except Exception as exc:
                logger.error("Backlog check failed: %s", redact_secrets(str(exc)))
                actions.append("backlog_check_error")

    return {"timestamp": now_local.isoformat(), "actions": actions}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ClipForge 24/7 Docker scheduler daemon")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--state-file", type=Path, default=DEFAULT_DAEMON_STATE_PATH)
    parser.add_argument("--poll-seconds", type=int, default=60)
    parser.add_argument("--once", action="store_true", help="Run a single scheduler tick and exit")
    parser.add_argument("--dry-run", action="store_true", help="Run without live uploads/deletions")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stdout,
    )

    stop_event = threading.Event()

    def _handle_stop(_signum: int, _frame: object) -> None:
        logger.info("Received shutdown signal; stopping scheduler loop.")
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_stop)

    if args.once:
        run_scheduler_tick(args.config, args.state_file, dry_run=args.dry_run)
        return 0

    poll_sec = max(10, int(args.poll_seconds))
    logger.info("ClipForge 24/7 scheduler started (poll=%ds, config=%s)", poll_sec, args.config)
    while not stop_event.is_set():
        try:
            run_scheduler_tick(args.config, args.state_file, dry_run=args.dry_run)
        except Exception as exc:
            logger.error("Unhandled scheduler tick error: %s", redact_secrets(str(exc)))
        stop_event.wait(poll_sec)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
