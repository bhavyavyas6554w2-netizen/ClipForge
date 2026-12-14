"""Tests for ClipForge Phase 1: config, scanner, downloader, and FFmpeg chunker."""

from __future__ import annotations

import json
import logging
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yt_dlp

from clipforge.config import ChannelConfig, DownloadConfig, ScannerConfig, load_config
from clipforge.scanner.chunker import get_video_duration, split_into_chunks
from clipforge.scanner.downloader import build_format_selector, download_video
from clipforge.scanner.youtube_scanner import (
    build_rss_url,
    parse_rss_xml,
    scan_channel,
    scan_channels_sequentially,
)


def _make_sample_rss(entries: list[tuple[str, str, datetime, datetime]]) -> str:
    items = []
    for vid, title, pub, upd in entries:
        items.append(
            f"""
            <entry>
                <id>yt:video:{vid}</id>
                <yt:videoId>{vid}</yt:videoId>
                <title>{title}</title>
                <link rel="alternate" href="https://www.youtube.com/watch?v={vid}"/>
                <published>{pub.isoformat()}</published>
                <updated>{upd.isoformat()}</updated>
            </entry>
            """
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" '
        'xmlns="http://www.w3.org/2005/Atom">\n'
        + "\n".join(items)
        + "\n</feed>"
    )


def test_load_config_and_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [
                    {"name": "IShowSpeed", "channel_id": "UCWsDFcIhY2DBi3GB5uykGXA", "handle": "@IShowSpeed"}
                ],
                "scanner": {"lookback_hours": 24, "max_rss_entries": 10},
                "download": {"output_dir": "temp/dl", "chunks_dir": "temp/ch", "chunk_duration_seconds": 3600},
            }
        ),
        encoding="utf-8",
    )
    env_file = tmp_path / ".env"
    env_file.write_text("YT_COOKIES_FILE=my_cookies.txt\n", encoding="utf-8")
    monkeypatch.delenv("YT_COOKIES_FILE", raising=False)

    cfg = load_config(config_path=cfg_file, env_path=env_file)
    assert cfg.brand_name == "ClipForge"
    assert len(cfg.channels) == 1
    assert cfg.get_channel("ishowspeed") is not None
    assert cfg.get_channel("@IShowSpeed") is not None
    assert cfg.scanner.english_only is True
    assert cfg.scanner.allow_unknown_language is True
    assert cfg.download.cookies_file == (tmp_path / "my_cookies.txt").resolve()

    repo_cfg = load_config(Path("config.json"))
    assert repo_cfg.scanner.english_only is True
    assert repo_cfg.scanner.allow_unknown_language is True

    cfg_file_false = tmp_path / "config_false.json"
    cfg_file_false.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "scanner": {
                    "lookback_hours": 12,
                    "english_only": False,
                    "allow_unknown_language": False,
                },
            }
        ),
        encoding="utf-8",
    )
    cfg_false = load_config(config_path=cfg_file_false, env_path=env_file)
    assert cfg_false.scanner.english_only is False
    assert cfg_false.scanner.allow_unknown_language is False


def test_parse_rss_xml_and_build_url() -> None:
    assert build_rss_url("UC123") == "https://www.youtube.com/feeds/videos.xml?channel_id=UC123"
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    xml = _make_sample_rss([("vid1", "Hello World", now - timedelta(hours=2), now - timedelta(hours=1))])
    parsed = parse_rss_xml(xml)
    assert len(parsed) == 1
    assert parsed[0].video_id == "vid1"
    assert parsed[0].title == "Hello World"
    assert parsed[0].url == "https://www.youtube.com/watch?v=vid1"


