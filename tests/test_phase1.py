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

from clipforge.config import ChannelConfig, DEFAULT_PLAYER_CLIENTS, DownloadConfig, ScannerConfig, load_config
from clipforge.scanner.chunker import get_video_duration, split_into_chunks
from clipforge.scanner.downloader import (
    YouTubeDownloadError,
    build_format_selector,
    download_video,
    filter_cookie_compatible_clients,
    normalize_player_clients,
)
from clipforge.scanner.pot_provider import PoTokenRuntimeManager, resolve_js_runtimes
from clipforge.scanner.youtube_scanner import (
    _extract_ytdlp_metadata,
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
    assert cfg.download.use_po_token is True
    assert cfg.download.po_token_mode == "auto"
    assert cfg.download.po_token_server_url == "http://127.0.0.1:4416"
    assert cfg.download.cookies_fallback is True
    assert cfg.download.player_clients == DEFAULT_PLAYER_CLIENTS
    assert cfg.download.js_runtimes == ("deno", "node")

    repo_cfg = load_config(Path("config.json"))
    assert isinstance(repo_cfg.scanner.english_only, bool)
    assert isinstance(repo_cfg.scanner.allow_unknown_language, bool)
    assert isinstance(repo_cfg.download.use_po_token, bool)
    assert isinstance(repo_cfg.download.cookies_fallback, bool)
    assert isinstance(repo_cfg.download.js_runtimes, tuple) and len(repo_cfg.download.js_runtimes) >= 1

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
                "download": {
                    "use_po_token": False,
                    "po_token_mode": "script",
                    "po_token_server_url": "http://127.0.0.1:5555",
                    "player_clients": ["android_vr", "mweb"],
                    "cookies_fallback": False,
                },
            }
        ),
        encoding="utf-8",
    )
    cfg_false = load_config(config_path=cfg_file_false, env_path=env_file)
    assert cfg_false.scanner.english_only is False
    assert cfg_false.scanner.allow_unknown_language is False
    assert cfg_false.download.use_po_token is False
    assert cfg_false.download.po_token_mode == "script"
    assert cfg_false.download.po_token_server_url == "http://127.0.0.1:5555"
    assert cfg_false.download.player_clients == ("android_vr", "mweb")
    assert cfg_false.download.cookies_fallback is False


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
    original_cookie_content = "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t2147483647\tSID\tkeep_me\n"
    cookies.write_text(original_cookie_content, encoding="utf-8")

    dl_cfg = DownloadConfig(
        output_dir=tmp_path / "downloads",
        chunks_dir=tmp_path / "chunks",
        cookies_file=cookies,
        player_clients=("android_vr", "mweb", "web"),
    )

    out_dir = dl_cfg.output_dir / "UC1"
    out_dir.mkdir(parents=True, exist_ok=True)
    existing_mp4 = out_dir / "abc123.mp4"
    existing_mp4.write_bytes(b"fake-mp4-bytes")

    attempts: list[dict] = []

    class FakeYDLSuccessFirst:
        def __init__(self, opts: dict) -> None:
            attempts.append(opts)

        def __enter__(self) -> FakeYDLSuccessFirst:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, url: str, download: bool = False) -> dict:
            return {"id": "abc123", "ext": "mp4"}

    # 1. Cookie-less attempt runs FIRST even when cookies.txt exists
    with patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeYDLSuccessFirst):
        result_path = download_video("https://www.youtube.com/watch?v=abc123", dl_cfg, channel_id="UC1")

    assert result_path == existing_mp4
    assert len(attempts) == 1
    assert "cookiefile" not in attempts[0]
    assert attempts[0]["extractor_args"]["youtube"]["player_client"] == ["android_vr"]

    # 2. When cookie-less clients fail, fall back to cookie-compatible clients with a NON-MUTATING copy
    attempts.clear()

    class FakeYDLFallbackToCookies:
        def __init__(self, opts: dict) -> None:
            self.opts = opts
            attempts.append(opts)

        def __enter__(self) -> FakeYDLFallbackToCookies:
            return self

        def __exit__(self, *args: object) -> None:
            # Simulate yt-dlp overwriting cookiefile on exit
            cf = self.opts.get("cookiefile")
            if cf:
                Path(cf).write_text("# overwritten by yt-dlp\n", encoding="utf-8")

        def extract_info(self, url: str, download: bool = False) -> dict:
            if "cookiefile" not in self.opts:
                raise yt_dlp.utils.DownloadError("Sign in to confirm you're not a bot")
            return {"id": "abc123", "ext": "mp4"}

    with patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeYDLFallbackToCookies):
        result_path = download_video("https://www.youtube.com/watch?v=abc123", dl_cfg, channel_id="UC1")

    assert result_path == existing_mp4
    # 3 cookie-less attempts (android_vr, mweb, web) -> then 1st cookie-compatible client (mweb, skipping android_vr)
    assert len(attempts) == 4
    assert [a["extractor_args"]["youtube"]["player_client"][0] for a in attempts[:3]] == [
        "android_vr",
        "mweb",
        "web",
    ]
    assert all("cookiefile" not in a for a in attempts[:3])
    assert attempts[3]["extractor_args"]["youtube"]["player_client"] == ["mweb"]
    assert "cookiefile" in attempts[3]
    assert attempts[3]["cookiefile"] != str(cookies)
    assert cookies.read_text(encoding="utf-8") == original_cookie_content

    # 3. Missing or empty cookies.txt never crashes and fails cleanly without cookiefile
    attempts.clear()
    dl_cfg_missing_cookie = DownloadConfig(
        output_dir=tmp_path / "downloads",
        chunks_dir=tmp_path / "chunks",
        cookies_file=tmp_path / "missing_cookies.txt",
        player_clients=("android_vr",),
    )
    with patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeYDLSuccessFirst):
        download_video("https://www.youtube.com/watch?v=abc123", dl_cfg_missing_cookie, channel_id="UC1")
    assert "cookiefile" not in attempts[0]

    empty_cookies = tmp_path / "empty_cookies.txt"
    empty_cookies.write_text("", encoding="utf-8")
    attempts.clear()
    dl_cfg_empty_cookie = DownloadConfig(
        output_dir=tmp_path / "downloads",
        chunks_dir=tmp_path / "chunks",
        cookies_file=empty_cookies,
        player_clients=("android_vr",),
    )
    with patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeYDLSuccessFirst):
        download_video("https://www.youtube.com/watch?v=abc123", dl_cfg_empty_cookie, channel_id="UC1")
    assert len(attempts) == 1
    assert "cookiefile" not in attempts[0]


