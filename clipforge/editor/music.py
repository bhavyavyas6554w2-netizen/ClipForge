"""Background music pool selection, Drive/local resolution, and FFmpeg audio mixing."""

from __future__ import annotations

import json
import logging
import random
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Sequence

from clipforge.config import MusicConfig, MusicTrackConfig

if TYPE_CHECKING:
    from clipforge.storage.gdrive import GoogleDriveClient

logger = logging.getLogger(__name__)


def _track_has_available_source(
    track: MusicTrackConfig,
    music_cfg: MusicConfig,
    drive_client: GoogleDriveClient | None = None,
) -> bool:
    """Return True if at least one configured source holds a non-empty file for ``track``."""
    raw_name = (track.filename or "").strip()
    if not raw_name:
        return False
    source = (music_cfg.source or "local_or_drive").strip().lower()
    if source in {"local", "local_or_drive"}:
        if _find_local_music_file(music_cfg.local_music_dir, raw_name) is not None:
            return True
    if source in {"drive", "local_or_drive"} and drive_client is not None:
        safe_name = Path(raw_name).name
        try:
            if (
                drive_client.find_music_file(
                    filename=safe_name,
                    folder=music_cfg.drive_music_folder_name,
                )
                is not None
            ):
                return True
        except Exception:
            return False
    return False

_TAG_TO_MOOD: dict[str, set[str]] = {
    "hype": {"hype", "viral", "reaction", "rage", "scream", "crazy", "insane", "energy", "clutch"},
    "gaming": {"gaming", "game", "esports", "fps", "minecraft", "fortnite", "roblox", "stream"},
    "chill": {"chill", "calm", "lofi", "lo-fi", "relax", "talk", "story", "vibe"},
    "suspense": {"suspense", "scary", "horror", "tension", "clutch", "mystery"},
    "cinematic": {"cinematic", "epic", "trailer", "movie", "dramatic", "story"},
    "comedy": {"comedy", "funny", "meme", "laugh", "fail", "troll", "prank"},
}

_HIGH_ENERGY_TAGS = {"hype", "clutch", "rage", "scream", "crazy", "insane", "viral", "action"}
_LOW_ENERGY_TAGS = {"chill", "calm", "lofi", "lo-fi", "relax", "ambient"}


@dataclass(frozen=True)
class ResolvedMusicFile:
    """Resolved local audio file path (from local dir or downloaded from Google Drive)."""

    track: MusicTrackConfig
    file_path: Path
    origin: str  # "local" | "drive"
    drive_file_id: str | None = None


@dataclass(frozen=True)
class MusicFilterGraph:
    """FFmpeg input flags and filter_complex audio chains for background music mixing."""

    input_flags: list[str]
    filter_chains: list[str]
    output_label: str
    volume_mode: str


def _default_history_state() -> dict[str, Any]:
    return {
        "last_track_id": "",
        "round_robin_index": -1,
        "recent_track_ids": [],
        "cycle_track_ids": [],
        "history": [],
    }


