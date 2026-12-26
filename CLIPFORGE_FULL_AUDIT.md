# ClipForge — Exhaustive End-to-End QA & Architectural Audit

- **Audit Date:** 2026-12-25
- **Scope:** Full-stack audit & live execution across Python backend (`clipforge/`), CLI (`python -m clipforge.cli`), GitHub Actions workflows (`.github/workflows/*.yml`), `web/` Companion UI (Studio, Manual, Analytics), `landing/` showcase site, and local runtime/system dependencies.
- **Policy:** Audit & test only — **zero production source files were modified**. All write/edit tests wrote only into isolated scratch paths outside the repository.
- **Baseline Unit Tests & Secret Scan:**
  - `.\.venv\Scripts\pytest.exe -v`: **84 passed in 53.69s** (mocked external APIs / local tests).
  - `.\.venv\Scripts\python.exe scripts/secret_scan.py`: **exit 0** (`ClipForge secret scan passed: 0 leaked secrets or forbidden credential files found.`).

---

## 1. System Health Scorecard

| Subsystem | Status | Key Finding |
| :--- | :---: | :--- |
| **Repo Config & `.gitignore` Hygiene** | **PARTIAL** | 84 unit tests & `secret_scan.py` pass, but untracked `reeeee/keys.txt` & `reeeee/` are not ignored in `.gitignore` or `secret_scan.py` (`BUG-13`), and Telegram vs Gmail alert config drifted (`BUG-10`). |
| **Dependencies & Headless GitHub Actions** | **FAIL** | All 8 YAML files are syntactically valid, but Ubuntu runners omit `libgl1`, `libglib2.0-0`, `libegl1`, `libgles2`, and `fonts-dejavu-core`; `upload-scheduler.yml` and `backlog-alert.yml` install zero apt packages despite eager `cv2`/`mediapipe` imports (`BUG-04`), and `DRIVE_MUSIC_FOLDER_ID` is unbound (`BUG-09`). |
| **Source Scanner (`yt-dlp` / RSS / Kick / PO Token)** | **PARTIAL** | All 8 YouTube RSS feeds (`0.70s`–`2.03s`), Kick v2 API (`xqc`, `adinross` HTTP 200), live download (`8.88s`), non-English filtering (`lang=es`), and PO-token warm server (`4.58s`–`6.97s`) pass; cold Deno PO-token server startup exceeded 15s (`17.47s`) twice before caching (`BUG-06`), and transient `WinError 10065` network errors are unhandled in RSS fetch. |
| **AI Scoring & Transcription (`faster-whisper` / LLM)** | **FAIL** | Default `config.json` (`whisper_model="base"`, `compute_type="int8"`) crashes on this 8 GB Windows host with `RuntimeError: mkl_malloc: failed to allocate memory` and hardcodes `int8`/`cpu_threads=2` ignoring config (`BUG-03`). LLM live scoring is **BLOCKED** (no API keys configured); heuristic fallback passes (`tiny` works in `24.42s`/90s). |
| **Editor Pipeline (Facecam, Subtitles, Branding, Music, FFmpeg)** | **FAIL** | When BlazeFace model is absent locally, `ensure_blazeface_model()` hangs `>120s–180s` against HuggingFace CDN `us.aws.cdn.hf.co` (12 A-records) without fallback to Haar (`BUG-02`). With local BlazeFace cached, `edit-clip` produces valid `1080x1920` 30fps `h264`/`aac` MP4s (all 4 variants + `noface` + `manual`), but music pool rotation drops missing MP3s (`BUG-07`), talking-head videos falsely trigger facecam (`BUG-14`), and 10s render takes `40.2s–44.4s` (~4.2x real-time). |
| **Cloud Edit Window (`run-edit-window`)** | **FAIL** | `run_edit_window(..., upload_drive=True)` deterministically crashes with `AttributeError: 'ClipCandidateRecord' object has no attribute 'metadata_file_id'` (`BUG-01`). |
| **Scheduler, Backlog Alerts & Campaigns** | **PARTIAL** | 50/50 `Cclips`+`Pclips` planning, `scheduler_state.json` no-double-upload persistence, 7-day aged backlog detection (`8.08d`), `campaigns-discover --dry-run`, `campaign-submissions`, and Policy Judge work; single-slot failure triggers premature `Pclips` overflow (`BUG-05`), `check-backlog` returns `rc=0` when unconfigured (`BUG-10`), and live Gmail/Drive calls are **BLOCKED**. |
| **Uploaders (YouTube / IG / FB / Custom API)** | **BLOCKED** | `--dry-run` passes cleanly; `upload-clip --platform youtube` crashes with unhandled `FileNotFoundError` traceback when secrets are missing (`BUG-11`). Live Google Drive, YouTube, Instagram, Facebook, Gmail SMTP, and LLM API calls are **BLOCKED** (missing credentials/tokens). |
| **Web Studio, Manual & Analytics UI (`web/`)** | **PARTIAL** | `oxlint` (0 errors/warnings), `tsc -b && vite build`, `npm audit` (0 vulns), `analytics-serve :8765` live sync, 9 panels, preview dragging, and `ClipDetailModal` pass; mobile `390px` header `Export` button overflows right (`x=421 > 390`), schema drops 3 config fields on round-trip, Schedule UI says Telegram instead of Gmail, and JS bundle is `898.15 kB` (`BUG-12`). |
| **Landing Page (`landing/`)** | **PASS** | `oxlint`, `tsc -b && vite build`, `npm audit`, 1440px & 390px overflow (`0px`), all 9 creator `.jpg` & 3 `.mp4` videos load with 0 console/page errors or HTTP >=400; minor copy drift (9 showcase creators vs 8 tracked in `config.json`). |

---

## 2. CRITICAL BLOCKERS (Breaks Core Pipeline or Uploads)

### BUG-01 — `run_edit_window(..., upload_drive=True)` Crashes with `AttributeError` on `metadata_file_id`
- **Severity & Subsystem:** `CRITICAL` — Scheduler / Daily 5 AM Cloud Edit Window
- **File & Line(s):** `clipforge/scheduler/manager.py:1289-1293` (references wrong attribute vs `clipforge/scanner/selector.py:43-44`)
- **Reproduction Command / Steps:**
  ```powershell
  .\.venv\Scripts\python.exe -u "<SCRATCH>\phase5_tail.py"
  ```
  (Calls `run_edit_window(cfg=cfg_p5, force_window=True, upload_drive=True, dry_run=False, drive_client=fake_drive)` with a valid `ClipCandidateRecord` returned by `select_top_clips_from_drive`).
