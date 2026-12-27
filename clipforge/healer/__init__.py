"""ClipForge Fix: Built-in self-healing CI bug-fixer package."""

from clipforge.healer.agent import (
    HealerReport,
    VerificationResult,
    compute_error_signature,
    count_recent_attempts,
    heal_failed_run,
    run_verification_gate,
)
from clipforge.healer.classifier import (
    AUTH_OR_CONFIG_ERROR,
    CODE_BUG,
    DEPENDENCY_OR_YTDLP_ERROR,
    TRANSIENT_INFRA,
    FailureClassification,
    classify_failure,
)
from clipforge.healer.log_parser import (
    MAX_ERROR_TAIL_BYTES,
    ParsedFailureLog,
    ReferencedLocation,
    WorkflowRunInfo,
    fetch_failed_run_logs,
    parse_log_text,
    scrub_log_text,
)
from clipforge.healer.memory import (
    HEALER_MEMORY_ROOT_FOLDER,
    MAX_ACTIVITY_LOG_ENTRIES,
    HealerMemoryStore,
    build_healer_memory_store,
    record_repo_activity,
)
from clipforge.healer.patcher import (
    PatchResult,
    PatchValidationError,
    ProtectedPathError,
    SearchReplaceEdit,
    apply_search_replace_patch,
    is_allowed_path,
    is_protected_path,
    revert_patch,
    validate_patch_path,
)

__all__ = [
    "AUTH_OR_CONFIG_ERROR",
    "CODE_BUG",
    "DEPENDENCY_OR_YTDLP_ERROR",
    "FailureClassification",
    "HEALER_MEMORY_ROOT_FOLDER",
    "HealerMemoryStore",
    "HealerReport",
    "MAX_ACTIVITY_LOG_ENTRIES",
    "MAX_ERROR_TAIL_BYTES",
    "ParsedFailureLog",
    "PatchResult",
    "PatchValidationError",
    "ProtectedPathError",
    "ReferencedLocation",
    "SearchReplaceEdit",
    "TRANSIENT_INFRA",
    "VerificationResult",
    "WorkflowRunInfo",
    "apply_search_replace_patch",
    "classify_failure",
    "compute_error_signature",
    "count_recent_attempts",
    "fetch_failed_run_logs",
    "heal_failed_run",
    "is_allowed_path",
    "is_protected_path",
    "parse_log_text",
    "revert_patch",
    "run_verification_gate",
    "scrub_log_text",
    "validate_patch_path",
]
