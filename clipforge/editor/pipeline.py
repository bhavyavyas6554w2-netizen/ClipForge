"""Phase 3 Steps 7-10: End-to-end clip editing pipeline and Google Drive Cclips/ output."""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from clipforge.config import DriveConfig, EditorConfig
from clipforge.editor.branding import (
    create_end_card_png,
    create_watermark_png,
    resolve_watermark_xy,
)
from clipforge.editor.facecam import (
    FacecamDetectionResult,
    FrameFaceDetector,
    build_facecam_filter_graph,
    detect_facecam_region,
    normalize_facecam_layout,
)
from clipforge.editor.subtitles import (
    escape_ffmpeg_filter_path,
    normalize_animation_name,
    normalize_filter_name,
    prepare_subtitles_for_clip,
)
from clipforge.storage.gdrive import GoogleDriveClient

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EditedClipResult:
    """Output artifact metadata from editing one raw clip into a 9:16 short."""

    clip_id: str
    source_clip_path: Path
    output_path: Path
    metadata_path: Path
    channel_name: str
    hook_title: str
    width: int
    height: int
    duration_seconds: float
    facecam_detected: bool
    facecam_layout: str
    subtitle_font: str
    subtitle_animation: str
    subtitle_filter: str
    word_count: int
    end_card_applied: bool
    drive_video_file_id: str | None = None
    drive_metadata_file_id: str | None = None
    created_at: str = ""
    video_id: str = ""
    start_sec: float | None = None
    end_sec: float | None = None


def probe_video_info(video_path: Path) -> tuple[int, int, float, bool]:
    """Probe (width, height, duration_seconds, has_audio) via ffprobe."""
    if not video_path.is_file():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "stream=codec_type,width,height",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {video_path}: {proc.stderr.strip()}")

    data = json.loads(proc.stdout or "{}")
    width = 0
    height = 0
    has_audio = False
    for stream in data.get("streams") or []:
        ctype = stream.get("codec_type")
        if ctype == "video" and width == 0:
            width = int(stream.get("width") or 0)
            height = int(stream.get("height") or 0)
        elif ctype == "audio":
            has_audio = True

    duration = float((data.get("format") or {}).get("duration") or 0.0)
    if width <= 0 or height <= 0:
        raise RuntimeError(f"Could not read video dimensions from {video_path}")
    return width, height, duration, has_audio


