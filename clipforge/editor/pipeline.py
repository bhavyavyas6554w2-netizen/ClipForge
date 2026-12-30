"""Phase 3 Steps 7-10: End-to-end clip editing pipeline and Google Drive Cclips/ output."""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from clipforge.campaigns.models import CampaignBrief
from clipforge.config import ChannelConfig, DriveConfig, EditorConfig
from clipforge.security import ensure_within_dir, sanitize_filename_component
from clipforge.editor.branding import (
    clean_creator_name,
    create_end_card_png,
    create_watermark_png,
    resolve_base_creator_name,
    resolve_creator_name,
    resolve_watermark_xy,
    strip_creator_name_suffixes,
)
from clipforge.editor.facecam import (
    FacecamDetectionResult,
    FrameFaceDetector,
    build_facecam_filter_graph,
    detect_facecam_region,
    normalize_facecam_layout,
)
from clipforge.editor.music import (
    MusicFilterGraph,
    build_music_audio_filter,
    resolve_music_file,
    select_music_track,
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
    transcript: str = ""
    tags: list[str] = field(default_factory=list)
    campaign_id: str = ""
    campaign_name: str = ""
    music_track: dict[str, Any] | None = None
    music_volume_mode: str | None = None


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
    if result.campaign_id:
        raw["campaign_id"] = result.campaign_id
    if result.music_track:
        raw["music_track"] = str(result.music_track.get("id") or result.music_track.get("filename") or "")
    if result.music_volume_mode:
        raw["music_volume_mode"] = result.music_volume_mode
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
    campaign: CampaignBrief | None = None,
    assigned_music_track_id: str | None = None,
    record_music_history: bool = True,
    channels: Sequence[ChannelConfig] | None = None,
    creator_handle: str | None = None,
) -> EditedClipResult:
    """Run Steps 7-10 on one raw clip: facecam layout, word subtitles, branding, and Cclips output."""
    clip_path = Path(clip_path)
    sidecar = _load_clip_sidecar(clip_path, metadata_path)

    clip_id = str(sidecar.get("clip_id") or clip_path.stem)
    channel_name = clean_creator_name(sidecar.get("channel_name")) or resolve_creator_name(sidecar)
    resolved_handle = (
        strip_creator_name_suffixes(creator_handle)
        if creator_handle and str(creator_handle).strip()
        else resolve_base_creator_name(sidecar, channels=channels, fallback=channel_name)
    )
    hook_title = str(sidecar.get("hook_title") or clip_id)
    video_id = str(sidecar.get("video_id") or "")
    raw_start = sidecar.get("start_sec") if sidecar.get("start_sec") is not None else sidecar.get("start_seconds")
    raw_end = sidecar.get("end_sec") if sidecar.get("end_sec") is not None else sidecar.get("end_seconds")
    start_sec = float(raw_start) if raw_start not in (None, "") else None
    end_sec = float(raw_end) if raw_end not in (None, "") else None
    existing_words = sidecar.get("words") if isinstance(sidecar.get("words"), list) else None
    raw_score = sidecar.get("composite_score")
    clip_score = float(raw_score) if raw_score not in (None, "") else None
    raw_energy = sidecar.get("audio_score")
    clip_energy = float(raw_energy) if raw_energy not in (None, "") else None
    raw_tags_init = sidecar.get("tags")
    clip_tags = [str(t).strip() for t in raw_tags_init if str(t).strip()] if isinstance(raw_tags_init, list) else None
    campaign_id = campaign.id if campaign is not None else str(sidecar.get("campaign_id") or "")
    campaign_name = campaign.name if campaign is not None else str(sidecar.get("campaign_name") or "")

    eff_editor_cfg = editor_cfg
    if campaign is not None and campaign.watermark_text.strip():
        eff_editor_cfg = replace(
            editor_cfg,
            branding=replace(
                editor_cfg.branding,
                enabled=True,
                brand_text=campaign.watermark_text.strip(),
            ),
        )
    editor_cfg = eff_editor_cfg

    src_w, src_h, raw_duration, has_audio = probe_video_info(clip_path)
    trim_lead_seconds = max(0.0, float(sidecar.get("trim_lead_seconds") or 0.0))
    raw_target_dur = sidecar.get("target_duration_seconds")
    if trim_lead_seconds >= max(0.0, raw_duration - 0.5):
        trim_lead_seconds = 0.0
    if raw_target_dur not in (None, ""):
        eff_duration = min(float(raw_target_dur), max(0.5, raw_duration - trim_lead_seconds))
    else:
        eff_duration = max(0.5, raw_duration - trim_lead_seconds)
    src_duration = eff_duration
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
    safe_clip_stem = sanitize_filename_component(clip_id, fallback="clip")
    out_mp4 = ensure_within_dir(dest_dir / f"{safe_clip_stem}_edited.mp4", dest_dir)
    out_meta = ensure_within_dir(dest_dir / f"{safe_clip_stem}_edited.json", dest_dir)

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
            trim_lead_seconds=trim_lead_seconds,
        )

        # Normalize source FPS and timestamps BEFORE heavy per-frame overlays/subtitles/blur.
        # If Stage 1 used keyframe-aligned -c copy, seek trim_lead_seconds frame-accurately here.
        fps = max(15, int(editor_cfg.fps))
        ffmpeg_inputs: list[Path] = [clip_path]
        input0_flags: list[str] = []
        if trim_lead_seconds > 0.0:
            input0_flags = ["-ss", f"{trim_lead_seconds:.3f}", "-t", f"{src_duration:.3f}"]
        elif raw_target_dur not in (None, "") and raw_duration > (src_duration + 0.5):
            input0_flags = ["-t", f"{src_duration:.3f}"]
        extra_input_flags: list[list[str]] = [input0_flags]

        face_filters, face_inputs, cur_v, applied_layout = build_facecam_filter_graph(
            source_w=src_w,
            source_h=src_h,
            target_w=target_w,
            target_h=target_h,
            facecam_cfg=editor_cfg.facecam,
            detection=detection,
            work_dir=work_dir,
            input_index_start=len(ffmpeg_inputs),
            source_label="[src_v]",
            fps=fps,
            creator_handle=resolved_handle,
            font_path=resolved_font.font_path if resolved_font else None,
        )
        for p in face_inputs:
            ffmpeg_inputs.append(p)
            extra_input_flags.append([])

        filter_chains = [f"[0:v]fps={fps},setpts=PTS-STARTPTS[src_v]"] + list(face_filters)

        if vignette_path is not None:
            vig_idx = len(ffmpeg_inputs)
            ffmpeg_inputs.append(vignette_path)
            extra_input_flags.append(["-loop", "1", "-framerate", str(fps)])
            filter_chains.append(f"[{vig_idx}:v]format=rgba,setpts=PTS-STARTPTS[vig_rgba]")
            filter_chains.append(
                f"{cur_v}[vig_rgba]overlay=0:0:shortest=1:eof_action=repeat:format=auto[v_vig]"
            )
            cur_v = "[v_vig]"

        if ass_path is not None and resolved_font is not None:
            ass_esc = escape_ffmpeg_filter_path(ass_path)
            fonts_esc = escape_ffmpeg_filter_path(resolved_font.fonts_dir)
            filter_chains.append(
                f"{cur_v}ass=filename='{ass_esc}':fontsdir='{fonts_esc}'[v_sub]"
            )
            cur_v = "[v_sub]"

        end_card_applied = False
        watermark_applied = False
        watermark_xy: tuple[int, int] | None = None
        if editor_cfg.branding.enabled:
            wm_path, wm_w, wm_h = create_watermark_png(
                brand_text=editor_cfg.branding.brand_text,
                out_path=work_dir / "watermark.png",
                opacity=editor_cfg.branding.watermark_opacity,
                font_path=resolved_font.font_path if resolved_font else None,
                branding_cfg=editor_cfg.branding,
            )
            wm_pos_norm = editor_cfg.branding.watermark_position.strip().lower().replace("-", "_")
            avoid_corner = (
                editor_cfg.facecam.position.strip().lower().replace("-", "_")
                if applied_layout in {"round", "square"} and wm_pos_norm != "custom"
                else None
            )
            wm_xy = resolve_watermark_xy(
                canvas_w=target_w,
                canvas_h=target_h,
                badge_w=wm_w,
                badge_h=wm_h,
                position=editor_cfg.branding.watermark_position,
                avoid_corner=avoid_corner,
                x_percent=editor_cfg.branding.watermark_x_percent,
                y_percent=editor_cfg.branding.watermark_y_percent,
            )
            if wm_xy is not None:
                wm_idx = len(ffmpeg_inputs)
                ffmpeg_inputs.append(wm_path)
                extra_input_flags.append(["-loop", "1", "-framerate", str(fps)])
                filter_chains.append(f"[{wm_idx}:v]format=rgba,setpts=PTS-STARTPTS[wm_rgba]")
                filter_chains.append(
                    f"{cur_v}[wm_rgba]overlay={wm_xy[0]}:{wm_xy[1]}:shortest=1:eof_action=repeat:format=auto[v_wm]"
                )
                cur_v = "[v_wm]"
                watermark_applied = True
                watermark_xy = wm_xy

        logger.info(
            "Editing clip %s: creator=%r facecam_found=%s zone=%s layout=%s "
            "watermark_applied=%s watermark_xy=%s trim_lead=%.3fs",
            clip_id,
            channel_name,
            detection.found,
            detection.facecam_zone,
            applied_layout,
            watermark_applied,
            watermark_xy,
            trim_lead_seconds,
        )

        # Resolve optional background music track before audio stream normalization
        music_cfg = editor_cfg.music
        applied_music_track: dict[str, Any] | None = None
        applied_music_volume_mode: str | None = None
        music_graph: MusicFilterGraph | None = None
        if music_cfg.enabled:
            history_path = music_cfg.history_file or (dest_dir.parent / "music_history.json")
            selected_track = select_music_track(
                music_cfg=music_cfg,
                clip_score=clip_score,
                clip_energy=clip_energy,
                clip_tags=clip_tags,
                clip_id=clip_id,
                history_path=history_path,
                drive_client=drive_client,
                require_available_file=True,
                assigned_track_id=assigned_music_track_id,
                record_history=record_music_history,
            )
            if selected_track is not None:
                resolved_music = resolve_music_file(
                    track=selected_track,
                    music_cfg=music_cfg,
                    work_dir=work_dir,
                    drive_client=drive_client,
                )
                if resolved_music is not None:
                    music_idx = len(ffmpeg_inputs)
                    music_graph = build_music_audio_filter(
                        music_input_index=music_idx,
                        clip_duration=src_duration,
                        music_cfg=music_cfg,
                        has_source_audio=has_audio,
                        voice_input_label="[a_voice_raw]",
                        output_label="[a_main]",
                    )
                    ffmpeg_inputs.append(resolved_music.file_path)
                    extra_input_flags.append(music_graph.input_flags)
                    applied_music_track = {
                        "id": resolved_music.track.id,
                        "title": resolved_music.track.title,
                        "filename": resolved_music.track.filename,
                        "mood": resolved_music.track.mood,
                        "energy": resolved_music.track.energy,
                        "origin": resolved_music.origin,
                    }
                    applied_music_volume_mode = music_graph.volume_mode

        # Normalize final video pixel format and audio streams
        filter_chains.append(f"{cur_v}format=yuv420p,setsar=1[v_main]")
        voice_out_label = "[a_voice_raw]" if music_graph is not None else "[a_main]"
        if has_audio:
            filter_chains.append(
                "[0:a]aresample=44100,aformat=sample_fmts=fltp:sample_rates=44100:"
                f"channel_layouts=stereo,asetpts=PTS-STARTPTS{voice_out_label}"
            )
        else:
            dur_safe = max(0.5, src_duration)
            filter_chains.append(f"anullsrc=r=44100:cl=stereo:d={dur_safe:.3f}{voice_out_label}")

        if music_graph is not None:
            filter_chains.extend(music_graph.filter_chains)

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
    resolved_transcript = str(
        sidecar.get("transcript")
        or " ".join(str(getattr(w, "text", getattr(w, "word", ""))).strip() for w in words).strip()
    ).strip()
    raw_tags = sidecar.get("tags")
    resolved_tags: list[str] = (
        [str(t).strip() for t in raw_tags if str(t).strip()]
        if isinstance(raw_tags, list)
        else []
    )
    if campaign is not None and campaign.required_hashtags:
        for req_tag in campaign.required_hashtags:
            cleaned = req_tag.lstrip("#").strip()
            if cleaned and cleaned.lower() not in {t.lstrip("#").lower() for t in resolved_tags}:
                resolved_tags.append(cleaned)

    layout_raw = str(editor_cfg.facecam.layout or "").strip().lower().replace("-", "_").replace(" ", "_")
    if applied_layout != "none" and detection.found:
        resolved_facecam_layout = applied_layout
    elif not editor_cfg.facecam.enabled or layout_raw in {"none", "off", "disabled"}:
        resolved_facecam_layout = "none"
    else:
        resolved_facecam_layout = f"none (configured={normalize_facecam_layout(editor_cfg.facecam.layout)})"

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
        facecam_layout=resolved_facecam_layout,
        subtitle_font=resolved_font.preset_name if resolved_font else editor_cfg.subtitles.font,
        subtitle_animation=canonical_anim,
        subtitle_filter=canonical_filter,
        word_count=len(words),
        end_card_applied=end_card_applied,
        created_at=created_at,
        video_id=video_id,
        start_sec=start_sec,
        end_sec=end_sec,
        transcript=resolved_transcript,
        tags=resolved_tags,
        campaign_id=campaign_id,
        campaign_name=campaign_name,
        music_track=applied_music_track,
        music_volume_mode=applied_music_volume_mode,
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
    assigned_music_track_id: str | None = None,
    record_music_history: bool = True,
) -> EditedClipResult:
    """Download a selected clip from Drive Aclips/, edit it, and save to Drive Cclips/."""
    client = drive_client
    if client is None:
        if drive_cfg is None:
            raise ValueError("Either drive_client or drive_cfg must be provided")
        client = GoogleDriveClient.from_config(drive_cfg)

    with tempfile.TemporaryDirectory(prefix="clipforge_drive_edit_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        safe_drive_stem = sanitize_filename_component(drive_file_id, fallback="drive_clip")
        raw_mp4 = ensure_within_dir(tmp_dir / f"{safe_drive_stem}.mp4", tmp_dir)
        client.download_file(drive_file_id, raw_mp4)
        raw_meta: Path | None = None
        if metadata_file_id:
            raw_meta = ensure_within_dir(tmp_dir / f"{safe_drive_stem}.json", tmp_dir)
            client.download_file(metadata_file_id, raw_meta)

        return edit_clip(
            clip_path=raw_mp4,
            editor_cfg=editor_cfg,
            metadata_path=raw_meta,
            whisper_model=whisper_model,
            drive_client=client,
            upload_to_drive=upload_to_drive,
            assigned_music_track_id=assigned_music_track_id,
            record_music_history=record_music_history,
        )