def test_scan_channel_filters_live_and_ended_vod() -> None:
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    channel = ChannelConfig(name="TestChannel", channel_id="UC_TEST")
    scanner_cfg = ScannerConfig(lookback_hours=24, max_rss_entries=10)

    xml = _make_sample_rss(
        [
            # Ended stream: started 25h ago, lasted 3h -> ended 22h ago (eligible!)
            ("ended1", "Ended Stream", now - timedelta(hours=25), now - timedelta(hours=22)),
            # Still live -> skip
            ("live1", "Live Now", now - timedelta(hours=1), now - timedelta(minutes=5)),
            # Old stream whose RSS <updated> was bumped recently -> skip!
            ("stale_edit", "Old Stream Edited", now - timedelta(days=5), now - timedelta(hours=1)),
            # Too old -> skip
            ("old1", "Old Video", now - timedelta(hours=80), now - timedelta(hours=80)),
        ]
    )

    def fake_extract(url: str, cookies_file: Path | None = None) -> dict:
        if "ended1" in url:
            return {
                "id": "ended1",
                "title": "Ended Stream",
                "webpage_url": url,
                "live_status": "was_live",
                "was_live": True,
                "release_timestamp": (now - timedelta(hours=25)).timestamp(),
                "timestamp": (now - timedelta(hours=22)).timestamp(),
                "duration": 10800,
            }
        if "stale_edit" in url:
            return {
                "id": "stale_edit",
                "title": "Old Stream Edited",
                "webpage_url": url,
                "live_status": "was_live",
                "was_live": True,
                "timestamp": (now - timedelta(days=5)).timestamp(),
                "duration": 3600,
            }
        return {
            "id": "live1",
            "title": "Live Now",
            "webpage_url": url,
            "live_status": "is_live",
            "is_live": True,
        }

    with (
        patch("clipforge.scanner.youtube_scanner.fetch_channel_rss", return_value=parse_rss_xml(xml)),
        patch("clipforge.scanner.youtube_scanner._extract_ytdlp_metadata", side_effect=fake_extract),
    ):
        found = scan_channel(channel, scanner_cfg, now=now)

    assert len(found) == 1
    assert found[0].video_id == "ended1"
    assert found[0].was_live is True
    assert found[0].live_status == "was_live"


def test_scan_channels_sequentially_skips_disabled_and_recovers() -> None:
    ch1 = ChannelConfig(name="Disabled", channel_id="UC1", enabled=False)
    ch2 = ChannelConfig(name="Broken", channel_id="UC2", enabled=True)
    ch3 = ChannelConfig(name="Healthy", channel_id="UC3", enabled=True)
    scanner_cfg = ScannerConfig(lookback_hours=24)

    with patch("clipforge.scanner.youtube_scanner.scan_channel") as mock_scan:
        mock_scan.side_effect = [RuntimeError("network blip"), []]
        res = scan_channels_sequentially([ch1, ch2, ch3], scanner_cfg)

    assert res == []
    assert mock_scan.call_count == 2


def test_download_video_cookie_handling(tmp_path: Path) -> None:
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")

    dl_cfg = DownloadConfig(
        output_dir=tmp_path / "downloads",
        chunks_dir=tmp_path / "chunks",
        cookies_file=cookies,
    )

    out_dir = dl_cfg.output_dir / "UC1"
    out_dir.mkdir(parents=True, exist_ok=True)
    existing_mp4 = out_dir / "abc123.mp4"
    existing_mp4.write_bytes(b"fake-mp4-bytes")

    captured_opts: dict = {}

    class FakeYDL:
        def __init__(self, opts: dict) -> None:
            captured_opts.update(opts)

        def __enter__(self) -> FakeYDL:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, url: str, download: bool = False) -> dict:
            return {"id": "abc123", "ext": "mp4"}

    with patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeYDL):
        result_path = download_video("https://www.youtube.com/watch?v=abc123", dl_cfg, channel_id="UC1")

    assert result_path == existing_mp4
    assert captured_opts.get("cookiefile") == str(cookies)

    # Non-existent cookies file should NOT be passed as cookiefile
    captured_opts.clear()
    dl_cfg_missing_cookie = DownloadConfig(
        output_dir=tmp_path / "downloads",
        chunks_dir=tmp_path / "chunks",
        cookies_file=tmp_path / "missing_cookies.txt",
    )
    with patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeYDL):
        download_video("https://www.youtube.com/watch?v=abc123", dl_cfg_missing_cookie, channel_id="UC1")
    assert "cookiefile" not in captured_opts


def test_chunker_with_real_ffmpeg(tmp_path: Path) -> None:
    sample_mp4 = tmp_path / "sample_5s.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=5:size=320x240:rate=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=5",
            "-c:v",
            "libx264",
            "-g",
            "30",
            "-keyint_min",
            "30",
            "-c:a",
            "aac",
            str(sample_mp4),
        ],
        check=True,
    )

    duration = get_video_duration(sample_mp4)
    assert 4.5 <= duration <= 5.5

    # Under threshold -> no split
    no_split = split_into_chunks(sample_mp4, tmp_path / "chunks", chunk_duration_seconds=3600)
    assert no_split.was_split is False
    assert no_split.chunks == [sample_mp4]

    # Over threshold (2s chunks for a 5s video) -> real FFmpeg split
    split_res = split_into_chunks(sample_mp4, tmp_path / "chunks", chunk_duration_seconds=2)
    assert split_res.was_split is True
    assert len(split_res.chunks) >= 2
    for chunk in split_res.chunks:
        assert chunk.is_file()
        assert get_video_duration(chunk) > 0.5


