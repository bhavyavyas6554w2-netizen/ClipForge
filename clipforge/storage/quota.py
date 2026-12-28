"""Auto-adaptive Google Drive StorageQuotaGuard for 15 GB Free vs 1 TB+ Power Users."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Sequence

from clipforge.config import StorageConfig
from clipforge.storage.gdrive import DriveFile, DriveQuotaInfo, GoogleDriveClient

BYTES_PER_GIB = 1024 ** 3


@dataclass(frozen=True)
class QuotaEvaluation:
    """Computed storage mode, capacity headroom, and concurrency limits."""

    mode: str  # "lite_15gb" | "high_capacity"
    configured_mode: str
    is_unlimited: bool
    limit_bytes: int | None
    usage_bytes: int
    free_bytes: int | None
    safety_buffer_bytes: int
    usable_free_bytes: int | None
    pending_aclips_count: int
    pending_aclips_bytes: int
    aclips_cap: int
    recommended_workers: int
    delete_after_upload: bool
    permanent_delete: bool
    can_ingest_more: bool
    pause_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["free_gb"] = (
            round(self.free_bytes / BYTES_PER_GIB, 3) if self.free_bytes is not None else None
        )
        payload["limit_gb"] = (
            round(self.limit_bytes / BYTES_PER_GIB, 3) if self.limit_bytes is not None else None
        )
        payload["usable_free_gb"] = (
            round(self.usable_free_bytes / BYTES_PER_GIB, 3)
            if self.usable_free_bytes is not None
            else None
        )
        return payload


class StorageQuotaGuard:
    """Inspects Drive quota + pending Aclips/ pool to gate ingestion and size matrix workers."""

    def __init__(self, config: StorageConfig | None = None) -> None:
        self.config = config or StorageConfig()

    @property
    def safety_buffer_bytes(self) -> int:
        return int(round(max(0.25, float(self.config.safety_buffer_gb)) * BYTES_PER_GIB))

    @property
    def lite_threshold_bytes(self) -> int:
        return int(round(max(2.0, float(self.config.lite_threshold_gb)) * BYTES_PER_GIB))

    def resolve_mode(self, quota: DriveQuotaInfo) -> str:
        raw_mode = (self.config.mode or "auto").strip().lower()
        if raw_mode in {"lite_15gb", "high_capacity"}:
            return raw_mode
        if quota.is_unlimited or quota.free_bytes is None:
            return "high_capacity"
        return "lite_15gb" if quota.free_bytes < self.lite_threshold_bytes else "high_capacity"

    def evaluate(
        self,
        quota: DriveQuotaInfo,
        *,
        pending_aclips_files: Sequence[DriveFile] | None = None,
        pending_aclips_count: int | None = None,
        pending_aclips_bytes: int | None = None,
        needed_bytes: int = 0,
    ) -> QuotaEvaluation:
        mode = self.resolve_mode(quota)
        buffer_bytes = self.safety_buffer_bytes
        usable = None if quota.free_bytes is None else max(0, quota.free_bytes - buffer_bytes)

        if pending_aclips_files is not None:
            mp4s = [f for f in pending_aclips_files if f.name.lower().endswith(".mp4")]
            eff_count = len(mp4s) if pending_aclips_count is None else pending_aclips_count
            eff_bytes = (
                sum(int(f.size or 0) for f in pending_aclips_files)
                if pending_aclips_bytes is None
                else pending_aclips_bytes
            )
        else:
            eff_count = int(pending_aclips_count or 0)
            eff_bytes = int(pending_aclips_bytes or 0)

        aclips_cap = (
            max(1, int(self.config.lite_aclips_cap))
            if mode == "lite_15gb"
            else max(1, int(self.config.high_aclips_cap))
        )
        max_workers = (
            max(1, min(5, int(self.config.lite_matrix_workers)))
            if mode == "lite_15gb"
            else max(1, min(10, int(self.config.high_matrix_workers)))
        )

        pause_reason: str | None = None
        if not quota.is_unlimited and quota.free_bytes is None:
            pause_reason = "drive_quota_unavailable"
        elif not quota.is_unlimited and quota.free_bytes is not None:
            if (quota.free_bytes - max(0, int(needed_bytes))) < buffer_bytes:
                pause_reason = "drive_safety_buffer"

        if pause_reason is None and eff_count >= aclips_cap:
            pause_reason = (
                "lite_rolling_aclips_cap" if mode == "lite_15gb" else "high_capacity_aclips_cap"
            )

        permanent_delete = mode == "lite_15gb" or bool(self.config.delete_after_upload)
        return QuotaEvaluation(
            mode=mode,
            configured_mode=self.config.mode,
            is_unlimited=quota.is_unlimited,
            limit_bytes=quota.limit_bytes,
            usage_bytes=quota.usage_bytes,
            free_bytes=quota.free_bytes,
            safety_buffer_bytes=buffer_bytes,
            usable_free_bytes=usable,
            pending_aclips_count=eff_count,
            pending_aclips_bytes=eff_bytes,
            aclips_cap=aclips_cap,
            recommended_workers=max_workers,
            delete_after_upload=bool(self.config.delete_after_upload or mode == "lite_15gb"),
            permanent_delete=permanent_delete,
            can_ingest_more=pause_reason is None,
            pause_reason=pause_reason,
        )

    def inspect_drive(
        self,
        drive_client: GoogleDriveClient,
        *,
        include_aclips: bool = True,
        needed_bytes: int = 0,
    ) -> QuotaEvaluation:
        try:
            quota = drive_client.get_storage_quota()
        except Exception:
            quota = DriveQuotaInfo(
                limit_bytes=None,
                usage_bytes=0,
                usage_in_drive_bytes=0,
                usage_in_trash_bytes=0,
                free_bytes=None,
                is_unlimited=False,
            )
        aclips_files: list[DriveFile] | None = None
        if include_aclips:
            folder_id = getattr(drive_client.config, "aclips_folder_id", None) or drive_client.find_folder(
                drive_client.config.aclips_folder_name
            )
            aclips_files = drive_client.list_files(folder_id) if folder_id else []
        return self.evaluate(
            quota,
            pending_aclips_files=aclips_files,
            needed_bytes=needed_bytes,
        )

    @staticmethod
    def worker_count_for_items(evaluation: QuotaEvaluation, item_count: int) -> int:
        if item_count <= 0:
            return 0
        return max(1, min(item_count, evaluation.recommended_workers))
