"""Tests for the unified Brand-Safe Profanity & Adult-Content Sanitizer across subtitles, titles, captions, and configs."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock

from clipforge.config import SubtitlesConfig, UploaderConfig, load_config
from clipforge.editor.fonts import ResolvedFont
from clipforge.editor.subtitles import (
    SubtitleWord,
    coerce_subtitle_words,
    extract_word_timestamps_for_clip,
    generate_ass_subtitles,
    group_words_into_lines,
)
from clipforge.storage.gdrive import DriveFile
from clipforge.uploader.direct_upload import resolve_direct_upload_metadata
from clipforge.uploader.facebook import upload_to_facebook_reels
from clipforge.uploader.instagram import upload_to_instagram_reels
from clipforge.uploader.models import build_upload_metadata
from clipforge.uploader.youtube import upload_to_youtube_shorts
from clipforge.utils.profanity import sanitize_hashtags, sanitize_text


def test_profanity_masking_preserves_casing_and_supports_modes() -> None:
    """Mask mode preserves case/inflections; remove and off modes behave cleanly."""
    assert sanitize_text("fuck") == "f***"
    assert sanitize_text("FUCK") == "F***"
    assert sanitize_text("fucking insane") == "f***ing insane"
    assert sanitize_text("Fucking insane") == "F***ing insane"
    assert sanitize_text("bullshit and shit") == "b******t and s***"
    assert sanitize_text("bitch asshole") == "b***h a*****e"
    assert sanitize_text("nsfw porn clip") == "n*** p*** clip"

    # Remove mode strips blocked words and collapses whitespace cleanly
    assert sanitize_text("What the fuck happened!", mode="remove") == "What the happened!"
    assert sanitize_text("Pure bullshit, total trash", mode="remove") == "Pure, total trash"

    # Off mode or disabled bypasses filtering
    assert sanitize_text("What the fuck happened!", mode="off") == "What the fuck happened!"
    assert sanitize_text("What the fuck happened!", enabled=False, mode="mask") == "What the fuck happened!"

    # Custom blocked words
    assert (
        sanitize_text("Try this casino gamble site", custom_blocked_words=["casino", "gamble"])
        == "Try this c****o g****e site"
    )
    assert (
        sanitize_text("Try this casino clip", mode="remove", custom_blocked_words=["casino"])
        == "Try this clip"
    )


def test_scunthorpe_safe_words_remain_untouched() -> None:
    """Legitimate words containing profane substrings are NEVER falsely censored."""
    safe_sentence = (
        "The classic class pass on grass has a title button for the cocktail "
        "document assassin in Scunthorpe analyst therapist basement."
    )
    assert sanitize_text(safe_sentence, mode="mask") == safe_sentence
    assert sanitize_text(safe_sentence, mode="remove") == safe_sentence


def test_sanitize_hashtags_drops_profane_and_adult_tags() -> None:
    """Blocked hashtags (including '#f***' or '#fuckyeah') are dropped while clean tags stay intact."""
    raw = ["#gta6", "#f***", "#fuckyeah", "#nsfw", "#porn", "#Shorts", "#classic", "#gamble", "#assassinscreed"]
    cleaned = sanitize_hashtags(raw, custom_blocked_words=["gamble"])
    assert cleaned == ["#gta6", "#Shorts", "#classic", "#assassinscreed"]
    assert sanitize_hashtags(["#f***"], mode="off") == ["#f***"]


def test_subtitles_ass_rendering_masks_profanity_and_preserves_karaoke_timestamps(tmp_path: Path) -> None:
    """Burned-in ASS subtitles mask swears cleanly while keeping exact word count and start/end timing."""
    raw_words = [
        {"word": "What", "start": 0.10, "end": 0.35},
        {"word": "the", "start": 0.35, "end": 0.55},
        {"word": "fuck", "start": 0.55, "end": 0.90},
        {"word": "is", "start": 0.90, "end": 1.10},
        {"word": "shit!", "start": 1.10, "end": 1.45},
    ]
    sub_cfg = SubtitlesConfig(enabled=True, profanity_filter_enabled=True, profanity_filter_mode="mask")
    parsed = extract_word_timestamps_for_clip(
        clip_path=tmp_path / "dummy.mp4",
        subtitles_cfg=sub_cfg,
        existing_words=raw_words,
    )

    assert len(parsed) == len(raw_words)
    assert [w.text for w in parsed] == ["What", "the", "f***", "is", "s***!"]
    assert [(w.start, w.end) for w in parsed] == [
        (0.10, 0.35),
        (0.35, 0.55),
        (0.55, 0.90),
        (0.90, 1.10),
        (1.10, 1.45),
    ]

    # Also test segment-without-word fallback transcription sanitization
    from unittest.mock import patch

    fake_seg = MagicMock()
    fake_seg.words = None
    fake_seg.text = "Fucking crazy shot"
    fake_seg.start = 0.0
    fake_seg.end = 1.5
    fake_model = MagicMock()
    fake_model.transcribe.return_value = ([fake_seg], None)

    with patch("clipforge.editor.subtitles.extract_audio_wav", return_value=True), patch(
        "clipforge.editor.subtitles.transcribe_audio_with_words",
        return_value=([fake_seg], "en"),
    ):
        seg_words = extract_word_timestamps_for_clip(
            clip_path=tmp_path / "dummy.mp4",
            subtitles_cfg=sub_cfg,
            whisper_model=fake_model,
        )
    assert [w.text for w in seg_words] == ["F***ing", "crazy", "shot"]
    assert [(w.start, w.end) for w in seg_words] == [(0.0, 0.5), (0.5, 1.0), (1.0, 1.5)]

    coerced = coerce_subtitle_words(
        [
            SubtitleWord(text="FUCKING", start=0.2, end=0.6),
            SubtitleWord(text="play", start=0.6, end=1.0),
        ]
    )
    assert [w.text for w in coerced] == ["F***ING", "play"]
    assert [(w.start, w.end) for w in coerced] == [(0.2, 0.6), (0.6, 1.0)]

    lines = group_words_into_lines(parsed, max_words_per_line=5)
    resolved_font = ResolvedFont(
        preset_name="Montserrat Captions",
        weight="bold",
        ass_font_name="Montserrat",
        font_path=None,
        fonts_dir=tmp_path,
        source="fallback",
    )
    ass_path, _ = generate_ass_subtitles(
        lines=lines,
        out_ass_path=tmp_path / "subtitles.ass",
        subtitles_cfg=sub_cfg,
        resolved_font=resolved_font,
    )
    ass_text = ass_path.read_text(encoding="utf-8")
    assert "f***" in ass_text
    assert "s***!" in ass_text
    assert "fuck" not in ass_text.lower()
    assert "shit" not in ass_text.lower()


def test_titles_captions_direct_upload_and_platform_uploaders_sanitize_end_to_end(tmp_path: Path) -> None:
    """Sidecar metadata, DirectUpload filenames, and YT/IG/FB uploaders strip/mask profanity and drop bad hashtags."""
    dummy_mp4 = tmp_path / "clip_safe.mp4"
    dummy_mp4.write_bytes(b"mp4-bytes")

    # 1. Standard build_upload_metadata
    meta = build_upload_metadata(
        dummy_mp4,
        sidecar={
            "clip_id": "c_01",
            "hook_title": "What the fuck just happened in GTA6",
            "channel_name": "Creator",
            "tags": ["gta6", "f***", "fuckyeah", "nsfw", "Shorts"],
        },
    )
    assert meta.title == "What the f*** just happened in GTA6 #Shorts"
    assert "fuck" not in meta.title.lower()
    assert "fuck" not in meta.description.lower()
    assert "#f***" not in meta.description.lower()
    assert "#fuckyeah" not in meta.description.lower()
    assert "#nsfw" not in meta.description.lower()
    assert "#gta6" in meta.description.lower()
    assert meta.tags == ("gta6", "Shorts", "ClipForge", "Reels", "Gaming")

    # 2. DirectUpload CVideo filename & sidecar resolution
    repo_cfg = load_config(Path(__file__).resolve().parent.parent / "config.json")
    df = DriveFile(
        id="drv_123456",
        name="what_the_fuck_asshole_clutch.mp4",
        mime_type="video/mp4",
        size=1234,
        created_time=None,
        modified_time=None,
        parents=["cvideo_id"],
    )
    du_meta = resolve_direct_upload_metadata(
        repo_cfg,
        df,
        sidecar={"hashtags": "#gta6 #fuck #porn #gaming"},
    )
    assert "fuck" not in du_meta.title.lower()
    assert "asshole" not in du_meta.title.lower()
    assert "f***" in du_meta.title.lower()
    assert "#fuck" not in du_meta.description.lower()
    assert "#porn" not in du_meta.description.lower()
    assert "#gta6" in du_meta.description.lower()

    # 3. Uploaders act as final defensive layer even if given raw UploadMetadata
    dirty_meta = replace(
        meta,
        title="Raw bullshit bitch title #Shorts",
        description="Line1 fuck\nLine2 shit #fuck #gta6",
        tags=("fuck", "gta6", "Shorts"),
    )
    up_cfg = UploaderConfig(public_video_base_url="https://cdn.example.com")
    yt_res = upload_to_youtube_shorts(dummy_mp4, dirty_meta, up_cfg, dry_run=True)
    ig_res = upload_to_instagram_reels(dummy_mp4, dirty_meta, up_cfg, dry_run=True)
    fb_res = upload_to_facebook_reels(dummy_mp4, dirty_meta, up_cfg, dry_run=True)

    assert yt_res.details["body"]["snippet"]["title"] == "Raw b******t b***h title #Shorts"
    assert yt_res.details["body"]["snippet"]["tags"] == ["gta6", "Shorts"]
    assert "fuck" not in yt_res.details["body"]["snippet"]["description"].lower()
    assert "fuck" not in ig_res.details["caption"].lower()
    assert "shit" not in fb_res.details["description"].lower()


def test_config_backwards_compatibility_defaults_profanity_filter(tmp_path: Path) -> None:
    """Older config.json files omitting profanity_filter_* fields default safely to enabled + mask."""
    repo_cfg = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text(encoding="utf-8"))
    assert repo_cfg["editor"]["subtitles"]["profanity_filter_enabled"] is True
    assert repo_cfg["editor"]["subtitles"]["profanity_filter_mode"] == "mask"
    assert repo_cfg["editor"]["subtitles"]["custom_blocked_words"] == []

    # Simulate legacy config omitting the new keys
    repo_cfg["editor"]["subtitles"].pop("profanity_filter_enabled", None)
    repo_cfg["editor"]["subtitles"].pop("profanity_filter_mode", None)
    repo_cfg["editor"]["subtitles"].pop("custom_blocked_words", None)

    legacy_path = tmp_path / "legacy_config.json"
    legacy_path.write_text(json.dumps(repo_cfg, indent=2), encoding="utf-8")
    loaded = load_config(legacy_path)
    assert loaded.editor is not None
    assert loaded.editor.subtitles.profanity_filter_enabled is True
    assert loaded.editor.subtitles.profanity_filter_mode == "mask"
    assert loaded.editor.subtitles.custom_blocked_words == ()
