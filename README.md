# Ingest

Fast, lightweight, 100% local desktop media downloader and editor workflow app for Windows 11 and Linux. Built with Python (`pywebview`), `yt-dlp`, `ffmpeg`/`ffprobe`, `pyperclip`, SQLite, and offline Vanilla HTML/CSS/JS.

- No accounts, no cloud sync, no runtime telemetry, no external CDNs.
- Default downloads folder: `~/Videos/YouTube Downloads` (`%USERPROFILE%\Videos\YouTube Downloads` on Windows).
- Optional read-only cookies file: `~/yt-dlp pro/cookies.txt` (or `cookies.txt` beside `main.py` / `Ingest.exe`).

## Windows Setup

1. **Install Python 3.12+** (with `python` on `PATH`).
2. **Install Python dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```
3. **Install FFmpeg & FFprobe** and make sure both are on your `PATH`:
   ```powershell
   winget install Gyan.FFmpeg
   ffmpeg -version
   ffprobe -version
   ```
4. **Install Deno runtime** (used by `yt-dlp` for YouTube JS challenges):
   ```powershell
   winget install DenoLand.Deno
   deno --version
   ```
5. **Run Ingest:**
   ```powershell
   python main.py
   ```

## Linux Setup

1. Install GTK3, WebKit2GTK, PyGObject, `ffmpeg`, `xdg-utils`, and clipboard tools (see exact distro commands in `requirements-linux.txt`).
2. Install Python dependencies:
   ```bash
   python3 -m pip install -r requirements-linux.txt
   ```
3. Run from source:
   ```bash
   python3 main.py
   ```

## Tests

```powershell
python -m unittest discover -s tests -v
```

## Portable Windows `.exe` Build

Install dev dependencies (`pyinstaller` and `Pillow` stay out of runtime `requirements.txt`):

```powershell
pip install -r requirements-dev.txt
powershell -ExecutionPolicy Bypass -File .\build_portable.ps1
```

Optional flags:
- `-BundleTools` — copies standalone `ffmpeg.exe`, `ffprobe.exe`, `deno.exe`, and `yt-dlp.exe` into `dist\Ingest\bin\`.
- `-DeployDir "C:\Path\To\Portable\Ingest"` — updates only `Ingest.exe`, `_internal\`, and (with `-BundleTools`) `bin\`, preserving existing `data\`, `logs\`, `settings.json`, and `cookies.txt`.

## Portable Linux Build

```bash
python3 -m pip install "pyinstaller>=6.10"
chmod +x build_linux.sh install_desktop.sh
./build_linux.sh            # add --bundle-tools to copy standalone binaries
./dist/Ingest/install_desktop.sh
```

Or build via **GitHub Actions** (`.github/workflows/build-linux.yml`): trigger manually from the Actions tab or via `gh workflow run build-linux.yml`, then download the `Ingest-Linux-x64` artifact (`Ingest-Linux-x64.tar.gz`).

## Clean Backup Export

Create a zip archive without databases, logs, caches, cookies, settings, build artifacts, or temp folders:

```powershell
powershell -ExecutionPolicy Bypass -File .\export_clean_zip.ps1
```