def _load_music_history(history_path: Path) -> dict[str, Any]:
    if not history_path.is_file():
        return _default_history_state()
    try:
        loaded = json.loads(history_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            state = _default_history_state()
            state.update(loaded)
            if not isinstance(state.get("recent_track_ids"), list):
                state["recent_track_ids"] = []
            if not isinstance(state.get("cycle_track_ids"), list):
                state["cycle_track_ids"] = []
            if not isinstance(state.get("history"), list):
                state["history"] = []
            return state
    except Exception as exc:
        logger.warning("Could not parse music history %s; resetting: %s", history_path, exc)
    return _default_history_state()


def _save_music_history(history_path: Path, state: dict[str, Any], max_entries: int = 200) -> None:
    try:
        history_path.parent.mkdir(parents=True, exist_ok=True)
        trimmed = dict(state)
        trimmed["recent_track_ids"] = list(state.get("recent_track_ids") or [])[-24:]
        trimmed["cycle_track_ids"] = list(state.get("cycle_track_ids") or [])[-24:]
        trimmed["history"] = list(state.get("history") or [])[-max_entries:]
        history_path.write_text(json.dumps(trimmed, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:
        logger.warning("Failed to save music history %s: %s", history_path, exc)


def _infer_target_energy(
    clip_score: float | None,
    clip_energy: float | None,
    tags: set[str],
) -> str:
    if clip_energy is not None and clip_score is not None:
        eff = 0.6 * float(clip_energy) + 0.4 * float(clip_score)
    elif clip_energy is not None:
        eff = float(clip_energy)
    elif clip_score is not None:
        eff = float(clip_score)
    else:
        eff = 0.65

    if tags & _LOW_ENERGY_TAGS and eff < 0.75:
        return "low"
    if eff >= 0.72 or (tags & _HIGH_ENERGY_TAGS and eff >= 0.50):
        return "high"
    if eff >= 0.42:
        return "medium"
    return "low"


def _energy_fallback_order(target_energy: str) -> tuple[str, ...]:
    if target_energy == "high":
        return ("high", "medium", "low")
    if target_energy == "low":
        return ("low", "medium", "high")
    return ("medium", "high", "low")


def select_music_track(
    music_cfg: MusicConfig,
    clip_score: float | None = None,
    clip_energy: float | None = None,
    clip_tags: Sequence[str] | None = None,
    clip_id: str | None = None,
    history_path: Path | None = None,
    rng: random.Random | None = None,
    *,
    drive_client: GoogleDriveClient | None = None,
    require_available_file: bool = False,
    assigned_track_id: str | None = None,
    record_history: bool = True,
) -> MusicTrackConfig | None:
    """Pick 1 enabled track from the configured 4-6 track pool (or use pre-assigned matrix track)."""
    if not music_cfg.enabled:
        return None

    enabled_tracks = [t for t in music_cfg.tracks if t.enabled]
    if not enabled_tracks:
        logger.warning("Background music is enabled, but no tracks are enabled in the pool.")
        return None

    if assigned_track_id:
        needle = assigned_track_id.strip().lower()
        preassigned = next(
            (t for t in enabled_tracks if t.id.strip().lower() == needle),
            None,
        )
        if preassigned is not None:
            return preassigned

    candidate_tracks = enabled_tracks
    if require_available_file:
        available_tracks = [
            t
            for t in enabled_tracks
            if _track_has_available_source(t, music_cfg, drive_client=drive_client)
        ]
        if not available_tracks:
            logger.warning(
                "Background music is enabled, but none of the %d enabled track files exist in '%s'%s; continuing without music.",
                len(enabled_tracks),
                music_cfg.local_music_dir,
                f" or Drive '{music_cfg.drive_music_folder_name}/'"
                if (music_cfg.source or "local_or_drive").strip().lower() != "local"
                else "",
            )
            return None
        candidate_tracks = available_tracks

    hist_file = history_path or music_cfg.history_file or Path("temp/music_history.json")
    state = _load_music_history(hist_file)
    mode = (music_cfg.selection_mode or "auto_pool").strip().lower()

    chosen: MusicTrackConfig
    strategy_used = mode

    if mode == "fixed":
        needle = (music_cfg.fixed_track_id or "").strip().lower()
        match = next(
            (
                t
                for t in candidate_tracks
                if t.id.strip().lower() == needle
                or t.filename.strip().lower() == needle
                or t.title.strip().lower() == needle
            ),
            None,
        )
        if match is None:
            if needle:
                logger.warning(
                    "Fixed music track '%s' unavailable or missing; falling back to '%s'.",
                    music_cfg.fixed_track_id,
                    candidate_tracks[0].id,
                )
            chosen = candidate_tracks[0]
        else:
            chosen = match
    else:
        strategy = (music_cfg.pool_strategy or "energy_match").strip().lower()
        strategy_used = strategy
        last_id = str(state.get("last_track_id") or "")
        recent_ids = [str(x) for x in (state.get("recent_track_ids") or [])]

        if strategy == "round_robin":
            idx_by_id = {t.id: idx for idx, t in enumerate(candidate_tracks)}
            if last_id in idx_by_id:
                next_idx = (idx_by_id[last_id] + 1) % len(candidate_tracks)
            else:
                prev_idx = int(state.get("round_robin_index", -1))
                next_idx = (prev_idx + 1) % len(candidate_tracks)
            chosen = candidate_tracks[next_idx]
            state["round_robin_index"] = next_idx

        elif strategy == "random_no_repeat":
            rand = rng or random.Random()
            enabled_ids = {t.id for t in candidate_tracks}
            cycle_seen = [str(tid) for tid in (state.get("cycle_track_ids") or []) if tid in enabled_ids]
            remaining = [t for t in candidate_tracks if t.id not in cycle_seen]
            if not remaining:
                cycle_seen = []
                remaining = [t for t in candidate_tracks if t.id != last_id] or list(candidate_tracks)
            elif len(remaining) > 1 and last_id:
                no_immediate = [t for t in remaining if t.id != last_id]
                if no_immediate:
                    remaining = no_immediate
            chosen = rand.choice(remaining)
            cycle_seen.append(chosen.id)
            state["cycle_track_ids"] = cycle_seen

        else:
            # energy_match (default): match clip score/energy & tags, rotate on ties
            norm_tags = {str(tag).strip().lower() for tag in (clip_tags or []) if str(tag).strip()}
            target_energy = _infer_target_energy(clip_score, clip_energy, norm_tags)
            candidates: list[MusicTrackConfig] = []
            for bucket in _energy_fallback_order(target_energy):
                bucket_tracks = [t for t in candidate_tracks if t.energy.strip().lower() == bucket]
                if bucket_tracks:
                    candidates = bucket_tracks
                    break
            if not candidates:
                candidates = list(candidate_tracks)

            def _score_candidate(track: MusicTrackConfig) -> tuple[float, int]:
                mood = track.mood.strip().lower()
                mood_hits = len(norm_tags & _TAG_TO_MOOD.get(mood, {mood}))
                score = float(mood_hits) * 3.0
                if track.id == last_id and len(candidates) > 1:
                    score -= 10.0
                elif track.id in recent_ids[-3:]:
                    # Small recency decay so equal-energy tracks rotate cleanly
                    recency_pos = len(recent_ids[-3:]) - recent_ids[-3:][::-1].index(track.id)
                    score -= 0.5 * recency_pos
                return (score, -candidate_tracks.index(track))

            chosen = max(candidates, key=_score_candidate)

    state["last_track_id"] = chosen.id
    recent = [str(x) for x in (state.get("recent_track_ids") or [])]
    recent.append(chosen.id)
    state["recent_track_ids"] = recent
    history = list(state.get("history") or [])
    history.append(
        {
            "clip_id": clip_id or "",
            "track_id": chosen.id,
            "filename": chosen.filename,
            "strategy": strategy_used,
            "selected_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    state["history"] = history
    if record_history:
        _save_music_history(hist_file, state)
    return chosen


def _item_attr(item: Any, key: str) -> Any:
    if isinstance(item, dict):
        return item.get(key)
    return getattr(item, key, None)


def preassign_music_tracks(
    music_cfg: MusicConfig,
    clip_items: Sequence[Any],
    *,
    history_path: Path | None = None,
    drive_client: GoogleDriveClient | None = None,
) -> list[str | None]:
    """Deterministically assign non-repeating tracks sequentially for parallel Stage 2 shards."""
    if not music_cfg.enabled:
        return [None] * len(clip_items)
    assigned: list[str | None] = []
    for item in clip_items:
        tr = select_music_track(
            music_cfg=music_cfg,
            clip_score=_item_attr(item, "composite_score"),
            clip_energy=_item_attr(item, "audio_score"),
            clip_tags=_item_attr(item, "tags"),
            clip_id=_item_attr(item, "clip_id"),
            history_path=history_path,
            drive_client=drive_client,
            require_available_file=True,
            record_history=True,
        )
        assigned.append(tr.id if tr is not None else None)
    return assigned


def _find_local_music_file(local_music_dir: Path, filename: str) -> Path | None:
    if not local_music_dir.is_dir():
        return None
    clean_name = Path(filename).name.strip()
    if not clean_name:
        return None

    direct = (local_music_dir / filename).resolve()
    try:
        direct.relative_to(local_music_dir.resolve())
        if direct.is_file() and direct.stat().st_size > 0:
            return direct
    except ValueError:
        pass

    by_basename = local_music_dir / clean_name
    if by_basename.is_file() and by_basename.stat().st_size > 0:
        return by_basename

    target_lower = clean_name.lower()
    for entry in sorted(local_music_dir.iterdir()):
        if entry.is_file() and entry.name.lower() == target_lower and entry.stat().st_size > 0:
            return entry
    return None


def resolve_music_file(
    track: MusicTrackConfig,
    music_cfg: MusicConfig,
    work_dir: Path,
    drive_client: GoogleDriveClient | None = None,
) -> ResolvedMusicFile | None:
    """Resolve a selected track locally first, then from Drive Music/ into work_dir."""
    raw_name = (track.filename or "").strip()
    if not raw_name:
        logger.warning(
            "Background music track '%s' (%s) has no filename configured; continuing without music.",
            track.title,
            track.id,
        )
        return None

    source = (music_cfg.source or "local_or_drive").strip().lower()
    if source in {"local", "local_or_drive"}:
        local_match = _find_local_music_file(music_cfg.local_music_dir, raw_name)
        if local_match is not None:
            return ResolvedMusicFile(track=track, file_path=local_match, origin="local")

    if source in {"drive", "local_or_drive"} and drive_client is not None:
        safe_name = Path(raw_name).name
        try:
            drive_match = drive_client.find_music_file(
                filename=safe_name,
                folder=music_cfg.drive_music_folder_name,
            )
            if drive_match is not None:
                dest_path = work_dir / f"bgm_{safe_name}"
                drive_client.download_file(drive_match.id, dest_path)
                if dest_path.is_file() and dest_path.stat().st_size > 0:
                    return ResolvedMusicFile(
                        track=track,
                        file_path=dest_path,
                        origin="drive",
                        drive_file_id=drive_match.id,
                    )
        except Exception as exc:
            logger.warning(
                "Failed to fetch music track '%s' from Google Drive '%s/': %s",
                safe_name,
                music_cfg.drive_music_folder_name,
                exc,
            )

    logger.warning(
        "Background music file '%s' (track '%s') not found in '%s'%s; continuing render without music.",
        raw_name,
        track.title,
        music_cfg.local_music_dir,
        f" or Drive '{music_cfg.drive_music_folder_name}/'" if source != "local" else "",
    )
    return None


def build_music_audio_filter(
    music_input_index: int,
    clip_duration: float,
    music_cfg: MusicConfig,
    has_source_audio: bool = True,
    voice_input_label: str = "[a_voice_raw]",
    output_label: str = "[a_main]",
) -> MusicFilterGraph:
    """Build FFmpeg input flags and filter_complex audio chains for Auto Duck or Manual volume."""
    dur_safe = max(0.5, float(clip_duration))
    input_flags = ["-stream_loop", "-1"] if music_cfg.loop_if_shorter else []

    fade_in = max(0.0, min(float(music_cfg.fade_in_seconds), dur_safe * 0.45))
    fade_out = max(0.0, min(float(music_cfg.fade_out_seconds), dur_safe * 0.45))
    fade_out_start = max(0.0, dur_safe - fade_out)

    fade_filters: list[str] = []
    if fade_in > 0.0:
        fade_filters.append(f"afade=t=in:st=0:d={fade_in:.3f}")
    if fade_out > 0.0:
        fade_filters.append(f"afade=t=out:st={fade_out_start:.3f}:d={fade_out:.3f}")
    fade_suffix = "," + ",".join(fade_filters) if fade_filters else ""

    voice_vol = max(0.0, min(1.5, float(music_cfg.voice_volume)))
    mode = (music_cfg.volume_mode or "auto").strip().lower()
    if mode not in {"auto", "manual"}:
        mode = "auto"

    filter_chains: list[str] = []

    if mode == "manual":
        manual_vol = max(0.0, min(1.0, float(music_cfg.manual_volume)))
        filter_chains.append(f"{voice_input_label}volume={voice_vol:.4f}[a_voice]")
        filter_chains.append(
            f"[{music_input_index}:a]aresample=44100,"
            "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
            f"atrim=0:{dur_safe:.3f},asetpts=PTS-STARTPTS"
            f"{fade_suffix},volume={manual_vol:.4f}[a_music]"
        )
        filter_chains.append(
            f"[a_voice][a_music]amix=inputs=2:duration=first:dropout_transition=2:normalize=0{output_label}"
        )
        return MusicFilterGraph(
            input_flags=input_flags,
            filter_chains=filter_chains,
            output_label=output_label,
            volume_mode="manual",
        )

    # Auto mode: EBU R128 loudness balance + speech-driven sidechaincompress ducking
    normal_db = max(-40.0, min(-5.0, float(music_cfg.auto_normal_level_db)))
    duck_db = max(-48.0, min(normal_db, float(music_cfg.auto_duck_level_db)))
    duck_depth_db = max(1.0, normal_db - duck_db)

    music_norm_out = "[a_music_norm]" if has_source_audio or fade_filters else "[a_music]"
    filter_chains.append(
        f"[{music_input_index}:a]aresample=44100,"
        "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
        f"atrim=0:{dur_safe:.3f},asetpts=PTS-STARTPTS,"
        f"loudnorm=I={normal_db:.1f}:TP=-2.0:LRA=9,aresample=44100,"
        f"atrim=0:{dur_safe:.3f},asetpts=PTS-STARTPTS{music_norm_out}"
    )

    if has_source_audio:
        ratio = round(min(20.0, max(2.0, 1.0 + duck_depth_db)), 2)
        level_sc = round(min(5.0, max(1.0, duck_depth_db / 4.5)), 2)
        threshold = round(max(0.010, min(0.035, 0.030 - (duck_depth_db * 0.001))), 4)

        filter_chains.append(f"{voice_input_label}asplit=2[a_voice_src][a_sc]")
        filter_chains.append(f"[a_voice_src]volume={voice_vol:.4f}[a_voice]")
        duck_out = "[a_music_ducked]" if fade_filters else "[a_music]"
        filter_chains.append(
            f"[a_music_norm][a_sc]sidechaincompress="
            f"threshold={threshold:.4f}:ratio={ratio:.2f}:attack=25:release=250:"
            f"knee=2.5:detection=rms:level_sc={level_sc:.2f}{duck_out}"
        )
        if fade_filters:
            filter_chains.append(f"[a_music_ducked]{','.join(fade_filters)}[a_music]")
    else:
        filter_chains.append(f"{voice_input_label}volume={voice_vol:.4f}[a_voice]")
        if fade_filters:
            filter_chains.append(f"[a_music_norm]{','.join(fade_filters)}[a_music]")

    filter_chains.append(
        f"[a_voice][a_music]amix=inputs=2:duration=first:dropout_transition=2:normalize=0{output_label}"
    )
    return MusicFilterGraph(
        input_flags=input_flags,
        filter_chains=filter_chains,
        output_label=output_label,
        volume_mode="auto",
    )