def test_download_video_multi_client_cascade_diagnostics_and_non_youtube(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR)

    # 1. Legacy tv_embedded alias expands cleanly and cookie-incompatible clients are excluded from cookie fallback
    normalized = normalize_player_clients(["tv_embedded", "android_vr", "mweb"])
    assert "android_vr" in normalized
    assert "mweb" in normalized
    assert "tv_downgraded" in normalized or "tv_embedded" in normalized
    cookie_clients = filter_cookie_compatible_clients(["android_vr", "ios", "visionos", "mweb", "web"])
    assert cookie_clients == ["mweb", "web"]

    # 2. Bot-check failure without cookies produces clear bot-check diagnostic
    dl_cfg_no_cookies = DownloadConfig(
        output_dir=tmp_path / "dl",
        chunks_dir=tmp_path / "ch",
        cookies_file=tmp_path / "missing.txt",
        player_clients=("tv_downgraded", "android_vr"),
    )

    class FakeYDLBotBlocked:
        def __init__(self, opts: dict) -> None:
            self.opts = opts

        def __enter__(self) -> FakeYDLBotBlocked:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, url: str, download: bool = False) -> dict:
            raise yt_dlp.utils.DownloadError("ERROR: Sign in to confirm you're not a bot")

    with (
        patch("clipforge.scanner.downloader.prepare_pot_extractor_args", return_value={"youtubepot-bgutilhttp": {"base_url": ["http://127.0.0.1:4416"]}}),
        patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeYDLBotBlocked),
        pytest.raises(YouTubeDownloadError) as bot_exc,
    ):
        download_video("https://www.youtube.com/watch?v=bot123", dl_cfg_no_cookies)

    assert "BOT CHECK" in str(bot_exc.value)
    assert "cookies file missing" in str(bot_exc.value)

    # 3. Expired/rotated cookies failure produces explicit expired-cookies diagnostic
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape\n.youtube.com\tTRUE\t/\tTRUE\t2147483647\tSID\tbad\n", encoding="utf-8")
    dl_cfg_expired = DownloadConfig(
        output_dir=tmp_path / "dl",
        chunks_dir=tmp_path / "ch",
        cookies_file=cookies,
        player_clients=("android_vr", "web"),
    )
    seen_opts: list[dict] = []

    class FakeYDLExpiredCookies:
        def __init__(self, opts: dict) -> None:
            self.opts = opts
            seen_opts.append(opts)

        def __enter__(self) -> FakeYDLExpiredCookies:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, url: str, download: bool = False) -> dict:
            if "cookiefile" in self.opts:
                self.opts["logger"].warning(
                    "The provided YouTube account cookies are no longer valid. "
                    "They have likely been rotated in the browser as a security measure."
                )
                raise yt_dlp.utils.DownloadError("Sign in to confirm you're not a bot")
            raise yt_dlp.utils.DownloadError("Sign in to confirm you're not a bot")

    with (
        patch("clipforge.scanner.downloader.prepare_pot_extractor_args", return_value={"youtubepot-bgutilhttp": {"base_url": ["http://127.0.0.1:4416"]}}),
        patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeYDLExpiredCookies),
        pytest.raises(YouTubeDownloadError) as exp_exc,
    ):
        download_video("https://www.youtube.com/watch?v=exp123", dl_cfg_expired)

    assert "EXPIRED OR INVALID COOKIES" in str(exp_exc.value)
    assert "Incognito" in str(exp_exc.value)
    # Verify PO token extractor args were preserved alongside player_client
    assert seen_opts[0]["extractor_args"]["youtubepot-bgutilhttp"] == {"base_url": ["http://127.0.0.1:4416"]}
    assert seen_opts[0]["extractor_args"]["youtube"] == {"player_client": ["android_vr"]}
    assert seen_opts[-1]["extractor_args"]["youtube"] == {"player_client": ["web"]}

    # 4. Non-YouTube URLs skip YouTube player_client/PO-token args and keep cookie-less first
    non_yt_opts: list[dict] = []

    class FakeYDLKick:
        def __init__(self, opts: dict) -> None:
            self.opts = opts
            non_yt_opts.append(opts)

        def __enter__(self) -> FakeYDLKick:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, url: str, download: bool = False) -> dict:
            return {"id": "kick1", "ext": "mp4"}

    kick_dir = dl_cfg_expired.output_dir
    kick_dir.mkdir(parents=True, exist_ok=True)
    (kick_dir / "kick1.mp4").write_bytes(b"kick-mp4")
    with patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeYDLKick):
        kick_path = download_video("https://kick.com/creator/videos/kick1", dl_cfg_expired)
    assert kick_path.name == "kick1.mp4"
    assert len(non_yt_opts) == 1
    assert "extractor_args" not in non_yt_opts[0]
    assert "cookiefile" not in non_yt_opts[0]


