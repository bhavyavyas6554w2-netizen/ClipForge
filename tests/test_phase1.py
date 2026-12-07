"""Tests for ClipForge Phase 1: config, scanner, downloader, and FFmpeg chunker."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from clipforge.config import ChannelConfig, DownloadConfig, ScannerConfig, load_config
from clipforge.scanner.chunker import get_video_duration, split_into_chunks
from clipforge.scanner.downloader import download_video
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
    assert cfg.download.cookies_file == (tmp_path / "my_cookies.txt").resolve()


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