- **Exact Raw Error / Output:**
  ```text
  CRASH REPRODUCED: AttributeError: 'ClipCandidateRecord' object has no attribute 'metadata_file_id'
  Traceback (most recent call last):
    File "<SCRATCH>\phase5_tail.py", line 39, in <module>
      run_edit_window(cfg=cfg_p5, force_window=True, upload_drive=True, dry_run=False, drive_client=fake_drive)
    File "<REPO>\clipforge\scheduler\manager.py", line 1290, in run_edit_window
      if clip_rec.metadata_file_id:
         ^^^^^^^^^^^^^^^^^^^^^^^^^
  AttributeError: 'ClipCandidateRecord' object has no attribute 'metadata_file_id'. Did you mean: 'drive_metadata_file_id'?
  ```
- **Root Cause Analysis:** `ClipCandidateRecord` defines `drive_file_id` and `drive_metadata_file_id` (`selector.py:43-44`), whereas `run_edit_window()` checks `clip_rec.metadata_file_id` (`manager.py:1289-1291`). Every non-dry-run Drive-backed `run-edit-window` job in `.github/workflows/edit-pipeline.yml` crashes before editing any clip.
- **Recommended Fix:** Replace `clip_rec.metadata_file_id` with `clip_rec.drive_metadata_file_id` in `clipforge/scheduler/manager.py:1289-1291` and add an integration test covering `run_edit_window(..., upload_drive=True)` with `drive_metadata_file_id` populated.

---

### BUG-02 — BlazeFace Model Fetch Hangs Indefinitely (`>180s`) & Lacks Detector Initialization Fallback
- **Severity & Subsystem:** `CRITICAL` — Editor / Facecam Model Resolution & Detector Fallback
- **File & Line(s):** `clipforge/editor/facecam.py:117-140`, `clipforge/editor/facecam.py:249-266`
- **Reproduction Command / Steps:**
  1. Run `edit-clip` using a config whose `facecam.model_path` resolves to an uncached directory when `us.aws.cdn.hf.co` stalls/throttles connections:
     ```powershell
     .\.venv\Scripts\python.exe -u -m clipforge.cli -v --config "<qa_config_without_cached_tflite>" edit-clip "<clip.mp4>" --output-dir "<out>"
     ```
  2. Call `_build_face_detector(FacecamConfig(model_path=Path(r"Z:\nonexistent_dir_12345\bad.tflite")))` (`task-301`).
- **Exact Raw Error / Output:**
  ```text
  # Reproduction 1 (task-335, hung >120s and in batch task-321 >180s before kill):
  2026-12-25 15:28:58,677 [INFO] clipforge.editor.facecam: Downloading MediaPipe BlazeFace model from https://huggingface.co/litert-community/MediaPipe-FaceDetector-BlazeFace-Short-Range/resolve/main/blaze_face_short_range.tflite...
  2026-12-25 15:28:58,685 [DEBUG] urllib3.connectionpool: Starting new HTTPS connection (1): huggingface.co:443
  2026-12-25 15:28:59,437 [DEBUG] urllib3.connectionpool: https://huggingface.co:443 "GET /litert-community/MediaPipe-FaceDetector-BlazeFace-Short-Range/resolve/main/blaze_face_short_range.tflite HTTP/1.1" 302 1096
  2026-12-25 15:28:59,453 [DEBUG] urllib3.connectionpool: Starting new HTTPS connection (1): us.aws.cdn.hf.co:443
  [Hung >120s with CPU 2.95s]

  # Reproduction 2 (task-301):
  broken model_path CRASH: FileNotFoundError [WinError 3] The system cannot find the path specified: 'Z:\\'
  ```
- **Root Cause Analysis:**
  1. `requests.get(url, timeout=25)` in `ensure_blazeface_model()` (`facecam.py:128`) applies the 25s timeout per connect/read socket attempt across all 12 DNS A-records of `us.aws.cdn.hf.co` before even attempting the mirror URL (`storage.googleapis.com`), allowing multi-minute stalls when CDN IPs drop packets.
  2. `_build_face_detector()` (`facecam.py:249-259`) neither falls back to repo-local `assets/models/blaze_face_short_range.tflite` when using external configs nor wraps `_MediaPipeTasksFaceDetector(...)` and `ensure_blazeface_model()` in `try/except` to degrade cleanly to `_OpenCVHaarFaceDetector()`.
- **Recommended Fix:** Enforce tight `(5, 10)` connect/read timeouts and an overall download deadline (or try Google Storage mirror first), check default repo `assets/models/blaze_face_short_range.tflite` fallback, and wrap MediaPipe init/model fetch in `try/except` falling back to `_OpenCVHaarFaceDetector`.

---

### BUG-03 — Default `whisper_model="base"` + Hardcoded `compute_type="int8"` Crashes with `mkl_malloc` OOM & Ignores Config
- **Severity & Subsystem:** `CRITICAL` — Moments Extractor & Subtitle Transcriber (`faster-whisper` / `ctranslate2`)
- **File & Line(s):** `clipforge/scanner/moment_extractor.py:374-380`, `clipforge/editor/subtitles.py:216-221`, `requirements.txt:10`
- **Reproduction Command / Steps:**
  Run `extract-moments` with default `config.json` (`"whisper_model": "base"`, `"whisper_compute_type": "int8"`) on the local 8 GB host (`FreeVirtualMemory ~1.28 GB`):
  ```powershell
  .\.venv\Scripts\python.exe -m clipforge.cli --config "<qa_config_with_default_base>" extract-moments "<chunk.mp4>" --video-id YJ6MBae2ODE --channel "MrBeast Gaming"
  ```
  Also run `WhisperModel("tiny").transcribe("temp/downloads/manual/jNQXAC9IVRw.mp4")` (`task-190`) to inspect PyAV compatibility in `.venv`.
