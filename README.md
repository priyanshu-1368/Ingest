<div align="center">

<img src="ui/ingest.png" alt="Ingest icon" width="110" />

# Ingest

**Local-first cross-platform desktop media pipeline & YouTube downloader.**
Built for Windows 11 & Linux with zero accounts, zero telemetry, and zero external CDNs.

[![Latest Release](https://img.shields.io/github/v/release/priyanshu-1368/Ingest?style=flat-square&color=8b9bff&labelColor=0b0c10)](https://github.com/priyanshu-1368/Ingest/releases/tag/v1.2.0)
[![Platform](https://img.shields.io/badge/platform-Windows%2011%20%7C%20Linux-6ee7b7?style=flat-square&labelColor=0b0c10)](#downloads--installation)
[![Stack](https://img.shields.io/badge/stack-Python%20%7C%20pywebview%20%7C%20yt--dlp%20%7C%20FFmpeg-60a5fa?style=flat-square&labelColor=0b0c10)](#build-from-source)
[![Privacy](https://img.shields.io/badge/privacy-100%25%20local--only-5fd3a4?style=flat-square&labelColor=0b0c10)](#strict-local-only-privacy)

[Download v1.2.0](https://github.com/priyanshu-1368/Ingest/releases/tag/v1.2.0) · [Features](#features) · [Screenshots](#screenshots) · [Build from Source](#build-from-source)

</div>

---

## Screenshots

<p align="center">
  <img src="docs/screenshots/downloader.png" alt="Ingest Downloader view showing preview card, quality selector, clip range, and live progress bar" width="100%" />
</p>

<table>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/queue.png" alt="Ingest Queue view showing compact KPI strip, simultaneous multi-video downloads, and live throughput sparkline" width="100%" />
      <p align="center"><sub><b>Simultaneous Queue &amp; Batch</b> — compact KPI strip, parallel downloads &amp; live sparkline</sub></p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/library-settings.png" alt="Ingest Settings view showing 6 Material 3 Studio Theme presets, UI Animations toggle, and Liquid Jelly UI & Physics toggle" width="100%" />
      <p align="center"><sub><b>Settings &amp; Themes</b> — 6 Material 3 tonal presets, animations &amp; Liquid Jelly toggles</sub></p>
    </td>
  </tr>
</table>

---

## Features

- **Simultaneous Multi-Video Queue & Batch Downloads:** Download multiple videos concurrently (configurable `2 / 3 / 4` active workers) with atomic SQLite task claiming, isolated `.ingest_tmp_<id>` staging, pause/resume (`.part` continuation), priority ordering, retry backoff, and live combined throughput sparkline.
- **Parallel Fragment Downloads:** Configurable `2 / 4 / 8 / 16` concurrent fragment connections per video (`yt-dlp --concurrent-fragments`), IPv4 routing option, smart `cookies.txt` auto-fallback (`Auto / Always / Off`), and automatic `yt-dlp` cache preservation.
- **Precision Clip Slicer & Editor Workflow:** Auto-colon timestamp masking (`MM:SS` / `HH:MM:SS`) strictly capped to video length, Two-Tier FFmpeg slicing (fast keyframe copy or opt-in exact re-encode), SponsorBlock auto-cut, Studio Audio Prep (`48 kHz WAV`, `-14 LUFS`), and one-click **Copy File (`Ctrl+V`)** for Premiere Pro / After Effects.
- **Auto-Pruning Media Library & FFmpeg Tools:** SQLite FTS5 instant search, duplicate finder, and automatic removal of files deleted from disk — with unplugged-drive guards on both Windows drive letters and Linux `/media` / `/run/media` / `/mnt` mounts. Includes Lossless Trim, Studio Audio Prep, Video-to-GIF, Frame Grab, and Quick Remux/Convert.
- **Material 3 Tonal Dark & 6 Studio Theme Presets (`v1.2.0`):** Calm single-hairline tonal dark elevation (`#0B0C10` canvas → `#232836` Surface 3) with consistent active theme across every view — **Material Indigo** (`#8B9BFF` default), **Cobalt Glass** (`#60A5FA`), **Sage Titanium** (`#6EE7B7`), **Soft Amethyst** (`#B794F6`), **Warm Rose Quartz** (`#F48FB1`), and **Monochrome Slate** (`#E2E8F0`) — with automatic legacy preset migration, frosted glass or solid matte toggle, and native geometric sans + `tabular-nums` monospace strictly on numeric metrics.
- **Unified Liquid Jelly Spring Physics & 9 Kinetic Interactions:** Composed `--tx`/`--ty`/`--rx`/`--ry`/`--sx`/`--sy` transforms with wrapper-separated entrance animations, auto-sleeping damped spring physics (`stiffness: 420, damping: 26`, press squish `1.04 / 0.96`), elastic stretch-glide nav/tab pills, **Search Expand** (`/`), **Skeleton Handoff**, **Toggle Squash + Spring**, **Origin-Aware Dropdowns & Modals**, **Magnetic CTAs**, **In-Place Button-to-Progress**, **Velocity Tilt** (preview/library/tools cards), animated SVG checkbox draw, and **`650ms` Hold-to-Confirm** — controlled by live **UI Animations & Transitions** and **Liquid Jelly UI & Physics** toggles plus full `prefers-reduced-motion: reduce` support.
- **Strict Local-Only Privacy:** Zero user accounts, zero analytics/telemetry, zero external CDNs, safe `shell=False` subprocess execution, redacted rotating logs (`logs/ingest.log`), and automatic pre-deploy backup & rollback on Windows portable updates.

---

## Downloads & Installation

Grab **`v1.2.0`** from **[GitHub Releases](https://github.com/priyanshu-1368/Ingest/releases/tag/v1.2.0)** and verify checksums against `SHA256SUMS.txt`.

| Platform | Package | Install / Run |
|---|---|---|
| **Windows 11 (x64)** | `Ingest-Windows-x64-Portable.zip` | Extract anywhere and launch `Ingest\Ingest.exe` (portable data stays beside the exe; falls back to `%LOCALAPPDATA%\Ingest` if read-only). |
| **Ubuntu / Debian (x64)** | `ingest_1.2.0_amd64.deb` | `sudo apt install ./ingest_1.2.0_amd64.deb` (installs to `/opt/ingest`, symlink `/usr/bin/ingest`, data in `~/.local/share/Ingest`). |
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
bash packaging/build_deb.sh 1.2.0          # outputs dist/ingest_1.2.0_amd64.deb
```
