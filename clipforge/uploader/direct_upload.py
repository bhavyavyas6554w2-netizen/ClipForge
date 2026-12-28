"""Direct-Upload Mode: Google Drive CVideo/ -> social platforms with persistent anti-repeat history."""

from __future__ import annotations

import logging
import os
import re
import tempfile
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping, Sequence

from clipforge.ai import UniversalLLMClient
from clipforge.ai.providers import coerce_ai_config
from clipforge.config import AppConfig, DirectUploadConfig
from clipforge.scanner.dedup import _interprocess_history_lock
from clipforge.security import (
    ensure_within_dir,
    redact_secrets,
    sanitize_filename_component,
)
from clipforge.uploader.dispatcher import normalize_platforms, upload_to_platforms
from clipforge.uploader.models import PlatformUploadResult, UploadMetadata
from clipforge.utils.profanity import sanitize_hashtags, sanitize_text

if TYPE_CHECKING:
    from clipforge.storage.gdrive import DriveFile, GoogleDriveClient

logger = logging.getLogger(__name__)

VIDEO_EXTENSIONS: tuple[str, ...] = (".mp4", ".mov", ".mkv", ".webm", ".m4v")
HISTORY_SCHEMA_VERSION = 1
UNCONFIGURED_PLATFORM_STATUSES: frozenset[str] = frozenset(
    {
        "missing_credentials",
        "missing_public_url",
        "disabled",
        "credentials_missing",
        "not_configured",
    }
)


@dataclass(frozen=True)
class DirectUploadItemResult:
    """Outcome for a single video file inspected or uploaded from Google Drive."""

    drive_file_id: str
    filename: str
    action: str  # "uploaded" | "skipped_duplicate" | "dry_run" | "partial" | "failed"
    status: str
    md5_checksum: str | None = None
    fingerprint: str = ""
    target_platforms: list[str] = field(default_factory=list)
    attempted_platforms: list[str] = field(default_factory=list)
    uploaded_platforms: list[str] = field(default_factory=list)
    platform_results: list[PlatformUploadResult] = field(default_factory=list)
    deleted_from_drive: bool = False
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["platform_results"] = [r.to_dict() for r in self.platform_results]
        return payload