- **Exact Raw Error / Output:**
  ```text
  # task-272 (default base model in CLI extract-moments):
    File "<REPO>\clipforge\scanner\moment_extractor.py", line 374, in transcribe_audio_with_words
      model = whisper_model or WhisperModel(
    File "<REPO>\.venv\Lib\site-packages\faster_whisper\transcribe.py", line 689, in __init__
      self.model = ctranslate2.models.Whisper(
  RuntimeError: mkl_malloc: failed to allocate memory

  # task-258 (base float32 during encode()):
    File "<REPO>\.venv\Lib\site-packages\faster_whisper\transcribe.py", line 1400, in encode
      return self.model.encode(features, to_cpu=to_cpu)
  RuntimeError: mkl_malloc: failed to allocate memory

  # task-190 (direct file path passed to faster-whisper with unpinned av==19.0.2):
    File "<REPO>\.venv\Lib\site-packages\faster_whisper\audio.py", line 46, in decode_audio
      with av.open(input_file, mode="r", metadata_errors="ignore") as container:
  TypeError: open() got an unexpected keyword argument 'metadata_errors'
  ```
- **Root Cause Analysis:**
  1. Both `transcribe_audio_with_words()` (`moment_extractor.py:374-380`) and `extract_words_for_clip()` (`subtitles.py:216-221`) hardcode `device="cpu"`, `compute_type="int8"`, `cpu_threads=2`, ignoring `moments_cfg.whisper_device`, `moments_cfg.whisper_compute_type`, and `moments_cfg.whisper_cpu_threads` exposed in `config.json` and the Web UI.
  2. Default `"whisper_model": "base"` exhausts commit memory when combined with eagerly imported MediaPipe/OpenCV/ONNX/librosa in the CLI process on 8 GB hosts and lacks any fallback to `"tiny"` on `RuntimeError`/`MemoryError`.
  3. Unpinned `faster-whisper>=1.1.0` (`1.2.1`) installed `av==19.0.2` in `.venv`, whose `av.open()` rejects `metadata_errors="ignore"` if any caller passes a path instead of a NumPy array.
- **Recommended Fix:** Pass configured `whisper_device`, `whisper_compute_type`, and `whisper_cpu_threads` into `WhisperModel(...)`, add automatic `mkl_malloc`/`MemoryError` fallback down to `"tiny"` (after `gc.collect()`), lazy-import heavy editor modules (`cv2`/`mediapipe`), and pin compatible `av`/`ctranslate2` bounds in `requirements.txt`.

---

### BUG-04 — GitHub Actions Ubuntu Workflows Missing `libGL` / `libEGL` / `ffmpeg` / Font Packages for Headless Linux
- **Severity & Subsystem:** `CRITICAL` — DevOps / GitHub Actions Runtime Compatibility
- **File & Line(s):**
  - `.github/workflows/edit-pipeline.yml:112-117`
  - `.github/workflows/manual-clip.yml:68-73`
  - `.github/workflows/ci.yml:40-48`
  - `.github/workflows/upload-scheduler.yml:118-122`
  - `.github/workflows/backlog-alert.yml:105-109`
  - `clipforge/cli.py:23`, `clipforge/editor/__init__.py:8-16`, `clipforge/editor/facecam.py:11-12`
- **Reproduction Command / Steps:**
  Inspect apt installation steps across all 5 Python workflows and MediaPipe (`mediapipe 1.3.0`) + OpenCV (`opencv-python 5.1.0.95`) Linux shared-library requirements (verified via `context7` MediaPipe docs + static AST audit):
  - `edit-pipeline.yml:114`, `manual-clip.yml:70`, `ci.yml:42` run only `sudo apt-get install -y --no-install-recommends ffmpeg`.
  - `upload-scheduler.yml:118-122` and `backlog-alert.yml:105-109` install zero apt packages.
  - Yet `clipforge/cli.py:23` unconditionally imports `from clipforge.editor import edit_clip, probe_video_info` -> `clipforge/editor/facecam.py:11-12` imports `cv2` (`opencv-python`) and `mediapipe` at module import time!
- **Exact Raw Error / Output:**
  On clean Ubuntu GitHub-hosted runners (`ubuntu-latest`):
  - `opencv-python` (non-headless wheel in `requirements.txt:18`) requires `libgl1` and `libglib2.0-0` for `import cv2` -> otherwise fails with `ImportError: libGL.so.1: cannot open shared object file: No such file or directory`.
  - MediaPipe Tasks (`FaceDetector.create_from_options`) requires `libegl1` and `libgles2` on Linux even when running CPU delegate (`--no-install-recommends ffmpeg` omits them).
  - `upload-scheduler.yml` executes `probe_video_info` (`clipforge/cli.py:761`, `clipforge/scheduler/manager.py:584`) during upload metadata/compliance probing, requiring `ffprobe` (`ffmpeg`).
  - `fonts-dejavu-core` (or `fontconfig`) is missing when `libass` falls back to default system fonts.
- **Root Cause Analysis:** Workflows omit Linux native graphics/font runtime libraries (`libgl1`, `libglib2.0-0`, `libegl1`, `libgles2`, `fonts-dejavu-core`) while `cli.py` eagerly imports `cv2` and `mediapipe` for every subcommand (even `upload-clip`, `schedule-slot`, and `check-backlog`). `requirements.txt` uses `opencv-python` instead of `opencv-python-headless`.
- **Recommended Fix:** Switch `requirements.txt:18` to `opencv-python-headless>=4.10.0`, lazy-import `clipforge.editor` inside the commands that edit/probe video, and install `ffmpeg libegl1 libgles2 libgl1 libglib2.0-0 fonts-dejavu-core` in `edit-pipeline.yml`, `manual-clip.yml`, `upload-scheduler.yml`, and `ci.yml`.

---

## 3. HIGH PRIORITY BUGS (Broken Features, API Errors, Workflow Gaps)

### BUG-05 — Single-Slot Upload Failure Prematurely Moves Overflow `Cclips/` into `Pclips/`
- **Severity & Subsystem:** `HIGH` — Upload Scheduler & Backlog Routing
- **File & Line(s):** `clipforge/scheduler/manager.py:900-908`
- **Reproduction Command / Steps:**
  Run `run_next_upload_slot()` when `daily_upload_cap=1` and 2 clips sit in `Cclips/` (`ov_c_1.mp4`, `ov_c_2.mp4`), with `upload_to_platforms` returning `success=False` (`task-390` Section 8):
  ```powershell
  .\.venv\Scripts\python.exe -u "<SCRATCH>\phase4b_and_5_audit.py"
  ```
- **Exact Raw Error / Output:**
  ```text
  Single-slot failed upload: reason=all_platforms_failed, uploads_after=0, overflow_moved=1
  ov_cclips left: ['ov_c_1.mp4'] ov_pclips: ['ov_c_2.mp4']
  ```
