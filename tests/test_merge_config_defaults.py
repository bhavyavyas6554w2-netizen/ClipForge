"""Unit tests for scripts/merge_config_defaults.py."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.merge_config_defaults import main as merge_main
from scripts.merge_config_defaults import merge_config_files, merge_missing_defaults


def test_merge_missing_defaults_adds_only_new_nested_keys_and_preserves_user_values() -> None:
    local_cfg = {
        "brand_name": "MyPrivateChannel",
        "channels": [
            {"name": "OnlyMyChannel", "channel_id": "UC_PRIVATE_1", "enabled": True},
        ],
        "download": {
            "output_dir": "custom/dl",
            "use_po_token": False,
            "player_clients": ["android_vr"],
        },
        "editor": {
            "branding": {
                "brand_text": "MyWatermark",
                "end_card_enabled": False,
            }
        },
        "schedule": {
            "timezone": "America/New_York",
            "platforms": ["youtube"],
            "daily_upload_cap": 3,
        },
        "moments": {
            "whisper_language": None,
        },
    }

    upstream_cfg = {
        "brand_name": "ClipForge",
        "channels": [
            {"name": "IShowSpeed", "channel_id": "UCWsDFcIhY2DBi3GB5uykGXA", "enabled": True},
            {"name": "MrBeast Gaming", "channel_id": "UCIPPMRA040LQr5QPyJEbmXA", "enabled": True},
        ],
        "download": {
            "output_dir": "temp/downloads",
            "use_po_token": True,
            "po_token_mode": "auto",
            "player_clients": ["tv_downgraded", "android_vr", "mweb", "web"],
            "cookies_fallback": True,
        },
        "editor": {
            "branding": {
                "brand_text": "ClipForge",
                "end_card_enabled": True,
                "new_badge_style": "pill",
            },
            "music": {
                "enabled": False,
                "volume_mode": "auto",
            },
        },
        "schedule": {
            "timezone": "UTC",
            "platforms": ["youtube", "instagram", "facebook"],
            "daily_upload_cap": 6,
            "new_schedule_flag": True,
        },
        "moments": {
            "whisper_language": "en",
            "deduplicate_clips": True,
        },
        "campaigns": {
            "enabled": False,
        },
    }

    merged, added = merge_missing_defaults(local_cfg, upstream_cfg)

    # Existing scalar, boolean, null, and list settings MUST remain untouched
    assert merged["brand_name"] == "MyPrivateChannel"
    assert merged["channels"] == [
        {"name": "OnlyMyChannel", "channel_id": "UC_PRIVATE_1", "enabled": True}
    ]
    assert merged["download"]["output_dir"] == "custom/dl"
    assert merged["download"]["use_po_token"] is False
    assert merged["download"]["player_clients"] == ["android_vr"]
    assert merged["editor"]["branding"]["brand_text"] == "MyWatermark"
    assert merged["editor"]["branding"]["end_card_enabled"] is False
    assert merged["schedule"]["timezone"] == "America/New_York"
    assert merged["schedule"]["platforms"] == ["youtube"]
    assert merged["schedule"]["daily_upload_cap"] == 3
    assert merged["moments"]["whisper_language"] is None

    # Brand-new nested and top-level keys MUST be added
    assert merged["download"]["po_token_mode"] == "auto"
    assert merged["download"]["cookies_fallback"] is True
    assert merged["editor"]["branding"]["new_badge_style"] == "pill"
    assert merged["editor"]["music"] == {"enabled": False, "volume_mode": "auto"}
    assert merged["schedule"]["new_schedule_flag"] is True
    assert merged["moments"]["deduplicate_clips"] is True
    assert merged["campaigns"] == {"enabled": False}

    assert set(added) == {
        "download.po_token_mode",
        "download.cookies_fallback",
        "editor.branding.new_badge_style",
        "editor.music",
        "schedule.new_schedule_flag",
        "moments.deduplicate_clips",
        "campaigns",
    }

    # Verify original input dicts were not mutated in place
    assert "po_token_mode" not in local_cfg["download"]


def test_merge_config_files_formatting_idempotency_and_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    upstream_path = tmp_path / "upstream_config.json"
    local_path = tmp_path / "config.json"

    upstream_payload = {
        "brand_name": "ClipForge",
        "channels": [{"name": "Channel A", "channel_id": "UC_A"}],
        "download": {
            "use_po_token": True,
            "cookies_fallback": True,
            "player_clients": ["tv_downgraded", "web"],
        },
        "schedule": {
            "timezone": "UTC",
            "platforms": ["youtube", "instagram", "facebook"],
            "new_option": 42,
        },
    }
    local_payload = {
        "brand_name": "ClipForge",
        "channels": [{"name": "Private Creator", "channel_id": "UC_PRIV"}],
        "download": {
            "use_po_token": True,
        },
        "schedule": {
            "timezone": "America/New_York",
            "platforms": ["youtube"],
        },
    }

    upstream_path.write_text(json.dumps(upstream_payload, indent=2) + "\n", encoding="utf-8")
    local_path.write_text(json.dumps(local_payload, indent=2) + "\n", encoding="utf-8")

    # First CLI run adds missing keys cleanly with 2-space indent + trailing newline
    rc1 = merge_main(["--upstream", str(upstream_path), "--local", str(local_path)])
    assert rc1 == 0
    out1 = capsys.readouterr().out
    assert "Merged 3 new upstream default key(s)" in out1

    raw_after_first = local_path.read_text(encoding="utf-8")
    assert raw_after_first.endswith("\n")
    assert not raw_after_first.endswith("\n\n")
    assert '\n  "schedule": {\n' in raw_after_first

    parsed_after_first = json.loads(raw_after_first)
    assert parsed_after_first["channels"] == [{"name": "Private Creator", "channel_id": "UC_PRIV"}]
    assert parsed_after_first["schedule"]["timezone"] == "America/New_York"
    assert parsed_after_first["schedule"]["platforms"] == ["youtube"]
    assert parsed_after_first["schedule"]["new_option"] == 42
    assert parsed_after_first["download"]["cookies_fallback"] is True
    assert parsed_after_first["download"]["player_clients"] == ["tv_downgraded", "web"]

    # Second CLI run is strictly idempotent and leaves file unmodified
    rc2 = merge_main(["--upstream", str(upstream_path), "--local", str(local_path)])
    assert rc2 == 0
    out2 = capsys.readouterr().out
    assert "No new upstream default keys found" in out2
    assert local_path.read_text(encoding="utf-8") == raw_after_first

    # Direct helper leaves existing custom formatting untouched when no keys are missing
    custom_text = '{\n  "brand_name": "Custom",\n  "channels": [],\n  "download": {"use_po_token": false, "cookies_fallback": false, "player_clients": ["mweb"]},\n  "schedule": {"timezone": "America/New_York", "platforms": ["youtube"], "new_option": 7}\n}\n'
    local_path.write_text(custom_text, encoding="utf-8")
    assert merge_config_files(upstream_path, local_path) == []
    assert local_path.read_text(encoding="utf-8") == custom_text