def test_scan_channel_language_filtering_and_ai_dubs(caplog: pytest.LogCaptureFixture) -> None:
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    channel = ChannelConfig(name="MultiLangCreator", channel_id="UC_MULTI")

    xml = _make_sample_rss(
        [
            ("hi_no_en", "Hindi Only", now - timedelta(hours=2), now - timedelta(hours=2)),
            ("ru_no_en", "Russian Only", now - timedelta(hours=3), now - timedelta(hours=3)),
            ("hi_with_dub", "Hindi With English Dub", now - timedelta(hours=4), now - timedelta(hours=4)),
            ("ru_with_dub", "Russian With Upper EN Dub", now - timedelta(hours=5), now - timedelta(hours=5)),
            ("en_native", "Native English", now - timedelta(hours=6), now - timedelta(hours=6)),
            ("unknown_lang", "No Lang Metadata", now - timedelta(hours=7), now - timedelta(hours=7)),
            ("hi_vid_en_only", "Hindi Audio Video Tagged En", now - timedelta(hours=8), now - timedelta(hours=8)),
        ]
    )

    base_ts = (now - timedelta(hours=2)).timestamp()
    metadata_by_id = {
        "hi_no_en": {
            "id": "hi_no_en",
            "title": "Hindi Only",
            "webpage_url": "https://www.youtube.com/watch?v=hi_no_en",
            "live_status": "not_live",
            "timestamp": base_ts,
            "language": "hi",
            "formats": [
                {"format_id": "137", "vcodec": "avc1.640028", "acodec": "none", "ext": "mp4"},
                {"format_id": "140-hi", "vcodec": "none", "acodec": "mp4a.40.2", "ext": "m4a", "language": "hi"},
            ],
        },
        "ru_no_en": {
            "id": "ru_no_en",
            "title": "Russian Only",
            "webpage_url": "https://www.youtube.com/watch?v=ru_no_en",
            "live_status": "not_live",
            "timestamp": base_ts,
            "language": "ru",
            "formats": [
                {"format_id": "251-ru", "vcodec": "none", "acodec": "opus", "ext": "webm", "language": "ru"},
            ],
        },
        "hi_with_dub": {
            "id": "hi_with_dub",
            "title": "Hindi With English Dub",
            "webpage_url": "https://www.youtube.com/watch?v=hi_with_dub",
            "live_status": "not_live",
            "timestamp": base_ts,
            "language": "hi",
            "formats": [
                {"format_id": "137", "vcodec": "avc1.640028", "acodec": "none", "ext": "mp4"},
                {"format_id": "140-hi", "vcodec": "none", "acodec": "mp4a.40.2", "ext": "m4a", "language": "hi"},
                {
                    "format_id": "140-en",
                    "vcodec": "none",
                    "acodec": "mp4a.40.2",
                    "ext": "m4a",
                    "language": "en-US",
                    "format_note": "English (auto-dubbed)",
                },
            ],
        },
        "ru_with_dub": {
            "id": "ru_with_dub",
            "title": "Russian With Upper EN Dub",
            "webpage_url": "https://www.youtube.com/watch?v=ru_with_dub",
            "live_status": "not_live",
            "timestamp": base_ts,
            "language": None,
            "formats": [
                {"format_id": "251-ru", "vcodec": "none", "acodec": "opus", "ext": "webm", "language": "ru"},
                {"format_id": "251-en", "vcodec": "none", "acodec": "opus", "ext": "webm", "language": "EN-GB"},
            ],
        },
        "en_native": {
            "id": "en_native",
            "title": "Native English",
            "webpage_url": "https://www.youtube.com/watch?v=en_native",
            "live_status": "not_live",
            "timestamp": base_ts,
            "language": "en",
            "formats": [],
        },
        "unknown_lang": {
            "id": "unknown_lang",
            "title": "No Lang Metadata",
            "webpage_url": "https://www.youtube.com/watch?v=unknown_lang",
            "live_status": "not_live",
            "timestamp": base_ts,
            "language": None,
            "formats": [
                {"format_id": "137", "vcodec": "avc1.640028", "acodec": "none", "ext": "mp4", "language": None},
                {"format_id": "140", "vcodec": "none", "acodec": "mp4a.40.2", "ext": "m4a", "language": None},
            ],
        },
        "hi_vid_en_only": {
            "id": "hi_vid_en_only",
            "title": "Hindi Audio Video Tagged En",
            "webpage_url": "https://www.youtube.com/watch?v=hi_vid_en_only",
            "live_status": "not_live",
            "timestamp": base_ts,
            "language": "hi",
            "formats": [
                {"format_id": "137", "vcodec": "avc1.640028", "acodec": "none", "ext": "mp4", "language": "en"},
                {"format_id": "140-hi", "vcodec": "none", "acodec": "mp4a.40.2", "ext": "m4a", "language": "hi"},
            ],
        },
    }

    def fake_extract(url: str, cookies_file: Path | None = None) -> dict:
        vid = url.split("v=")[-1]
        return metadata_by_id[vid]

    caplog.set_level(logging.INFO)
    with (
        patch("clipforge.scanner.youtube_scanner.fetch_channel_rss", return_value=parse_rss_xml(xml)),
        patch("clipforge.scanner.youtube_scanner._extract_ytdlp_metadata", side_effect=fake_extract),
    ):
        found_default = scan_channel(
            channel,
            ScannerConfig(lookback_hours=24, english_only=True, allow_unknown_language=True),
            now=now,
        )

    assert [v.video_id for v in found_default] == [
        "hi_with_dub",
        "ru_with_dub",
        "en_native",
        "unknown_lang",
    ]
    by_id = {v.video_id: v for v in found_default}
    assert by_id["hi_with_dub"].has_english_audio_track is True
    assert by_id["hi_with_dub"].language == "hi"
    assert by_id["ru_with_dub"].has_english_audio_track is True
    assert by_id["en_native"].has_english_audio_track is True
    assert by_id["unknown_lang"].has_english_audio_track is False
    assert by_id["unknown_lang"].language is None

    assert "lang=hi, no English audio track" in caplog.text
    assert "lang=ru, no English audio track" in caplog.text

    # Strict unknown language rejection
    with (
        patch("clipforge.scanner.youtube_scanner.fetch_channel_rss", return_value=parse_rss_xml(xml)),
        patch("clipforge.scanner.youtube_scanner._extract_ytdlp_metadata", side_effect=fake_extract),
    ):
        found_strict = scan_channel(
            channel,
            ScannerConfig(lookback_hours=24, english_only=True, allow_unknown_language=False),
            now=now,
        )
    assert [v.video_id for v in found_strict] == ["hi_with_dub", "ru_with_dub", "en_native"]

    # English filter disabled -> all videos accepted
    with (
        patch("clipforge.scanner.youtube_scanner.fetch_channel_rss", return_value=parse_rss_xml(xml)),
        patch("clipforge.scanner.youtube_scanner._extract_ytdlp_metadata", side_effect=fake_extract),
    ):
        found_all = scan_channel(
            channel,
            ScannerConfig(lookback_hours=24, english_only=False, allow_unknown_language=False),
            now=now,
        )
    assert len(found_all) == 7
    all_by_id = {v.video_id: v for v in found_all}
    assert all_by_id["hi_no_en"].has_english_audio_track is False
    assert all_by_id["hi_with_dub"].has_english_audio_track is True