def _load_clip_sidecar(clip_path: Path, metadata_path: Path | None) -> dict[str, Any]:
    candidate = metadata_path or clip_path.with_suffix(".json")
    if candidate.is_file():
        try:
            loaded = json.loads(candidate.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                return loaded
        except Exception as exc:
            logger.warning("Failed to parse clip metadata %s: %s", candidate, exc)
    return {}


def _edited_app_properties(result: EditedClipResult) -> dict[str, str]:
    raw = {
        "clip_id": result.clip_id,
        "channel_name": result.channel_name,
        "facecam_layout": result.facecam_layout,
        "facecam_detected": "true" if result.facecam_detected else "false",
        "subtitle_font": result.subtitle_font,
        "subtitle_animation": result.subtitle_animation,
        "subtitle_filter": result.subtitle_filter,
        "duration_seconds": f"{result.duration_seconds:.3f}",
        "resolution": f"{result.width}x{result.height}",
        "stage": "cclips",
    }
    if result.video_id:
        raw["video_id"] = result.video_id
    if result.start_sec is not None:
        raw["start_sec"] = f"{result.start_sec:.3f}"
    if result.end_sec is not None:
        raw["end_sec"] = f"{result.end_sec:.3f}"
    safe: dict[str, str] = {}
    for k, v in raw.items():
        budget = max(0, 120 - len(k.encode("utf-8")))
        encoded = str(v).encode("utf-8")[:budget].decode("utf-8", errors="ignore")
        safe[k] = encoded
    return safe


def upload_edited_clip_to_cclips(
    result: EditedClipResult,
    drive_client: GoogleDriveClient,
    overwrite: bool = True,
) -> EditedClipResult:
    """Upload an edited 9:16 MP4 and its sidecar JSON to Google Drive Cclips/."""
    app_props = _edited_app_properties(result)
    video_file = drive_client.upload_file(
        local_path=result.output_path,
        folder="Cclips",
        mimetype="video/mp4",
        app_properties=app_props,
        description=f"{result.channel_name} | {result.hook_title} | {result.width}x{result.height}",
        overwrite=overwrite,
    )
    meta_file = drive_client.upload_file(
        local_path=result.metadata_path,
        folder="Cclips",
        mimetype="application/json",
        app_properties={"clip_id": app_props["clip_id"], "kind": "edited_clip_metadata"},
        overwrite=overwrite,
    )

    updated = replace(
        result,
        drive_video_file_id=video_file.id,
        drive_metadata_file_id=meta_file.id,
    )
    payload = asdict(updated)
    payload["source_clip_path"] = str(updated.source_clip_path)
    payload["output_path"] = str(updated.output_path)
    payload["metadata_path"] = str(updated.metadata_path)
    updated.metadata_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return updated


def edit_clip(
    clip_path: Path,
    editor_cfg: EditorConfig,
    metadata_path: Path | None = None,
    output_dir: Path | None = None,
    face_detector: FrameFaceDetector | None = None,
    whisper_model: Any | None = None,
    drive_client: GoogleDriveClient | None = None,
    upload_to_drive: bool = False,
    allow_font_download: bool = True,
) -> EditedClipResult:
    """Run Steps 7-10 on one raw clip: facecam layout, word subtitles, branding, and Cclips output."""
    clip_path = Path(clip_path)
    sidecar = _load_clip_sidecar(clip_path, metadata_path)

    clip_id = str(sidecar.get("clip_id") or clip_path.stem)
    channel_name = str(sidecar.get("channel_name") or "")
    hook_title = str(sidecar.get("hook_title") or clip_id)
    video_id = str(sidecar.get("video_id") or "")
    raw_start = sidecar.get("start_sec") if sidecar.get("start_sec") is not None else sidecar.get("start_seconds")
    raw_end = sidecar.get("end_sec") if sidecar.get("end_sec") is not None else sidecar.get("end_seconds")
    start_sec = float(raw_start) if raw_start not in (None, "") else None
    end_sec = float(raw_end) if raw_end not in (None, "") else None
    existing_words = sidecar.get("words") if isinstance(sidecar.get("words"), list) else None

    src_w, src_h, src_duration, has_audio = probe_video_info(clip_path)
    target_w = editor_cfg.target_width
    target_h = editor_cfg.target_height

    if editor_cfg.facecam.enabled:
        detection = detect_facecam_region(
            video_path=clip_path,
            facecam_cfg=editor_cfg.facecam,
            detector=face_detector,
        )
    else:
        detection = FacecamDetectionResult(
            found=False,
            region=None,
            source_width=src_w,
            source_height=src_h,
            detector_backend="disabled",
            reason="Facecam disabled in configuration",
        )

    dest_dir = Path(output_dir or editor_cfg.output_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = dest_dir / f"{clip_id}_edited.mp4"
    out_meta = dest_dir / f"{clip_id}_edited.json"

    with tempfile.TemporaryDirectory(prefix="clipforge_edit_") as tmp_dir_str:
        work_dir = Path(tmp_dir_str)

        ass_path, resolved_font, vignette_path, words = prepare_subtitles_for_clip(
            clip_path=clip_path,
            subtitles_cfg=editor_cfg.subtitles,
            work_dir=work_dir,
            existing_words=existing_words,
            clip_duration=src_duration,
            canvas_w=target_w,
            canvas_h=target_h,
            whisper_model=whisper_model,
            allow_font_download=allow_font_download,
        )

        # Build FFmpeg inputs & filter_complex graph
        ffmpeg_inputs: list[Path] = [clip_path]
        extra_input_flags: list[list[str]] = [[]]

        face_filters, face_inputs, cur_v, applied_layout = build_facecam_filter_graph(
            source_w=src_w,
            source_h=src_h,
            target_w=target_w,
            target_h=target_h,
            facecam_cfg=editor_cfg.facecam,
            detection=detection,
            work_dir=work_dir,
            input_index_start=len(ffmpeg_inputs),
        )
        for p in face_inputs:
            ffmpeg_inputs.append(p)
            extra_input_flags.append([])

        filter_chains = list(face_filters)

        if vignette_path is not None:
            vig_idx = len(ffmpeg_inputs)
            ffmpeg_inputs.append(vignette_path)
            extra_input_flags.append([])
            filter_chains.append(f"{cur_v}[{vig_idx}:v]overlay=0:0:eof_action=repeat[v_vig]")
            cur_v = "[v_vig]"

        if ass_path is not None and resolved_font is not None:
            ass_esc = escape_ffmpeg_filter_path(ass_path)
            fonts_esc = escape_ffmpeg_filter_path(resolved_font.fonts_dir)
            filter_chains.append(
                f"{cur_v}ass=filename='{ass_esc}':fontsdir='{fonts_esc}'[v_sub]"
            )
            cur_v = "[v_sub]"

        end_card_applied = False
        if editor_cfg.branding.enabled:
            wm_path, wm_w, wm_h = create_watermark_png(
                brand_text=editor_cfg.branding.brand_text,
                out_path=work_dir / "watermark.png",
                opacity=editor_cfg.branding.watermark_opacity,
                font_path=resolved_font.font_path if resolved_font else None,
            )
            avoid_corner = (
                editor_cfg.facecam.position.strip().lower().replace("-", "_")
                if applied_layout in {"round", "square"}
                else None
            )
            wm_xy = resolve_watermark_xy(
                canvas_w=target_w,
                canvas_h=target_h,
                badge_w=wm_w,
                badge_h=wm_h,
                position=editor_cfg.branding.watermark_position,
                avoid_corner=avoid_corner,
            )
            if wm_xy is not None:
                wm_idx = len(ffmpeg_inputs)
                ffmpeg_inputs.append(wm_path)
                extra_input_flags.append([])
                filter_chains.append(
                    f"{cur_v}[{wm_idx}:v]overlay={wm_xy[0]}:{wm_xy[1]}:eof_action=repeat[v_wm]"
                )
                cur_v = "[v_wm]"

        # Normalize main video and audio streams
        fps = max(15, int(editor_cfg.fps))
        filter_chains.append(f"{cur_v}fps={fps},format=yuv420p,setsar=1,setpts=PTS-STARTPTS[v_main]")
        if has_audio:
            filter_chains.append(
                "[0:a]aresample=44100,aformat=sample_fmts=fltp:sample_rates=44100:"
                "channel_layouts=stereo,asetpts=PTS-STARTPTS[a_main]"
            )
        else:
            dur_safe = max(0.5, src_duration)
            filter_chains.append(f"anullsrc=r=44100:cl=stereo:d={dur_safe:.3f}[a_main]")

        if (
            editor_cfg.branding.enabled
            and editor_cfg.branding.end_card_enabled
            and editor_cfg.branding.end_card_seconds > 0.0
        ):
            card_secs = float(editor_cfg.branding.end_card_seconds)
            card_frames = max(1, int(round(card_secs * fps)))
            card_png = create_end_card_png(
                branding_cfg=editor_cfg.branding,
                out_path=work_dir / "end_card.png",
                width=target_w,
                height=target_h,
                channel_name=channel_name,
                font_path=resolved_font.font_path if resolved_font else None,
            )
            card_idx = len(ffmpeg_inputs)
            ffmpeg_inputs.append(card_png)
            extra_input_flags.append([])
            filter_chains.append(
                f"[{card_idx}:v]loop=loop={card_frames - 1}:size=1:start=0,"
                f"setpts=N/({fps}*TB),fps={fps},format=yuv420p,setsar=1[v_card]"
            )
            filter_chains.append(f"anullsrc=r=44100:cl=stereo:d={card_secs:.3f}[a_card]")
            filter_chains.append("[v_main][a_main][v_card][a_card]concat=n=2:v=1:a=1[v_out][a_out]")
            v_map, a_map = "[v_out]", "[a_out]"
            end_card_applied = True
        else:
            v_map, a_map = "[v_main]", "[a_main]"

        filter_complex_str = ";".join(filter_chains)

        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-threads",
            "2",
            "-filter_threads",
            "2",
            "-filter_complex_threads",
            "2",
        ]
        for flags, inp in zip(extra_input_flags, ffmpeg_inputs):
            cmd.extend(flags)
            cmd.extend(["-i", str(inp)])
        cmd.extend(
            [
                "-filter_complex",
                filter_complex_str,
                "-map",
                v_map,
                "-map",
                a_map,
                "-c:v",
                "libx264",
                "-preset",
                editor_cfg.video_preset,
                "-crf",
                str(editor_cfg.video_crf),
                "-threads",
                "2",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                editor_cfg.audio_bitrate,
                "-movflags",
                "+faststart",
                str(out_mp4),
            ]
        )

        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"FFmpeg edit failed for {clip_path} (exit {proc.returncode}): {proc.stderr.strip()}"
            )

    out_w, out_h, out_dur, _ = probe_video_info(out_mp4)
    canonical_anim = normalize_animation_name(editor_cfg.subtitles.animation)
    canonical_filter = normalize_filter_name(editor_cfg.subtitles.filter)
    created_at = datetime.now(timezone.utc).isoformat()

    result = EditedClipResult(
        clip_id=clip_id,
        source_clip_path=clip_path,
        output_path=out_mp4,
        metadata_path=out_meta,
        channel_name=channel_name,
        hook_title=hook_title,
        width=out_w,
        height=out_h,
        duration_seconds=round(out_dur, 3),
        facecam_detected=detection.found,
        facecam_layout=applied_layout if detection.found else f"none (configured={normalize_facecam_layout(editor_cfg.facecam.layout)})",
        subtitle_font=resolved_font.preset_name if resolved_font else editor_cfg.subtitles.font,
        subtitle_animation=canonical_anim,
        subtitle_filter=canonical_filter,
        word_count=len(words),
        end_card_applied=end_card_applied,
        created_at=created_at,
        video_id=video_id,
        start_sec=start_sec,
        end_sec=end_sec,
    )

    payload = asdict(result)
    payload["source_clip_path"] = str(result.source_clip_path)
    payload["output_path"] = str(result.output_path)
    payload["metadata_path"] = str(result.metadata_path)
    out_meta.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    if upload_to_drive:
        if drive_client is None:
            raise ValueError("upload_to_drive=True requires drive_client or config")
        result = upload_edited_clip_to_cclips(result, drive_client=drive_client)

    return result