- **Root Cause Analysis:** Line `901` triggers overflow if `uploads_after >= cfg.schedule.daily_upload_cap or len(plan.scheduled) == 1`. When only 1 remaining slot is available and that upload fails (`uploads_after == 0`), `len(plan.scheduled) == 1` still evaluates `True`, draining remaining `Cclips/` into `Pclips/` prematurely.
- **Recommended Fix:** Gate overflow movement on `any_success and (uploads_after >= cfg.schedule.daily_upload_cap)` (or end of daily batch), never on `len(plan.scheduled) == 1` after a failed upload.

---

### BUG-06 — Cold-Start `bgutil` PO-Token HTTP Server Fails 15s Startup Timeout & Discards Stderr
- **Severity & Subsystem:** `HIGH` — Scanner / YouTube PO-Token Runtime
- **File & Line(s):** `clipforge/scanner/pot_provider.py:440-466`
- **Reproduction Command / Steps:**
  Invoke `prepare_pot_extractor_args()` with a cold Deno compilation cache (`task-144`), then warm (`task-170`, `task-190`):
  ```powershell
  .\.venv\Scripts\python.exe "<SCRATCH>\phase3_live_checks.py"
  ```
- **Exact Raw Error / Output:**
  ```text
  # task-144 (cold Deno cache):
  Managed bgutil PO token HTTP server did not become ready in time; falling back.
  Managed bgutil PO token HTTP server did not become ready in time; falling back.
  prepare_pot_extractor_args (17.47s): {'youtubepot-bgutilscript': {'server_home': ['<USERPROFILE>\\.cache\\clipforge\\bgutil-pot-provider\\v2.0.2\\server']}}

  # task-170 / task-190 (warm cache):
  /ping ready_at=4.5779999999999745 | ping_resp=(200, '{"server_uptime":4.4851066,"version":"2.0.2"}')
  call 1 in 6.97s -> {'youtubepot-bgutilhttp': {'base_url': ['http://127.0.0.1:4416']}, ...}
  ```
- **Root Cause Analysis:** `_start_managed_server_locked()` redirects `stdout`/`stderr` to `subprocess.DEVNULL` (`445-446`) and waits only `15.0s` (`454`). On cold Deno caches (every fresh GitHub Actions runner), first-time TypeScript compilation exceeds 15s, wastes 15s+ per retry, and drops into slower one-shot script mode.
- **Recommended Fix:** Pre-warm `deno cache src/main.ts` during bootstrap (`ensure_bgutil_server_dir`), increase cold-start wait window to 30–35s (with process exit/stderr capture on failure), and avoid retrying server spawn on every call within the same cooldown window after failure.

---

### BUG-07 — Music Pool Rotation Selects Unpopulated Track Filenames & Silently Drops Audio
- **Severity & Subsystem:** `HIGH` — Editor / Background Music Mixer
- **File & Line(s):** `clipforge/editor/music.py:173-248`
- **Reproduction Command / Steps:**
  Place only `turbo_arena_rush.mp3` (`track_01`) inside `music_dir`, keep default 6 tracks enabled from `config.json`, and run two `edit-clip --music-mode auto_pool` passes sequentially (`v3` then `v4` in `task-354` / `task-390`):
  ```powershell
  .\.venv\Scripts\python.exe -m clipforge.cli --config "<qa_cfg>" edit-clip "<clip.mp4>" --music-mode auto_pool --music-volume-mode manual --music-volume 0.28 --output-dir "<out>"
  ```
- **Exact Raw Error / Output:**
  ```text
  # First run (v3):
  v3_leftsplit_3d_music_auto/...: music_track={'id': 'track_01', 'title': 'Turbo Arena Rush', 'filename': 'turbo_arena_rush.mp3', ...} music_vol_mode=auto
  # Second run (v4):
  v4_round_box_noend_music_man/...: music_track=None music_vol_mode=None
  ```
- **Root Cause Analysis:** `select_music_track()` ranks all 6 enabled metadata tracks in `config.json` and immediately writes the winner (`track_02: neon_pixel_drift.mp3` on run 2) to `music_history.json` **before** checking if the audio file exists locally or on Drive. `resolve_music_file()` then returns `None`, silently producing a musicless video even when `turbo_arena_rush.mp3` is available on disk.
- **Recommended Fix:** Filter or fall back across candidate tracks whose `filename` resolves via `_find_local_music_file()` / Drive `Music/` before committing selection to `music_history.json`.

---

### BUG-08 — `clipforge manual` CLI Cannot Re-Enable Music, Override Whisper Model, or Set Privacy Status
- **Severity & Subsystem:** `HIGH` — Manual Mode CLI (`clipforge/cli.py` & `clipforge/manual.py`)
- **File & Line(s):** `clipforge/cli.py:371-375`, `clipforge/manual.py:441-454`, `clipforge/manual.py:674-682`, `config.json:268`
- **Reproduction Command / Steps:**
  Inspect `clipforge manual --help` and `cli.py:371-375`, plus `config.json:268` (`"youtube_privacy_status": "public"`).
- **Exact Raw Error / Output:**
  ```python
  # clipforge/cli.py:371-375
  manual_parser.add_argument(
      "--no-music",
      action="store_true",
      default=True,
      help="Strictly disable background music mixing (default: true in manual mode)",
  )
  ```
  There is no `--music` / `--no-no-music` option (unlike `BooleanOptionalAction` on `--upload-drive` / `--auto-upload`), no `--whisper-model` argument, and `merge_manual_style_overrides()` (`manual.py:441-454`) only merges `editor` / `brand_name`, leaving `uploader.youtube_privacy_status` locked to `"public"` when `--auto-upload` runs.
- **Root Cause Analysis:** `--no-music` used `action="store_true", default=True` instead of `argparse.BooleanOptionalAction`, permanently pinning `no_music=True` from CLI, and `manual` omits `--whisper-model` and `uploader.youtube_privacy_status` override handling.
- **Recommended Fix:** Use `argparse.BooleanOptionalAction` (`default=True`) for `--no-music`, add `--whisper-model` and `--privacy-status {public,unlisted,private}` options (and allow `uploader.youtube_privacy_status` in `merge_manual_style_overrides()`).

---

