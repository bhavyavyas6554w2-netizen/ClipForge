"""Dry-run test script for ClipForge Phase 4 (scheduler, 50/50 Pclips split, 7-day Telegram alert, uploaders)."""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from clipforge.config import load_config  # noqa: E402
from clipforge.scheduler import run_daily_upload_batch  # noqa: E402


def _seed_dry_run_pool(sim_root: Path, base_clip: Path | None) -> tuple[Path, Path]:
    cclips_dir = sim_root / "cclips"
    pclips_dir = sim_root / "pclips"
    if sim_root.exists():
        shutil.rmtree(sim_root)
    cclips_dir.mkdir(parents=True, exist_ok=True)
    pclips_dir.mkdir(parents=True, exist_ok=True)

    now_utc = datetime.now(timezone.utc)
    payload_bytes = base_clip.read_bytes() if (base_clip and base_clip.is_file()) else b"FAKE_MP4_DRY_RUN"

    # Seed 5 fresh clips in Cclips/
    for idx in range(1, 6):
        cid = f"fresh_clip_{idx:02d}"
        mp4 = cclips_dir / f"{cid}_edited.mp4"
        meta = cclips_dir / f"{cid}_edited.json"
        mp4.write_bytes(payload_bytes)
        meta.write_text(
            json.dumps(
                {
                    "clip_id": cid,
                    "channel_name": "IShowSpeed",
                    "hook_title": f"Fresh Highlight #{idx}",
                    "tags": ["gaming", "viral"],
                    "created_at": (now_utc - timedelta(hours=2 - idx * 0.1)).isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    # Seed 4 backlog clips in Pclips/ (oldest one is 8 days old -> triggers 7-day Telegram alert)
    ages_days = [8.2, 4.0, 2.5, 1.0]
    for idx, age in enumerate(ages_days, start=1):
        cid = f"backlog_clip_{idx:02d}"
        mp4 = pclips_dir / f"{cid}_edited.mp4"
        meta = pclips_dir / f"{cid}_edited.json"
        mp4.write_bytes(payload_bytes)
        meta.write_text(
            json.dumps(
                {
                    "clip_id": cid,
                    "channel_name": "MrBeast Gaming",
                    "hook_title": f"Backlog Clip #{idx}",
                    "tags": ["clutch", "shorts"],
                    "created_at": (now_utc - timedelta(days=age)).isoformat(),
                    "queued_at": (now_utc - timedelta(days=age)).isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    return cclips_dir, pclips_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="ClipForge Phase 4 dry-run: simulates 6/day 50/50 split, 10-min slots, uploaders, and 7-day alert"
    )
    parser.add_argument(
        "--sim-dir",
        type=Path,
        default=PROJECT_ROOT / "temp" / "dry_run" / "phase4_sim",
        help="Temporary simulation directory under temp/dry_run/",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    cfg = load_config(PROJECT_ROOT / "config.json")
    assert cfg.schedule is not None
    cfg = replace(
        cfg,
        schedule=replace(
            cfg.schedule,
            state_file=args.sim_dir / "scheduler_state.json",
        ),
    )

    existing_cclips = sorted((PROJECT_ROOT / "temp" / "dry_run" / "cclips").glob("*.mp4"))
    base_clip = existing_cclips[0] if existing_cclips else None
    cclips_dir, pclips_dir = _seed_dry_run_pool(args.sim_dir, base_clip)

    sim_now = datetime.now(timezone.utc).replace(hour=7, minute=0, second=0, microsecond=0)
    report = run_daily_upload_batch(
        cfg=cfg,
        source="local",
        local_cclips_dir=cclips_dir,
        local_pclips_dir=pclips_dir,
        now=sim_now,
        force_window=True,
        wait_cadence=False,
        dry_run=True,
    )
    print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