def edit_clip_from_drive(
    drive_file_id: str,
    editor_cfg: EditorConfig,
    drive_cfg: DriveConfig | None = None,
    drive_client: GoogleDriveClient | None = None,
    metadata_file_id: str | None = None,
    upload_to_drive: bool = True,
    whisper_model: Any | None = None,
) -> EditedClipResult:
    """Download a selected clip from Drive Aclips/, edit it, and save to Drive Cclips/."""
    client = drive_client
    if client is None:
        if drive_cfg is None:
            raise ValueError("Either drive_client or drive_cfg must be provided")
        client = GoogleDriveClient.from_config(drive_cfg)

    with tempfile.TemporaryDirectory(prefix="clipforge_drive_edit_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        raw_mp4 = tmp_dir / f"{drive_file_id}.mp4"
        client.download_file(drive_file_id, raw_mp4)
        raw_meta: Path | None = None
        if metadata_file_id:
            raw_meta = tmp_dir / f"{drive_file_id}.json"
            client.download_file(metadata_file_id, raw_meta)

        return edit_clip(
            clip_path=raw_mp4,
            editor_cfg=editor_cfg,
            metadata_path=raw_meta,
            whisper_model=whisper_model,
            drive_client=client,
            upload_to_drive=upload_to_drive,
        )