def test_downloader_selects_english_ai_dub_and_respects_flags(tmp_path: Path) -> None:
    dl_cfg = DownloadConfig(output_dir=tmp_path / "dl", chunks_dir=tmp_path / "ch")

    def _select(formats: list[dict], scanner_cfg: ScannerConfig) -> list[str]:
        spec = build_format_selector(dl_cfg, scanner_config=scanner_cfg)
        ydl = yt_dlp.YoutubeDL(
            {
                "quiet": True,
                "format": spec,
                "format_sort": list(dl_cfg.format_sort),
                "merge_output_format": dl_cfg.merge_output_format,
            }
        )
        selector = ydl.build_format_selector(spec)
        return [r["format_id"] for r in ydl._select_formats(formats, selector)]

    # 1. Hindi original (higher language_preference=10) + English AI-dubbed M4A (language_preference=-1)
    dub_m4a_formats = [
        {"format_id": "137", "vcodec": "avc1.640028", "acodec": "none", "ext": "mp4", "height": 1080, "protocol": "https"},
        {
            "format_id": "140-hi",
            "vcodec": "none",
            "acodec": "mp4a.40.2",
            "ext": "m4a",
            "language": "hi",
            "format_note": "Hindi original",
            "language_preference": 10,
            "abr": 128,
            "protocol": "https",
        },
        {
            "format_id": "140-en",
            "vcodec": "none",
            "acodec": "mp4a.40.2",
            "ext": "m4a",
            "language": "en-US",
            "format_note": "English (auto-dubbed)",
            "language_preference": -1,
            "abr": 128,
            "protocol": "https",
        },
    ]
    assert _select(dub_m4a_formats, ScannerConfig(english_only=True, allow_unknown_language=True)) == ["137+140-en"]
    assert _select(dub_m4a_formats, ScannerConfig(english_only=False)) == ["137+140-hi"]

    # 2. Russian original M4A + English AI-dubbed Opus/WebM only -> MUST still pick English audio
    dub_webm_formats = [
        {"format_id": "137", "vcodec": "avc1.640028", "acodec": "none", "ext": "mp4", "height": 1080, "protocol": "https"},
        {
            "format_id": "140-ru",
            "vcodec": "none",
            "acodec": "mp4a.40.2",
            "ext": "m4a",
            "language": "ru",
            "format_note": "Russian original",
            "language_preference": 10,
            "abr": 128,
            "protocol": "https",
        },
        {
            "format_id": "251-en",
            "vcodec": "none",
            "acodec": "opus",
            "ext": "webm",
            "language": "en",
            "format_note": "English (auto-dubbed)",
            "language_preference": -1,
            "abr": 160,
            "protocol": "https",
        },
    ]
    assert _select(dub_webm_formats, ScannerConfig(english_only=True, allow_unknown_language=True)) == ["137+251-en"]

    # 3. Unknown language video -> allowed only when allow_unknown_language=True
    unknown_formats = [
        {"format_id": "137", "vcodec": "avc1.640028", "acodec": "none", "ext": "mp4", "height": 1080, "protocol": "https"},
        {"format_id": "140", "vcodec": "none", "acodec": "mp4a.40.2", "ext": "m4a", "language": None, "abr": 128, "protocol": "https"},
    ]
    assert _select(unknown_formats, ScannerConfig(english_only=True, allow_unknown_language=True)) == ["137+140"]
    assert _select(unknown_formats, ScannerConfig(english_only=True, allow_unknown_language=False)) == []

    # 4. download_video wires scanner_config into YoutubeDL options while keeping mp4 merge
    out_dir = dl_cfg.output_dir / "UC1"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "vid99.mp4").write_bytes(b"mp4")
    captured_opts: dict = {}

    class FakeYDL:
        def __init__(self, opts: dict) -> None:
            captured_opts.update(opts)

        def __enter__(self) -> FakeYDL:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, url: str, download: bool = False) -> dict:
            return {"id": "vid99", "ext": "mp4"}

    with patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeYDL):
        download_video(
            "https://www.youtube.com/watch?v=vid99",
            dl_cfg,
            channel_id="UC1",
            scanner_config=ScannerConfig(english_only=True, allow_unknown_language=False),
        )
    assert "language^=en" in captured_opts["format"]
    assert "language^=?en" not in captured_opts["format"]
    assert captured_opts["merge_output_format"] == "mp4"