### BUG-09 — GitHub Actions Workflows Omit `DRIVE_MUSIC_FOLDER_ID` & Lose State/Submissions on Cache/Failures
- **Severity & Subsystem:** `HIGH` — DevOps / GitHub Actions Secret Bindings & Persistence
- **File & Line(s):**
  - `.github/workflows/edit-pipeline.yml:140-169`
  - `.github/workflows/upload-scheduler.yml:124-198`
  - `.github/workflows/manual-clip.yml:106-191`
  - `clipforge/config.py:710`, `clipforge/config.py:910-911`, `.env.example:42`
- **Reproduction Command / Steps:** Cross-reference env vars read by `clipforge/config.py` against all `env:` blocks in `.github/workflows/*.yml`.
- **Exact Raw Error / Output:**
  - `DRIVE_MUSIC_FOLDER_ID` (`clipforge/config.py:710`, `.env.example:42`) is **never** passed in `edit-pipeline.yml`, `upload-scheduler.yml`, or `manual-clip.yml`.
  - `YT_USE_PO_TOKEN`, `YT_POT_SERVER_URL`, `GMAIL_SMTP_HOST`, `GMAIL_SMTP_PORT` are absent from workflow `env:` blocks.
  - `upload-scheduler.yml:124-130` caches only `temp/scheduler_state.json` via `actions/cache@v4` (post-job save fails when a workflow errors/cancels, creating double-upload risk; `temp/campaign_submissions.json` is never persisted).
  - `edit-pipeline.yml` never persists `temp/clip_history.json` or `temp/music_history.json` across daily runs (only Drive folder dedup saves partial metadata).
- **Root Cause Analysis:** New features (Drive Music folder ID, campaign submissions tracking, clip/music history, PO-token overrides) were added to Python `config.py` without updating the workflow `env:` and persistence steps.
- **Recommended Fix:** Bind `DRIVE_MUSIC_FOLDER_ID`, `YT_USE_PO_TOKEN`, `YT_POT_SERVER_URL` in the workflows, and store `clip_history.json`, `music_history.json`, `scheduler_state.json`, and `campaign_submissions.json` on Drive (or explicit always-run upload/branch persistence) instead of brittle `actions/cache`.

---

### BUG-10 — Backlog Alert Drift (`Telegram` in Spec/UI vs `Gmail` in Code) & `check-backlog` Exits `0` When Unconfigured
- **Severity & Subsystem:** `HIGH` — Alerts & Spec/UI Consistency
- **File & Line(s):**
  - `GEMINI.md` Decision #7 (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`)
  - `web/src/components/panels/SchedulePanel.tsx:218` (`hint="Telegram Bot alert after N days."`)
  - `clipforge/scheduler/alerts.py:1-192`, `clipforge/config.py:906-912`, `clipforge/cli.py:870-888`
- **Reproduction Command / Steps:**
  1. Navigate to `Schedule` tab in Web Studio (`task-471`) -> reads `"Telegram Bot alert after N days."`.
  2. Run `check-backlog` without Gmail credentials on an 8-day aged `Pclips/` backlog (`task-390`):
     ```powershell
     .\.venv\Scripts\python.exe -m clipforge.cli --config "<qa_p5_config>" check-backlog --source local --pclips-dir "<pdir>"
     ```
- **Exact Raw Error / Output:**
  ```text
  # Playwright UI (task-471):
  Schedule panel mentions Telegram=true, Gmail=false

  # CLI check-backlog LIVE (no creds) rc=0 (task-390):
  "alert_result": {
    "sent": false,
    "dry_run": false,
    "aged_count": 2,
    "status": "unconfigured",
    "recipient": null,
    "error": "GMAIL_ALERT_EMAIL and GMAIL_APP_PASSWORD must be set in .env."
  }
  ```
- **Root Cause Analysis:** Project specification (`GEMINI.md`) and Studio UI (`SchedulePanel.tsx:218`) still promise Telegram Bot alerts (and `.env` carries empty `TELEGRAM_*` vars), whereas backend & `backlog-alert.yml` switched to Gmail SMTP SSL. Additionally, `cli.py:888` unconditionally returns `0` from `check-backlog` even when `alert_res.status in {"unconfigured", "failed"}`, hiding alert delivery failures in GitHub Actions.
- **Recommended Fix:** Align UI (`SchedulePanel.tsx:218`) and `GEMINI.md`/`.env` on Gmail SMTP (or add optional Telegram transport in `alerts.py`), and return non-zero exit code when `aged` items exist and live alert delivery fails (`not dry_run and not alert_res.sent`).

---

## 4. MEDIUM / LOW ISSUES (Warnings, Edge Cases, UI/UX Glitches, Dead Code)

### BUG-11 — `upload-clip --platform youtube` Crashes with Unhandled Traceback on Missing Secrets
- **Severity & Subsystem:** `MEDIUM` — Uploader CLI Error Consistency
- **File & Line(s):** `clipforge/cli.py:801-824`, `clipforge/uploader/youtube.py:50`
- **Reproduction Command / Steps:**
  ```powershell
  .\.venv\Scripts\python.exe -m clipforge.cli --config "<qa_p5_config>" upload-clip "<edited.mp4>" --platform youtube
  ```
- **Exact Raw Error / Output:**
  ```text
  File "<REPO>\clipforge\uploader\youtube.py", line 50, in load_youtube_credentials
    raise FileNotFoundError(
  FileNotFoundError: YouTube OAuth client secrets file not found: ...\credentials.json. Set YOUTUBE_CLIENT_SECRETS_FILE in .env.
  ```
  (By contrast, `--platform instagram` and `--platform facebook` return clean JSON `[{"status": "missing_credentials", ...}]` in `task-419`).
- **Root Cause Analysis:** `dispatcher.py` / `youtube.py` raises `FileNotFoundError` cleanly, which `manual.py:683` catches into `PlatformUploadResult`, whereas `cli.py:801` lets it escape uncaught for `upload-clip`.
- **Recommended Fix:** Catch `FileNotFoundError`/`RuntimeError` in `dispatcher.upload_to_platforms` (or `cli.py` `upload-clip`) for YouTube so all platforms emit consistent `PlatformUploadResult` JSON errors.

---

### BUG-12 — Web Studio Mobile `390px` Header Overflow, Config Round-Trip Field Omissions & Large Bundle Warning
- **Severity & Subsystem:** `MEDIUM` — Web Companion UI (`web/`)
- **File & Line(s):**
  - `web/src/App.tsx:488-544` (Mobile header flex row overflow)
  - `web/src/utils/configSchema.ts:1223-1228`, `1265-1298`, `1349-1388`
  - `web/package.json` / Vite build chunking
