"""FFmpeg 1-hour video chunker using stream copy segmentation."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from clipforge.security import ensure_within_dir, sanitize_filename_component

logger = logging.getLogger(__name__)
_CHUNK_MANIFEST_NAME = ".chunk_manifest.json"


@dataclass(frozen=True)
class ChunkResult:
    """Result of probing and optionally splitting a video into 1-hour chunks."""

    source_path: Path
    duration_seconds: float
    chunks: list[Path]
    was_split: bool


def get_video_duration(video_path: Path) -> float:
    """Return video duration in seconds using ffprobe."""
    if not video_path.is_file():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    safe_video = video_path.resolve()
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(safe_video),
    ]
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"ffprobe failed for {video_path} (exit {proc.returncode}): {proc.stderr.strip()}"
        )

    raw = proc.stdout.strip()
    try:
        return float(raw)
    except ValueError as exc:
        raise RuntimeError(f"Invalid duration returned by ffprobe for {video_path}: {raw!r}") from exc


def split_into_chunks(
    video_path: Path,
    chunks_dir: Path,
    chunk_duration_seconds: int = 3600,
    overwrite: bool = False,
) -> ChunkResult:
    """Split a video into fixed-duration chunks via FFmpeg stream copy if > chunk_duration_seconds."""
    if chunk_duration_seconds <= 0:
        raise ValueError("chunk_duration_seconds must be positive")

    duration = get_video_duration(video_path)
    if duration <= float(chunk_duration_seconds):
        logger.info(
            "Video %s is %.1fs (<= %ds); no chunking required.",
            video_path.name,
            duration,
            chunk_duration_seconds,
        )
        return ChunkResult(
            source_path=video_path,
            duration_seconds=duration,
            chunks=[video_path],
            was_split=False,
        )

    safe_stem = sanitize_filename_component(video_path.stem, fallback="video")
    out_dir = ensure_within_dir(chunks_dir / safe_stem, chunks_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pattern = f"{safe_stem}_part%03d.mp4"
    manifest_path = out_dir / _CHUNK_MANIFEST_NAME

    src_stat = video_path.stat()
    if not overwrite and manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = None
        if (
            isinstance(manifest, dict)
            and manifest.get("source_size") == int(src_stat.st_size)
            and manifest.get("source_mtime_ns") == int(src_stat.st_mtime_ns)
            and int(manifest.get("chunk_duration_seconds") or 0) == int(chunk_duration_seconds)
            and isinstance(manifest.get("chunks"), list)
            and manifest["chunks"]
        ):
            reusable: list[Path] = []
            valid = True
            for fname in manifest["chunks"]:
                cand = ensure_within_dir(out_dir / Path(str(fname)).name, out_dir)
                if not cand.is_file() or cand.stat().st_size <= 0:
                    valid = False
                    break
                reusable.append(cand)
            if valid:
                logger.info("Using %d verified existing chunk(s) in %s.", len(reusable), out_dir)
                return ChunkResult(
                    source_path=video_path,
                    duration_seconds=duration,
                    chunks=reusable,
                    was_split=True,
                )

    manifest_path.unlink(missing_ok=True)
    for old_chunk in out_dir.glob(f"{safe_stem}_part*.mp4"):
        old_chunk.unlink()

    out_template = str(out_dir / pattern)
    safe_video = video_path.resolve()
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(safe_video),
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-c",
        "copy",
        "-f",
        "segment",
        "-segment_time",
        str(chunk_duration_seconds),
        "-reset_timestamps",
        "1",
        "-segment_format_options",
        "movflags=+faststart",
        out_template,
    ]

    logger.info(
        "Splitting %s (%.1fs) into %ds chunks in %s...",
        video_path.name,
        duration,
        chunk_duration_seconds,
        out_dir,
    )
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        for partial in out_dir.glob(f"{safe_stem}_part*.mp4"):
            partial.unlink(missing_ok=True)
        manifest_path.unlink(missing_ok=True)
        raise RuntimeError(
            f"ffmpeg chunking failed for {video_path} (exit {proc.returncode}): {proc.stderr.strip()}"
        )

    chunks = sorted(p for p in out_dir.glob(f"{safe_stem}_part*.mp4") if p.stat().st_size > 0)
    if not chunks:
        manifest_path.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg finished without producing chunks in {out_dir}")

    manifest_payload = json.dumps(
        {
            "source_size": int(src_stat.st_size),
            "source_mtime_ns": int(src_stat.st_mtime_ns),
            "chunk_duration_seconds": int(chunk_duration_seconds),
            "chunks": [c.name for c in chunks],
        },
        indent=2,
    )
    fd, tmp_manifest = tempfile.mkstemp(prefix=".chunk_manifest_", suffix=".tmp", dir=str(out_dir))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(manifest_payload)
        os.replace(tmp_manifest, manifest_path)
    except Exception:
        try:
            os.unlink(tmp_manifest)
        except OSError:
            pass
        raise

    return ChunkResult(
        source_path=video_path,
        duration_seconds=duration,
        chunks=chunks,
        was_split=True,
    )
