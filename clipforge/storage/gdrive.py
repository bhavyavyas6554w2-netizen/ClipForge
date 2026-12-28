"""Phase 2 Step 5: Google Drive API v3 client for Aclips/, Cclips/, and Pclips/."""

from __future__ import annotations

import http.client
import io
import json
import logging
import mimetypes
import os
import random
import re
import ssl
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

import google_auth_httplib2
import httplib2
from google.auth.exceptions import RefreshError, TransportError
from google.auth.transport.requests import Request
from google.oauth2 import service_account
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload, MediaIoBaseUpload

from clipforge.config import DriveConfig
from clipforge.security import redact_secrets, write_private_text

if TYPE_CHECKING:
    from clipforge.scanner.moment_extractor import ExtractedClip

logger = logging.getLogger(__name__)

DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive"]
FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"
DEFAULT_CHUNK_SIZE = 5 * 1024 * 1024
DEFAULT_DRIVE_HTTP_TIMEOUT_SECONDS = 120.0
DEFAULT_DRIVE_MAX_ATTEMPTS = 5
TRANSIENT_DRIVE_HTTP_STATUS_CODES: frozenset[int] = frozenset({408, 429, 500, 502, 503, 504})
_NON_TRANSIENT_OS_ERRORS = (
    FileNotFoundError,
    IsADirectoryError,
    NotADirectoryError,
    FileExistsError,
    PermissionError,
)
_HTTP_ERROR_STATUS_RE = re.compile(r"\bHttpError\s+(\d{3})\b")
AUDIO_FILE_EXTENSIONS = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac")


@dataclass(frozen=True)
class DriveQuotaInfo:
    """Normalized Google Drive storage quota snapshot from about.get(fields='storageQuota,user')."""

    limit_bytes: int | None
    usage_bytes: int
    usage_in_drive_bytes: int
    usage_in_trash_bytes: int
    free_bytes: int | None
    is_unlimited: bool
    user_email: str = ""

    @property
    def free_gb(self) -> float | None:
        return round(self.free_bytes / (1024 ** 3), 3) if self.free_bytes is not None else None

    @property
    def limit_gb(self) -> float | None:
        return round(self.limit_bytes / (1024 ** 3), 3) if self.limit_bytes is not None else None


def _get_http_status(exc: BaseException) -> int | None:
    resp = getattr(exc, "resp", None)
    status = getattr(resp, "status", None) if resp is not None else None
    if isinstance(status, int):
        return status
    raw_sc = getattr(exc, "status_code", None)
    if isinstance(raw_sc, int):
        return raw_sc
    match = _HTTP_ERROR_STATUS_RE.search(str(exc))
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            return None
    return None


def _is_http_status(exc: Exception, status_code: int) -> bool:
    if _get_http_status(exc) == status_code:
        return True
    msg = str(exc)
    return f" {status_code} " in msg or f"status {status_code}" in msg.lower()


def _is_transient_drive_error(exc: BaseException) -> bool:
    """Return True for transient socket/transport errors or retryable Google HTTP statuses."""
    if isinstance(exc, (RefreshError, ValueError, httplib2.RedirectMissingLocation)):
        return False
    status = _get_http_status(exc)
    if status is not None:
        return status in TRANSIENT_DRIVE_HTTP_STATUS_CODES
    if isinstance(
        exc,
        (
            BrokenPipeError,
            ConnectionResetError,
            ConnectionAbortedError,
            TimeoutError,
            ssl.SSLError,
            http.client.HTTPException,
            httplib2.HttpLib2Error,
            TransportError,
        ),
    ):
        return True
    if isinstance(exc, OSError) and not isinstance(exc, _NON_TRANSIENT_OS_ERRORS):
        return True
    return False


