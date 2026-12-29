<div align="center">

<img src="ui/ingest.png" alt="Ingest icon" width="110" />

# Ingest

**Local-first cross-platform desktop media pipeline & YouTube downloader.**
Built for Windows 11 & Linux with zero accounts, zero telemetry, and zero external CDNs.

[![Latest Release](https://img.shields.io/github/v/release/priyanshu-1368/Ingest?style=flat-square&color=c8f500&labelColor=0b0d12)](https://github.com/priyanshu-1368/Ingest/releases/latest)
[![Platform](https://img.shields.io/badge/platform-Windows%2011%20%7C%20Linux-35c9b0?style=flat-square&labelColor=0b0d12)](#downloads--installation)
[![Stack](https://img.shields.io/badge/stack-Python%20%7C%20pywebview%20%7C%20yt--dlp%20%7C%20FFmpeg-7667f7?style=flat-square&labelColor=0b0d12)](#build-from-source)
[![Privacy](https://img.shields.io/badge/privacy-100%25%20local--only-35c98a?style=flat-square&labelColor=0b0d12)](#strict-local-only-privacy)

[Download Latest Release](https://github.com/priyanshu-1368/Ingest/releases/latest) · [Features](#features) · [Screenshots](#screenshots) · [Build from Source](#build-from-source)

</div>

---

## Screenshots

<p align="center">
  <img src="docs/screenshots/downloader.png" alt="Ingest Downloader view showing preview card, quality selector, clip range, and live progress bar" width="100%" />
</p>

<table>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/queue.png" alt="Ingest Queue view showing simultaneous multi-video downloads and live throughput sparkline" width="100%" />
      <p align="center"><sub><b>Simultaneous Queue &amp; Batch</b> — parallel downloads with GPU <code>scaleX()</code> progress &amp; live sparkline</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/library-settings.png" alt="Ingest Settings view showing UI Animations toggle, Concurrency & Speed controls, and Engine Health" width="100%" />
      <p align="center"><sub><b>Settings &amp; Engine Health</b> — animations toggle, concurrency controls &amp; local tool diagnostics</sub></p>
    </td>
  </tr>
</table>

---

## Features

- **Simultaneous Multi-Video Queue & Batch Downloads:** Download multiple videos concurrently (configurable `2 / 3 / 4` active workers) with atomic SQLite task claiming, isolated `.ingest_tmp_<id>` staging, pause/resume (`.part` continuation), priority ordering, retry backoff, and live combined throughput sparkline.
- **Parallel Fragment Downloads:** Configurable `2 / 4 / 8 / 16` concurrent fragment connections per video (`yt-dlp --concurrent-fragments`), IPv4 routing option, smart `cookies.txt` auto-fallback (`Auto / Always / Off`), and automatic `yt-dlp` cache preservation.
- **Precision Clip Slicer & Editor Workflow:** Auto-colon timestamp masking (`MM:SS` / `HH:MM:SS`) strictly capped to video length, Two-Tier FFmpeg slicing (fast keyframe copy or opt-in exact re-encode), SponsorBlock auto-cut, Studio Audio Prep (`48 kHz WAV`, `-14 LUFS`), and one-click **Copy File (`Ctrl+V`)** for Premiere Pro / After Effects.
- **Auto-Pruning Media Library & FFmpeg Tools:** SQLite FTS5 instant search, duplicate finder, and automatic removal of files deleted from disk — with unplugged-drive guards on both Windows drive letters and Linux `/media` / `/run/media` / `/mnt` mounts. Includes Lossless Trim, Studio Audio Prep, Video-to-GIF, Frame Grab, and Quick Remux/Convert.
- **6 Studio Themes & Kinetic UI Motion System (`v1.1.0`):** Instant-switch CSS variable palettes (including **AMOLED Acid-Lime** and **Stitch Obsidian**), frosted glass or solid matte toggle, and 9 GPU-only tactile interactions — floating **Tab Pill Glide**, **Search Expand + Auto-Focus** (`/`), **Skeleton Handoff** (`translateX` shimmer), **Toggle Squash + Spring**, **Origin-Aware Dropdowns & Modals**, **Magnetic CTAs**, **In-Place Button-to-Progress**, **Velocity Tilt** on preview/library cards, and **Hold-to-Confirm (`~650ms`)** on destructive actions — plus a live **UI Animations & Transitions** toggle and full `prefers-reduced-motion: reduce` support.
- **Strict Local-Only Privacy:** Zero user accounts, zero analytics/telemetry, zero external CDNs, safe `shell=False` subprocess execution, redacted rotating logs (`logs/ingest.log`), and automatic pre-deploy backup & rollback on Windows portable updates.

---

## Downloads & Installation

Grab the latest verified release from **[GitHub Releases](https://github.com/priyanshu-1368/Ingest/releases/latest)** and verify checksums against `SHA256SUMS.txt`.

| Platform | Package | Install / Run |
|---|---|---|
| **Windows 11 (x64)** | `Ingest-Windows-x64-Portable.zip` | Extract anywhere and launch `Ingest\Ingest.exe` (portable data stays beside the exe; falls back to `%LOCALAPPDATA%\Ingest` if read-only). |
| **Ubuntu / Debian (x64)** | `ingest_<ver>_amd64.deb` | `sudo apt install ./ingest_<ver>_amd64.deb` (installs to `/opt/ingest`, symlink `/usr/bin/ingest`, data in `~/.local/share/Ingest`). |
| **Linux Portable (x64)** | `Ingest-Linux-x64-Portable.zip` | `unzip Ingest-Linux-x64-Portable.zip && ./Ingest/Ingest` (run `./Ingest/install_desktop.sh` to add a launcher icon). |
| **Checksums** | `SHA256SUMS.txt` | Verify integrity with `sha256sum -c SHA256SUMS.txt` (or `Get-FileHash`). |

> **External tools:** Ensure **`ffmpeg`**, **`ffprobe`**, **`yt-dlp`**, and **`deno`** (for YouTube JS challenges) are installed on `PATH` — or drop standalone binaries into the portable `bin/` folder beside `Ingest`. On Linux, install `xclip` or `wl-clipboard` for clipboard copy and `xdg-utils` for opening folders.

---

## Repository Structure

```text
Ingest/
├── .github/workflows/release.yml   # Automated Windows + Linux (.deb & .zip) release pipeline
├── core/                           # Modular local backend (paths, db, engine, queue, media_tools, diagnostics, logger)
├── docs/screenshots/               # Privacy-verified UI showcase screenshots (excluded from PyInstaller builds)
├── packaging/                      # PyInstaller specs, Windows/Linux build scripts, .deb packager, dev/Linux deps
├── scripts/generate_icon.py        # Supersampled icon generator -> ui/ingest.png & ui/ingest.ico
├── tests/test_ingest.py            # Offline unittest suite (Windows + Linux cross-platform checks)
├── ui/                             # 100% offline Vanilla HTML/CSS/JS frontend + icon assets
├── main.py                         # Thin pywebview RPC bridge
└── requirements.txt                # Runtime Python dependencies
```

---

## Build from Source

### Run Locally

```powershell
# Windows
pip install -r requirements.txt
python main.py
```

```bash
# Linux (install GTK3, WebKit2GTK, PyGObject, ffmpeg, xclip, xdg-utils — see packaging/requirements-linux.txt)
python3 -m pip install -r packaging/requirements-linux.txt
python3 main.py
```

### Run Offline Test Suite

```bash
python -m py_compile main.py scripts/generate_icon.py core/*.py tests/test_ingest.py
python -m unittest discover -s tests -v
```

### Build Portable Packages

```powershell
# Windows portable --onedir build (optional: -BundleTools, -DeployDir "C:\Path\To\Ingest" with auto backup/rollback)
pip install -r packaging/requirements-dev.txt
powershell -ExecutionPolicy Bypass -File .\packaging\build_portable.ps1
```

```bash
# Linux portable .zip + Debian/Ubuntu .deb
python3 -m pip install -r packaging/requirements-dev.txt
bash packaging/build_linux.sh              # add --bundle-tools to copy standalone binaries
bash packaging/build_deb.sh 1.1.0          # outputs dist/ingest_1.1.0_amd64.deb
```