- **Reproduction Command / Steps:**
  Open `http://127.0.0.1:5173/` at `390x844` in Chromium (`task-471`, `phase6_dom_check.mjs`); paste repo `config.json` into `JSON Inspector`; run `npm run build` in `web/` (`task-399`).
- **Exact Raw Error / Output:**
  ```text
  # Mobile 390x844 bounding-box audit (phase6_dom_check.mjs):
  Mobile 390px header check: {"hdrRight":378,"overflowKids":[{"tag":"DIV","text":"Export","tid":null,"left":260,"right":421},{"tag":"BUTTON","text":"Export","tid":"export-config-btn","left":340,"right":421}]}

  # JSON Inspector round-trip (task-471):
  omitted by UI schema: [ 'drive.music_folder_name', 'editor.music.history_file', 'campaigns.submissions_file' ]

  # Vite build warning (task-399):
  dist/assets/index-EChf6Tkb.js   898.15 kB │ gzip: 238.50 kB
  (!) Some chunks are larger than 500 kB after minification.
  ```
- **Root Cause Analysis:** On `< 640px` (`390px`) viewports, brand logo + 3-mode switcher + theme/Import/Export sit in a single horizontal header row, pushing `Export` (`export-config-btn`) `43px` past the header (`left=340, right=421 > 390`). Meanwhile `configSchema.ts` preserves/exports `editor.music.drive_music_folder_name` only and silently drops `drive.music_folder_name`, `editor.music.history_file`, and `campaigns.submissions_file` on round-trip, and `web/` eagerly bundles Studio, Manual, Analytics, and Recharts/Framer Motion into one `898 kB` JS chunk.
- **Recommended Fix:** Stack or compact the header controls below `sm:` (e.g., move Import/Export or mode pills cleanly within `390px`), preserve optional `history_file`/`submissions_file`/`music_folder_name` keys in `configSchema.ts`, and lazy-load `ManualView` & `AnalyticsDashboard` via `React.lazy`.

---

### BUG-13 — Security/Repo Hygiene Gap (`reeeee/keys.txt`) & Landing Creator Count Drift
- **Severity & Subsystem:** `MEDIUM` — Security Hygiene & Marketing Consistency
- **File & Line(s):**
  - `.gitignore:1-80`, `scripts/secret_scan.py:25-60`, untracked `reeeee/keys.txt` & `reeeee/SETUP_README.md`
  - `landing/src/data/clipforgeLandingData.ts:86-177` vs `config.json:3-52`
- **Reproduction Command / Steps:**
  Run `git status --short` (`?? reeeee/`), inspect `.gitignore`, and compare `SOURCE_CREATORS` in `landing/` with `channels` in `config.json`.
- **Exact Raw Error / Output:**
  `git status --short` reports `?? reeeee/` containing `keys.txt` (9,153 bytes) and `SETUP_README.md` (15,856 bytes). Neither `reeeee/` nor `*keys.txt` is matched by `.gitignore` or `secret_scan.py`'s `FORBIDDEN_FILE_PATTERNS`. On `landing/`, `SOURCE_CREATORS` displays **9** creators (adds `Techno Gamerz`, `Total Gaming`; omits `Skibidi Toilet`), whereas `config.json` & `web/` Studio track **8** creators (plus note `landing/` off-screen duplicated `<img loading="lazy">` marquee elements show `naturalWidth === 0` in Playwright until scrolled horizontally).
- **Root Cause Analysis:** Local setup notes directory `reeeee/` was left unignored in the repo root, and `landing/` creator showcase was never synced after `Skibidi Toilet` replaced other sample creators in `config.json`.
- **Recommended Fix:** Add `reeeee/` and `*keys.txt` to `.gitignore` and `scripts/secret_scan.py`, and align `landing/src/data/clipforgeLandingData.ts` with `config.json`'s 8 creators.

---

### BUG-14 — Redundant Pre-Dedup Audio/Whisper Processing & Talking-Head False Facecam Trigger
- **Severity & Subsystem:** `MEDIUM` — Pipeline Efficiency & Facecam Heuristic Accuracy
- **File & Line(s):** `clipforge/scanner/moment_extractor.py:949-1035`, `clipforge/editor/facecam.py:442-493`
- **Reproduction Command / Steps:**
  1. Run `extract-moments` twice on the same `chunk0` (`task-316`).
  2. Run `clipforge manual` on `jNQXAC9IVRw` ("Me at the zoo", a single-person full-frame vlog) with `--config-override '{"facecam":{"layout":"bottom_half"}}'` (`task-354`).
- **Exact Raw Error / Output:**
  ```text
  # task-316 (chunk0 already in clip_history.json):
  Duration: 37s -> Full WAV extract + Whisper tiny + heuristic scoring executed BEFORE:
  Skipping duplicate clip for video_id=YJ6MBae2ODE [0.00s-40.59s] (overlap >= 50% with existing clip history).
  Skipping duplicate clip for video_id=YJ6MBae2ODE [50.35s-89.98s] (overlap >= 50% with existing clip history).

  # task-354 (jNQXAC9IVRw full-frame vlog):
  "facecam_detected": true, "facecam_layout": "bottom_half"
  ```
- **Root Cause Analysis:**
  1. `extract_best_moments()` only checks `is_duplicate_clip()` at line `1011` (after WAV extraction, librosa FFT, Whisper transcription, and LLM scoring); for single-chunk or already-covered time ranges, 100% of compute is wasted.
  2. `detect_facecam_region()` only checks stationarity (`max(std_x, std_y) <= 0.16`) without verifying facecam aspect/corner/screen-inset bounds or box-size ratio, so centered talking heads trigger split-screen facecam mode.
- **Recommended Fix:** Short-circuit before Whisper/librosa when existing `clip_history.json` entries already cover a source chunk (`chunk_offset..chunk_offset+dur`), and constrain facecam detection to likely webcam corner/inset sizes or face-to-frame ratios unless split mode explicitly forces it.

---