def test_pot_provider_runtime_and_scanner_metadata_fallback(tmp_path: Path) -> None:
    # 1. resolve_js_runtimes adds venv deno automatically when legacy config only lists node < 22
    with (
        patch("clipforge.scanner.pot_provider.find_executable", side_effect=lambda name: f"/venv/bin/{name}" if name in {"deno", "node"} else None),
        patch("clipforge.scanner.pot_provider._probe_js_runtime_version", return_value=(20, 18, 0)),
    ):
        resolved = resolve_js_runtimes(("node",))
    assert "deno" in resolved and resolved["deno"] == {"path": "/venv/bin/deno"}
    assert "node" in resolved

    # 2. PoTokenRuntimeManager reuses reachable external HTTP server
    mgr = PoTokenRuntimeManager()
    ping_ok = MagicMock(status_code=200)
    ping_ok.json.return_value = {"version": "2.0.2"}
    with (
        patch("clipforge.scanner.pot_provider.get_bgutil_plugin_version", return_value="2.0.2"),
        patch("clipforge.scanner.pot_provider.requests.get", return_value=ping_ok),
    ):
        ext_args = mgr.prepare_extractor_args(use_po_token=True, mode="auto", server_url="http://127.0.0.1:4416")
    assert ext_args == {"youtubepot-bgutilhttp": {"base_url": ["http://127.0.0.1:4416"]}}

    # 3. PoTokenRuntimeManager in script mode uses existing server_home cleanly
    fake_server = tmp_path / "bgutil" / "server"
    (fake_server / "src").mkdir(parents=True)
    (fake_server / "node_modules").mkdir(parents=True)
    (fake_server / "src" / "generate_once.ts").write_text("// ok", encoding="utf-8")
    (fake_server / "src" / "main.ts").write_text("// ok", encoding="utf-8")
    (fake_server / "package.json").write_text('{"version":"2.0.2"}', encoding="utf-8")
    with (
        patch.dict("os.environ", {"YT_POT_SERVER_HOME": str(fake_server)}),
        patch("clipforge.scanner.pot_provider.get_bgutil_plugin_version", return_value="2.0.2"),
    ):
        script_args = mgr.prepare_extractor_args(use_po_token=True, mode="script")
    assert script_args == {"youtubepot-bgutilscript": {"server_home": [str(fake_server.resolve())]}}

    # 4. Scanner metadata helper tries cookie-less first then falls back to non-mutating cookies copy
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape\n.youtube.com\tTRUE\t/\tTRUE\t2147483647\tSID\tok\n", encoding="utf-8")
    meta_calls: list[dict] = []

    class FakeScannerYDL:
        def __init__(self, opts: dict) -> None:
            self.opts = opts
            meta_calls.append(opts)

        def __enter__(self) -> FakeScannerYDL:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def extract_info(self, url: str, download: bool = False) -> dict:
            if "cookiefile" not in self.opts:
                raise yt_dlp.utils.DownloadError("Sign in to confirm you're not a bot")
            return {"id": "scan1", "title": "Recovered With Cookies"}

        def sanitize_info(self, info: dict) -> dict:
            return info

    dl_cfg = DownloadConfig(
        output_dir=tmp_path / "dl",
        chunks_dir=tmp_path / "ch",
        cookies_file=cookies,
        player_clients=("android_vr", "web"),
    )
    with patch("clipforge.scanner.downloader.yt_dlp.YoutubeDL", FakeScannerYDL):
        info = _extract_ytdlp_metadata(
            "https://www.youtube.com/watch?v=scan1",
            cookies_file=cookies,
            download_config=dl_cfg,
        )
    assert info["id"] == "scan1"
    assert [c["extractor_args"]["youtube"]["player_client"][0] for c in meta_calls] == [
        "android_vr",
        "web",
        "web",
    ]
    assert "cookiefile" not in meta_calls[0]
    assert "cookiefile" not in meta_calls[1]
    assert "cookiefile" in meta_calls[2]
    assert meta_calls[2]["cookiefile"] != str(cookies)

    # 5. Bootstrap tarball extraction + Deno install flow works cleanly with mocked network/subprocess
    import io
    import tarfile

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for rel, content in [
            ("bgutil-ytdlp-pot-provider-2.0.2/server/package.json", b'{"version":"2.0.2"}'),
            ("bgutil-ytdlp-pot-provider-2.0.2/server/src/generate_once.ts", b"// gen"),
            ("bgutil-ytdlp-pot-provider-2.0.2/server/src/main.ts", b"// main"),
        ]:
            ti = tarfile.TarInfo(name=rel)
            ti.size = len(content)
            tf.addfile(ti, io.BytesIO(content))
    archive_resp = MagicMock(status_code=200, content=buf.getvalue())
    archive_resp.raise_for_status.return_value = None

    cache_root = tmp_path / "pot_cache"

    def fake_deno_install(cmd: list[str], cwd: Path, **_kwargs: object) -> MagicMock:
        (Path(cwd) / "node_modules").mkdir(parents=True, exist_ok=True)
        return MagicMock(returncode=0, stdout="ok", stderr="")

    with (
        patch.dict("os.environ", {"CLIPFORGE_POT_CACHE_DIR": str(cache_root)}, clear=False),
        patch("clipforge.scanner.pot_provider.get_bgutil_plugin_version", return_value="2.0.2"),
        patch("clipforge.scanner.pot_provider.requests.get", return_value=archive_resp),
        patch("clipforge.scanner.pot_provider.find_executable", side_effect=lambda n: "/venv/bin/deno" if n == "deno" else None),
        patch("clipforge.scanner.pot_provider._probe_js_runtime_version", return_value=(2, 9, 9)),
        patch("clipforge.scanner.pot_provider.subprocess.run", side_effect=fake_deno_install),
    ):
        from clipforge.scanner.pot_provider import ensure_bgutil_server_dir

        bootstrapped = ensure_bgutil_server_dir(plugin_version="2.0.2", allow_bootstrap=True)
    assert bootstrapped is not None
    assert (bootstrapped / "src" / "generate_once.ts").is_file()
    assert (bootstrapped / "node_modules").is_dir()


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


