"""Dry-run test script for ClipForge Phase 2 on 1 local video chunk.

Runs Steps 4 to 6 end-to-end against a single local chunk:
1. Best-moment extraction (FFmpeg audio + librosa RMS/onset peaks + faster-whisper + FreeLLMAPI/fallback)
2. Google Drive Aclips/ upload preview (or live upload with --upload-drive)
3. Cross-channel Top-6 selector over the extracted local clips

If --chunk is omitted, generates a 30-second synthetic MP4 chunk in temp/dry_run/sample_chunk.mp4.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from clipforge.config import MomentsConfig, load_config  # noqa: E402
from clipforge.scanner.moment_extractor import extract_best_moments  # noqa: E402
from clipforge.scanner.selector import select_top_clips_from_local  # noqa: E402
from clipforge.storage.gdrive import GoogleDriveClient, clip_to_app_properties  # noqa: E402


def _try_synthesize_speech_wav(text: str, wav_path: Path) -> bool:
    """Use built-in Windows SpeechSynthesizer to generate real spoken WAV if available."""
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.SetOutputToWaveFile($env:CLIPFORGE_TTS_WAV); "
        "$s.Speak($env:CLIPFORGE_TTS_TEXT); "
        "$s.Dispose()"
    )
    proc_env = os.environ.copy()
    proc_env["CLIPFORGE_TTS_WAV"] = str(wav_path)
    proc_env["CLIPFORGE_TTS_TEXT"] = text
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        env=proc_env,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode == 0 and wav_path.is_file() and wav_path.stat().st_size > 0


def _generate_sample_chunk(out_path: Path) -> Path:
    """Create a 30s synthetic MP4 chunk with quiet baseline + 2 loud speech/energy bursts."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    speech1 = out_path.parent / "_speech1.wav"
    speech2 = out_path.parent / "_speech2.wav"
    has_tts = _try_synthesize_speech_wav(
        "Oh my god, no way! Wait, what just happened right there?",
        speech1,
    ) and _try_synthesize_speech_wav(
        "Let's go! That was the craziest clutch ever!",
        speech2,
    )

    try:
        if has_tts:
            filter_complex = (
                "sine=frequency=200:duration=30,volume=0.03[base];"
                "[1:a]adelay=5000|5000,volume=1.8[s1];"
                "[2:a]adelay=19000|19000,volume=1.8[s2];"
                "[base][s1][s2]amix=inputs=3:duration=first:normalize=0[aout]"
            )
            cmd = [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=duration=30:size=640x360:rate=24",
                "-i",
                str(speech1),
                "-i",
                str(speech2),
                "-filter_complex",
                filter_complex,
                "-map",
                "0:v:0",
                "-map",
                "[aout]",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-c:a",
                "aac",
                str(out_path),
            ]
        else:
            filter_complex = (
                "sine=frequency=200:duration=30,volume=0.05[base];"
                "sine=frequency=880:duration=3,adelay=5000|5000,volume=0.9[b1];"
                "sine=frequency=660:duration=4,adelay=20000|20000,volume=0.9[b2];"
                "[base][b1][b2]amix=inputs=3:duration=first:normalize=0[aout]"
            )
            cmd = [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=duration=30:size=640x360:rate=24",
                "-filter_complex",
                filter_complex,
                "-map",
                "0:v:0",
                "-map",
                "[aout]",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-c:a",
                "aac",
                str(out_path),
            ]
        subprocess.run(cmd, check=True)
    finally:
        for tmp_wav in (speech1, speech2):
            if tmp_wav.is_file():
                tmp_wav.unlink()
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="ClipForge Phase 2 dry-run test script for 1 local chunk"
    )
    parser.add_argument(
        "--chunk",
        type=Path,
        default=None,
        help="Path to a local MP4 chunk (if omitted, generates a 30s sample chunk)",
    )
    parser.add_argument("--channel", type=str, default="IShowSpeed", help="Channel name label")
    parser.add_argument("--video-id", type=str, default="dry_run_vid", help="Video ID label")
    parser.add_argument(
        "--whisper-model",
        type=str,
        default="tiny",
        help="faster-whisper model size for dry-run (default: tiny)",
    )
    parser.add_argument(
        "--min-seconds",
        type=float,
        default=6.0,
        help="Minimum extracted clip duration in seconds (default: 6.0 for short dry-run chunks)",
    )
    parser.add_argument(
        "--max-seconds",
        type=float,
        default=15.0,
        help="Maximum extracted clip duration in seconds (default: 15.0 for short dry-run chunks)",
    )
    parser.add_argument(
        "--target-seconds",
        type=float,
        default=10.0,
        help="Target extracted clip duration in seconds (default: 10.0)",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=0.30,
        help="Minimum composite score threshold (default: 0.30 for dry-run)",
    )
    parser.add_argument(
        "--upload-drive",
        action="store_true",
        help="Actually upload extracted clips to Google Drive Aclips/ (requires credentials)",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    cfg = load_config(PROJECT_ROOT / "config.json")
    dry_dir = PROJECT_ROOT / "temp" / "dry_run"
    aclips_dir = dry_dir / "aclips"

    chunk_path = args.chunk
    if chunk_path is None:
        chunk_path = _generate_sample_chunk(dry_dir / "sample_chunk.mp4")
        print(f"[Dry-Run] Generated sample 30s chunk: {chunk_path}")
    elif not chunk_path.is_file():
        print(f"Chunk file not found: {chunk_path}", file=sys.stderr)
        return 1

    base_moments = cfg.moments or MomentsConfig(clips_dir=aclips_dir)
    moments_cfg = MomentsConfig(
        clips_dir=aclips_dir,
        min_clip_seconds=args.min_seconds,
        max_clip_seconds=args.max_seconds,
        target_clip_seconds=args.target_seconds,
        min_gap_seconds=min(base_moments.min_gap_seconds, 4.0),
        energy_threshold_z=0.9,
        min_score_threshold=args.min_score,
        whisper_model=args.whisper_model,
        whisper_device=base_moments.whisper_device,
        whisper_compute_type=base_moments.whisper_compute_type,
        whisper_language=base_moments.whisper_language,
        freellm_model=base_moments.freellm_model,
        freellm_timeout_seconds=base_moments.freellm_timeout_seconds,
        reencode_clips=True,
    )

    ch = cfg.get_channel(args.channel)
    channel_name = ch.name if ch else args.channel
    channel_id = ch.channel_id if ch else "local_dry_run"

    print("[Step 4] Running best-moment extractor (librosa + faster-whisper + Multi-Provider AI/fallback)...")
    extracted = extract_best_moments(
        chunk_path=chunk_path,
        moments_cfg=moments_cfg,
        freellm_cfg=cfg.freellm,
        ai_cfg=cfg.ai,
        channel_name=channel_name,
        channel_id=channel_id,
        video_id=args.video_id,
        video_title=chunk_path.stem,
        output_dir=aclips_dir,
    )
    print(f"[Step 4] Extracted {len(extracted)} raw clip(s) into {aclips_dir}")

    print("[Step 5] Checking Google Drive Aclips/ upload payload...")
    if args.upload_drive:
        if cfg.drive is None:
            raise RuntimeError("Drive configuration missing")
        drive_client = GoogleDriveClient.from_config(cfg.drive)
        folders = drive_client.ensure_stage_folders()
        print(f"  Drive folders verified: {folders}")
        for clip in extracted:
            vf, mf = drive_client.upload_clip_with_metadata(clip, folder="Aclips")
            print(f"  Uploaded {vf.name} (id={vf.id}) + {mf.name} (id={mf.id})")
    else:
        for clip in extracted:
            props = clip_to_app_properties(clip)
            print(
                f"  [Dry-Run Drive Preview] Would upload {clip.clip_path.name} -> Aclips/ "
                f"appProperties={json.dumps(props)}"
            )

    print("[Step 6] Running cross-channel Top-6 selector over local Aclips/...")
    manifest_path = dry_dir / "top_6_selection.json"
    selection = select_top_clips_from_local(
        clips_dir=aclips_dir,
        top_k=cfg.drive.top_k if cfg.drive else 6,
        target_clip_seconds=moments_cfg.target_clip_seconds,
        manifest_output=manifest_path,
    )
    print(json.dumps(selection.to_dict(), indent=2))
    print(f"[Dry-Run] Selection manifest saved to {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