### BUG-15 — Duplicate Constant Definition & Transient RSS Network Error Handling
- **Severity & Subsystem:** `LOW` — Scanner Maintainability & Network Resilience
- **File & Line(s):** `clipforge/scanner/moment_extractor.py:50,63,76,90,108` (`DEFAULT_FREELM_TIMEOUT_SECONDS = 90` defined 5 times); `clipforge/scanner/youtube_scanner.py:242` (`fetch_channel_rss`)
- **Reproduction Command / Steps:** Search `DEFAULT_FREELM_TIMEOUT_SECONDS` in `moment_extractor.py`; observe `task-225` transient `requests.exceptions.ConnectionError: [WinError 10065] A socket operation was attempted to an unreachable host` when fetching RSS.
- **Exact Raw Error / Output:** Exact 5 duplicate definitions at lines `50, 63, 76, 90, 108` in `moment_extractor.py`; `fetch_channel_rss` fails immediately on transient socket glitch (`task-225`) with no retry/backoff (though `scan_channels_sequentially` catches per-channel errors).
- **Recommended Fix:** Remove the 4 duplicate constants in `moment_extractor.py` and add a lightweight 2-attempt backoff retry in `fetch_channel_rss()`.

---

## 5. PERFORMANCE & 100-CLIP SCALING BOTTLENECKS

### Observed Benchmarks (Real Hardware Run on 8-Core/8 GB Host, Python 3.12 CPU)

| Stage / Operation | Sample Workload | Observed Time | Observed Size / Notes |
| :--- | :--- | :---: | :--- |
| **YouTube RSS Scan** | All 8 channels (5 entries each) | **0.70s – 2.03s / channel** | 0 YT Data API quota used |
| **PO-Token Runtime Startup** | Cold Deno cache vs Warm cache | **17.47s** cold (failed 15s wait ×2) / **4.58s–6.97s** warm | Starts `deno` HTTP server on `:4416` |
| **Video Download (`yt-dlp`)** | `jNQXAC9IVRw` (19.06s, `320x240`) | **8.88s** | `744,413 B` (`0.74 MB`) |
| **Chunking (`split_into_chunks`)** | 180s slice (`104.12 MB`, `1080p60` AV1) -> 2×90s chunks | **0.70s** | Stream copy (`-c copy`) |
| **Audio Extraction (`extract_audio_wav`)** | 90.02s 1080p60 chunk | **0.34s** | 16 kHz mono WAV (~`2.88 MB`) |
| **Audio Energy (`librosa` RMS + onset)** | 90.02s WAV | **2.95s** | Found 2 peaks (`z >= 0.5`) |
| **`faster-whisper` (`tiny`, `int8`)** | Model load + 90.02s transcribe | **1.12s** load + **24.42s** trans (~0.27x RT) | VAD cut `5.34s`; 42 segments |
| **Sub-Clip Cut (`cut_clip_ffmpeg`)** | 2×40s clips (`reencode=true`, `1080p60` AV1 -> `x264`) | **~120s** (~**60s / clip**) | Total `extract-moments` took **2m29s (149s)** for 90s chunk |
| **Facecam Scan + `edit-clip` (No-Face)** | `8.32s` 1080p30 clip | **~33s** | Outputs `9.90s` (`1080x1920`, `30fps`) |
| **Facecam Scan + `edit-clip` Matrix (4 variants)** | `10.0s` 1080p60 clip (`round`, `top_half+glassmorphism`, `left_split+3d+music`, `round+noendcard`) | **40.19s – 44.42s / 10s clip** (~**4.2x real-time**) | `11.14 MB – 15.31 MB` / 10s (`~1.1–1.5 MB/s`) |
| **Full `manual` End-to-End** | `jNQXAC9IVRw` (`19s` -> `15.73s` edited w/ `Cinzel` + vignette + end card) | **60.52s** | `8.24 MB` |

### Extrapolation to Long Streams (3 Hours) & 100-Clip Batch on GitHub Actions

1. **FFmpeg Filter Ordering Bottleneck (`pipeline.py:401`):**
   `fps=30` is placed **after** `build_facecam_filter_graph`, `ass`, `overlay`, `alphamerge`, and `gblur` (`pipeline.py:401`). For `60fps` VODs (`YJ6MBae2ODE.mp4` is 1080p60 AV1), FFmpeg executes expensive per-frame `gblur`, `alphamerge`, `libass`, and alpha overlays at **60 fps** before discarding half the frames at the end. Moving `fps=30` to the start of the graph cuts render work ~50% on 60fps sources.