def test_pot_provider_cooldown_stderr_and_rss_transient_retry(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """BUG-06 & BUG-15 regressions: bgutil stderr+cooldown & RSS transient retry."""
    import requests as req_mod

    from clipforge.scanner.youtube_scanner import fetch_channel_rss

    # BUG-06: failed server start records cooldown and skips immediate respawn
    mgr = PoTokenRuntimeManager()
    mgr._start_failure_cooldown_seconds = 60.0

    fake_proc = MagicMock()
    fake_proc.poll.return_value = 1

    def _popen_side_effect(*args: object, **kwargs: object) -> MagicMock:
        stderr_fh = kwargs.get("stderr")
        if stderr_fh is not None and hasattr(stderr_fh, "write"):
            stderr_fh.write(b"Error: deno module cache failure")  # type: ignore[union-attr]
        return fake_proc

    with (
        patch("clipforge.scanner.pot_provider.find_executable", side_effect=lambda name: name),
        patch("clipforge.scanner.pot_provider._probe_js_runtime_version", return_value=(2, 9, 8)),
        patch("clipforge.scanner.pot_provider.subprocess.Popen", side_effect=_popen_side_effect) as mock_popen,
    ):
        main_ts = tmp_path / "src" / "main.ts"
        main_ts.parent.mkdir(parents=True, exist_ok=True)
        main_ts.write_text("console.log('hi');", encoding="utf-8")
        caplog.set_level(logging.WARNING)
        res1 = mgr._start_managed_server_locked(tmp_path, "2")
        res2 = mgr._start_managed_server_locked(tmp_path, "2")

    assert res1 is None
    assert res2 is None
    assert mock_popen.call_count == 1
    assert "deno module cache failure" in caplog.text

    # BUG-15: fetch_channel_rss retries transient RequestException once and succeeds
    now = datetime.now(timezone.utc)
    ok_resp = MagicMock()
    ok_resp.raise_for_status.return_value = None
    ok_resp.text = _make_sample_rss([("vid_retry_1", "Retry OK", now, now)])
    with patch(
        "clipforge.scanner.youtube_scanner.requests.get",
        side_effect=[req_mod.ConnectionError("transient reset"), ok_resp],
    ) as mock_get:
        entries = fetch_channel_rss("UCWsDFcIhY2DBi3GB5uykGXA", max_attempts=2, retry_backoff_seconds=0.0)
    assert mock_get.call_count == 2
    assert [e.video_id for e in entries] == ["vid_retry_1"]
