"""Security regression tests for secret redaction, SSRF, path traversal, CORS, and CI secret scanning."""

from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

from clipforge.analytics.facebook import fetch_facebook_analytics
from clipforge.analytics.instagram import fetch_instagram_analytics
from clipforge.analytics.server import build_analytics_handler
from clipforge.config import GmailAlertConfig, UploaderConfig
from clipforge.scanner.youtube_scanner import parse_rss_xml
from clipforge.scheduler.alerts import send_gmail_alert
from clipforge.security import (
    build_sanitized_subprocess_env,
    ensure_within_dir,
    redact_secrets,
    sanitize_filename_component,
    validate_http_url,
    write_private_text,
)
from clipforge.uploader.instagram import upload_to_instagram_reels
from clipforge.uploader.models import UploadMetadata
from scripts.secret_scan import is_forbidden_tracked_path, scan_repository


def test_redact_secrets_masks_tokens_urls_and_headers() -> None:
    fake_ig = "EAA" + "Bcdef1234567890ABCDEF"
    fake_sk = "sk-" + "abcdef1234567890abcdef"
    fake_ghp = "ghp_" + "1234567890abcdefghij1234567890"
    sample = (
        f"HTTPError for https://user:pw99@graph.facebook.com/v21.0/123?access_token={fake_ig} "
        f"Authorization: Bearer {fake_sk} "
        f"{fake_ghp} fake_pass_xyz"
    )
    masked = redact_secrets(sample, extra_secrets=["fake_pass_xyz"])
    assert "pw99" not in masked
    assert fake_ig not in masked
    assert fake_sk not in masked
    assert fake_ghp not in masked
    assert "fake_pass_xyz" not in masked
    assert "[REDACTED]" in masked


def test_path_and_filename_sanitization_blocks_traversal_and_flags(tmp_path: Path) -> None:
    assert sanitize_filename_component("../../etc/passwd") == "passwd"
    assert sanitize_filename_component("--exec=evil.mp4") == "exec_evil.mp4"
    assert sanitize_filename_component("..") == "item"
    assert sanitize_filename_component("..\\sub\\my..clip.mp4", allow_spaces=True) == "my_clip.mp4"

    safe_file = ensure_within_dir(tmp_path / "nested" / "clip.mp4", tmp_path)
    assert safe_file == (tmp_path / "nested" / "clip.mp4").resolve(strict=False)

    with pytest.raises(ValueError):
        ensure_within_dir(tmp_path / ".." / "escape.mp4", tmp_path)
    with pytest.raises(ValueError):
        ensure_within_dir(tmp_path, tmp_path)


def test_validate_http_url_rejects_unsafe_schemes_and_ssrf_targets() -> None:
    assert validate_http_url("https://api.example.com/v1/upload") == "https://api.example.com/v1/upload"
    assert validate_http_url("http://127.0.0.1:4416") == "http://127.0.0.1:4416"

    for bad in [
        "",
        "-v",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://user:pass@example.com/api",
        "https://example.com/\r\nX-Test: 1",
    ]:
        with pytest.raises(ValueError):
            validate_http_url(bad)

    with pytest.raises(ValueError):
        validate_http_url("http://169.254.169.254/latest/meta-data", allow_private_ips=False)
    with pytest.raises(ValueError):
        validate_http_url("http://localhost:8080/admin", allow_localhost=False)


def test_build_sanitized_subprocess_env_strips_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREELLM_API_KEY", "secret-llm")
    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "secret-ig")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "secret-gmail")
    monkeypatch.setenv("YT_COOKIES_FILE", "cookies.txt")
    monkeypatch.setenv("VPS_SSH_KEY", "PRIVATE KEY")
    monkeypatch.setenv("CLIPFORGE_PUBLIC_TEST_FLAG", "safe-val")

    clean_env = build_sanitized_subprocess_env({"DENO_NO_PROMPT": "1"})
    assert "FREELLM_API_KEY" not in clean_env
    assert "INSTAGRAM_ACCESS_TOKEN" not in clean_env
    assert "GMAIL_APP_PASSWORD" not in clean_env
    assert "YT_COOKIES_FILE" not in clean_env
    assert "VPS_SSH_KEY" not in clean_env
    assert clean_env["CLIPFORGE_PUBLIC_TEST_FLAG"] == "safe-val"
    assert clean_env["DENO_NO_PROMPT"] == "1"