2. **Double Re-Encoding (`cut_clip_ffmpeg` + `edit_clip`):**
   `config.json:99` enables `"reencode_clips": true`, spending **~60s per 40s clip** decoding AV1/VP9 to H.264 during Phase 2 extraction only for Phase 3 (`edit-clip`) to decode and re-encode again. At 100×45s clips:
   - Phase 2 cutting alone ≈ `100 × 60s = 6,000s` (**100 minutes**, already breaching `edit-pipeline.yml`'s `timeout-minutes: 90`).
   - Phase 3 editing at ~4.2x real-time (`~180s` per 45s clip) ≈ `100 × 180s = 18,000s` (**5.0 hours**), breaching `edit-pipeline.yml`'s 90-minute timeout (`BUG`) and coming close to GitHub Actions' 6-hour hard runner termination (`360 min`) BEFORE download/chunking/transcription!
3. **Transcription + AI Sequential Bottleneck (3-Hour Stream = 3×1h chunks):**
   - `faster-whisper` `tiny` measured `~0.27x RT` (`24.4s` for `90s`); a 3-hour stream (`10,800s`) takes **~48 minutes** with `tiny` (or `~95+ minutes` / OOM risk on `base`), plus sequential 8-channel processing (`run_edit_window` processes all channels + chunks linearly in one runner).
4. **Disk Exhaustion Risk on GitHub Actions (~14 GB Free Space):**
   - A single 42.5-min 1080p60 VOD (`temp/downloads/UCIPPMRA040LQr5QPyJEbmXA/YJ6MBae2ODE.mp4`) is **1.31 GB** (`1.85 GB/hr`). Stream-copied 1h chunks double that to **~2.6 GB/hr** (`+` raw clips + edited `~50 MB` clips). Across 8 channels of 1h–3h streams without per-video cleanup (`run_edit_window` never deletes downloaded source VODs or `chunks/` after extraction), temp disk usage easily reaches **15–30+ GB**, failing with `No space left on device` on GitHub Actions.

---

## 6. UNTESTED / BLOCKED ITEMS

Every external authenticated API was **BLOCKED / UNTESTED** live because `.env` has empty values and credential JSON/cookie files do not exist locally (`credentials.json`, `token.json`, `youtube_token.json`, `cookies.txt` all absent):

| Item | Status | Exact Missing Credential / Input Needed |
| :--- | :---: | :--- |
| **Google Drive API (`drive-init`, `Aclips/`, `Cclips/`, `Pclips/`, `Music/`)** | **BLOCKED / UNTESTED** | `credentials.json` (OAuth client secret or service account JSON), `token.json`, and `DRIVE_ACLIPS_FOLDER_ID` / `DRIVE_CCLIPS_FOLDER_ID` / `DRIVE_PCLIPS_FOLDER_ID` / `DRIVE_MUSIC_FOLDER_ID`. |
| **YouTube Data API (`youtube.upload`, Analytics live sync)** | **BLOCKED / UNTESTED** | `credentials.json` / `YOUTUBE_CLIENT_SECRETS_FILE` + authorized OAuth `token.json` / `youtube_token.json`. |
| **Gmail SMTP Live Alert Delivery** | **BLOCKED / UNTESTED** | Non-empty `GMAIL_ALERT_EMAIL`, `GMAIL_APP_PASSWORD`, and `GMAIL_ALERT_TO` in `.env` (TLS 1.3 handshake to `smtp.gmail.com:465` passed). |
| **Meta Graph API (Instagram Reels & Facebook Reels Publish + Insights)** | **BLOCKED / UNTESTED** | `INSTAGRAM_ACCESS_TOKEN`, `INSTAGRAM_IG_USER_ID`, `FACEBOOK_ACCESS_TOKEN`, `FACEBOOK_PAGE_ID`, and `PUBLIC_VIDEO_BASE_URL` (TLS 1.3 to `graph.facebook.com:443` passed). |
| **LLM / AI Providers (`FreeLLM`, `Gemini`, `OpenAI`, `Groq`, `OpenRouter`, etc.)** | **BLOCKED / UNTESTED** | Non-empty `GEMINI_API_KEY` / `OPENAI_API_KEY` / `GROQ_API_KEY` / `FREELLM_API_KEY` + `FREELLM_BASE_URL` (heuristic fallback verified; LLM HTTP responses untested). |
| **Telegram Bot API Alerts** | **BLOCKED / NOT IMPLEMENTED** | Missing `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID`, AND no Telegram sender code exists in `clipforge/scheduler/alerts.py` (Gmail SMTP only). |
| **Authenticated `yt-dlp` Cookie Bot-Check / Age-Gate Bypass** | **BLOCKED / UNTESTED** | Valid exported Netscape `cookies.txt` (non-mutating temp copy + error classification tested cleanly with dummy cookie file). |
| **Live GitHub Actions Runner Execution (Headless Linux)** | **BLOCKED / UNTESTED** | No Linux VM/WSL distro installed locally; Linux shared library gaps verified via workflow YAML + MediaPipe/OpenCV package audits. |
| **Custom Platform Connectors & Live Campaign Discovery Feed** | **BLOCKED / UNTESTED** | Live external endpoint URL + API keys (tested with `--dry-run` Whop/Vyro fixtures + unit tests). |

---

## 7. READY-FOR-FIX ROADMAP

Recommended execution batches so a single follow-up prompt can fix everything safely without regressions:

1. **Batch 1 — Immediate Pipeline & Crash Fixes (`BUG-01`, `BUG-02`, `BUG-03`, `BUG-05`, `BUG-07`):**
   - Fix `clip_rec.drive_metadata_file_id` in `clipforge/scheduler/manager.py:1290`.
   - Fix `ensure_blazeface_model()` timeout/deadline & repo-fallback path + `_build_face_detector()` fallback to `_OpenCVHaarFaceDetector` in `clipforge/editor/facecam.py`.
   - Wire configured `whisper_device`, `whisper_compute_type`, `whisper_cpu_threads` into `moment_extractor.py:374` and `subtitles.py:216`; add OOM fallback (`base` -> `tiny`); pin `av` / switch `opencv-python` -> `opencv-python-headless` in `requirements.txt`.
   - Fix `manager.py:901` premature overflow condition (`any_success and uploads_after >= cap`).
   - Update `music.py` `select_music_track()` to only pick & record tracks whose file resolves on disk/Drive.
2. **Batch 2 — Headless GitHub Actions & Runtime Performance (`BUG-04`, `BUG-06`, `BUG-09`, `BUG-14`):**
   - Add `ffmpeg libegl1 libgles2 libgl1 libglib2.0-0 fonts-dejavu-core` apt step across workflows (`edit-pipeline.yml`, `manual-clip.yml`, `upload-scheduler.yml`, `ci.yml`) and lazy-import `clipforge.editor` in `cli.py`.
   - Bind `DRIVE_MUSIC_FOLDER_ID`, `YT_USE_PO_TOKEN`, `YT_POT_SERVER_URL`, `GMAIL_SMTP_HOST`, `GMAIL_SMTP_PORT` in workflow `env:` blocks, pre-cache Deno `main.ts` in `pot_provider.py`, persist state/history JSONs cleanly, and delete processed source/chunk `.mp4`s inside `run_edit_window` after extracting clips to stay well under GitHub Actions' 14 GB disk limit.
   - Move `fps={fps}` before heavy per-frame facecam/overlay filters in `pipeline.py`, skip duplicate chunks before running Whisper/librosa in `moment_extractor.py`, and consider `-c copy` for raw sub-clip extraction where keyframe precision permits.
3. **Batch 3 — CLI Parity, Alert Alignment & UI Fixes (`BUG-08`, `BUG-10`, `BUG-11`, `BUG-12`, `BUG-13`, `BUG-15`):**
   - Fix `clipforge manual` CLI `--no-music` (`BooleanOptionalAction`), add `--whisper-model` & `--privacy-status` overrides, catch missing YouTube secrets into structured `PlatformUploadResult`, and return non-zero from `check-backlog` when live alerts fail/unconfigured.
   - Update `SchedulePanel.tsx:218` hint (`Gmail` vs `Telegram`), fix mobile `390px` header overflow in `web/src/App.tsx`, preserve omitted schema keys in `web/src/utils/configSchema.ts`, code-split `ManualView`/`AnalyticsDashboard` in Vite, add `reeeee/` + `*keys.txt` to `.gitignore` + `secret_scan.py`, align `landing/` creator showcase count, and clean up duplicate `DEFAULT_FREELM_TIMEOUT_SECONDS` constants.
