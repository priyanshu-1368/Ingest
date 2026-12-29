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

1. Install GTK3, WebKit2GTK, PyGObject, `ffmpeg`, `xdg-utils`, and clipboard tools (see exact distro commands in `packaging/requirements-linux.txt`).
2. Install Python dependencies:
   ```bash
   python3 -m pip install -r packaging/requirements-linux.txt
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
pip install -r packaging/requirements-dev.txt
powershell -ExecutionPolicy Bypass -File .\packaging\build_portable.ps1
```

Optional flags:
- `-BundleTools` — copies standalone `ffmpeg.exe`, `ffprobe.exe`, `deno.exe`, and `yt-dlp.exe` into `dist\Ingest\bin\`.
- `-DeployDir "C:\Path\To\Portable\Ingest"` — updates only `Ingest.exe`, `_internal\`, and (with `-BundleTools`) `bin\`, preserving existing `data\`, `logs\`, `settings.json`, and `cookies.txt`.

## Portable Linux & `.deb` Build

```bash
python3 -m pip install -r packaging/requirements-dev.txt
chmod +x packaging/build_linux.sh packaging/build_deb.sh packaging/install_desktop.sh
bash packaging/build_linux.sh            # add --bundle-tools to copy standalone binaries
bash packaging/build_deb.sh 1.0.0        # outputs dist/ingest_1.0.0_amd64.deb
```

Install the Debian/Ubuntu package:

```bash
sudo apt install ./dist/ingest_1.0.0_amd64.deb
```

Or download prebuilt **Windows Portable**, **Ubuntu/Debian `.deb`**, and **Linux Portable** binaries from GitHub Releases (built automatically by `.github/workflows/release.yml` on `v*` tags and manual dispatch).