def test_write_private_text_writes_content(tmp_path: Path) -> None:
    out = write_private_text(tmp_path / "sec" / "token.json", '{"refresh_token": "abc"}')
    assert out.is_file()
    assert json.loads(out.read_text(encoding="utf-8"))["refresh_token"] == "abc"
    if os.name != "nt":
        assert (out.stat().st_mode & 0o777) == 0o600


def test_analytics_server_cors_ssrf_and_body_limits(tmp_path: Path) -> None:
    subs_file = tmp_path / "secret_user_dir" / "campaign_submissions.json"
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(
        json.dumps(
            {
                "brand_name": "ClipForge",
                "channels": [],
                "campaigns": {"submissions_file": str(subs_file)},
            }
        ),
        encoding="utf-8",
    )

    server = ThreadingHTTPServer(("127.0.0.1", 0), build_analytics_handler(cfg_file))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"

    try:
        # Allowed local origin is echoed; evil origin gets no ACAO header and never '*'
        req_local = urllib.request.Request(f"{base}/api/health", headers={"Origin": "http://localhost:5173"})
        with urllib.request.urlopen(req_local, timeout=5) as resp:
            assert resp.status == 200
            assert resp.headers.get("Access-Control-Allow-Origin") == "http://localhost:5173"

        req_evil = urllib.request.Request(f"{base}/api/health", headers={"Origin": "https://evil.example"})
        with urllib.request.urlopen(req_evil, timeout=5) as resp:
            assert resp.status == 200
            assert resp.headers.get("Access-Control-Allow-Origin") is None

        # Arbitrary ?feed= SSRF / file read override is rejected
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(f"{base}/api/campaigns/discover?feed=file:///etc/passwd", timeout=5)
        assert exc_info.value.code == 400

        # Submissions endpoint does not expose local filesystem directories
        with urllib.request.urlopen(f"{base}/api/campaigns/submissions", timeout=5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            assert payload["submissions_file"] == "campaign_submissions.json"

        # Oversized POST body rejected with 413
        oversize_req = urllib.request.Request(
            f"{base}/api/campaigns/submissions/status",
            data=b"x" * (65 * 1024),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as post_exc:
            urllib.request.urlopen(oversize_req, timeout=5)
        assert post_exc.value.code == 413
    finally:
        server.shutdown()
        server.server_close()


def test_uploaders_analytics_and_alerts_redact_tokens_on_error(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"mp4")
    secret_ig = "EAA" + "SuperSecretIGToken99999"
    secret_fb = "EAA" + "SuperSecretFBToken88888"
    secret_gmail = "gmail-app-pw-9999"

    ig_sess = MagicMock()
    ig_sess.post.side_effect = requests.HTTPError(
        f"400 Client Error for url: https://graph.facebook.com/v21.0/1/media?access_token={secret_ig}"
    )
    ig_res = upload_to_instagram_reels(
        clip,
        UploadMetadata(clip_id="c1", title="T", description="D", video_url="https://cdn.example.com/c.mp4"),
        UploaderConfig(instagram_access_token=secret_ig, instagram_ig_user_id="1"),
        session=ig_sess,
        dry_run=False,
    )
    assert ig_res.success is False
    assert secret_ig not in (ig_res.error or "")

    ig_an_sess = MagicMock()
    ig_an_sess.get.side_effect = RuntimeError(f"failed with access_token={secret_ig}")
    st_ig, _ = fetch_instagram_analytics(
        UploaderConfig(instagram_access_token=secret_ig, instagram_ig_user_id="1"),
        http_session=ig_an_sess,
    )
    assert secret_ig not in (st_ig.error or "")

    fb_an_sess = MagicMock()
    fb_an_sess.get.side_effect = RuntimeError(f"failed with access_token={secret_fb}")
    st_fb, _ = fetch_facebook_analytics(
        UploaderConfig(facebook_access_token=secret_fb, facebook_page_id="2"),
        http_session=fb_an_sess,
    )
    assert secret_fb not in (st_fb.error or "")

    def bad_smtp(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError(f"AUTH PLAIN failed for pw={secret_gmail}")

    alert_res = send_gmail_alert(
        GmailAlertConfig(email="bot@example.com", app_password=secret_gmail),
        "Aged clip backlog warning",
        aged_count=1,
        dry_run=False,
        smtp_factory=bad_smtp,
    )
    assert secret_gmail not in (alert_res.error or "")


def test_parse_rss_xml_rejects_doctype() -> None:
    with pytest.raises(ValueError, match="Unsafe XML"):
        parse_rss_xml('<?xml version="1.0"?><!DOCTYPE feed [<!ENTITY xxe "bad">]><feed/>')


def test_secret_scan_passes_repo_and_detects_violations(tmp_path: Path) -> None:
    # Live repository passes cleanly
    assert scan_repository(Path(__file__).resolve().parent.parent) == []

    # Credential file detection
    assert is_forbidden_tracked_path(".env") is True
    assert is_forbidden_tracked_path(".env.production") is True
    assert is_forbidden_tracked_path(".env.example") is False
    assert is_forbidden_tracked_path("credentials.json") is True
    assert is_forbidden_tracked_path("token.json") is True
    assert is_forbidden_tracked_path("cookies.txt") is True
    assert is_forbidden_tracked_path("vps.pem") is True
    assert is_forbidden_tracked_path("reeeee/keys.txt") is True
    assert is_forbidden_tracked_path("my_keys.txt") is True

    # Leak detection in standalone folder without git
    (tmp_path / "ok.py").write_text("API_KEY = 'YOUR_KEY_HERE'\n", encoding="utf-8")
    assert scan_repository(tmp_path) == []

    (tmp_path / "leak.py").write_text(
        "TOKEN = '" + "AIza" + "SyD-fakeGoogleApiKey1234567890abcd'\n",
        encoding="utf-8",
    )
    findings = scan_repository(tmp_path)
    assert len(findings) == 1
    assert "Google API Key" in findings[0]
    assert "1234567890abcd" not in findings[0]


def test_public_template_hygiene_and_workflow_isolation_guards() -> None:
    """Enforce zero private leaks, zero FREELLM_API_KEY in CI, and strict public/private workflow guards."""
    import re
    import subprocess
    import yaml

    root = Path(__file__).resolve().parent.parent

    # 1. Tracked files must contain zero hardcoded personal repo slugs or worker URLs.
    tracked = subprocess.check_output(["git", "ls-files"], cwd=root, text=True).splitlines()
    forbidden_re = re.compile(
        r"(?i)" + ("clipforge" + "6677") + "|" + ("workers" + r"\.dev")
    )
    for rel in tracked:
        fp = root / rel
        if not fp.is_file() or fp.suffix.lower() in {".mp4", ".png", ".jpg", ".tflite"}:
            continue
        text = fp.read_text(encoding="utf-8", errors="replace")
        assert not forbidden_re.search(text), f"Hardcoded private repo/worker reference leaked in {rel}"

    # 2. Public config.json defaults must stay provider-agnostic with zero hardcoded credentials.
    cfg_doc = json.loads((root / "config.json").read_text(encoding="utf-8"))
    assert cfg_doc["ai"]["provider"] == "auto"
    assert "api_key" not in cfg_doc["ai"]

    # 3. Audit all workflows (11 upstream incl. release.yml, or 10 in downstream private repos).
    wf_dir = root / ".github" / "workflows"
    wfs = {p.name: p for p in wf_dir.glob("*.yml")}
    assert len(wfs) in (10, 11)

    sha_pin_re = re.compile(r"^[^@]+@[0-9a-f]{40}$")
    for name, path in wfs.items():
        raw = path.read_text(encoding="utf-8")
        assert "FREELLM_API_KEY" not in raw, f"FREELLM_API_KEY must stay local-only ({name})"
        doc = yaml.safe_load(raw)
        assert isinstance(doc, dict)
        assert "permissions" in doc, f"Missing top-level permissions in {name}"
        for jname, job in (doc.get("jobs") or {}).items():
            for step in (job.get("steps") or []):
                uses = step.get("uses")
                if uses:
                    assert sha_pin_re.match(str(uses).strip()), f"Action not SHA-pinned in {name}:{jname}: {uses}"
                run_s = step.get("run") or ""
                assert "${{" not in run_s, f"Expression injection risk in {name}:{jname}"

    # Private-execution workflows must guard scheduled / workflow_run execution with private == true.
    for priv_wf in (
        "edit-pipeline.yml",
        "upload-scheduler.yml",
        "backlog-alert.yml",
        "sync-from-upstream.yml",
        "analytics-sync.yml",
    ):
        doc = yaml.safe_load(wfs[priv_wf].read_text(encoding="utf-8"))
        for jname, job in doc["jobs"].items():
            assert "github.event.repository.private == true" in str(job.get("if") or ""), (
                f"{priv_wf}:{jname} missing private == true guard"
            )

    fix_doc = yaml.safe_load(wfs["clipforge-fix.yml"].read_text(encoding="utf-8"))
    assert "github.event.repository.private == true" in str(fix_doc["jobs"]["clipforge-fix"]["if"])

    # Public-only workflows must guard with private == false.
    deploy_doc = yaml.safe_load(wfs["deploy-landing.yml"].read_text(encoding="utf-8"))
    for jname, job in deploy_doc["jobs"].items():
        assert "github.event.repository.private == false" in str(job.get("if") or "")

    notify_doc = yaml.safe_load(wfs["notify-private-sync.yml"].read_text(encoding="utf-8"))
    assert "github.event.repository.private == false" in str(notify_doc["jobs"]["notify"].get("if") or "")
    notify_raw = wfs["notify-private-sync.yml"].read_text(encoding="utf-8")
    assert "vars.PRIVATE_SYNC_REPO" in notify_raw

    # Universal CI runs on both public and private repos without private == true restriction.
    ci_raw = wfs["ci.yml"].read_text(encoding="utf-8")
    assert "github.event.repository.private" not in ci_raw

    # Release workflow compiles Windows installer, generates SHA256SUMS.txt, and scopes write perms to release job.
    if "release.yml" in wfs:
        rel_raw = wfs["release.yml"].read_text(encoding="utf-8")
        rel_doc = yaml.safe_load(rel_raw)
        assert rel_doc["permissions"]["contents"] == "read"
        rel_job = rel_doc["jobs"]["build-and-release"]
        assert rel_job["runs-on"] == "windows-latest"
        assert rel_job["permissions"]["contents"] == "write"
        assert "ClipForgeSetup.iss" in rel_raw
        assert "SHA256SUMS.txt" in rel_raw
        assert "softprops/action-gh-release" in rel_raw


def test_colab_notebook_valid_json_and_cells() -> None:
    """Validate ClipForge_Colab.ipynb is valid nbformat 4 JSON with GPU, secrets, and preview cells."""
    root = Path(__file__).resolve().parent.parent
    nb_path = root / "ClipForge_Colab.ipynb"
    assert nb_path.is_file()
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4
    code_cells = [c for c in nb["cells"] if c.get("cell_type") == "code"]
    assert len(code_cells) == 4
    sources = ["".join(c.get("source") or []) for c in code_cells]
    assert "nvidia-smi" in sources[0] and "ffmpeg" in sources[0]
    assert "google.colab" in sources[1] and "userdata" in sources[1] and "whisper_device" in sources[1]
    assert "clipforge" in sources[2]
    assert "Video(" in sources[3] and "ClipForge_Shorts" in sources[3]


def test_zero_fake_demo_metrics_in_web_and_landing() -> None:
    """Verify zero hardcoded demo view counts, fake revenue, or default DEMO mode remain in web/ or landing/."""
    import re

    root = Path(__file__).resolve().parent.parent
    assert not (root / "web" / "src" / "data" / "analyticsMock.ts").exists()

    banned_patterns = [
        re.compile(r"\b1\.78M\b"),
        re.compile(r"\b1\.43M\b"),
        re.compile(r"\$119\.24\b"),
        re.compile(r"\b786\.1K\b"),
        re.compile(r"\b571\.5K\b"),
        re.compile(r"\b417\.7K\b"),
        re.compile(r"generateDemoAnalyticsSnapshot"),
        re.compile(r"generate_demo_analytics_snapshot"),
        re.compile(r"demo_telemetry"),
        re.compile(r"demo_clutch_01"),
        re.compile(r"demo_founder_02"),
        re.compile(r"10M\+ views"),
    ]

    scan_roots = [root / "web" / "src", root / "landing" / "src", root / "clipforge" / "analytics"]
    for base in scan_roots:
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in {".ts", ".tsx", ".py"}:
                continue
            text = path.read_text(encoding="utf-8")
            for pat in banned_patterns:
                assert not pat.search(text), f"Banned mock/demo pattern {pat.pattern!r} found in {path}"


def test_title_profanity_sanitizer_and_upload_metadata_masks_raw_profanity(tmp_path: Path) -> None:
    """Profanity in generated/fallback clip titles is censored cleanly without mutating normal titles."""
    from clipforge.config import UploaderConfig
    from clipforge.security import sanitize_title_profanity
    from clipforge.uploader.models import build_upload_metadata
    from clipforge.uploader.youtube import upload_to_youtube_shorts

    assert sanitize_title_profanity("What the fuck just happened") == "What the f*** just happened"
    assert sanitize_title_profanity("SHIT happens Bitch!") == "S*** happens B***h!"
    assert sanitize_title_profanity("Classic clutch assessment & documentary") == "Classic clutch assessment & documentary"
    assert sanitize_title_profanity("High-energy moment (42s)") == "High-energy moment (42s)"

    dummy_mp4 = tmp_path / "clip_001.mp4"
    dummy_mp4.write_bytes(b"mp4-bytes")
    meta = build_upload_metadata(
        dummy_mp4,
        sidecar={"clip_id": "clip_001", "hook_title": "What the fuck was that shot", "channel_name": "Creator"},
    )
    assert meta.title == "What the f*** was that shot #Shorts"
    assert "fuck" not in meta.title.lower()
    assert "fuck" not in meta.description.lower()

    res = upload_to_youtube_shorts(
        video_path=dummy_mp4,
        metadata=meta,
        uploader_cfg=UploaderConfig(),
        dry_run=True,
    )
    assert res.success is True
    assert res.details["body"]["snippet"]["title"] == "What the f*** was that shot #Shorts"


def test_analytics_sync_workflow_analytics_data_branch_strictly_private_only() -> None:
    """analytics-sync.yml pushes orphan analytics-data branch ONLY on private repos without touching main."""
    import yaml

    root = Path(__file__).resolve().parent.parent
    wf_path = root / ".github" / "workflows" / "analytics-sync.yml"
    raw = wf_path.read_text(encoding="utf-8")
    doc = yaml.safe_load(raw)

    assert doc["permissions"]["contents"] == "write"
    steps = doc["jobs"]["analytics-sync"]["steps"]
    pub_steps = [s for s in steps if "analytics-data" in (s.get("run") or "")]
    assert len(pub_steps) == 1
    pub_step = pub_steps[0]
    assert "github.event.repository.private == true" in str(pub_step.get("if") or "")
    assert "refs/heads/analytics-data" in (pub_step.get("run") or "")
    assert "refs/heads/main" not in (pub_step.get("run") or "")
    assert "${{" not in (pub_step.get("run") or "")
    assert any("actions/upload-artifact" in str(s.get("uses") or "") for s in steps)
    assert "--save-drive" in raw


def test_meta_analytics_4xx_json_error_never_leaks_access_token(caplog: pytest.LogCaptureFixture) -> None:
    import logging

    secret_ig = "EAA" + "SuperSecretIG4xxLeakTest999"
    secret_fb = "EAA" + "SuperSecretFB4xxLeakTest888"

    def _err_resp(url: str, message: str, code: int) -> requests.Response:
        resp = requests.Response()
        resp.status_code = 400
        resp.reason = "Bad Request"
        resp.url = url
        resp._content = json.dumps(
            {"error": {"message": message, "type": "OAuthException", "code": code}}
        ).encode("utf-8")
        return resp

    ig_sess = MagicMock()
    ig_sess.get.return_value = _err_resp(
        f"https://graph.facebook.com/v21.0/1?access_token={secret_ig}",
        f"Token rejected: {secret_ig}",
        190,
    )
    fb_sess = MagicMock()
    fb_sess.get.return_value = _err_resp(
        f"https://graph.facebook.com/v21.0/2?access_token={secret_fb}",
        f"Invalid token: {secret_fb}",
        190,
    )

    with caplog.at_level(logging.DEBUG):
        st_ig, _ = fetch_instagram_analytics(
            UploaderConfig(instagram_access_token=secret_ig, instagram_ig_user_id="1"),
            http_session=ig_sess,
        )
        st_fb, _ = fetch_facebook_analytics(
            UploaderConfig(facebook_access_token=secret_fb, facebook_page_id="2"),
            http_session=fb_sess,
        )

    assert "code=190" in (st_ig.error or "")
    assert "Token rejected:" in (st_ig.error or "")
    assert secret_ig not in (st_ig.error or "")

    assert "code=190" in (st_fb.error or "")
    assert "Invalid token:" in (st_fb.error or "")
    assert secret_fb not in (st_fb.error or "")

    assert secret_ig not in caplog.text
    assert secret_fb not in caplog.text