def _close_service_transport(service: Any) -> None:
    """Best-effort close and clear cached httplib2 connections on an existing Drive service."""
    if service is None:
        return
    http_obj = getattr(service, "_http", None)
    if http_obj is None:
        return
    inner = getattr(http_obj, "http", http_obj)
    connections = getattr(inner, "connections", None)
    if isinstance(connections, dict):
        for conn in list(connections.values()):
            close_fn = getattr(conn, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass
        connections.clear()
    close_outer = getattr(http_obj, "close", None)
    if callable(close_outer):
        try:
            close_outer()
        except Exception:
            pass


@dataclass(frozen=True)
class DriveFile:
    """Normalized metadata for a file or folder in Google Drive."""

    id: str
    name: str
    mime_type: str
    size: int | None = None
    md5_checksum: str | None = None
    created_time: str | None = None
    modified_time: str | None = None
    parents: list[str] = field(default_factory=list)
    app_properties: dict[str, str] = field(default_factory=dict)
    description: str | None = None

    @classmethod
    def from_api(cls, item: dict[str, Any]) -> DriveFile:
        raw_size = item.get("size")
        raw_md5 = item.get("md5Checksum")
        return cls(
            id=str(item["id"]),
            name=str(item.get("name") or ""),
            mime_type=str(item.get("mimeType") or ""),
            size=int(raw_size) if raw_size is not None else None,
            md5_checksum=str(raw_md5).strip() if raw_md5 else None,
            created_time=item.get("createdTime"),
            modified_time=item.get("modifiedTime"),
            parents=list(item.get("parents") or []),
            app_properties=dict(item.get("appProperties") or {}),
            description=item.get("description"),
        )


def _truncate_utf8(value: str, max_bytes: int) -> str:
    encoded = value.encode("utf-8")
    if len(encoded) <= max_bytes:
        return value
    return encoded[:max_bytes].decode("utf-8", errors="ignore")


def clip_to_app_properties(clip: ExtractedClip) -> dict[str, str]:
    """Convert ExtractedClip metadata into Drive appProperties within 124-byte key+value limits."""
    raw = {
        "clip_id": clip.clip_id,
        "channel_name": clip.channel_name,
        "channel_id": clip.channel_id,
        "video_id": clip.video_id,
        "composite_score": f"{clip.composite_score:.4f}",
        "audio_score": f"{clip.audio_score:.4f}",
        "speech_score": f"{clip.speech_score:.4f}",
        "llm_score": f"{clip.llm_score:.4f}" if clip.llm_score is not None else "",
        "duration_seconds": f"{clip.duration_seconds:.3f}",
        "start_seconds": f"{clip.start_seconds:.3f}",
        "end_seconds": f"{clip.end_seconds:.3f}",
        "start_sec": f"{(clip.start_sec if clip.start_sec is not None else clip.start_seconds):.3f}",
        "end_sec": f"{(clip.end_sec if clip.end_sec is not None else clip.end_seconds):.3f}",
        "scoring_mode": clip.scoring_mode,
        "language": clip.language,
    }
    safe: dict[str, str] = {}
    for k, v in raw.items():
        budget = max(0, 120 - len(k.encode("utf-8")))
        safe[k] = _truncate_utf8(str(v), budget)
    return safe


def load_drive_credentials(
    drive_config: DriveConfig,
    scopes: list[str] | None = None,
    allow_interactive_oauth: bool = True,
) -> Any:
    """Load Service Account or OAuth2 user credentials for Google Drive."""
    effective_scopes = scopes or DRIVE_SCOPES
    creds_path = drive_config.credentials_file
    token_path = drive_config.token_file

    if creds_path.is_file():
        try:
            creds_info = json.loads(creds_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in credentials file {creds_path}: {exc}") from exc

        if creds_info.get("type") == "service_account":
            logger.info("Authenticating Google Drive via service account: %s", creds_path)
            return service_account.Credentials.from_service_account_file(
                str(creds_path),
                scopes=effective_scopes,
            )

    creds: Credentials | None = None
    if token_path.is_file():
        creds = Credentials.from_authorized_user_file(str(token_path), effective_scopes)

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        logger.info("Refreshing expired Google Drive OAuth token: %s", token_path)
        creds.refresh(Request())
        write_private_text(token_path, creds.to_json())
        return creds

    if not creds_path.is_file():
        raise FileNotFoundError(
            f"Google Drive credentials file not found: {creds_path}. "
            "Place OAuth client secrets or service account JSON at this path."
        )

    if not allow_interactive_oauth:
        raise RuntimeError(
            f"No valid Google Drive token at {token_path} and interactive OAuth is disabled."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(creds_path), effective_scopes)
    creds = flow.run_local_server(port=0)
    write_private_text(token_path, creds.to_json())
    return creds


def _build_httplib2_http(timeout: float = DEFAULT_DRIVE_HTTP_TIMEOUT_SECONDS) -> httplib2.Http:
    """Build a fresh httplib2.Http transport with HTTP 308 stripped from redirect_codes.

    Google Drive resumable uploads return HTTP 308 Resume Incomplete without a Location header;
    leaving 308 in httplib2's redirect_codes causes httplib2.RedirectMissingLocation crashes.
    """
    http_obj = httplib2.Http(timeout=timeout)
    http_obj.redirect_codes = set(getattr(http_obj, "redirect_codes", ())) - {308}
    return http_obj


def build_drive_service(
    drive_config: DriveConfig,
    allow_interactive_oauth: bool = True,
    http_timeout: float = DEFAULT_DRIVE_HTTP_TIMEOUT_SECONDS,
) -> Any:
    """Build and return a Google Drive v3 API service object with a fresh httplib2 transport."""
    creds = load_drive_credentials(
        drive_config=drive_config,
        allow_interactive_oauth=allow_interactive_oauth,
    )
    http = _build_httplib2_http(timeout=http_timeout)
    authorized_http = google_auth_httplib2.AuthorizedHttp(creds, http=http)
    return build("drive", "v3", http=authorized_http, cache_discovery=False)


def _escape_query_literal(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


class GoogleDriveClient:
    """High-level wrapper for ClipForge's Aclips/, Cclips/, and Pclips/ Drive folders."""

    STAGE_ALIASES = {
        "aclips": "aclips",
        "cclips": "cclips",
        "pclips": "pclips",
    }

    def __init__(
        self,
        service: Any,
        config: DriveConfig,
        *,
        allow_interactive_oauth: bool = True,
        http_timeout: float = DEFAULT_DRIVE_HTTP_TIMEOUT_SECONDS,
        max_attempts: int = DEFAULT_DRIVE_MAX_ATTEMPTS,
        service_factory: Callable[[], Any] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self.service = service
        self.config = config
        self._allow_interactive_oauth = allow_interactive_oauth
        self._http_timeout = float(http_timeout)
        self._max_attempts = max(1, int(max_attempts))
        self._service_factory = service_factory
        self._sleep = sleep_fn or time.sleep
        self._rebuild_count = 0
        self._folder_cache: dict[str, str] = {}
        if config.aclips_folder_id:
            self._folder_cache["aclips"] = config.aclips_folder_id
        if config.cclips_folder_id:
            self._folder_cache["cclips"] = config.cclips_folder_id
        if config.pclips_folder_id:
            self._folder_cache["pclips"] = config.pclips_folder_id
        if config.music_folder_id:
            self._folder_cache["music"] = config.music_folder_id
        if config.state_folder_id:
            self._folder_cache["state"] = config.state_folder_id

    @classmethod
    def from_config(
        cls,
        config: DriveConfig,
        allow_interactive_oauth: bool = True,
        *,
        http_timeout: float = DEFAULT_DRIVE_HTTP_TIMEOUT_SECONDS,
        max_attempts: int = DEFAULT_DRIVE_MAX_ATTEMPTS,
    ) -> GoogleDriveClient:
        factory = lambda: build_drive_service(
            config,
            allow_interactive_oauth=allow_interactive_oauth,
            http_timeout=http_timeout,
        )
        service = factory()
        return cls(
            service=service,
            config=config,
            allow_interactive_oauth=allow_interactive_oauth,
            http_timeout=http_timeout,
            max_attempts=max_attempts,
            service_factory=factory,
        )

    def _current_http(self) -> Any | None:
        return getattr(self.service, "_http", None)

    def _refresh_service_credentials_if_needed(self) -> None:
        http_obj = self._current_http()
        creds = getattr(http_obj, "credentials", None)
        if creds is None:
            return
        if getattr(creds, "expired", False) and getattr(creds, "refresh_token", None):
            logger.info("Refreshing expired Google Drive OAuth token during transport reset.")
            creds.refresh(Request())
            if self.config.token_file.is_file() or self._service_factory is not None:
                try:
                    write_private_text(self.config.token_file, creds.to_json())
                except OSError:
                    pass

    def _rebuild_service(self) -> None:
        """Close broken transport sockets and rebuild the Drive service + OAuth transport."""
        _close_service_transport(self.service)
        if self._service_factory is not None:
            self.service = self._service_factory()
        elif self.config.credentials_file.is_file() or self.config.token_file.is_file():
            self.service = build_drive_service(
                self.config,
                allow_interactive_oauth=self._allow_interactive_oauth,
                http_timeout=self._http_timeout,
            )
        else:
            self._refresh_service_credentials_if_needed()
        self._rebuild_count += 1

    @staticmethod
    def _compute_backoff(attempt: int) -> float:
        base = min(30.0, float(2 ** max(0, attempt - 1)))
        return base + random.uniform(0.0, 0.5 * base)

    def _execute_single_request(
        self,
        req: Any,
        *,
        max_attempts: int | None = None,
    ) -> Any:
        """Execute a single Drive HttpRequest (or resumable upload loop) cleanly."""
        attempts_limit = max(1, int(max_attempts if max_attempts is not None else self._max_attempts))
        if callable(getattr(req, "next_chunk", None)) and getattr(req, "resumable", None) is not None:
            response = None
            chunk_attempt = 0
            while response is None:
                try:
                    _, response = req.next_chunk(http=self._current_http())
                except httplib2.RedirectMissingLocation:
                    raise
                except Exception as chunk_exc:
                    if not _is_transient_drive_error(chunk_exc):
                        raise
                    chunk_attempt += 1
                    # If resumable session hasn't started or chunk retries are exhausted,
                    # bubble out so _execute_with_retry recreates MediaFileUpload & request cleanly.
                    if getattr(req, "resumable_uri", None) is None or chunk_attempt >= attempts_limit:
                        raise
                    delay = self._compute_backoff(chunk_attempt)
                    logger.warning(
                        "Google Drive resumable upload transient error (%s, chunk retry %d/%d); "
                        "rebuilding transport and resuming in %.2fs: %s",
                        type(chunk_exc).__name__,
                        chunk_attempt,
                        attempts_limit,
                        delay,
                        redact_secrets(str(chunk_exc)),
                    )
                    self._rebuild_service()
                    if delay > 0:
                        self._sleep(delay)
            return response
        if callable(getattr(req, "execute", None)):
            return req.execute()
        return req

    def _execute_with_retry(
        self,
        request_factory: Callable[[], Any],
        *,
        max_attempts: int = DEFAULT_DRIVE_MAX_ATTEMPTS,
    ) -> Any:
        """Execute a Drive API request/operation with transport rebuild + exponential backoff."""
        attempts_limit = max(1, int(max_attempts if max_attempts != DEFAULT_DRIVE_MAX_ATTEMPTS else self._max_attempts))
        last_exc: Exception | None = None
        for attempt in range(1, attempts_limit + 1):
            try:
                req = request_factory()
                return self._execute_single_request(req, max_attempts=attempts_limit)
            except httplib2.RedirectMissingLocation:
                raise
            except Exception as exc:
                last_exc = exc
                if not _is_transient_drive_error(exc) or attempt >= attempts_limit:
                    raise
                delay = self._compute_backoff(attempt)
                logger.warning(
                    "Google Drive API transient error (%s, attempt %d/%d); "
                    "rebuilding transport and retrying in %.2fs: %s",
                    type(exc).__name__,
                    attempt,
                    attempts_limit,
                    delay,
                    redact_secrets(str(exc)),
                )
                try:
                    self._rebuild_service()
                except Exception as rebuild_exc:
                    if not _is_transient_drive_error(rebuild_exc):
                        raise
                    logger.warning(
                        "Google Drive transport rebuild hit transient error (%s): %s",
                        type(rebuild_exc).__name__,
                        redact_secrets(str(rebuild_exc)),
                    )
                if delay > 0:
                    self._sleep(delay)
        assert last_exc is not None
        raise last_exc

    def _stage_folder_name(self, stage: str) -> str:
        key = stage.strip().lower()
        if key == "aclips":
            return self.config.aclips_folder_name
        if key == "cclips":
            return self.config.cclips_folder_name
        if key == "pclips":
            return self.config.pclips_folder_name
        raise ValueError(f"Unknown ClipForge Drive stage '{stage}'. Expected Aclips, Cclips, or Pclips.")

    def find_folder(self, folder_name: str, parent_id: str | None = None) -> str | None:
        """Find an existing non-trashed folder by name in Drive without creating one."""
        escaped = _escape_query_literal(folder_name)
        q_parts = [
            f"mimeType = '{FOLDER_MIME_TYPE}'",
            f"name = '{escaped}'",
            "trashed = false",
        ]
        if parent_id:
            q_parts.append(f"'{_escape_query_literal(parent_id)}' in parents")

        resp = self._execute_with_retry(
            lambda: self.service.files().list(
                q=" and ".join(q_parts),
                fields="files(id, name)",
                pageSize=10,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
        )
        files = resp.get("files") or []
        return str(files[0]["id"]) if files else None

    def create_folder(self, folder_name: str, parent_id: str | None = None) -> str:
        """Create a Google Drive folder with retry protection and return its folder ID."""
        body: dict[str, Any] = {
            "name": folder_name,
            "mimeType": FOLDER_MIME_TYPE,
        }
        if parent_id:
            body["parents"] = [parent_id]

        attempts_seen = 0

        def _create_or_find() -> Any:
            nonlocal attempts_seen
            if attempts_seen > 0:
                existing_id = self.find_folder(folder_name, parent_id=parent_id)
                if existing_id:
                    return {"id": existing_id, "name": folder_name}
            attempts_seen += 1
            return self._execute_single_request(
                self.service.files().create(
                    body=body,
                    fields="id, name",
                    supportsAllDrives=True,
                )
            )

        created = self._execute_with_retry(_create_or_find)
        folder_id = str(created["id"])
        logger.info("Created Google Drive folder '%s' (%s).", folder_name, folder_id)
        return folder_id

    def ensure_folder(self, folder_name: str, parent_id: str | None = None) -> str:
        """Find or create a folder by name in Drive and return its folder ID."""
        existing_id = self.find_folder(folder_name, parent_id=parent_id)
        if existing_id:
            return existing_id
        return self.create_folder(folder_name, parent_id=parent_id)

    def resolve_folder_id(self, stage_or_id: str) -> str:
        """Resolve 'Aclips'/'Cclips'/'Pclips'/'Uploaded'/'Music'/'State' or pass through a folder ID."""
        key = stage_or_id.strip().lower()
        if key in self.STAGE_ALIASES:
            if key not in self._folder_cache:
                folder_name = self._stage_folder_name(key)
                self._folder_cache[key] = self.ensure_folder(folder_name)
            return self._folder_cache[key]
        if key == "uploaded":
            if "uploaded" not in self._folder_cache:
                self._folder_cache["uploaded"] = self.ensure_folder("Uploaded")
            return self._folder_cache["uploaded"]
        if key == "music" or key == self.config.music_folder_name.strip().lower():
            if "music" not in self._folder_cache:
                self._folder_cache["music"] = self.ensure_folder(self.config.music_folder_name)
            return self._folder_cache["music"]
        if key in {"state", "_clipforge_state"} or key == self.config.state_folder_name.strip().lower():
            if "state" not in self._folder_cache:
                self._folder_cache["state"] = self.ensure_folder(self.config.state_folder_name)
            return self._folder_cache["state"]
        return stage_or_id.strip()

    def ensure_state_folder(self, folder_name: str | None = None) -> str:
        """Ensure the Drive _clipforge_state/ folder exists and return its folder ID."""
        target_name = (folder_name or self.config.state_folder_name or "_clipforge_state").strip() or "_clipforge_state"
        if target_name.lower() == self.config.state_folder_name.strip().lower():
            return self.resolve_folder_id("State")
        return self.ensure_folder(target_name)

    def ensure_music_folder(self, folder_name: str | None = None) -> str:
        """Ensure the Drive Music/ folder exists and return its folder ID."""
        target_name = (folder_name or self.config.music_folder_name or "Music").strip() or "Music"
        if target_name.lower() == self.config.music_folder_name.strip().lower():
            return self.resolve_folder_id("Music")
        return self.ensure_folder(target_name)

    def ensure_stage_folders(
        self,
        include_music: bool = False,
        include_state: bool = False,
    ) -> dict[str, str]:
        """Ensure Aclips/, Cclips/, and Pclips/ (plus optional Music/ and _clipforge_state/) exist."""
        folders = {
            "Aclips": self.resolve_folder_id("Aclips"),
            "Cclips": self.resolve_folder_id("Cclips"),
            "Pclips": self.resolve_folder_id("Pclips"),
        }
        if include_music:
            folders["Music"] = self.resolve_folder_id("Music")
        if include_state:
            folders["State"] = self.resolve_folder_id("State")
        return folders

    def get_storage_quota(self) -> DriveQuotaInfo:
        """Query Google Drive about.get(fields='storageQuota,user') for quota & free space."""
        resp = self._execute_with_retry(
            lambda: self.service.about().get(fields="storageQuota,user")
        )
        sq = resp.get("storageQuota") or {}
        user = resp.get("user") or {}
        raw_limit = sq.get("limit")
        limit_bytes = int(raw_limit) if raw_limit not in (None, "") else None
        usage_bytes = int(sq.get("usage") or 0)
        usage_drive = int(sq.get("usageInDrive") or 0)
        usage_trash = int(sq.get("usageInDriveTrash") or 0)
        is_unlimited = limit_bytes is None
        free_bytes = None if limit_bytes is None else max(0, limit_bytes - usage_bytes)
        return DriveQuotaInfo(
            limit_bytes=limit_bytes,
            usage_bytes=usage_bytes,
            usage_in_drive_bytes=usage_drive,
            usage_in_trash_bytes=usage_trash,
            free_bytes=free_bytes,
            is_unlimited=is_unlimited,
            user_email=str(user.get("emailAddress") or ""),
        )

    def list_music_files(
        self,
        folder: str | None = None,
        audio_extensions: tuple[str, ...] = AUDIO_FILE_EXTENSIONS,
        create_if_missing: bool = False,
    ) -> list[DriveFile]:
        """List audio tracks inside the Drive Music/ folder without forcing folder creation."""
        target_name = (folder or self.config.music_folder_name or "Music").strip() or "Music"
        is_default_music = target_name.lower() in {
            "music",
            self.config.music_folder_name.strip().lower(),
        }
        if is_default_music and "music" in self._folder_cache:
            folder_id: str | None = self._folder_cache["music"]
        elif create_if_missing:
            folder_id = self.ensure_music_folder(target_name)
        else:
            folder_id = self.find_folder(
                self.config.music_folder_name if is_default_music else target_name
            )
            if folder_id and is_default_music:
                self._folder_cache["music"] = folder_id
        if not folder_id:
            return []

        files = self.list_files(folder_id)
        exts = tuple(ext.lower() for ext in audio_extensions)
        return [
            item
            for item in files
            if item.mime_type != FOLDER_MIME_TYPE
            and (
                item.name.lower().endswith(exts)
                or item.mime_type.lower().startswith("audio/")
            )
        ]

    def find_music_file(self, filename: str, folder: str | None = None) -> DriveFile | None:
        """Find a background audio track by filename (case-insensitive fallback) in Drive Music/."""
        needle = Path(filename).name.strip()
        if not needle:
            return None
        audio_files = self.list_music_files(folder=folder)
        for item in audio_files:
            if item.name == needle:
                return item
        needle_lower = needle.lower()
        for item in audio_files:
            if item.name.lower() == needle_lower:
                return item
        return None

    def download_music_file(
        self,
        filename: str,
        destination_path: Path,
        folder: str | None = None,
    ) -> Path | None:
        """Download a named music file from Drive Music/ into destination_path if present."""
        match = self.find_music_file(filename=filename, folder=folder)
        if match is None:
            return None
        return self.download_file(match.id, destination_path)

    def list_files(
        self,
        folder: str,
        name_contains: str | None = None,
        mime_type: str | None = None,
        order_by: str = "createdTime asc",
        page_size: int = 100,
    ) -> list[DriveFile]:
        """List all non-trashed files inside a stage folder or Drive folder ID."""
        folder_id = self.resolve_folder_id(folder)
        q_parts = [f"'{_escape_query_literal(folder_id)}' in parents", "trashed = false"]
        if name_contains:
            q_parts.append(f"name contains '{_escape_query_literal(name_contains)}'")
        if mime_type:
            q_parts.append(f"mimeType = '{_escape_query_literal(mime_type)}'")

        results: list[DriveFile] = []
        page_token: str | None = None
        while True:
            cur_page_token = page_token
            resp = self._execute_with_retry(
                lambda: self.service.files().list(
                    q=" and ".join(q_parts),
                    fields=(
                        "nextPageToken, "
                        "files(id, name, mimeType, size, md5Checksum, createdTime, modifiedTime, "
                        "parents, appProperties, description)"
                    ),
                    orderBy=order_by,
                    pageSize=page_size,
                    pageToken=cur_page_token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
            )
            for item in resp.get("files") or []:
                results.append(DriveFile.from_api(item))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return results

    def find_file_in_folder(self, folder: str, filename: str) -> DriveFile | None:
        """Find a single exact-name file in a Drive folder."""
        folder_id = self.resolve_folder_id(folder)
        q = (
            f"'{_escape_query_literal(folder_id)}' in parents "
            f"and name = '{_escape_query_literal(filename)}' and trashed = false"
        )
        resp = self._execute_with_retry(
            lambda: self.service.files().list(
                q=q,
                fields=(
                    "files(id, name, mimeType, size, md5Checksum, createdTime, modifiedTime, "
                    "parents, appProperties, description)"
                ),
                pageSize=5,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
        )
        items = resp.get("files") or []
        return DriveFile.from_api(items[0]) if items else None

    def upload_file(
        self,
        local_path: Path,
        folder: str,
        remote_name: str | None = None,
        mimetype: str | None = None,
        app_properties: dict[str, str] | None = None,
        description: str | None = None,
        overwrite: bool = True,
    ) -> DriveFile:
        """Upload a local file to a Drive stage folder (resumable upload with retry)."""
        local_path = Path(local_path)
        if not local_path.is_file():
            raise FileNotFoundError(f"Local file not found for Drive upload: {local_path}")

        folder_id = self.resolve_folder_id(folder)
        target_name = remote_name or local_path.name
        guessed_mime, _ = mimetypes.guess_type(str(local_path))
        resolved_mime = mimetype or guessed_mime or "application/octet-stream"

        fields = (
            "id, name, mimeType, size, md5Checksum, createdTime, modifiedTime, "
            "parents, appProperties, description"
        )

        def _do_upload() -> Any:
            existing = self.find_file_in_folder(folder_id, target_name) if overwrite else None
            metadata: dict[str, Any] = {"name": target_name}
            if app_properties is not None:
                metadata["appProperties"] = app_properties
            if description is not None:
                metadata["description"] = description
            if existing is not None:
                logger.info("Updating existing Drive file '%s' (%s)...", target_name, existing.id)
            else:
                metadata["parents"] = [folder_id]

            media = MediaFileUpload(
                str(local_path),
                mimetype=resolved_mime,
                chunksize=DEFAULT_CHUNK_SIZE,
                resumable=True,
            )
            try:
                if existing is not None:
                    req = self.service.files().update(
                        fileId=existing.id,
                        body=metadata,
                        media_body=media,
                        fields=fields,
                        supportsAllDrives=True,
                    )
                else:
                    req = self.service.files().create(
                        body=metadata,
                        media_body=media,
                        fields=fields,
                        supportsAllDrives=True,
                    )
                return self._execute_single_request(req)
            finally:
                fd = getattr(media, "_fd", None)
                if fd is not None and not fd.closed:
                    fd.close()

        result_payload = self._execute_with_retry(_do_upload)
        return DriveFile.from_api(result_payload)

    def upload_clip_with_metadata(
        self,
        clip: ExtractedClip,
        folder: str = "Aclips",
        overwrite: bool = True,
    ) -> tuple[DriveFile, DriveFile]:
        """Upload an extracted MP4 clip and its JSON metadata sidecar to Drive."""
        app_props = clip_to_app_properties(clip)
        video_file = self.upload_file(
            local_path=clip.clip_path,
            folder=folder,
            mimetype="video/mp4",
            app_properties=app_props,
            description=f"{clip.channel_name} | {clip.hook_title} | score={clip.composite_score:.4f}",
            overwrite=overwrite,
        )
        meta_file = self.upload_file(
            local_path=clip.metadata_path,
            folder=folder,
            mimetype="application/json",
            app_properties={"clip_id": app_props["clip_id"], "kind": "clip_metadata"},
            overwrite=overwrite,
        )
        return video_file, meta_file

    def download_file(self, file_id: str, destination_path: Path) -> Path:
        """Download a Drive file by fileId into destination_path with retry protection."""
        destination_path = Path(destination_path)
        destination_path.parent.mkdir(parents=True, exist_ok=True)

        def _do_download() -> Path:
            request = self.service.files().get_media(fileId=file_id, supportsAllDrives=True)
            fd, tmp_name = tempfile.mkstemp(
                prefix=f".{destination_path.stem}_",
                suffix=".tmp",
                dir=str(destination_path.parent),
            )
            os.close(fd)
            tmp_path = Path(tmp_name)
            try:
                with io.FileIO(str(tmp_path), mode="wb") as fh:
                    downloader = MediaIoBaseDownload(fh, request, chunksize=DEFAULT_CHUNK_SIZE)
                    done = False
                    while not done:
                        _, done = downloader.next_chunk()
                os.replace(tmp_path, destination_path)
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise
            return destination_path

        return self._execute_with_retry(_do_download)

    def read_text_file(self, file_id: str) -> str:
        """Download a small UTF-8 text file from Drive into memory."""
        def _do_read_text() -> str:
            request = self.service.files().get_media(fileId=file_id, supportsAllDrives=True)
            buf = io.BytesIO()
            downloader = MediaIoBaseDownload(buf, request, chunksize=DEFAULT_CHUNK_SIZE)
            done = False
            while not done:
                _, done = downloader.next_chunk()
            return buf.getvalue().decode("utf-8", errors="replace")

        return self._execute_with_retry(_do_read_text)

    def read_json_file(self, file_id: str) -> dict[str, Any]:
        """Download a small JSON file from Drive into memory and parse it."""
        def _do_read_json() -> dict[str, Any]:
            request = self.service.files().get_media(fileId=file_id, supportsAllDrives=True)
            buf = io.BytesIO()
            downloader = MediaIoBaseDownload(buf, request, chunksize=DEFAULT_CHUNK_SIZE)
            done = False
            while not done:
                _, done = downloader.next_chunk()
            return json.loads(buf.getvalue().decode("utf-8"))

        return self._execute_with_retry(_do_read_json)

    def move_file(
        self,
        file_id: str,
        target_folder: str,
        remove_from_folder: str | None = None,
    ) -> DriveFile:
        """Move a Drive file from its current parent(s) into target_folder."""
        target_id = self.resolve_folder_id(target_folder)
        if remove_from_folder:
            remove_parents = self.resolve_folder_id(remove_from_folder)
        else:
            meta = self._execute_with_retry(
                lambda: self.service.files().get(
                    fileId=file_id,
                    fields="parents",
                    supportsAllDrives=True,
                )
            )
            remove_parents = ",".join(meta.get("parents") or [])

        updated = self._execute_with_retry(
            lambda: self.service.files().update(
                fileId=file_id,
                addParents=target_id,
                removeParents=remove_parents,
                fields=(
                    "id, name, mimeType, size, createdTime, modifiedTime, "
                    "parents, appProperties, description"
                ),
                supportsAllDrives=True,
            )
        )
        return DriveFile.from_api(updated)

    def update_app_properties(self, file_id: str, app_properties: dict[str, str]) -> DriveFile:
        """Update Drive appProperties on an existing file."""
        updated = self._execute_with_retry(
            lambda: self.service.files().update(
                fileId=file_id,
                body={"appProperties": app_properties},
                fields=(
                    "id, name, mimeType, size, createdTime, modifiedTime, "
                    "parents, appProperties, description"
                ),
                supportsAllDrives=True,
            )
        )
        return DriveFile.from_api(updated)

    def upload_text_data(
        self,
        text: str,
        folder: str,
        filename: str,
        mimetype: str = "text/plain",
        overwrite: bool = True,
        app_properties: dict[str, str] | None = None,
    ) -> DriveFile:
        """Upload in-memory UTF-8 text payload directly to a Drive folder."""
        folder_id = self.resolve_folder_id(folder)
        raw_bytes = text.encode("utf-8")
        fields = (
            "id, name, mimeType, size, md5Checksum, createdTime, modifiedTime, "
            "parents, appProperties, description"
        )

        def _do_upload_text() -> Any:
            existing = self.find_file_in_folder(folder_id, filename) if overwrite else None
            metadata: dict[str, Any] = {"name": filename}
            if app_properties is not None:
                metadata["appProperties"] = app_properties
            if existing is None:
                metadata["parents"] = [folder_id]
            buf = io.BytesIO(raw_bytes)
            media = MediaIoBaseUpload(buf, mimetype=mimetype, resumable=False)
            if existing is not None:
                req = self.service.files().update(
                    fileId=existing.id,
                    body=metadata,
                    media_body=media,
                    fields=fields,
                    supportsAllDrives=True,
                )
            else:
                req = self.service.files().create(
                    body=metadata,
                    media_body=media,
                    fields=fields,
                    supportsAllDrives=True,
                )
            return self._execute_single_request(req)

        result_payload = self._execute_with_retry(_do_upload_text)
        return DriveFile.from_api(result_payload)

    def upload_json_data(
        self,
        data: Any,
        folder: str,
        filename: str,
        overwrite: bool = True,
        app_properties: dict[str, str] | None = None,
    ) -> DriveFile:
        """Upload in-memory JSON payload directly to a Drive folder."""
        return self.upload_text_data(
            text=json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            folder=folder,
            filename=filename,
            mimetype="application/json",
            overwrite=overwrite,
            app_properties=app_properties,
        )

    def delete_file(self, file_id: str, trash_fallback: bool = True) -> str:
        """Permanently delete a Drive file, falling back to Trash on Shared Drive 403 permissions."""
        try:
            self._execute_with_retry(
                lambda: self.service.files().delete(fileId=file_id, supportsAllDrives=True)
            )
            return "deleted"
        except Exception as exc:
            if _is_http_status(exc, 404):
                logger.debug("Drive file %s already missing during delete.", file_id)
                return "already_missing"
            if trash_fallback and _is_http_status(exc, 403):
                logger.warning(
                    "Permanent delete denied (403) for Drive file %s; falling back to Trash.",
                    file_id,
                )
                self._execute_with_retry(
                    lambda: self.service.files().update(
                        fileId=file_id,
                        body={"trashed": True},
                        supportsAllDrives=True,
                    )
                )
                return "trashed"
            raise

    def delete_clip_pair(
        self,
        video_file_id: str | None,
        metadata_file_id: str | None = None,
        permanent: bool = True,
    ) -> dict[str, str]:
        """Delete or trash an MP4 + optional sidecar JSON pair on Drive."""
        outcomes: dict[str, str] = {}
        for label, fid in (("video", video_file_id), ("metadata", metadata_file_id)):
            if not fid:
                continue
            if permanent:
                outcomes[label] = self.delete_file(fid, trash_fallback=True)
            else:
                self._execute_with_retry(
                    lambda target_id=fid: self.service.files().update(
                        fileId=target_id,
                        body={"trashed": True},
                        supportsAllDrives=True,
                    )
                )
                outcomes[label] = "trashed"
        return outcomes
