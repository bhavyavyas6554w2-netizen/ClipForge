"""Standalone wrapper for ClipForge System Doctor (works before editable install)."""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from clipforge.doctor import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
