"""Safely merge newly added upstream config.json defaults into a local config.json.

Only inserts keys that are missing from the local configuration (recursively for
nested JSON objects). Existing local values—including primitives, nulls, and lists
such as ``channels`` or ``schedule.platforms``—are never overwritten.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any


def merge_missing_defaults(
    local_data: dict[str, Any],
    upstream_data: dict[str, Any],
    _prefix: str = "",
) -> tuple[dict[str, Any], list[str]]:
    """Return ``(merged_copy, added_key_paths)`` adding only missing upstream keys.

    Nested dictionaries are merged recursively; all existing local scalar values,
    ``None`` values, and lists are preserved untouched.
    """
    if not isinstance(local_data, dict) or not isinstance(upstream_data, dict):
        raise ValueError("Both local and upstream configs must be JSON objects.")

    merged: dict[str, Any] = copy.deepcopy(local_data)
    added_keys: list[str] = []

    for key, upstream_value in upstream_data.items():
        key_path = f"{_prefix}.{key}" if _prefix else key
        if key not in merged:
            merged[key] = copy.deepcopy(upstream_value)
            added_keys.append(key_path)
            continue

        local_value = merged[key]
        if isinstance(local_value, dict) and isinstance(upstream_value, dict):
            nested_merged, nested_added = merge_missing_defaults(
                local_value,
                upstream_value,
                _prefix=key_path,
            )
            merged[key] = nested_merged
            added_keys.extend(nested_added)

    return merged, added_keys


def _load_json_object(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"{label} config file not found: {path}")
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {label} config ({path}): {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"{label} config root must be a JSON object ({path}).")
    return parsed


def merge_config_files(upstream_path: Path, local_path: Path) -> list[str]:
    """Merge missing keys from ``upstream_path`` into ``local_path``.

    If ``local_path`` does not exist yet, writes a copy of ``upstream_path``.
    If no new keys are found, leaves ``local_path`` unmodified and returns ``[]``.
    """
    upstream_data = _load_json_object(upstream_path, "Upstream")

    if not local_path.exists():
        local_path.parent.mkdir(parents=True, exist_ok=True)
        local_path.write_text(
            json.dumps(upstream_data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return list(upstream_data.keys())

    local_data = _load_json_object(local_path, "Local")
    merged, added_keys = merge_missing_defaults(local_data, upstream_data)

    if added_keys:
        local_path.write_text(
            json.dumps(merged, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    return added_keys


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for merging upstream config defaults into local config.json."""
    parser = argparse.ArgumentParser(
        description="Deep-merge only newly added keys from upstream config.json into local config.json."
    )
    parser.add_argument(
        "--upstream",
        type=Path,
        required=True,
        help="Path to upstream reference config.json",
    )
    parser.add_argument(
        "--local",
        type=Path,
        required=True,
        help="Path to local target config.json",
    )
    args = parser.parse_args(argv)

    try:
        added_keys = merge_config_files(args.upstream, args.local)
    except Exception as exc:
        print(f"Error merging config defaults: {exc}", file=sys.stderr)
        return 1

    if added_keys:
        print(f"Merged {len(added_keys)} new upstream default key(s) into {args.local}:")
        for key_path in added_keys:
            print(f"  + {key_path}")
    else:
        print(f"No new upstream default keys found; {args.local} left unchanged.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