@dataclass(frozen=True)
class DirectUploadReport:
    """Summary of one Direct-Upload run against a Google Drive folder."""

    executed: bool
    dry_run: bool
    drive_folder: str
    drive_folder_id: str | None
    history_filename: str
    total_videos_found: int
    skipped_count: int
    processed_count: int
    uploaded_count: int
    partial_count: int
    failed_count: int
    deleted_count: int
    reason: str = ""
    items: list[DirectUploadItemResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["items"] = [item.to_dict() for item in self.items]
        return payload


def humanize_video_filename(filename: str) -> str:
    """Turn a raw video filename like 'my_cool_video_01.mp4' into 'My Cool Video 01'."""
    stem = Path(filename).stem
    spaced = re.sub(r"[_\-.]+", " ", stem)
    tokens = [tok for tok in spaced.split() if tok]
    if not tokens:
        return "Untitled Video"

    formatted: list[str] = []
    for tok in tokens:
        if any(ch.isupper() for ch in tok) and any(ch.islower() for ch in tok):
            formatted.append(tok)
        elif tok.isupper() and len(tok) <= 4 and tok.isalpha():
            formatted.append(tok)
        elif tok.isdigit():
            formatted.append(tok)
        else:
            formatted.append(tok.capitalize())
    return " ".join(formatted)


def compute_drive_file_fingerprint(drive_file: DriveFile) -> str:
    """Build a stable deduplication fingerprint using Drive md5Checksum or filename+size fallback."""
    if drive_file.md5_checksum and drive_file.md5_checksum.strip():
        return f"md5:{drive_file.md5_checksum.strip().lower()}"
    size_val = drive_file.size if drive_file.size is not None else -1
    return f"name_size:{drive_file.name.strip().lower()}:{size_val}"


def _empty_history_doc() -> dict[str, Any]:
    return {
        "schema_version": HISTORY_SCHEMA_VERSION,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "records": [],
    }


_DIRECT_UPLOAD_LOCK_GUARD = threading.Lock()
_DIRECT_UPLOAD_LOCKS: dict[tuple[str, str], threading.RLock] = {}


def _get_direct_upload_lock(folder_id: str, history_filename: str) -> threading.RLock:
    key = (str(folder_id or ""), str(history_filename or ""))
    with _DIRECT_UPLOAD_LOCK_GUARD:
        lock = _DIRECT_UPLOAD_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _DIRECT_UPLOAD_LOCKS[key] = lock
        return lock


def _normalize_history_doc(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return _empty_history_doc()
    records_raw = raw.get("records")
    records: list[dict[str, Any]] = []
    if isinstance(records_raw, list):
        for item in records_raw:
            if isinstance(item, dict):
                records.append(dict(item))
    try:
        schema_ver = int(raw.get("schema_version") or HISTORY_SCHEMA_VERSION)
    except (TypeError, ValueError):
        schema_ver = HISTORY_SCHEMA_VERSION
    return {
        "schema_version": schema_ver,
        "updated_at": str(raw.get("updated_at") or datetime.now(timezone.utc).isoformat()),
        "records": records,
    }


def _find_history_record(
    records: Sequence[dict[str, Any]],
    drive_file: DriveFile,
    fingerprint: str,
) -> dict[str, Any] | None:
    """Match an existing history entry by drive_file_id OR md5_checksum (or fallback fingerprint)."""
    for rec in records:
        if str(rec.get("drive_file_id") or "") == drive_file.id:
            return rec
    if drive_file.md5_checksum:
        md5_norm = drive_file.md5_checksum.strip().lower()
        for rec in records:
            rec_md5 = str(rec.get("md5_checksum") or "").strip().lower()
            if rec_md5 and rec_md5 == md5_norm:
                return rec
    for rec in records:
        if str(rec.get("fingerprint") or "") == fingerprint:
            return rec
    return None


def _is_video_drive_file(drive_file: DriveFile) -> bool:
    name_lower = drive_file.name.strip().lower()
    mime_lower = drive_file.mime_type.strip().lower()
    if mime_lower == "application/vnd.google-apps.folder":
        return False
    if name_lower.endswith(VIDEO_EXTENSIONS):
        return True
    return mime_lower.startswith("video/")


def _index_sidecar_jsons(files: Sequence[DriveFile]) -> dict[str, DriveFile]:
    by_stem: dict[str, DriveFile] = {}
    for item in files:
        if item.name.strip().lower().endswith(".json"):
            stem_key = Path(item.name).stem.strip().lower()
            if stem_key:
                by_stem[stem_key] = item
    return by_stem


def _normalize_tags(raw_items: Sequence[Any]) -> tuple[list[str], list[str]]:
    """Return (hashtag_strings_with_hash, clean_tags_without_hash) deduplicated."""
    hashtags: list[str] = []
    clean_tags: list[str] = []
    seen: set[str] = set()
    for raw in raw_items:
        cleaned = re.sub(r"\s+", "", str(raw or "").strip()).lstrip("#")
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        hashtags.append(f"#{cleaned}")
        clean_tags.append(cleaned)
    return hashtags, clean_tags


def _apply_template(template: str, *, filename_human: str, raw_stem: str, title: str) -> str:
    return (
        str(template or "")
        .replace("{filename}", filename_human)
        .replace("{raw_filename}", raw_stem)
        .replace("{title}", title)
    )


def _enhance_metadata_with_ai(
    cfg: AppConfig,
    *,
    filename: str,
    title: str,
    description: str,
    hashtags: Sequence[str],
) -> tuple[str, str, list[str]]:
    """Optionally polish title, description, and hashtags via UniversalLLMClient with safe fallback."""
    client = UniversalLLMClient(coerce_ai_config(cfg.ai, cfg.freellm))
    system_prompt = (
        "You write concise, high-converting short-form video titles, captions, and hashtags "
        "for YouTube Shorts, Instagram Reels, and Facebook Reels. "
        "Write 100% brand-safe, advertiser-friendly titles and captions with zero profanity, "
        "swear words, or adult/NSFW phrasing. Return ONLY JSON with keys: "
        '"title" (string, max 90 chars), "description" (string, 1-2 short sentences), '
        '"hashtags" (array of 3-5 hashtag strings starting with #).'
    )
    user_prompt = (
        f"Source video filename: {filename}\n"
        f"Draft title: {title}\n"
        f"Draft description: {description or '(none)'}\n"
        f"Default hashtags: {' '.join(hashtags)}"
    )
    resp = client.chat_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        required_keys=("title",),
    )
    payload = resp.parsed_json or {}
    sub_cfg = cfg.editor.subtitles if cfg.editor is not None else None
    prof_enabled = bool(getattr(sub_cfg, "profanity_filter_enabled", True))
    prof_mode = str(getattr(sub_cfg, "profanity_filter_mode", "mask"))
    custom_words = tuple(getattr(sub_cfg, "custom_blocked_words", ()) or ())
    ai_title = sanitize_text(
        str(payload.get("title") or "").strip(),
        enabled=prof_enabled,
        mode=prof_mode,
        custom_blocked_words=custom_words,
    ) or sanitize_text(
        title,
        enabled=prof_enabled,
        mode=prof_mode,
        custom_blocked_words=custom_words,
    )
    ai_desc = sanitize_text(
        str(payload.get("description") if payload.get("description") is not None else description).strip(),
        enabled=prof_enabled,
        mode=prof_mode,
        custom_blocked_words=custom_words,
        preserve_newlines=True,
    )
    raw_ai_tags = payload.get("hashtags")
    if isinstance(raw_ai_tags, list) and raw_ai_tags:
        merged_tags, _ = _normalize_tags([*raw_ai_tags, *hashtags])
    else:
        merged_tags = list(hashtags)
    merged_tags = sanitize_hashtags(
        merged_tags,
        enabled=prof_enabled,
        mode=prof_mode,
        custom_blocked_words=custom_words,
    )
    return ai_title[:95], ai_desc, merged_tags


def resolve_direct_upload_metadata(
    cfg: AppConfig,
    video_file: DriveFile,
    *,
    sidecar: Mapping[str, Any] | None = None,
    du_cfg: DirectUploadConfig | None = None,
) -> UploadMetadata:
    """Resolve UploadMetadata from sidecar JSON, humanized filename, templates, and optional AI polish."""
    effective_du = du_cfg or cfg.direct_upload
    sidecar_map = dict(sidecar or {})

    raw_stem = Path(video_file.name).stem
    human_name = humanize_video_filename(video_file.name)

    sidecar_title = " ".join(str(sidecar_map.get("title") or "").split()).strip()
    if sidecar_title:
        title = sidecar_title
    else:
        tpl_title = _apply_template(
            effective_du.title_template or "{filename}",
            filename_human=human_name,
            raw_stem=raw_stem,
            title=human_name,
        )
        title = " ".join(tpl_title.split()).strip() or human_name

    sidecar_desc = str(sidecar_map.get("description") or "").strip()
    if sidecar_desc:
        desc_body = sidecar_desc
    else:
        desc_body = _apply_template(
            effective_du.description_template,
            filename_human=human_name,
            raw_stem=raw_stem,
            title=title,
        ).strip()

    raw_tag_inputs: list[Any] = []
    for k in ("hashtags", "tags"):
        val = sidecar_map.get(k)
        if isinstance(val, (list, tuple)):
            raw_tag_inputs.extend(val)
        elif isinstance(val, str) and val.strip():
            raw_tag_inputs.extend(re.split(r"[\s,]+", val.strip()))
    raw_tag_inputs.extend(effective_du.default_hashtags)
    hashtags, clean_tags = _normalize_tags(raw_tag_inputs)

    sub_cfg = cfg.editor.subtitles if cfg.editor is not None else None
    prof_enabled = bool(getattr(sub_cfg, "profanity_filter_enabled", True))
    prof_mode = str(getattr(sub_cfg, "profanity_filter_mode", "mask"))
    custom_words = tuple(getattr(sub_cfg, "custom_blocked_words", ()) or ())

    if effective_du.use_ai_metadata:
        try:
            title, desc_body, hashtags = _enhance_metadata_with_ai(
                cfg,
                filename=video_file.name,
                title=title,
                description=desc_body,
                hashtags=hashtags,
            )
            _, clean_tags = _normalize_tags(hashtags)
        except Exception as exc:
            logger.warning(
                "AI metadata polish skipped for '%s' (%s); using derived filename/sidecar metadata.",
                video_file.name,
                redact_secrets(str(exc)),
            )

    hashtags = sanitize_hashtags(
        hashtags,
        enabled=prof_enabled,
        mode=prof_mode,
        custom_blocked_words=custom_words,
    )
    clean_tags = [h.lstrip("#") for h in hashtags]
    desc_body = sanitize_text(
        desc_body,
        enabled=prof_enabled,
        mode=prof_mode,
        custom_blocked_words=custom_words,
        preserve_newlines=True,
    )

    hashtag_line = " ".join(hashtags[:12]).strip()
    if desc_body and hashtag_line:
        existing_lower = desc_body.lower()
        missing_tags = [h for h in hashtags[:12] if h.lower() not in existing_lower]
        full_description = f"{desc_body}\n\n{' '.join(missing_tags)}".strip() if missing_tags else desc_body
    else:
        full_description = desc_body or hashtag_line

    safe_human = sanitize_text(
        human_name,
        enabled=prof_enabled,
        mode=prof_mode,
        custom_blocked_words=custom_words,
    )
    title = sanitize_text(
        title,
        enabled=prof_enabled,
        mode=prof_mode,
        custom_blocked_words=custom_words,
    ) or safe_human or "Clip"
    if len(title) > 100:
        title = title[:97].rstrip() + "..."

    safe_stem = sanitize_filename_component(raw_stem, fallback="direct_video")
    clip_id = f"direct_{safe_stem}_{video_file.id[:8]}" if video_file.id else f"direct_{safe_stem}"
    raw_video_url = str(sidecar_map.get("video_url") or "").strip() or None

    return UploadMetadata(
        clip_id=clip_id,
        title=title,
        description=full_description,
        tags=tuple(clean_tags[:15]),
        channel_name=cfg.brand_name,
        video_url=raw_video_url,
    )


def resolve_target_platforms(
    cfg: AppConfig,
    *,
    du_cfg: DirectUploadConfig | None = None,
    platforms_override: Sequence[str] | None = None,
) -> tuple[tuple[str, ...], bool]:
    """Resolve target upload platforms and whether they were explicitly narrowed."""
    effective_du = du_cfg or cfg.direct_upload
    if platforms_override is not None:
        explicit = [str(p).strip().lower() for p in platforms_override if str(p).strip()]
        if explicit:
            return normalize_platforms(explicit, custom_platforms=cfg.custom_platforms), True

    if effective_du.platforms:
        return (
            normalize_platforms(effective_du.platforms, custom_platforms=cfg.custom_platforms),
            True,
        )

    global_plats = list(cfg.schedule.platforms) if cfg.schedule else ["youtube", "instagram", "facebook"]
    for cp in cfg.custom_platforms:
        if cp.enabled and cp.upload.enabled and cp.id not in global_plats:
            global_plats.append(cp.id)
    return normalize_platforms(global_plats, custom_platforms=cfg.custom_platforms), False


def run_direct_upload(
    cfg: AppConfig,
    *,
    drive_client: GoogleDriveClient | None = None,
    folder_override: str | None = None,
    max_uploads_override: int | None = None,
    platforms_override: Sequence[str] | None = None,
    delete_after_upload_override: bool | None = None,
    dry_run: bool = False,
    youtube_service: Any | None = None,
    http_session: Any | None = None,
) -> DirectUploadReport:
    """Scan Drive folder (default CVideo), upload unposted videos to platforms, and persist history."""
    from clipforge.storage.gdrive import GoogleDriveClient
    from clipforge.storage.state_store import DriveStateStore

    assert cfg.drive is not None and cfg.uploader is not None
    du_cfg = cfg.direct_upload
    folder_name = (folder_override or du_cfg.drive_folder or "CVideo").strip() or "CVideo"
    max_uploads = max(
        1,
        int(max_uploads_override if max_uploads_override is not None else du_cfg.max_uploads_per_run),
    )
    delete_after_upload = (
        bool(delete_after_upload_override)
        if delete_after_upload_override is not None
        else bool(du_cfg.delete_after_upload)
    )
    history_filename = (du_cfg.history_filename or "direct_upload_history.json").strip() or "direct_upload_history.json"

    client = drive_client or GoogleDriveClient.from_config(cfg.drive, allow_interactive_oauth=False)
    if dry_run:
        folder_id = client.find_folder(folder_name)
        if not folder_id:
            return DirectUploadReport(
                executed=True,
                dry_run=True,
                drive_folder=folder_name,
                drive_folder_id="",
                history_filename=history_filename,
                total_videos_found=0,
                skipped_count=0,
                processed_count=0,
                uploaded_count=0,
                partial_count=0,
                failed_count=0,
                deleted_count=0,
                reason=f"Drive folder '{folder_name}' not found (dry-run).",
                items=[],
            )
    else:
        folder_id = client.ensure_folder(folder_name)
    state_store = DriveStateStore(client, cfg.drive.state_folder_name)

    target_platforms, platforms_explicit = resolve_target_platforms(
        cfg,
        du_cfg=du_cfg,
        platforms_override=platforms_override,
    )

    upload_lock = _get_direct_upload_lock(folder_id, history_filename)
    local_lock_path = Path(tempfile.gettempdir()) / f"clipforge_du_{sanitize_filename_component(folder_id)}_{sanitize_filename_component(history_filename)}.lock"
    with upload_lock, _interprocess_history_lock(local_lock_path):
        try:
            raw_history = state_store.pull_json(history_filename)
        except Exception as exc:
            safe_err = redact_secrets(str(exc))
            logger.error(
                "Failed reading remote %s (%s); aborting direct-upload run to prevent duplicate uploads.",
                history_filename,
                safe_err,
            )
            return DirectUploadReport(
                executed=False,
                dry_run=dry_run,
                drive_folder=folder_name,
                drive_folder_id=folder_id,
                history_filename=history_filename,
                total_videos_found=0,
                skipped_count=0,
                processed_count=0,
                uploaded_count=0,
                partial_count=0,
                failed_count=0,
                deleted_count=0,
                reason=f"Failed reading {history_filename}: {safe_err}",
                items=[],
            )
        history_doc = _normalize_history_doc(raw_history)
        records: list[dict[str, Any]] = history_doc["records"]

        all_files = client.list_files(folder_id, order_by="createdTime asc")
        video_files = [f for f in all_files if _is_video_drive_file(f)]
        sidecars_by_stem = _index_sidecar_jsons(all_files)

        if not video_files:
            return DirectUploadReport(
                executed=True,
                dry_run=dry_run,
                drive_folder=folder_name,
                drive_folder_id=folder_id,
                history_filename=history_filename,
                total_videos_found=0,
                skipped_count=0,
                processed_count=0,
                uploaded_count=0,
                partial_count=0,
                failed_count=0,
                deleted_count=0,
                reason=f"No video files found in Drive folder '{folder_name}'.",
                items=[],
            )

        def _save_history() -> None:
            if dry_run:
                return
            history_doc["updated_at"] = datetime.now(timezone.utc).isoformat()
            state_store.push_json(
                history_filename,
                history_doc,
                app_properties={"kind": "direct_upload_history"},
            )

        items: list[DirectUploadItemResult] = []
        skipped_count = 0
        processed_count = 0
        uploaded_count = 0
        partial_count = 0
        failed_count = 0
        deleted_count = 0

        for vf in video_files:
            fingerprint = compute_drive_file_fingerprint(vf)
            existing_rec = _find_history_record(records, vf, fingerprint)
            already_done = {
                str(p).strip().lower()
                for p in (existing_rec.get("uploaded_platforms") or [])
                if str(p).strip()
            } if existing_rec and isinstance(existing_rec.get("uploaded_platforms"), (list, tuple)) else set()

            prev_targets = {
                str(p).strip().lower()
                for p in (existing_rec.get("target_platforms") or [])
                if str(p).strip()
            } if existing_rec and isinstance(existing_rec.get("target_platforms"), (list, tuple)) else set()

            already_completed_for_targets = bool(
                existing_rec
                and existing_rec.get("status") == "completed"
                and bool(already_done)
                and set(target_platforms).issubset(already_done)
            )
            remaining_platforms = [p for p in target_platforms if p not in already_done]

            if already_completed_for_targets or not remaining_platforms:
                deleted_retry = bool(existing_rec and existing_rec.get("deleted_from_drive"))
                if (
                    existing_rec is not None
                    and existing_rec.get("status") == "completed"
                    and existing_rec.get("delete_pending") is True
                    and delete_after_upload
                    and not dry_run
                    and not deleted_retry
                ):
                    try:
                        sidecar_match = sidecars_by_stem.get(Path(vf.name).stem.strip().lower())
                        client.delete_clip_pair(
                            vf.id,
                            sidecar_match.id if sidecar_match is not None else None,
                            permanent=True,
                        )
                        existing_rec["deleted_from_drive"] = True
                        existing_rec["delete_pending"] = False
                        deleted_retry = True
                        deleted_count += 1
                        _save_history()
                    except Exception as exc:
                        logger.warning(
                            "Retry delete failed for completed Drive file '%s': %s",
                            vf.name,
                            redact_secrets(str(exc)),
                        )
                skipped_count += 1
                items.append(
                    DirectUploadItemResult(
                        drive_file_id=vf.id,
                        filename=vf.name,
                        action="skipped_duplicate",
                        status="skipped_already_uploaded",
                        md5_checksum=vf.md5_checksum,
                        fingerprint=fingerprint,
                        target_platforms=list(target_platforms),
                        attempted_platforms=[],
                        uploaded_platforms=sorted(already_done),
                        deleted_from_drive=deleted_retry,
                    )
                )
                continue

            if processed_count >= max_uploads:
                break

            processed_count += 1

            sidecar_file = sidecars_by_stem.get(Path(vf.name).stem.strip().lower())
            sidecar_data: dict[str, Any] = {}
            if sidecar_file is not None:
                try:
                    loaded_sc = client.read_json_file(sidecar_file.id)
                    if isinstance(loaded_sc, dict):
                        sidecar_data = loaded_sc
                except Exception as exc:
                    logger.warning(
                        "Failed reading sidecar JSON '%s' for '%s': %s",
                        sidecar_file.name,
                        vf.name,
                        redact_secrets(str(exc)),
                    )

            meta = resolve_direct_upload_metadata(
                cfg,
                vf,
                sidecar=sidecar_data,
                du_cfg=du_cfg,
            )

            if existing_rec is None:
                record: dict[str, Any] = {
                    "drive_file_id": vf.id,
                    "filename": vf.name,
                    "md5_checksum": vf.md5_checksum,
                    "fingerprint": fingerprint,
                    "size": vf.size,
                    "target_platforms": list(target_platforms),
                    "uploaded_platforms": [],
                    "platform_post_ids": {},
                    "platform_urls": {},
                    "uploaded_at": None,
                    "status": "pending",
                    "deleted_from_drive": False,
                    "last_error": None,
                }
                records.append(record)
            else:
                record = existing_rec
                record["drive_file_id"] = vf.id
                record["filename"] = vf.name
                if vf.md5_checksum:
                    record["md5_checksum"] = vf.md5_checksum
                record["target_platforms"] = sorted(set(prev_targets) | set(target_platforms))
                if not isinstance(record.get("uploaded_platforms"), list):
                    record["uploaded_platforms"] = list(already_done)
                if not isinstance(record.get("platform_post_ids"), dict):
                    record["platform_post_ids"] = {}
                if not isinstance(record.get("platform_urls"), dict):
                    record["platform_urls"] = {}

            platform_results: list[PlatformUploadResult] = []
            active_failures: list[str] = []

            with tempfile.TemporaryDirectory(prefix="clipforge_direct_") as tmp_dir_str:
                tmp_dir = Path(tmp_dir_str)
                safe_name = sanitize_filename_component(vf.name, fallback="video.mp4", allow_spaces=True)
                local_video = ensure_within_dir(tmp_dir / safe_name, tmp_dir)

                try:
                    if dry_run:
                        local_video.write_bytes(b"")
                    else:
                        client.download_file(vf.id, local_video)

                    sub_cfg = cfg.editor.subtitles if cfg.editor is not None else None
                    prof_enabled = bool(getattr(sub_cfg, "profanity_filter_enabled", True))
                    prof_mode = str(getattr(sub_cfg, "profanity_filter_mode", "mask"))
                    custom_words = tuple(getattr(sub_cfg, "custom_blocked_words", ()) or ())
                    for plat in remaining_platforms:
                        res_list = upload_to_platforms(
                            video_path=local_video,
                            metadata=meta,
                            uploader_cfg=cfg.uploader,
                            platforms=[plat],
                            dry_run=dry_run,
                            youtube_service=youtube_service,
                            http_session=http_session,
                            custom_platforms=cfg.custom_platforms,
                            profanity_enabled=prof_enabled,
                            profanity_mode=prof_mode,
                            custom_blocked_words=custom_words,
                        )
                        res = res_list[0]
                        platform_results.append(res)

                        if dry_run:
                            continue

                        norm_status = (res.status or "").strip().lower()
                        if res.success and norm_status not in UNCONFIGURED_PLATFORM_STATUSES:
                            if plat not in record["uploaded_platforms"]:
                                record["uploaded_platforms"].append(plat)
                            if res.remote_id:
                                record["platform_post_ids"][plat] = res.remote_id
                            if res.remote_url:
                                record["platform_urls"][plat] = res.remote_url
                            record["last_error"] = None
                        elif not res.success:
                            err_text = f"{plat}: {res.error or res.status or 'upload_failed'}"
                            record["last_error"] = err_text
                            if platforms_explicit or norm_status not in UNCONFIGURED_PLATFORM_STATUSES:
                                active_failures.append(err_text)
                        else:
                            # Explicitly targeted destination returned disabled/unconfigured -> do not mark completed.
                            if platforms_explicit:
                                active_failures.append(f"{plat}: {res.status or 'disabled'}")

                        now_iso = datetime.now(timezone.utc).isoformat()
                        record["uploaded_at"] = now_iso
                        done_set = {p.strip().lower() for p in record["uploaded_platforms"] if p}
                        if platforms_explicit:
                            completed_now = all(p in done_set for p in target_platforms)
                        else:
                            completed_now = bool(done_set) and len(active_failures) == 0

                        if completed_now:
                            record["status"] = "completed"
                        elif done_set:
                            record["status"] = "partial"
                        else:
                            record["status"] = "failed"

                        # Persist immediately after EVERY platform attempt so crashes/timeouts never lose progress.
                        _save_history()
                finally:
                    local_video.unlink(missing_ok=True)

            if dry_run:
                items.append(
                    DirectUploadItemResult(
                        drive_file_id=vf.id,
                        filename=vf.name,
                        action="dry_run",
                        status="dry_run",
                        md5_checksum=vf.md5_checksum,
                        fingerprint=fingerprint,
                        target_platforms=list(target_platforms),
                        attempted_platforms=list(remaining_platforms),
                        uploaded_platforms=sorted(already_done),
                        platform_results=platform_results,
                    )
                )
                continue

            done_after = {str(p).strip().lower() for p in record["uploaded_platforms"] if p}
            all_succeeded = record.get("status") == "completed"
            deleted_flag = False
            if all_succeeded and delete_after_upload:
                record["delete_pending"] = True
                _save_history()
                client.delete_clip_pair(
                    vf.id,
                    sidecar_file.id if sidecar_file is not None else None,
                    permanent=True,
                )
                record["deleted_from_drive"] = True
                record["delete_pending"] = False
                deleted_flag = True
                deleted_count += 1
                _save_history()

            if all_succeeded:
                uploaded_count += 1
                action = "uploaded"
            elif done_after:
                partial_count += 1
                action = "partial"
            else:
                failed_count += 1
                action = "failed"

            items.append(
                DirectUploadItemResult(
                    drive_file_id=vf.id,
                    filename=vf.name,
                    action=action,
                    status=str(record.get("status") or action),
                    md5_checksum=vf.md5_checksum,
                    fingerprint=fingerprint,
                    target_platforms=list(target_platforms),
                    attempted_platforms=list(remaining_platforms),
                    uploaded_platforms=sorted(done_after),
                    platform_results=platform_results,
                    deleted_from_drive=deleted_flag,
                    error=record.get("last_error"),
                )
            )

        return DirectUploadReport(
            executed=True,
            dry_run=dry_run,
            drive_folder=folder_name,
            drive_folder_id=folder_id,
            history_filename=history_filename,
            total_videos_found=len(video_files),
            skipped_count=skipped_count,
            processed_count=processed_count,
            uploaded_count=uploaded_count,
            partial_count=partial_count,
            failed_count=failed_count,
            deleted_count=deleted_count,
            reason="dry_run" if dry_run else "completed",
            items=items,
        )