def test_multi_source_scanner_kick_twitch_and_custom_urls(tmp_path: Path) -> None:
    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    recent_iso = (now - timedelta(hours=3)).isoformat()
    old_iso = (now - timedelta(hours=30)).isoformat()

    # 1. Backward-compatible defaults + custom source config loading
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "channels": [
                    {"name": "Legacy YT", "channel_id": "UC12345"},
                    {"name": "KickCreator", "platform": "kick", "source_url": "https://kick.com/kickcreator"},
                    {"name": "TwitchCreator", "platform": "twitch", "source_url": "twitchcreator"},
                    {"name": "RumbleCustom", "platform": "custom", "source_url": "https://rumble.com/c/example"},
                ]
            }
        ),
        encoding="utf-8",
    )
    loaded = load_config(cfg_path)
    assert loaded.channels[0].platform == "youtube"
    assert loaded.channels[0].source_url is None
    assert [c.platform for c in loaded.channels[1:]] == ["kick", "twitch", "custom"]

    # 2. Kick v2 API scan skips live streams and old VODs, returns recent ended VOD
    kick_resp = MagicMock()
    kick_resp.status_code = 200
    kick_resp.json.return_value = [
        {
            "id": "kick_live_1",
            "is_live": True,
            "session_title": "Live right now",
            "created_at": recent_iso,
            "duration": 1800000,
        },
        {
            "id": "kick_old_1",
            "is_live": False,
            "session_title": "Old VOD",
            "created_at": old_iso,
            "duration": 3600000,
        },
        {
            "id": "kick_recent_1",
            "is_live": False,
            "session_title": "Crazy Clutch VOD",
            "created_at": recent_iso,
            "duration": 1800000,  # ms -> 1800s
            "language": "en",
            "video": {"uuid": "uuid-abc-123"},
        },
    ]
    scanner_cfg = ScannerConfig(lookback_hours=24, english_only=True, allow_unknown_language=True)
    with patch("clipforge.scanner.youtube_scanner.requests.get", return_value=kick_resp):
        kick_videos = scan_channel(loaded.channels[1], scanner_cfg, now=now)

    assert len(kick_videos) == 1
    assert kick_videos[0].platform == "kick"
    assert kick_videos[0].video_id == "kick_recent_1"
    assert kick_videos[0].duration_seconds == 1800.0
    assert kick_videos[0].url == "https://kick.com/kickcreator/videos/uuid-abc-123"

    # 3. Kick non-200 falls back cleanly to yt-dlp channel scan
    kick_err = MagicMock()
    kick_err.status_code = 403
    fallback_entries = [
        {"id": "kick_fb_1", "title": "Fallback VOD", "url": "https://kick.com/kickcreator/videos/fb1"},
    ]
    with (
        patch("clipforge.scanner.youtube_scanner.requests.get", return_value=kick_err),
        patch("clipforge.scanner.youtube_scanner._extract_ytdlp_flat_entries", return_value=fallback_entries),
        patch(
            "clipforge.scanner.youtube_scanner._extract_ytdlp_metadata",
            return_value={
                "id": "kick_fb_1",
                "title": "Fallback VOD",
                "webpage_url": "https://kick.com/kickcreator/videos/fb1",
                "timestamp": (now - timedelta(hours=2)).timestamp(),
                "duration": 900,
                "live_status": "was_live",
                "language": "en",
            },
        ),
    ):
        fb_videos = scan_channel(loaded.channels[1], scanner_cfg, now=now)
    assert [v.video_id for v in fb_videos] == ["kick_fb_1"]
    assert fb_videos[0].platform == "kick"

    # 4. Twitch and custom URL channels scan via yt-dlp flat extraction + lookback filter
    flat_entries = [
        {"id": "vod_recent", "title": "Recent Twitch VOD", "url": "https://www.twitch.tv/videos/111"},
        {"id": "vod_old", "title": "Old Twitch VOD", "url": "https://www.twitch.tv/videos/222"},
    ]

    def fake_meta(url: str, **_kwargs: object) -> dict:
        if "111" in url:
            return {
                "id": "111",
                "title": "Recent Twitch VOD",
                "webpage_url": url,
                "timestamp": (now - timedelta(hours=4)).timestamp(),
                "duration": 2400,
                "live_status": "was_live",
                "language": "en",
            }
        return {
            "id": "222",
            "title": "Old Twitch VOD",
            "webpage_url": url,
            "timestamp": (now - timedelta(hours=48)).timestamp(),
            "duration": 2400,
            "live_status": "was_live",
            "language": "en",
        }

    with (
        patch("clipforge.scanner.youtube_scanner._extract_ytdlp_flat_entries", return_value=flat_entries),
        patch("clipforge.scanner.youtube_scanner._extract_ytdlp_metadata", side_effect=fake_meta),
    ):
        tw_videos = scan_channel(loaded.channels[2], scanner_cfg, now=now)
        cu_videos = scan_channel(loaded.channels[3], scanner_cfg, now=now)

    assert [v.video_id for v in tw_videos] == ["111"]
    assert tw_videos[0].platform == "twitch"
    assert [v.video_id for v in cu_videos] == ["111"]
    assert cu_videos[0].platform == "custom"
