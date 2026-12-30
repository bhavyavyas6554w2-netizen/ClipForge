"""Comprehensive tests for Custom Brand Logo Upload and Direct-Upload Mode (Drive CVideo)."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import subprocess
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import pytest
from PIL import Image

from clipforge.cli import main as cli_main
from clipforge.config import BrandingConfig, DirectUploadConfig, load_config
from clipforge.editor.branding import (
    create_end_card_png,
    create_watermark_png,
    load_brand_logo_image,
)
from clipforge.editor.pipeline import edit_clip, probe_video_info
from clipforge.scheduler.manager import run_daily_upload_batch, run_next_upload_slot
from clipforge.scheduler.pipeline_stages import run_stage1_ingest
from clipforge.storage.gdrive import GoogleDriveClient
from clipforge.storage.state_store import DriveStateStore
from clipforge.uploader.direct_upload import (
    humanize_video_filename,
    resolve_direct_upload_metadata,
    run_direct_upload,
)
from clipforge.uploader.models import PlatformUploadResult
from tests.test_phase2 import _FakeDriveService, _FakeMediaDownloader


def _make_sample_logo_png_bytes(size: int = 96) -> bytes:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    px = img.load()
    for y in range(size):
        for x in range(size):
            # Bright magenta/cyan brand badge with transparent border
            if 6 <= x < size - 6 and 6 <= y < size - 6:
                px[x, y] = (235, 64, 180, 255) if (x + y) % 16 < 8 else (40, 220, 240, 255)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_sample_logo_data_url(size: int = 96) -> str:
    b64 = base64.b64encode(_make_sample_logo_png_bytes(size)).decode("ascii")
    return f"data:image/png;base64,{b64}"


class _DirectUploadFakeDriveService(_FakeDriveService):
    """In-memory Drive service that computes real md5Checksum on uploaded binary payloads."""

    def create(self, **kwargs: object) -> _FakeDriveService._Req:
        body = dict(kwargs.get("body") or {})  # type: ignore[arg-type]
        media_body = kwargs.get("media_body")
        fid = self._next_id("file")
        data_bytes = b""
        if media_body is not None:
            fd = getattr(media_body, "_fd", None)
            if fd is not None:
                fd.seek(0)
                data_bytes = fd.read()
        is_folder = body.get("mimeType") == "application/vnd.google-apps.folder"
        item = {
            "id": fid,
            "name": body.get("name", fid),
            "mimeType": body.get("mimeType", "application/octet-stream"),
            "parents": list(body.get("parents") or []),
            "appProperties": dict(body.get("appProperties") or {}),
            "description": body.get("description"),
            "size": str(len(data_bytes)),
            "createdTime": f"2026-12-27T0{min(9, self._seq)}:00:00Z",
        }
        if not is_folder:
            item["md5Checksum"] = hashlib.md5(data_bytes).hexdigest()
        self.items[fid] = item
        self.contents[fid] = data_bytes
        return _FakeDriveService._Req(item)

    def update(self, **kwargs: object) -> _FakeDriveService._Req:
        req = super().update(**kwargs)
        fid = str(kwargs["fileId"])
        if fid in self.contents and self.items[fid].get("mimeType") != "application/vnd.google-apps.folder":
            self.items[fid]["md5Checksum"] = hashlib.md5(self.contents[fid]).hexdigest()
        return req


# ---------------------------------------------------------------------------
# Feature 1: Custom Brand Logo Upload Tests
# ---------------------------------------------------------------------------


def test_load_brand_logo_image_shapes_path_and_invalid_fallback(tmp_path: Path) -> None:
    data_url = _make_sample_logo_data_url(80)

    # 1. Original shape preserves square opaque/transparent pixels
    orig_img = load_brand_logo_image(
        BrandingConfig(logo_data_url=data_url, logo_shape="original"),
        size=32,
    )
    assert orig_img is not None
    assert orig_img.mode == "RGBA"
    assert orig_img.size == (32, 32)

    # 2. Circle shape masks corners cleanly to alpha == 0
    circle_img = load_brand_logo_image(
        BrandingConfig(logo_data_url=data_url, logo_shape="circle"),
        size=40,
    )
    assert circle_img is not None
    assert circle_img.size == (40, 40)
    assert circle_img.getpixel((0, 0))[3] == 0
    assert circle_img.getpixel((20, 20))[3] > 200

    # 3. Rounded shape masks extreme corner pixels
    rounded_img = load_brand_logo_image(
        BrandingConfig(logo_data_url=data_url, logo_shape="rounded"),
        size=40,
    )
    assert rounded_img is not None
    assert rounded_img.size == (40, 40)
    assert rounded_img.getpixel((0, 0))[3] == 0
    assert rounded_img.getpixel((20, 20))[3] > 200

    # 4. Local logo_path fallback works when logo_data_url is empty
    logo_file = tmp_path / "brand.png"
    logo_file.write_bytes(_make_sample_logo_png_bytes(64))
    path_img = load_brand_logo_image(
        BrandingConfig(logo_data_url="", logo_path=str(logo_file), logo_shape="rounded"),
        size=28,
    )
    assert path_img is not None
    assert path_img.size == (28, 28)

    # 5. Corrupt/invalid data URL or missing file gracefully returns None (never crashes)
    assert load_brand_logo_image(BrandingConfig(logo_data_url="not-a-data-url")) is None
    assert (
        load_brand_logo_image(BrandingConfig(logo_data_url="data:image/png;base64,!!!invalid!!!"))
        is None
    )
    assert load_brand_logo_image(BrandingConfig(logo_path=str(tmp_path / "missing.png"))) is None


def test_watermark_and_end_card_render_custom_logo_and_bright_frame_contrast(tmp_path: Path) -> None:
    data_url = _make_sample_logo_data_url(96)
    cfg_no_logo = BrandingConfig(brand_text="ClipForge", logo_data_url="")
    cfg_with_logo = BrandingConfig(
        brand_text="ClipForge",
        logo_data_url=data_url,
        logo_shape="circle",
        logo_size=32,
        show_logo_in_watermark=True,
        show_logo_in_end_card=True,
    )

    wm_default, wd1, hd1 = create_watermark_png(
        "ClipForge",
        tmp_path / "wm_default.png",
        branding_cfg=cfg_no_logo,
    )
    wm_custom, wd2, hd2 = create_watermark_png(
        "ClipForge",
        tmp_path / "wm_custom.png",
        branding_cfg=cfg_with_logo,
    )
    assert wd1 > 0 and hd1 > 0 and wd2 > 0 and hd2 > 0

    arr_default = np.array(Image.open(wm_default).convert("RGBA").resize((240, 64)))
    arr_custom = np.array(Image.open(wm_custom).convert("RGBA").resize((240, 64)))
    # Custom logo render differs visually from default diamond badge
    assert float(np.abs(arr_custom.astype(np.float32) - arr_default.astype(np.float32)).mean()) > 2.0

    # Verify bright #FFFFFF frame contrast when compositing watermark pill
    white_frame = Image.new("RGBA", (400, 160), (255, 255, 255, 255))
    wm_img = Image.open(wm_custom).convert("RGBA")
    white_frame.alpha_composite(wm_img, dest=(20, 20))
    pill_crop = np.array(white_frame.crop((20, 20, 20 + wm_img.width, 20 + wm_img.height)))
    # Pill keeps dark high-contrast pixels (not washed out to pure white)
    assert int(pill_crop[:, :, :3].min()) < 45
    assert int(pill_crop[:, :, :3].max()) >= 245

    # End Card pixel diff with custom logo vs default diamond
    ec_default = create_end_card_png(
        cfg_no_logo,
        tmp_path / "ec_default.png",
        width=540,
        height=960,
        channel_name="CreatorOne",
    )
    ec_custom = create_end_card_png(
        cfg_with_logo,
        tmp_path / "ec_custom.png",
        width=540,
        height=960,
        channel_name="CreatorOne",
    )
    ec_arr_1 = np.array(Image.open(ec_default)).astype(np.float32)
    ec_arr_2 = np.array(Image.open(ec_custom)).astype(np.float32)
    assert float(np.abs(ec_arr_2 - ec_arr_1).mean()) > 1.5

    # show_logo_in_watermark=False falls back to default diamond render
    cfg_hidden_wm_logo = replace(cfg_with_logo, show_logo_in_watermark=False)
    wm_hidden, _, _ = create_watermark_png(
        "ClipForge",
        tmp_path / "wm_hidden.png",
        branding_cfg=cfg_hidden_wm_logo,
    )
    assert Image.open(wm_hidden).size == Image.open(wm_default).size


def test_edit_clip_with_custom_logo_on_bright_video(tmp_path: Path) -> None:
    src_mp4 = tmp_path / "white_clip.mp4"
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
            "color=c=white:s=640x360:d=1.5:r=24",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.5",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            str(src_mp4),
        ],
        check=True,
    )
    cfg = load_config(Path("config.json"))
    assert cfg.editor is not None
    editor_cfg = replace(
        cfg.editor,
        output_dir=tmp_path / "out",
        target_width=360,
        target_height=640,
        fps=24,
        video_preset="ultrafast",
        facecam=replace(cfg.editor.facecam, enabled=False),
        subtitles=replace(cfg.editor.subtitles, enabled=False),
        branding=replace(
            cfg.editor.branding,
            enabled=True,
            brand_text="MyBrand",
            logo_data_url=_make_sample_logo_data_url(64),
            logo_shape="circle",
            logo_size=28,
            end_card_enabled=True,
            end_card_seconds=0.8,
        ),
        music=replace(cfg.editor.music, enabled=False),
    )

    res = edit_clip(src_mp4, editor_cfg=editor_cfg, output_dir=tmp_path / "out")
    w, h, dur, _ = probe_video_info(res.output_path)
    assert (w, h) == (360, 640)
    assert dur >= 2.0

    # Verify top-left watermark pill (margin_x=36, margin_y=72) renders dark backing + custom logo over pure white
    cap = cv2.VideoCapture(str(res.output_path))
    ok, frame = cap.read()
    cap.release()
    assert ok and frame is not None
    pill_patch = frame[70:145, 30:260]
    assert int(pill_patch.min()) < 60
    assert float(np.percentile(pill_patch, 5)) < 80
    chroma = (
        pill_patch.astype(np.int16).max(axis=2) - pill_patch.astype(np.int16).min(axis=2)
    ).max()
    assert int(chroma) > 80


# ---------------------------------------------------------------------------
# Feature 2: Direct-Upload Mode (Drive CVideo -> Platforms + History)
# ---------------------------------------------------------------------------


def _seed_drive_video(
    svc: _DirectUploadFakeDriveService,
    client: GoogleDriveClient,
    folder_id: str,
    name: str,
    content: bytes,
    sidecar: dict | None = None,
) -> tuple[str, str | None]:
    media_req = svc.files().create(
        body={"name": name, "mimeType": "video/mp4", "parents": [folder_id]},
        media_body=SimpleNamespace(_fd=io.BytesIO(content)),
    )
    vid_item = media_req.execute()
    sc_id: str | None = None
    if sidecar is not None:
        sc_bytes = json.dumps(sidecar).encode("utf-8")
        sc_req = svc.files().create(
            body={
                "name": f"{Path(name).stem}.json",
                "mimeType": "application/json",
                "parents": [folder_id],
            },
            media_body=SimpleNamespace(_fd=io.BytesIO(sc_bytes)),
        )
        sc_id = sc_req.execute()["id"]
    return vid_item["id"], sc_id


def test_direct_upload_metadata_sidecar_and_ai_polish(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert humanize_video_filename("my_cool_video_01.mp4") == "My Cool Video 01"
    assert humanize_video_filename("epic-GTA-clutch.mov") == "Epic GTA Clutch"

    cfg = load_config(Path("config.json"))
    vf = SimpleNamespace(
        id="drv_1",
        name="my_cool_video_01.mp4",
        mime_type="video/mp4",
        size=1024,
        md5_checksum="abc123",
    )

    # Filename-only derivation with template + hashtags
    du_cfg = replace(
        cfg.direct_upload,
        title_template="Watch: {filename}",
        description_template="New drop - {filename}",
        default_hashtags=("#shorts", "#gaming"),
        use_ai_metadata=False,
    )
    meta = resolve_direct_upload_metadata(cfg, vf, du_cfg=du_cfg)  # type: ignore[arg-type]
    assert meta.title == "Watch: My Cool Video 01"
    assert "New drop - My Cool Video 01" in meta.description
    assert "#shorts" in meta.description and "#gaming" in meta.description
    assert meta.tags == ("shorts", "gaming")

    # Sidecar overrides title/description/tags
    meta_sc = resolve_direct_upload_metadata(
        cfg,
        vf,  # type: ignore[arg-type]
        sidecar={
            "title": "Custom Sidecar Title",
            "description": "Custom caption body",
            "hashtags": ["#custom", "#viral"],
            "video_url": "https://cdn.example.com/v.mp4",
        },
        du_cfg=du_cfg,
    )
    assert meta_sc.title == "Custom Sidecar Title"
    assert "Custom caption body" in meta_sc.description
    assert meta_sc.video_url == "https://cdn.example.com/v.mp4"
    assert "custom" in meta_sc.tags

    # use_ai_metadata=True polishes via UniversalLLMClient, and falls back cleanly on error
    du_ai = replace(du_cfg, use_ai_metadata=True)
    with patch("clipforge.uploader.direct_upload.UniversalLLMClient") as mock_llm_cls:
        mock_llm_cls.return_value.chat_json.return_value = SimpleNamespace(
            parsed_json={
                "title": "AI Polished Short Title",
                "description": "AI enhanced caption",
                "hashtags": ["#ai", "#shorts"],
            }
        )
        meta_ai = resolve_direct_upload_metadata(cfg, vf, du_cfg=du_ai)  # type: ignore[arg-type]
        assert meta_ai.title == "AI Polished Short Title"
        assert "AI enhanced caption" in meta_ai.description
        assert "ai" in meta_ai.tags

    with patch("clipforge.uploader.direct_upload.UniversalLLMClient") as mock_llm_cls:
        mock_llm_cls.return_value.chat_json.side_effect = RuntimeError("no api key")
        meta_fb = resolve_direct_upload_metadata(cfg, vf, du_cfg=du_ai)  # type: ignore[arg-type]
        assert meta_fb.title == "Watch: My Cool Video 01"


def test_direct_upload_dedup_by_id_and_md5_partial_retry_and_delete(tmp_path: Path) -> None:
    svc = _DirectUploadFakeDriveService()
    base_cfg = load_config(Path("config.json"))
    assert base_cfg.drive is not None
    drive_cfg = replace(
        base_cfg.drive,
        credentials_file=tmp_path / "creds.json",
        token_file=tmp_path / "tok.json",
    )
    client = GoogleDriveClient(svc, drive_cfg)
    cvideo_id = client.ensure_folder("CVideo")

    # Seed 2 videos: video_a and a renamed duplicate of video_a (identical bytes => identical md5)
    vid_a_bytes = b"VIDEO_A_CONTENT_123456"
    vid_a_id, _ = _seed_drive_video(
        svc,
        client,
        cvideo_id,
        "my_cool_video_01.mp4",
        vid_a_bytes,
        sidecar={"title": "Cool Video 01", "hashtags": ["#shorts"]},
    )

    cfg = replace(
        base_cfg,
        drive=drive_cfg,
        direct_upload=DirectUploadConfig(
            enabled=True,
            drive_folder="CVideo",
            delete_after_upload=False,
            platforms=("youtube", "facebook"),
            max_uploads_per_run=1,
        ),
    )

    upload_calls: list[tuple[str, str]] = []

    def _fake_upload_partial(
        video_path: Path,
        metadata: object,
        uploader_cfg: object,
        platforms: list[str] | None = None,
        **kwargs: object,
    ) -> list[PlatformUploadResult]:
        assert platforms is not None and len(platforms) == 1
        plat = platforms[0]
        upload_calls.append((video_path.name, plat))
        if plat == "youtube":
            return [
                PlatformUploadResult(
                    platform="youtube",
                    clip_id=getattr(metadata, "clip_id"),
                    success=True,
                    dry_run=False,
                    remote_id="yt_vid_1",
                    remote_url="https://youtube.com/shorts/yt_vid_1",
                    status="uploaded",
                )
            ]
        return [
            PlatformUploadResult(
                platform="facebook",
                clip_id=getattr(metadata, "clip_id"),
                success=False,
                dry_run=False,
                status="api_error",
                error="Transient FB 500",
            )
        ]

    with (
        patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader),
        patch("clipforge.uploader.direct_upload.upload_to_platforms", side_effect=_fake_upload_partial),
    ):
        report_1 = run_direct_upload(cfg, drive_client=client)

        assert report_1.uploaded_count == 0
        assert report_1.partial_count == 1
        assert report_1.items[0].action == "partial"
        assert report_1.items[0].uploaded_platforms == ["youtube"]
        assert vid_a_id in svc.items  # File stays in CVideo

        # History persisted on Drive immediately
        store = DriveStateStore(client)
        hist_1 = store.pull_json("direct_upload_history.json")
        assert hist_1 is not None
        assert len(hist_1["records"]) == 1
        assert hist_1["records"][0]["status"] == "partial"
        assert hist_1["records"][0]["uploaded_platforms"] == ["youtube"]
        assert hist_1["records"][0]["platform_post_ids"] == {"youtube": "yt_vid_1"}

    # Run 2: Facebook succeeds -> retries ONLY Facebook (never duplicates YouTube!)
    upload_calls.clear()

    def _fake_upload_success(
        video_path: Path,
        metadata: object,
        uploader_cfg: object,
        platforms: list[str] | None = None,
        **kwargs: object,
    ) -> list[PlatformUploadResult]:
        assert platforms is not None and len(platforms) == 1
        plat = platforms[0]
        upload_calls.append((video_path.name, plat))
        return [
            PlatformUploadResult(
                platform=plat,
                clip_id=getattr(metadata, "clip_id"),
                success=True,
                dry_run=False,
                remote_id=f"{plat}_ok_1",
                remote_url=f"https://example.com/{plat}_ok_1",
                status="uploaded",
            )
        ]

    with (
        patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader),
        patch("clipforge.uploader.direct_upload.upload_to_platforms", side_effect=_fake_upload_success),
    ):
        report_2 = run_direct_upload(cfg, drive_client=client)

    assert upload_calls == [("my_cool_video_01.mp4", "facebook")]
    assert report_2.uploaded_count == 1
    assert report_2.items[0].status == "completed"
    assert report_2.items[0].uploaded_platforms == ["facebook", "youtube"]
    assert vid_a_id in svc.items  # delete_after_upload=False keeps file safely in CVideo

    # Run 3: Same file in CVideo AND renamed duplicate with identical MD5 -> BOTH skipped 100%!
    dup_id, _ = _seed_drive_video(
        svc,
        client,
        cvideo_id,
        "renamed_copy_of_cool_video.mp4",
        vid_a_bytes,
    )
    upload_calls.clear()
    with (
        patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader),
        patch("clipforge.uploader.direct_upload.upload_to_platforms", side_effect=_fake_upload_success),
    ):
        report_3 = run_direct_upload(cfg, drive_client=client)

    assert upload_calls == []
    assert report_3.skipped_count == 2
    assert report_3.processed_count == 0
    assert {it.drive_file_id for it in report_3.items} == {vid_a_id, dup_id}
    assert all(it.action == "skipped_duplicate" for it in report_3.items)

    # Run 4: New unique video with delete_after_upload=True -> uploads & deletes video + sidecar from Drive
    vid_b_id, sc_b_id = _seed_drive_video(
        svc,
        client,
        cvideo_id,
        "brand_new_video.mov",
        b"VIDEO_B_UNIQUE_BYTES_999",
        sidecar={"title": "Brand New"},
    )
    cfg_del = replace(cfg, direct_upload=replace(cfg.direct_upload, delete_after_upload=True))
    with (
        patch("clipforge.storage.gdrive.MediaIoBaseDownload", _FakeMediaDownloader),
        patch("clipforge.uploader.direct_upload.upload_to_platforms", side_effect=_fake_upload_success),
    ):
        report_4 = run_direct_upload(cfg_del, drive_client=client)

    assert report_4.uploaded_count == 1
    assert report_4.deleted_count == 1
    assert vid_b_id not in svc.items
    assert sc_b_id not in svc.items


def test_direct_upload_scheduler_cli_and_skip_clipping_pipeline(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    svc = _DirectUploadFakeDriveService()
    base_cfg = load_config(Path("config.json"))
    assert base_cfg.drive is not None and base_cfg.schedule is not None
    drive_cfg = replace(
        base_cfg.drive,
        credentials_file=tmp_path / "creds.json",
        token_file=tmp_path / "tok.json",
    )
    client = GoogleDriveClient(svc, drive_cfg)
    custom_folder_id = client.ensure_folder("CustomUploads")
    _seed_drive_video(svc, client, custom_folder_id, "ready_reel.mp4", b"REEL_DATA_123")

    cfg = replace(
        base_cfg,
        drive=drive_cfg,
        schedule=replace(base_cfg.schedule, state_file=tmp_path / "sched_state.json"),
        direct_upload=DirectUploadConfig(
            enabled=True,
            drive_folder="CustomUploads",
            skip_clipping_pipeline=True,
            platforms=("youtube",),
            max_uploads_per_run=1,
        ),
    )

    # 1. stage1-ingest cleanly no-ops when direct_upload.enabled and skip_clipping_pipeline are True
    s1 = run_stage1_ingest(
        cfg,
        now=datetime(2026, 12, 27, 6, 0, tzinfo=timezone.utc),
        force_window=True,
        upload_drive=False,
    )
    assert s1["executed"] is False
    assert s1["skipped"] is True
    assert s1["raw_clips_extracted"] == 0

    # 2. Scheduler run_next_upload_slot & run_daily_upload_batch integrate direct_upload seamlessly
    slot_dry = run_next_upload_slot(
        cfg,
        source="drive",
        drive_client=client,
        force_window=True,
        dry_run=True,
    )
    assert slot_dry.executed is True
    assert slot_dry.source_folder == "CustomUploads"
    assert slot_dry.direct_upload is not None
    assert slot_dry.direct_upload["dry_run"] is True

    batch_dry = run_daily_upload_batch(
        cfg,
        source="drive",
        drive_client=client,
        force_window=True,
        dry_run=True,
    )
    assert batch_dry.direct_upload is not None
    assert batch_dry.direct_upload["processed_count"] == 1

    # 3. CLI direct-upload subcommand executes cleanly
    cfg_path = tmp_path / "config.json"
    cfg_doc = json.loads(Path("config.json").read_text(encoding="utf-8"))
    cfg_doc["direct_upload"]["enabled"] = True
    cfg_doc["direct_upload"]["drive_folder"] = "CustomUploads"
    cfg_path.write_text(json.dumps(cfg_doc, indent=2), encoding="utf-8")

    with patch("clipforge.storage.gdrive.GoogleDriveClient.from_config", return_value=client):
        rc = cli_main(["--config", str(cfg_path), "direct-upload", "--dry-run", "--folder", "CustomUploads"])
    assert rc == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert cli_out["dry_run"] is True
    assert cli_out["drive_folder"] == "CustomUploads"
    assert cli_out["processed_count"] == 1


def test_config_schema_defaults_backward_compat_and_lazy_cli_imports(tmp_path: Path) -> None:
    # Public config.json defaults
    cfg = load_config(Path("config.json"))
    assert cfg.editor is not None
    assert cfg.editor.branding.logo_data_url == ""
    assert cfg.editor.branding.logo_path == ""
    assert cfg.editor.branding.logo_shape == "rounded"
    assert cfg.editor.branding.logo_size == 28
    assert cfg.editor.branding.show_logo_in_watermark is True
    assert cfg.editor.branding.show_logo_in_end_card is True
    assert cfg.direct_upload.enabled is False
    assert cfg.direct_upload.drive_folder == "CVideo"
    assert cfg.direct_upload.skip_clipping_pipeline is False
    assert cfg.direct_upload.delete_after_upload is False
    assert cfg.direct_upload.history_filename == "direct_upload_history.json"

    # Legacy config.json without new fields loads cleanly with defaults
    legacy_cfg_path = tmp_path / "legacy_config.json"
    legacy_cfg_path.write_text(json.dumps({"brand_name": "LegacyBrand", "channels": []}), encoding="utf-8")
    legacy = load_config(legacy_cfg_path)
    assert legacy.editor is not None
    assert legacy.editor.branding.logo_data_url == ""
    assert legacy.editor.branding.logo_shape == "rounded"
    assert legacy.direct_upload.enabled is False
    assert legacy.direct_upload.drive_folder == "CVideo"

    # Lazy import check: importing clipforge.cli must never eagerly import cv2 or mediapipe
    probe_code = (
        "import sys; import clipforge.cli; "
        "assert 'cv2' not in sys.modules, 'cv2 loaded eagerly'; "
        "assert 'mediapipe' not in sys.modules, 'mediapipe loaded eagerly'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
