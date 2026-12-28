"""Google Drive-backed persistent state store (_clipforge_state/) with parallel delta merge."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from clipforge.scanner.dedup import (
    ClipHistoryEntry,
    load_clip_history_file,
    parse_history_entry,
    record_clips_in_history,
    save_clip_history_file,
)
from clipforge.storage.gdrive import DriveFile, GoogleDriveClient

logger = logging.getLogger(__name__)

def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.stem}_",
        suffix=".tmp",
        dir=str(path.parent),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


STATE_FILENAMES: dict[str, str] = {
    "clip_history": "clip_history.json",
    "music_history": "music_history.json",
    "scheduler_state": "scheduler_state.json",
    "ingestion_state": "ingestion_state.json",
    "campaign_submissions": "campaign_submissions.json",
    "healer_state": "healer_state.json",
    "direct_upload_history": "direct_upload_history.json",
    "analytics_snapshot": "analytics_snapshot.json",
}


class DriveStateStore:
    """Reads/writes ClipForge JSON state docs in Drive _clipforge_state/ and merges matrix deltas."""

    def __init__(
        self,
        drive_client: GoogleDriveClient,
        state_folder_name: str | None = None,
    ) -> None:
        self.drive_client = drive_client
        self.state_folder_name = (
            state_folder_name or drive_client.config.state_folder_name or "_clipforge_state"
        )
        self._state_folder_id: str | None = None
        self._subfolder_cache: dict[tuple[str, ...], str] = {}

    def ensure_state_folder(self) -> str:
        if self._state_folder_id is None:
            if self.state_folder_name == self.drive_client.config.state_folder_name:
                self._state_folder_id = self.drive_client.resolve_folder_id("State")
            else:
                self._state_folder_id = self.drive_client.ensure_folder(self.state_folder_name)
        return self._state_folder_id

    def _find_state_folder(self) -> str | None:
        if self._state_folder_id is not None:
            return self._state_folder_id
        if getattr(self.drive_client.config, "state_folder_id", None):
            self._state_folder_id = self.drive_client.config.state_folder_id
            return self._state_folder_id
        found = self.drive_client.find_folder(self.state_folder_name)
        if found:
            self._state_folder_id = found
        return found

    @staticmethod
    def _normalize_subpath(subfolders: Sequence[str] | str | None) -> tuple[str, ...]:
        if not subfolders:
            return ()
        if isinstance(subfolders, str):
            parts = [p.strip() for p in subfolders.replace("\\", "/").split("/") if p.strip()]
        else:
            parts = [str(p).strip() for p in subfolders if str(p).strip()]
        return tuple(parts)

    def _find_subfolder_path(self, subfolders: Sequence[str] | str | None = None) -> str | None:
        parts = self._normalize_subpath(subfolders)
        if not parts:
            return self._find_state_folder()
        if parts in self._subfolder_cache:
            return self._subfolder_cache[parts]
        cur_id = self._find_state_folder()
        if not cur_id:
            return None
        for idx, segment in enumerate(parts, start=1):
            prefix = parts[:idx]
            if prefix in self._subfolder_cache:
                cur_id = self._subfolder_cache[prefix]
                continue
            found = self.drive_client.find_folder(segment, parent_id=cur_id)
            if not found:
                return None
            self._subfolder_cache[prefix] = found
            cur_id = found
        return cur_id

    def ensure_subfolder_path(self, subfolders: Sequence[str] | str | None = None) -> str:
        """Ensure nested folders inside _clipforge_state/ exist and return leaf folder ID."""
        parts = self._normalize_subpath(subfolders)
        if not parts:
            return self.ensure_state_folder()
        if parts in self._subfolder_cache:
            return self._subfolder_cache[parts]
        cur_id = self.ensure_state_folder()
        for idx, segment in enumerate(parts, start=1):
            prefix = parts[:idx]
            if prefix in self._subfolder_cache:
                cur_id = self._subfolder_cache[prefix]
                continue
            cur_id = self.drive_client.ensure_folder(segment, parent_id=cur_id)
            self._subfolder_cache[prefix] = cur_id
        return cur_id

    @staticmethod
    def resolve_filename(key_or_filename: str) -> str:
        return STATE_FILENAMES.get(key_or_filename, key_or_filename)

    def pull_json(
        self,
        key_or_filename: str,
        *,
        subfolders: Sequence[str] | str | None = None,
    ) -> Any | None:
        """Read a JSON state file from Drive _clipforge_state/ (or nested subfolder), returning None if absent or corrupt."""
        folder_id = self._find_subfolder_path(subfolders)
        if not folder_id:
            return None
        filename = self.resolve_filename(key_or_filename)
        match = self.drive_client.find_file_in_folder(folder_id, filename)
        if match is None:
            return None
        try:
            return self.drive_client.read_json_file(match.id)
        except (ValueError, UnicodeDecodeError) as exc:
            logger.warning("Ignoring corrupted remote JSON state '%s': %s", filename, exc)
            return None

    def push_json(
        self,
        key_or_filename: str,
        payload: Any,
        app_properties: dict[str, str] | None = None,
        *,
        subfolders: Sequence[str] | str | None = None,
    ) -> DriveFile:
        """Upload or overwrite a JSON state document inside Drive _clipforge_state/."""
        folder_id = self.ensure_subfolder_path(subfolders)
        filename = self.resolve_filename(key_or_filename)
        return self.drive_client.upload_json_data(
            payload,
            folder=folder_id,
            filename=filename,
            overwrite=True,
            app_properties=app_properties,
        )

    def pull_text(
        self,
        filename: str,
        *,
        subfolders: Sequence[str] | str | None = None,
    ) -> str | None:
        """Read a UTF-8 text/JSONL file from Drive _clipforge_state/ (or nested subfolder)."""
        folder_id = self._find_subfolder_path(subfolders)
        if not folder_id:
            return None
        match = self.drive_client.find_file_in_folder(folder_id, filename)
        if match is None:
            return None
        return self.drive_client.read_text_file(match.id)

    def push_text(
        self,
        filename: str,
        text: str,
        *,
        mimetype: str = "text/plain",
        app_properties: dict[str, str] | None = None,
        subfolders: Sequence[str] | str | None = None,
    ) -> DriveFile:
        """Upload or overwrite a UTF-8 text/JSONL document inside Drive _clipforge_state/."""
        folder_id = self.ensure_subfolder_path(subfolders)
        return self.drive_client.upload_text_data(
            text,
            folder=folder_id,
            filename=filename,
            mimetype=mimetype,
            overwrite=True,
            app_properties=app_properties,
        )

    def sync_down_to_paths(self, targets: Mapping[str, Path]) -> dict[str, bool]:
        """Download existing state JSONs from _clipforge_state/ to local mirror paths."""
        folder_id = self._find_state_folder()
        synced: dict[str, bool] = {k: False for k in targets}
        if not folder_id:
            return synced

        files = self.drive_client.list_files(folder_id, page_size=100)
        by_name = {f.name: f for f in files}
        for key, local_path in targets.items():
            filename = self.resolve_filename(key)
            remote = by_name.get(filename)
            if remote is None:
                continue
            dest = Path(local_path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            self.drive_client.download_file(remote.id, dest)
            synced[key] = True
        return synced

    def push_from_path(self, key_or_filename: str, local_path: Path) -> DriveFile | None:
        """Upload a local JSON state file to _clipforge_state/ if the file exists."""
        path = Path(local_path)
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return self.push_json(key_or_filename, data)

    def write_worker_delta(
        self,
        run_id: str,
        worker_index: int,
        *,
        clip_entries: Sequence[ClipHistoryEntry | Mapping[str, Any]] = (),
        music_events: Sequence[Mapping[str, Any]] = (),
        edited_clip_ids: Sequence[str] = (),
        deleted_aclips_ids: Sequence[str] = (),
    ) -> DriveFile:
        """Write an isolated append-only worker delta JSON to _clipforge_state/."""
        safe_run = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(run_id or "run"))
        filename = f"delta_{safe_run}_w{int(worker_index):03d}.json"
        serialized_clips = [
            e.to_dict() if isinstance(e, ClipHistoryEntry) else dict(e)
            for e in clip_entries
        ]
        payload = {
            "run_id": safe_run,
            "worker_index": int(worker_index),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "clip_entries": serialized_clips,
            "music_events": [dict(m) for m in music_events],
            "edited_clip_ids": list(edited_clip_ids),
            "deleted_aclips_ids": list(deleted_aclips_ids),
        }
        return self.push_json(
            filename,
            payload,
            app_properties={"kind": "worker_delta", "run_id": safe_run[:64]},
        )

    def merge_worker_deltas(
        self,
        run_id: str,
        *,
        clip_history_path: Path,
        music_history_path: Path | None = None,
        delete_merged_deltas: bool = True,
        commit_changes: bool = True,
    ) -> dict[str, Any]:
        """Merge all worker delta files for ``run_id`` into clip_history.json & music_history.json."""
        folder_id = self.ensure_state_folder()
        safe_run = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(run_id or "run"))
        prefix = f"delta_{safe_run}_w"

        # Pull latest canonical files from Drive first
        sync_targets: dict[str, Path] = {"clip_history": clip_history_path}
        if music_history_path is not None:
            sync_targets["music_history"] = music_history_path
        self.sync_down_to_paths(sync_targets)

        all_files = self.drive_client.list_files(folder_id, page_size=200)
        delta_files = sorted(
            [f for f in all_files if f.name.startswith(prefix) and f.name.endswith(".json")],
            key=lambda f: f.name,
        )

        existing_clips = load_clip_history_file(clip_history_path)
        new_clips: list[ClipHistoryEntry] = []
        new_music_events: list[dict[str, Any]] = []
        edited_ids: list[str] = []
        merged_delta_names: list[str] = []
        failed_deltas: list[str] = []

        for df in delta_files:
            try:
                raw = self.drive_client.read_json_file(df.id)
            except Exception as exc:
                logger.warning("Failed reading worker delta %s: %s", df.name, exc)
                failed_deltas.append(df.name)
                continue
            if not isinstance(raw, dict):
                logger.warning("Worker delta %s returned non-object payload.", df.name)
                failed_deltas.append(df.name)
                continue
            for item in raw.get("clip_entries") or []:
                if isinstance(item, dict):
                    parsed = parse_history_entry(item)
                    if parsed is not None:
                        new_clips.append(parsed)
            for me in raw.get("music_events") or []:
                if isinstance(me, dict):
                    new_music_events.append(me)
            for cid in raw.get("edited_clip_ids") or []:
                edited_ids.append(str(cid))
            merged_delta_names.append(df.name)

        if failed_deltas:
            raise RuntimeError(
                f"Incomplete worker delta merge for run {safe_run}; failed reading: {', '.join(failed_deltas)}"
            )

        if commit_changes:
            if new_clips:
                # Re-pull canonical clip_history right before merge/push to minimize lost updates across writers.
                self.sync_down_to_paths({"clip_history": clip_history_path})
                record_clips_in_history(clip_history_path, new_clips)
                self.push_from_path("clip_history", clip_history_path)
            elif existing_clips:
                save_clip_history_file(clip_history_path, existing_clips)
                self.push_from_path("clip_history", clip_history_path)

            if music_history_path is not None and new_music_events:
                music_state: dict[str, Any] = {
                    "last_track_id": "",
                    "round_robin_index": -1,
                    "recent_track_ids": [],
                    "cycle_track_ids": [],
                    "history": [],
                }
                if music_history_path.is_file():
                    try:
                        loaded_m = json.loads(music_history_path.read_text(encoding="utf-8"))
                        if isinstance(loaded_m, dict):
                            music_state.update(loaded_m)
                    except Exception:
                        pass
                history_list = list(music_state.get("history") or [])
                recent_ids = list(music_state.get("recent_track_ids") or [])
                cycle_ids = list(music_state.get("cycle_track_ids") or [])
                for ev in new_music_events:
                    tid = str(ev.get("track_id") or "")
                    if tid:
                        music_state["last_track_id"] = tid
                        recent_ids.append(tid)
                        if tid not in cycle_ids:
                            cycle_ids.append(tid)
                    if "round_robin_index" in ev and ev["round_robin_index"] is not None:
                        music_state["round_robin_index"] = int(ev["round_robin_index"])
                    history_list.append(ev)
                music_state["recent_track_ids"] = recent_ids[-24:]
                music_state["cycle_track_ids"] = cycle_ids[-24:]
                music_state["history"] = history_list[-200:]
                _atomic_write_text(
                    music_history_path,
                    json.dumps(music_state, indent=2, ensure_ascii=False),
                )
                self.push_from_path("music_history", music_history_path)

        deleted_count = 0
        if commit_changes and delete_merged_deltas:
            for df in delta_files:
                if df.name in merged_delta_names:
                    self.drive_client.delete_file(df.id, trash_fallback=True)
                    deleted_count += 1

        final_clips = load_clip_history_file(clip_history_path)
        return {
            "run_id": safe_run,
            "deltas_merged": len(merged_delta_names),
            "deltas_deleted": deleted_count,
            "new_clip_entries": len(new_clips),
            "total_clip_history": len(final_clips),
            "edited_clip_ids": edited_ids,
        }
