# Local PC 1-Click Setup & Windows Installer Guide

ClipForge ships with a cross-platform 1-click installer, an interactive boot launcher (with direct `--studio` desktop mode), a secret-safe System Doctor, and a Windows Inno Setup wizard (`ClipForge-Setup.exe`).

---

## Prerequisites

- **Python 3.12+** (`python --version` / `python3.12 --version`)
- **Node.js 20+ LTS & npm** (`node --version`)
- **FFmpeg & `ffprobe`** (on Windows, `install.bat` offers automatic `winget install Gyan.FFmpeg` if missing; on macOS/Linux, `install.sh` offers `brew` / `apt-get`)
- **Git** (optional for running locally; required for `[4] Update ClipForge`)

---

## 1. Quick Start (1-Click Scripts)

### Windows
1. Double-click **`install.bat`** (or run `install.bat` in Command Prompt / PowerShell).
   - Verifies Python 3.12+, Node.js, Git, and FFmpeg/`ffprobe` (offering `winget` install for FFmpeg if missing).
   - Creates/reuses `.venv`, upgrades `pip`, installs `requirements.txt` and `clipforge` (`pip install -e .`).
   - Installs `web/` npm dependencies.
   - Copies `.env.example` to `.env` **only if `.env` does not already exist** (existing secrets are never overwritten).
   - Runs **System Doctor** and displays **Ready to launch!**
2. Double-click **`ClipForge.bat`** (or run `ClipForge.bat --studio` to jump straight into the Web Studio).

### macOS & Linux
```bash
chmod +x install.sh start_clipforge.sh
./install.sh
./start_clipforge.sh
```
Pass `--studio` (`./start_clipforge.sh --studio`) to launch the Web Studio and Local API directly without the menu.

---

## 2. Boot Launcher Menu (`ClipForge.bat` / `start_clipforge.sh`)

If `.venv` or `web/node_modules` is missing when you open the launcher, it automatically runs `install.bat` / `install.sh`.

| Option | Flag | What It Does |
|---|---|---|
| `[1] Launch ClipForge Web Studio + Local API` | `--studio` | Starts the local API bridge (`http://127.0.0.1:8765`) and Web Studio (`http://127.0.0.1:5173`), waits until both are ready, opens your browser automatically, and cleanly terminates child processes on exit (`Ctrl+C`). |
| `[2] Run Manual / Pipeline CLI` | `--cli` | Runs a quick `clipforge manual` / CLI command or opens an activated `.venv` shell. |
| `[3] Run System Doctor` | `--doctor` | Runs all environment and config health checks. |
| `[4] Update ClipForge` | `--update` | Checks `git status --porcelain` (aborts safely if you have uncommitted edits), pulls `origin/main` (`--ff-only`), syncs Python + `web/` dependencies, and runs System Doctor. |

---

## 3. System Doctor (`clipforge doctor`)

Run System Doctor anytime from your activated `.venv` or standalone before setup:

```bash
clipforge doctor
# or without editable install:
python scripts/local_doctor.py
```

Useful flags:
- `--json`: Outputs machine-readable JSON diagnostics.
- `--strict`: Exits non-zero on warnings (`WARN`) as well as failures (`FAIL`).
- `--no-color`: Disables ANSI terminal colors.

### What It Checks
- **Python & `.venv`:** Confirms Python 3.12+ and core dependencies (`clipforge`, `yt_dlp`, `dotenv`, `requests`).
- **FFmpeg & `ffprobe`:** Verifies both binaries on `PATH` and probes active **NVIDIA NVENC** hardware encoders (`h264_nvenc`, `hevc_nvenc`, `av1_nvenc`), falling back cleanly to CPU `libx264` when no GPU encoder is active.
- **Node.js & `web/`:** Checks `node`/`npm` versions, `web/node_modules/`, and whether `web/dist/` has been built.
- **`config.json` & `.env`:** Validates `config.json` syntax and checks `.env` keys strictly as **`SET` or `MISSING`** — secret values are **never** printed or logged.

---

## 4. Building the Windows Installer (`ClipForge-Setup.exe`)

Maintainers can compile a standalone Windows Setup wizard (`dist/ClipForge-Setup.exe`) for GitHub Releases using [Inno Setup 6](https://jrsoftware.org/isdl.php):

1. Install **Inno Setup 6** (`ISCC.exe`):
   ```powershell
   winget install -e --id JRSoftware.InnoSetup
   ```
2. Run the build script from the repository root:
   ```bat
   installer\build_installer.bat
   ```
3. The compiled installer is written to `dist\ClipForge-Setup.exe` (`dist/` and `*.exe` are gitignored so binaries are never committed).

### What `ClipForge-Setup.exe` Includes
- Modern Inno Setup 6 wizard (Welcome, MIT License, Install Directory picker, optional Desktop icon).
- Lightweight source packaging (excludes `.env`, `.venv`, `node_modules`, `temp/`, credentials, and tokens).
- Automatic post-install setup trigger running `install.bat --yes`.
- Desktop and Start Menu shortcuts (`ClipForge Studio` via `ClipForge.bat --studio`, `ClipForge Launcher`, `ClipForge System Doctor`, and `Uninstall ClipForge`).
- Clean uninstaller that removes `.venv` and `web/node_modules` while **preserving `.env`, `config.json`, OAuth tokens, and `temp/` media by default** (unless you explicitly confirm deletion).
