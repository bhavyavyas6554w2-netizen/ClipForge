"""Dry-run test script for ClipForge Phase 3 on 1 local clip from temp/dry_run/aclips/.

Runs Steps 7 to 10 end-to-end:
1. MediaPipe + OpenCV facecam auto-detection (no facecam forced if none exists)
2. faster-whisper word-level subtitle generation (reusing Phase 2 sidecar words or transcribing)
3. Font resolution, ASS styling/animations/filters, and ClipForge branding/watermark + end card
4. Renders a vertical 9:16 (1080x1920) MP4 into temp/dry_run/cclips/ (with optional Drive Cclips/ upload)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import replace
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from clipforge.config import load_config  # noqa: E402
from clipforge.editor.pipeline import edit_clip, probe_video_info  # noqa: E402
from clipforge.storage.gdrive import GoogleDriveClient  # noqa: E402


def _find_default_dry_run_clip(aclips_dir: Path) -> Path:
    if not aclips_dir.is_dir():
        raise FileNotFoundError(
            f"Dry-run Aclips directory not found: {aclips_dir}. "
            "Run scripts/dry_run_phase2.py first or pass --clip."
        )
    mp4s = sorted(aclips_dir.rglob("*.mp4"))
    if not mp4s:
        raise FileNotFoundError(
            f"No .mp4 clips found under {aclips_dir}. "
            "Run scripts/dry_run_phase2.py first or pass --clip."
        )
    # Prefer the highest composite_score clip if sidecar JSON exists
    best_path = mp4s[0]
    best_score = -1.0
    for mp4 in mp4s:
        meta = mp4.with_suffix(".json")
        if meta.is_file():
            try:
                data = json.loads(meta.read_text(encoding="utf-8"))
                score = float(data.get("composite_score") or 0.0)
                if score > best_score:
                    best_score = score
                    best_path = mp4
            except Exception:
                continue
    return best_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="ClipForge Phase 3 dry-run script: edits 1 clip from temp/dry_run/aclips/ into 9:16 MP4"
    )
    parser.add_argument("--clip", type=Path, default=None, help="Path to input raw clip MP4")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_ROOT / "temp" / "dry_run" / "cclips",
        help="Output directory for edited 9:16 MP4 (default: temp/dry_run/cclips)",
    )
    parser.add_argument("--layout", type=str, default=None, help="Facecam layout override")
    parser.add_argument("--font", type=str, default=None, help="Subtitle font preset override (e.g. Cinzel)")
    parser.add_argument("--animation", type=str, default=None, help="Subtitle animation override")
    parser.add_argument("--filter", dest="sub_filter", type=str, default=None, help="Subtitle filter override")
    parser.add_argument("--no-end-card", action="store_true", help="Disable end card")
    parser.add_argument(
        "--upload-drive",
        action="store_true",
        help="Actually upload edited MP4 + JSON to Google Drive Cclips/ (requires credentials)",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    cfg = load_config(PROJECT_ROOT / "config.json")
    assert cfg.editor is not None

    dry_aclips = PROJECT_ROOT / "temp" / "dry_run" / "aclips"
    clip_path = args.clip or _find_default_dry_run_clip(dry_aclips)
    if not clip_path.is_file():
        print(f"Input clip not found: {clip_path}", file=sys.stderr)
        return 1

    editor_cfg = replace(cfg.editor, output_dir=args.output_dir)
    if args.layout is not None:
        editor_cfg = replace(editor_cfg, facecam=replace(editor_cfg.facecam, layout=args.layout))
    sub_cfg = editor_cfg.subtitles
    if args.font is not None:
        sub_cfg = replace(sub_cfg, font=args.font)
    if args.animation is not None:
        sub_cfg = replace(sub_cfg, animation=args.animation)
    if args.sub_filter is not None:
        sub_cfg = replace(sub_cfg, filter=args.sub_filter)
    editor_cfg = replace(editor_cfg, subtitles=sub_cfg)
    if args.no_end_card:
        editor_cfg = replace(editor_cfg, branding=replace(editor_cfg.branding, end_card_enabled=False))

    drive_client = None
    if args.upload_drive:
        assert cfg.drive is not None
        drive_client = GoogleDriveClient.from_config(cfg.drive)

    print(f"[Phase 3 Dry-Run] Editing clip: {clip_path}")
    result = edit_clip(
        clip_path=clip_path,
        editor_cfg=editor_cfg,
        drive_client=drive_client,
        upload_to_drive=args.upload_drive,
    )

    out_w, out_h, out_dur, has_audio = probe_video_info(result.output_path)
    summary = {
        "clip_id": result.clip_id,
        "source_clip": str(result.source_clip_path),
        "edited_mp4": str(result.output_path),
        "edited_json": str(result.metadata_path),
        "resolution": f"{out_w}x{out_h}",
        "aspect_ratio": round(out_w / float(out_h), 4),
        "duration_seconds": round(out_dur, 3),
        "has_audio": has_audio,
        "facecam_detected": result.facecam_detected,
        "facecam_layout": result.facecam_layout,
        "subtitle_font": result.subtitle_font,
        "subtitle_animation": result.subtitle_animation,
        "subtitle_filter": result.subtitle_filter,
        "word_count": result.word_count,
        "end_card_applied": result.end_card_applied,
        "drive_cclips_preview": (
            {"video_file_id": result.drive_video_file_id, "meta_file_id": result.drive_metadata_file_id}
            if args.upload_drive
            else f"Would upload {result.output_path.name} + {result.metadata_path.name} -> Drive Cclips/"
        ),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if out_w != 1080 or out_h != 1920:
        print(f"Expected 1080x1920 output, got {out_w}x{out_h}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
