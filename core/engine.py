"""Core Ingest media engine (clean rewrite): deadlock-free SubprocessRunner + Two-Tier Clip Slicer."""

from __future__ import annotations

from collections import deque
import hashlib
import json
import logging
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable

import pyperclip

from .db import Database
from .diagnostics import (
    SUBPROCESS_FLAGS,
    check_disk_space,
    detect_hdr,
    diagnose_error,
    extract_audio_languages,
    extract_source_id,
    extract_subtitle_languages,
    find_ffmpeg_dir,
    format_bytes,
    format_clip_tag,
    format_duration,
    format_speed,
    get_tool_versions,
    get_ytdlp_base_cmd,
    is_path_within,
    is_safe_http_url,
    parse_ffmpeg_progress_kv,
    parse_speed_to_bps,
    parse_url_info,
    resolve_unique_filepath,
    sanitize_subfolder,
    sanitize_windows_filename,
    sort_audio_options,
    sort_video_options,
    validate_clip_range,
)
from .logger import safe_log
from .paths import (
    build_subprocess_env,
    get_app_data_dir,
    get_exe_dir,
    is_dir_writable,
    is_frozen,
    is_mount_accessible,
    open_directory as os_open_directory,
    resolve_tool_path,
    reveal_file as os_reveal_file,
)

DEFAULT_OUTPUT_DIR = Path.home() / "Videos" / "YouTube Downloads"


def _default_cookies_path() -> Path:
    candidates = (
        Path.home() / "yt-dlp pro" / "cookies.txt",
        get_app_data_dir() / "cookies.txt",
        get_exe_dir() / "cookies.txt",
    )
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return candidates[0]


DEFAULT_COOKIES = _default_cookies_path()

FINAL_PATH_MARKER = "INGEST_FINAL_PATH:"
META_MARKER = "INGEST_META:"
_DUP_SUFFIX_RE = re.compile(r"\s*\(\d+\)$")


def _is_url_placeholder(text: str | None) -> bool:
    t = (text or "").strip().lower()
    return not t or t.startswith(("http://", "https://"))


def _clean_title_from_stem(stem: str) -> str:
    return _DUP_SUFFIX_RE.sub("", (stem or "").strip()).strip() or stem
VIDEO_EXTS = frozenset({".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi"})
AUDIO_EXTS = frozenset({".mp3", ".m4a", ".wav", ".flac", ".opus", ".ogg", ".aac"})
SUB_EXTS = frozenset({".srt", ".vtt", ".ass"})
IMG_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
PART_EXTS = frozenset({".part", ".ytdl", ".temp"})
TEMP_ARTIFACT_RE = re.compile(
    r"(?:\.part(?:-Frag\d+)?|\.ytdl|\.temp\.[^.]+|\.f\d+\.(?:mp4|webm|m4a))$",
    re.IGNORECASE,
)


def _default_ytdlp_cache_dirs() -> list[Path]:
    dirs: list[Path] = []
    local_app = os.environ.get("LOCALAPPDATA")
    app_data = os.environ.get("APPDATA")
    user_profile = os.environ.get("USERPROFILE") or str(Path.home())
    if local_app:
        dirs.append(Path(local_app) / "yt-dlp" / "cache")
    if app_data:
        dirs.append(Path(app_data) / "yt-dlp" / "cache")
    if user_profile:
        dirs.append(Path(user_profile) / ".cache" / "yt-dlp")
    return dirs


_is_dir_writable = is_dir_writable


def _remove_dir_with_retry(path: Path, retries: int = 3, delay: float = 0.15) -> bool:
    """Remove a directory tree with short retries for late Windows file-handle release."""
    for attempt in range(max(1, retries)):
        if not path.exists():
            return True
        try:
            shutil.rmtree(str(path))
            return True
        except OSError:
            if attempt + 1 < retries:
                time.sleep(delay)
    return not path.exists()

PROGRESS_RE = re.compile(
    r"\[download\]\s+(\d+(?:\.\d+)?)%\s+of\s+~?\s*([\d.]+\s*[KMG]?i?B)\s+at\s+(\S+)\s+ETA\s+(\S+)",
    re.IGNORECASE,
)
PROGRESS_SIMPLE_RE = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")
MERGER_RE = re.compile(r'\[Merger\]\s+Merging formats into\s+"(.+)"')
EXTRACT_AUDIO_RE = re.compile(r"\[ExtractAudio\]\s+Destination:\s+(.+)")
DEST_RE = re.compile(r"\[download\]\s+Destination:\s+(.+)")
ALREADY_RE = re.compile(r"\[download\]\s+(.+?)\s+has already been downloaded")

EXPORT_EXCLUDED_KEYS = frozenset({"cookies_path", "use_cookies_path"})

THEME_CANVAS_COLORS: dict[str, str] = {
    "material-indigo": "#0B0C10",
    "cobalt-glass": "#0A0D12",
    "sage-titanium": "#0A0D0C",
    "soft-amethyst": "#0C0B10",
    "rose-quartz": "#0E0B0D",
    "monochrome-slate": "#0B0C0E",
}
LEGACY_THEME_ALIASES: dict[str, str] = {
    "obsidian": "material-indigo",
    "amoled": "sage-titanium",
    "amoled-lime": "sage-titanium",
    "amoled-blue": "cobalt-glass",
    "nordic-slate": "cobalt-glass",
    "crimson-noir": "rose-quartz",
    "monochrome": "monochrome-slate",
}
VALID_THEMES = frozenset(THEME_CANVAS_COLORS.keys())
VALID_DUPLICATE_POLICIES = frozenset({"auto_rename", "ask", "skip"})
VALID_GLASS_STYLES = frozenset({"frosted", "matte"})
VALID_COOKIES_MODES = frozenset({"auto", "always", "off"})

POST_PROC_MARKERS = (
    "[Merger]",
    "Merging formats",
    "[ExtractAudio]",
    "[EmbedSubtitle]",
    "[EmbedThumbnail]",
    "loudnorm",
)

ALLOWED_SETTINGS_KEYS = frozenset(
    {
        "auto_clipboard",
        "use_cookies",
        "cookies_mode",
        "clip_slicer",
        "exact_clip_cut",
        "sponsorblock",
        "studio_audio",
        "copy_file_btn",
        "dynamic_glow",
        "cursor_glow",
        "animations_enabled",
        "jelly_ui_enabled",
        "theme",
        "glass_style",
        "duplicate_policy",
        "multi_download_enabled",
        "max_concurrent_downloads",
        "max_concurrent",
        "parallel_fragments_enabled",
        "concurrent_fragments",
        "force_ipv4",
        "speed_limit_kbps",
        "filename_template",
        "auto_subfolder",
        "output_dir",
        "completion_toast",
        "completion_open_folder",
        "completion_auto_copy",
        "always_on_top",
        "default_container",
        "default_codec",
        "embed_chapters",
        "embed_art",
        "skip_duplicates",
    }
)


def normalize_cookies_mode(value: Any) -> str:
    key = str(value or "").strip().lower()
    return key if key in VALID_COOKIES_MODES else "auto"


def _is_post_proc_line(line: str) -> bool:
    return any(m in line for m in POST_PROC_MARKERS)


def _should_attempt_tier1(url: str, streams: list[dict[str, Any]]) -> bool:
    """Skip direct FFmpeg fast-seek on non-HLS YouTube streams (SABR/403 stalls)."""
    if not streams:
        return False
    is_yt = bool(parse_url_info(url).get("is_youtube"))
    if not is_yt:
        return True
    return all(
        "m3u8" in str(s.get("protocol") or "").lower()
        or ".m3u8" in str(s.get("url") or "").lower()
        for s in streams
    )


def normalize_theme(value: Any) -> str:
    key = str(value or "").strip().lower()
    if key in LEGACY_THEME_ALIASES:
        return LEGACY_THEME_ALIASES[key]
    return key if key in VALID_THEMES else "material-indigo"


def get_theme_canvas_color(value: Any) -> str:
    return THEME_CANVAS_COLORS[normalize_theme(value)]


def normalize_duplicate_policy(value: Any) -> str:
    key = str(value or "").strip().lower()
    return key if key in VALID_DUPLICATE_POLICIES else "auto_rename"


def normalize_glass_style(value: Any) -> str:
    key = str(value or "").strip().lower()
    return key if key in VALID_GLASS_STYLES else "frosted"


def terminate_process_tree(proc: Any) -> None:
    """Safely terminate a subprocess and all child processes on Windows."""
    if proc is None:
        return
    try:
        if proc.poll() is not None:
            return
    except Exception:
        return
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=6,
                creationflags=SUBPROCESS_FLAGS,
            )
        else:
            proc.terminate()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _media_type_for_ext(ext_dot: str) -> str:
    low = ext_dot.lower()
    if low in VIDEO_EXTS:
        return "video"
    if low in AUDIO_EXTS:
        return "audio"
    if low in SUB_EXTS:
        return "subs"
    if low in IMG_EXTS:
        return "thumbnail"
    return "other"


def _file_sha256_fast(path: Path, full: bool = False) -> str:
    h = hashlib.sha256()
    size = path.stat().st_size
    with path.open("rb") as fh:
        if full or size <= 2 * 1024 * 1024:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        else:
            h.update(fh.read(1024 * 1024))
            fh.seek(max(0, size - 1024 * 1024))
            h.update(fh.read(1024 * 1024))
    return h.hexdigest()


def _format_ffmpeg_headers(headers: dict[str, Any] | None) -> str:
    """Format HTTP headers as CRLF-separated block required by FFmpeg -headers."""
    if not headers or not isinstance(headers, dict):
        return ""
    lines: list[str] = []
    for k, v in headers.items():
        ks = str(k).replace("\r", "").replace("\n", "").strip()
        vs = str(v).replace("\r", "").replace("\n", "").strip()
        if ks and vs:
            lines.append(f"{ks}: {vs}")
    return ("\r\n".join(lines) + "\r\n") if lines else ""


def _audio_codec_is_mp4_safe(acodec: str) -> bool:
    low = (acodec or "").lower()
    return low.startswith("mp4a") or low.startswith("aac") or low == "mp3" or low == "alac"


def _resolve_ffmpeg_exe() -> str:
    return resolve_tool_path("ffmpeg")


class SubprocessRunner:
    """Deadlock-free subprocess runner with dual stdout/stderr reader threads and watchdogs."""

    def __init__(self, logger: logging.Logger):
        self.logger = logger

    def _spawn_reader(
        self,
        stream: Any,
        tag: str,
        out_q: queue.Queue[tuple[str, str | None]],
        stderr_tail: deque[str] | None = None,
    ) -> threading.Thread:
        def _reader() -> None:
            buf = bytearray()
            read_fn = getattr(stream, "read1", None) or stream.read
            try:
                while True:
                    chunk = read_fn(512)
                    if not chunk:
                        break
                    if isinstance(chunk, str):
                        chunk = chunk.encode("utf-8", errors="replace")
                    for b in chunk:
                        if b in (10, 13):  # \n or \r
                            if buf:
                                line = buf.decode("utf-8", errors="replace").strip()
                                buf.clear()
                                if line:
                                    if stderr_tail is not None:
                                        stderr_tail.append(line)
                                    out_q.put((tag, line))
                        else:
                            buf.append(b)
                if buf:
                    line = buf.decode("utf-8", errors="replace").strip()
                    if line:
                        if stderr_tail is not None:
                            stderr_tail.append(line)
                        out_q.put((tag, line))
            except Exception:
                pass
            finally:
                out_q.put((tag, None))

        t = threading.Thread(target=_reader, daemon=True, name=f"ingest-{tag}-reader")
        t.start()
        return t

    def run(
        self,
        cmd: list[str],
        cancel_event: threading.Event,
        register_proc: Callable[[Any], None],
        on_stdout: Callable[[str], bool] | None = None,
        on_stderr: Callable[[str], bool] | None = None,
        startup_timeout_sec: float | None = None,
        idle_timeout_sec: float | None = 60.0,
        idle_timeout_ref: list[float] | None = None,
    ) -> dict[str, Any]:
        """Run a subprocess safely with dual reader threads and deterministic watchdogs.

        on_stdout / on_stderr callbacks return True when meaningful progress occurred
        (resets the startup watchdog).
        """
        env = build_subprocess_env()
        stderr_tail: deque[str] = deque(maxlen=40)
        out_q: queue.Queue[tuple[str, str | None]] = queue.Queue()
        proc: Any = None
        readers: list[threading.Thread] = []

        started = time.monotonic()
        last_activity = started
        got_progress = False
        startup_timed_out = False
        idle_timed_out = False
        cancelled = False

        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
                env=env,
                creationflags=SUBPROCESS_FLAGS,
            )
            register_proc(proc)

            open_streams = 0
            if getattr(proc, "stdout", None) is not None:
                open_streams += 1
                readers.append(self._spawn_reader(proc.stdout, "stdout", out_q))
            if getattr(proc, "stderr", None) is not None:
                open_streams += 1
                readers.append(self._spawn_reader(proc.stderr, "stderr", out_q, stderr_tail=stderr_tail))

            while open_streams > 0:
                if cancel_event.is_set():
                    cancelled = True
                    terminate_process_tree(proc)
                    break

                now = time.monotonic()
                if startup_timeout_sec is not None and not got_progress:
                    if (now - started) >= startup_timeout_sec:
                        startup_timed_out = True
                        terminate_process_tree(proc)
                        break
                cur_idle = idle_timeout_ref[0] if idle_timeout_ref is not None else idle_timeout_sec
                if cur_idle is not None and (now - last_activity) >= cur_idle:
                    idle_timed_out = True
                    terminate_process_tree(proc)
                    break

                try:
                    tag, line = out_q.get(timeout=0.25)
                except queue.Empty:
                    continue

                if line is None:
                    open_streams -= 1
                    continue

                last_activity = time.monotonic()
                if tag == "stdout" and on_stdout is not None:
                    if on_stdout(line):
                        got_progress = True
                elif tag == "stderr" and on_stderr is not None:
                    if on_stderr(line):
                        got_progress = True

            # Wait briefly for process exit and reader cleanup
            if proc is not None:
                try:
                    rc = proc.wait(timeout=10)
                except Exception:
                    terminate_process_tree(proc)
                    rc = -1
            else:
                rc = -1

            for t in readers:
                t.join(timeout=1.0)

            return {
                "returncode": rc,
                "cancelled": cancelled or cancel_event.is_set(),
                "startup_timeout": startup_timed_out,
                "idle_timeout": idle_timed_out,
                "got_progress": got_progress,
                "stderr_tail": list(stderr_tail),
            }
        except Exception as exc:
            if proc is not None:
                terminate_process_tree(proc)
            safe_log(self.logger, logging.ERROR, f"SubprocessRunner exception: {exc}")
            return {
                "returncode": -1,
                "cancelled": cancel_event.is_set(),
                "startup_timeout": False,
                "idle_timeout": False,
                "got_progress": got_progress,
                "stderr_tail": [*stderr_tail, str(exc)],
            }
        finally:
            register_proc(None)


class IngestEngine:
    """Local-only media engine wrapping yt-dlp + direct ffmpeg two-tier slicing."""

    def __init__(
        self,
        settings_path: Path,
        db: Database,
        logger: logging.Logger,
        cookies_path: Path = DEFAULT_COOKIES,
        on_notice: Callable[[dict[str, Any]], None] | None = None,
    ):
        self.settings_path = Path(settings_path)
        self.db = db
        self.logger = logger
        self.cookies_path = Path(cookies_path)
        self._on_notice = on_notice
        self._settings_lock = threading.RLock()
        self._move_lock = threading.RLock()
        self._runner = SubprocessRunner(logger)
        self._runtime_output_dir: Path | None = None
        self._output_dir_fallback_notice: str = ""
        self._fallback_notified: bool = False
        self.settings = self._load_settings()
        self._tool_cache: dict[str, Any] | None = None

    # ── Settings & Persistence ────────────────────────────────────────────────
    def default_settings(self) -> dict[str, Any]:
        return {
            "auto_clipboard": True,
            "use_cookies": False,
            "cookies_mode": "auto",
            "clip_slicer": True,
            "exact_clip_cut": False,
            "sponsorblock": False,
            "studio_audio": False,
            "copy_file_btn": True,
            "dynamic_glow": True,
            "cursor_glow": True,
            "animations_enabled": True,
            "jelly_ui_enabled": True,
            "theme": "material-indigo",
            "glass_style": "frosted",
            "duplicate_policy": "auto_rename",
            "multi_download_enabled": True,
            "max_concurrent_downloads": 2,
            "max_concurrent": 2,
            "parallel_fragments_enabled": True,
            "concurrent_fragments": 4,
            "force_ipv4": True,
            "speed_limit_kbps": 0,
            "filename_template": "%(title)s.%(ext)s",
            "auto_subfolder": "none",
            "output_dir": str(DEFAULT_OUTPUT_DIR),
            "completion_toast": True,
            "completion_open_folder": False,
            "completion_auto_copy": False,
            "always_on_top": False,
            "default_container": "mp4",
            "default_codec": "h264",
            "embed_chapters": True,
            "embed_art": True,
            "skip_duplicates": False,
        }

    def _load_settings(self) -> dict[str, Any]:
        defaults = self.default_settings()
        saved: dict[str, Any] = {}
        if self.settings_path.is_file():
            try:
                raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    saved = raw
                    for k, v in saved.items():
                        if k in ALLOWED_SETTINGS_KEYS:
                            defaults[k] = v
            except Exception as exc:
                safe_log(self.logger, logging.WARNING, f"Failed to read settings.json: {exc}")
        defaults["multi_download_enabled"] = bool(defaults.get("multi_download_enabled", True))
        if "max_concurrent_downloads" not in saved:
            legacy_mc = saved.get("max_concurrent")
            try:
                defaults["max_concurrent_downloads"] = max(1, min(4, int(legacy_mc))) if legacy_mc else 2
            except (TypeError, ValueError):
                defaults["max_concurrent_downloads"] = 2
        else:
            try:
                defaults["max_concurrent_downloads"] = max(1, min(4, int(defaults.get("max_concurrent_downloads") or 2)))
            except (TypeError, ValueError):
                defaults["max_concurrent_downloads"] = 2
        defaults["max_concurrent"] = defaults["max_concurrent_downloads"]
        defaults["parallel_fragments_enabled"] = bool(defaults.get("parallel_fragments_enabled", True))
        try:
            defaults["concurrent_fragments"] = max(1, min(16, int(defaults.get("concurrent_fragments") or 4)))
        except (TypeError, ValueError):
            defaults["concurrent_fragments"] = 4
        defaults["force_ipv4"] = bool(defaults.get("force_ipv4", True))
        defaults["animations_enabled"] = bool(defaults.get("animations_enabled", True))
        defaults["jelly_ui_enabled"] = bool(defaults.get("jelly_ui_enabled", True))
        defaults["speed_limit_kbps"] = max(0, int(defaults.get("speed_limit_kbps") or 0))
        defaults["theme"] = normalize_theme(defaults.get("theme"))
        defaults["glass_style"] = normalize_glass_style(defaults.get("glass_style"))

        # Legacy migration: honor skip_duplicates=True when duplicate_policy was never set explicitly
        if "duplicate_policy" not in saved and saved.get("skip_duplicates") is True:
            defaults["duplicate_policy"] = "skip"
        else:
            defaults["duplicate_policy"] = normalize_duplicate_policy(defaults.get("duplicate_policy"))
        defaults["skip_duplicates"] = defaults["duplicate_policy"] == "skip"

        # Smart cookies_mode migration & sync with legacy use_cookies
        if "cookies_mode" not in saved:
            if "use_cookies" in saved:
                defaults["cookies_mode"] = "auto" if bool(saved.get("use_cookies")) else "off"
            else:
                defaults["cookies_mode"] = "auto" if self.has_default_cookies() else "off"
        else:
            defaults["cookies_mode"] = normalize_cookies_mode(defaults.get("cookies_mode"))
        defaults["use_cookies"] = defaults["cookies_mode"] != "off"

        if defaults.get("auto_subfolder") not in ("none", "mode", "channel"):
            defaults["auto_subfolder"] = "none"
        try:
            self.db.set_meta("theme", defaults["theme"])
            self.db.set_meta("glass_style", defaults["glass_style"])
            self.db.set_meta("duplicate_policy", defaults["duplicate_policy"])
            self.db.set_meta("cookies_mode", defaults["cookies_mode"])
        except Exception:
            pass
        return defaults

    def _configured_output_dir(self) -> Path:
        raw = (self.settings.get("output_dir") or "").strip()
        return Path(raw) if raw else DEFAULT_OUTPUT_DIR

    @property
    def output_dir(self) -> Path:
        if self._runtime_output_dir is not None:
            return self._runtime_output_dir
        return self._configured_output_dir()

    def ensure_output_dir(self) -> Path:
        configured = self._configured_output_dir()
        if _is_dir_writable(configured):
            if self._runtime_output_dir is not None:
                self._runtime_output_dir = None
                self._output_dir_fallback_notice = ""
                self._fallback_notified = False
            return configured

        fallback = DEFAULT_OUTPUT_DIR
        _is_dir_writable(fallback)
        self._runtime_output_dir = fallback
        notice = f"Configured folder unavailable ({configured}). Using default: {fallback}"
        self._output_dir_fallback_notice = notice
        if not self._fallback_notified:
            self._fallback_notified = True
            safe_log(self.logger, logging.WARNING, notice)
            if self._on_notice:
                try:
                    self._on_notice(
                        {
                            "event": "output_dir_fallback",
                            "data": {"message": notice, "path": str(fallback)},
                        }
                    )
                except Exception:
                    pass
        return fallback

    def get_settings(self) -> dict[str, Any]:
        with self._settings_lock:
            return dict(self.settings)

    def save_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            return self.get_settings()
        with self._settings_lock:
            for k, v in patch.items():
                if k not in ALLOWED_SETTINGS_KEYS:
                    continue
                if k == "multi_download_enabled":
                    v = bool(v)
                elif k == "max_concurrent_downloads":
                    try:
                        v = max(1, min(4, int(v)))
                    except (TypeError, ValueError):
                        continue
                    self.settings["max_concurrent"] = v
                elif k == "max_concurrent":
                    try:
                        v = max(1, min(4, int(v)))
                    except (TypeError, ValueError):
                        continue
                    if "max_concurrent_downloads" not in patch:
                        self.settings["max_concurrent_downloads"] = v
                elif k == "parallel_fragments_enabled":
                    v = bool(v)
                elif k == "concurrent_fragments":
                    try:
                        v = max(1, min(16, int(v)))
                    except (TypeError, ValueError):
                        continue
                elif k == "force_ipv4":
                    v = bool(v)
                elif k == "animations_enabled":
                    v = bool(v)
                elif k == "jelly_ui_enabled":
                    v = bool(v)
                elif k == "cookies_mode":
                    v = normalize_cookies_mode(v)
                    self.settings["use_cookies"] = v != "off"
                    try:
                        self.db.set_meta("cookies_mode", v)
                    except Exception:
                        pass
                elif k == "use_cookies":
                    v = bool(v)
                    if "cookies_mode" not in patch:
                        cm = "auto" if v else "off"
                        self.settings["cookies_mode"] = cm
                        try:
                            self.db.set_meta("cookies_mode", cm)
                        except Exception:
                            pass
                elif k == "speed_limit_kbps":
                    try:
                        v = max(0, min(500000, int(v)))
                    except (TypeError, ValueError):
                        continue
                elif k == "theme":
                    v = normalize_theme(v)
                    try:
                        self.db.set_meta("theme", v)
                    except Exception:
                        pass
                elif k == "glass_style":
                    v = normalize_glass_style(v)
                    try:
                        self.db.set_meta("glass_style", v)
                    except Exception:
                        pass
                elif k == "duplicate_policy":
                    v = normalize_duplicate_policy(v)
                    self.settings["skip_duplicates"] = v == "skip"
                    try:
                        self.db.set_meta("duplicate_policy", v)
                    except Exception:
                        pass
                elif k == "skip_duplicates":
                    v = bool(v)
                    self.settings["duplicate_policy"] = "skip" if v else "auto_rename"
                    try:
                        self.db.set_meta("duplicate_policy", self.settings["duplicate_policy"])
                    except Exception:
                        pass
                elif k == "auto_subfolder":
                    if v not in ("none", "mode", "channel"):
                        continue
                elif k == "output_dir":
                    cleaned = str(v or "").strip()
                    if not cleaned:
                        continue
                    v = str(Path(cleaned))
                    self._runtime_output_dir = None
                    self._output_dir_fallback_notice = ""
                    self._fallback_notified = False
                elif k == "filename_template":
                    tpl = str(v or "").strip().replace("..", "").lstrip("/\\")
                    v = tpl or "%(title)s.%(ext)s"
                elif k == "default_container":
                    if v not in ("mp4", "mkv", "webm", "mp3", "m4a", "wav", "flac"):
                        continue
                elif k == "default_codec":
                    if v not in ("h264", "raw"):
                        continue
                self.settings[k] = v

            try:
                tmp = self.settings_path.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
                os.replace(str(tmp), str(self.settings_path))
            except Exception as exc:
                safe_log(self.logger, logging.ERROR, f"Failed to persist settings.json: {exc}")
            return dict(self.settings)

    def export_settings(self) -> dict[str, Any]:
        with self._settings_lock:
            clean = {
                k: v
                for k, v in self.settings.items()
                if k not in EXPORT_EXCLUDED_KEYS and "cookie" not in k.lower()
            }
        return {"app": "Ingest", "settings": clean, "presets": self.db.export_custom_presets()}

    def import_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict):
            return {"ok": False, "message": "Invalid settings JSON."}
        raw_settings = payload.get("settings") if "settings" in payload else payload
        if not isinstance(raw_settings, dict):
            return {"ok": False, "message": "Missing settings object."}
        filtered = {
            k: v
            for k, v in raw_settings.items()
            if k in ALLOWED_SETTINGS_KEYS and "cookie" not in k.lower()
        }
        updated = self.save_settings(filtered)
        imported_presets = 0
        for p in payload.get("presets") or []:
            if isinstance(p, dict) and p.get("name"):
                try:
                    self.db.save_preset(p)
                    imported_presets += 1
                except Exception:
                    pass
        return {
            "ok": True,
            "settings": updated,
            "presets_imported": imported_presets,
            "message": f"Imported {len(filtered)} settings and {imported_presets} preset(s).",
        }

    # ── Health, Clipboard & Filesystem Helpers ────────────────────────────────
    def has_default_cookies(self) -> bool:
        try:
            return self.cookies_path.is_file()
        except OSError:
            return False

    def get_tool_health(self, force_refresh: bool = False) -> dict[str, Any]:
        if self._tool_cache is None or force_refresh:
            self._tool_cache = get_tool_versions()
        effective_out = self.ensure_output_dir()
        return {
            **self._tool_cache,
            "cookies_found": self.has_default_cookies(),
            "cookies_enabled": bool(self.settings.get("use_cookies")),
            "cookies_mode": str(self.settings.get("cookies_mode") or "auto"),
            "output_dir": str(effective_out),
            "output_dir_fallback": self._runtime_output_dir is not None,
            "output_dir_fallback_notice": self._output_dir_fallback_notice,
            "disk": check_disk_space(effective_out),
        }

    def get_clipboard_url(self) -> str:
        try:
            text = (pyperclip.paste() or "").strip()
            if is_safe_http_url(text) and parse_url_info(text)["is_youtube"]:
                return text
        except Exception:
            pass
        return ""

    def get_clipboard_text(self) -> str:
        try:
            return (pyperclip.paste() or "").strip()
        except Exception:
            return ""

    def open_output_folder(self) -> dict[str, Any]:
        try:
            out = self.ensure_output_dir()
            return os_open_directory(out)
        except Exception as exc:
            safe_log(self.logger, logging.WARNING, f"open_output_folder failed: {exc}")
            return {"ok": False, "message": "Could not open Downloads folder."}

    def _is_anchor_accessible(self, filepath: str) -> bool:
        return is_mount_accessible(filepath)

    def reveal_file(self, filepath: str) -> dict[str, Any]:
        try:
            if filepath and os.path.exists(filepath):
                return os_reveal_file(filepath)
            if filepath and self._is_anchor_accessible(filepath):
                removed = self.db.delete_download_record(filepath)
                return {
                    "ok": False,
                    "missing": True,
                    "removed": removed,
                    "message": "File was removed from disk — removed from Media Library.",
                }
            return {
                "ok": False,
                "missing": True,
                "removed": False,
                "message": "File or drive is currently unavailable.",
            }
        except Exception as exc:
            safe_log(self.logger, logging.WARNING, f"reveal_file failed: {exc}")
            return {"ok": False, "message": "Could not reveal file."}

    def copy_text_to_clipboard(self, text: str) -> dict[str, Any]:
        val = str(text or "")
        if not val:
            return {"ok": False, "message": "Nothing to copy."}
        try:
            pyperclip.copy(val)
            return {"ok": True, "text": val, "message": "Path copied to clipboard."}
        except Exception as exc:
            safe_log(self.logger, logging.WARNING, f"copy_text failed: {exc}")
            return {"ok": False, "message": "Could not copy path."}

    def copy_file_to_clipboard(self, filepath: str) -> dict[str, Any]:
        if not filepath:
            return {"ok": False, "filename": "", "path": "", "message": "File not found."}
        norm = os.path.normpath(filepath)
        filename = Path(norm).name
        if not os.path.exists(filepath):
            if self._is_anchor_accessible(filepath):
                removed = self.db.delete_download_record(filepath)
                return {
                    "ok": False,
                    "missing": True,
                    "removed": removed,
                    "filename": filename,
                    "path": norm,
                    "message": "File was removed from disk — removed from Media Library.",
                }
            return {
                "ok": False,
                "missing": True,
                "removed": False,
                "filename": filename,
                "path": norm,
                "message": "File or drive is currently unavailable.",
            }
        if sys.platform != "win32":
            try:
                pyperclip.copy(norm)
                return {
                    "ok": True,
                    "filename": filename,
                    "path": norm,
                    "message": "Copied file path to clipboard.",
                }
            except Exception as exc:
                safe_log(self.logger, logging.WARNING, f"copy_file POSIX clipboard unavailable: {exc}")
                return {
                    "ok": False,
                    "filename": filename,
                    "path": norm,
                    "message": "Clipboard tool not found (install xclip, xsel, or wl-clipboard).",
                }
        safe_path = norm.replace("'", "''")
        try:
            res = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    f"Set-Clipboard -LiteralPath '{safe_path}'",
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=8,
                creationflags=SUBPROCESS_FLAGS,
            )
            if res.returncode == 0:
                return {
                    "ok": True,
                    "filename": filename,
                    "path": norm,
                    "message": "Copied to clipboard — Press Ctrl+V in AE / PR",
                }
            return {"ok": False, "filename": filename, "path": norm, "message": "Clipboard copy failed."}
        except Exception as exc:
            safe_log(self.logger, logging.WARNING, f"copy_file failed: {exc}")
            return {"ok": False, "filename": filename, "path": norm, "message": "Clipboard copy failed."}

    def _cookies_args(self, force_cookies: bool = False) -> list[str]:
        if not self.has_default_cookies():
            return []
        if force_cookies or self.settings.get("cookies_mode") == "always":
            return ["--cookies", str(self.cookies_path)]
        return []

    def _should_retry_with_cookies(self, error_code: str, already_used_cookies: bool) -> bool:
        return (
            not already_used_cookies
            and self.settings.get("cookies_mode") == "auto"
            and self.has_default_cookies()
            and error_code in ("auth_cookies", "http_403")
        )

    # ── Metadata & Playlist Probing ───────────────────────────────────────────
    def fetch_info(self, url: str) -> dict[str, Any]:
        info_cls = parse_url_info(url)
        if not info_cls["valid"]:
            return {
                "ok": False,
                "is_playlist": False,
                "error_code": "invalid_url",
                "message": "Enter a valid http:// or https:// media URL.",
                "hint": "Paste a YouTube video, Short, playlist, or permitted media URL.",
            }

        def _build_cmd(force_cookies: bool) -> list[str]:
            c = [*get_ytdlp_base_cmd(), "--dump-single-json", "--no-warnings"]
            c.extend(self._cookies_args(force_cookies=force_cookies))
            c.append("--flat-playlist" if info_cls["is_pure_playlist"] else "--no-playlist")
            c.append(info_cls["url"])
            return c

        try:
            used_cookies = self.settings.get("cookies_mode") == "always" and self.has_default_cookies()
            res = subprocess.run(
                _build_cmd(force_cookies=False),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=build_subprocess_env(),
                timeout=28,
                creationflags=SUBPROCESS_FLAGS,
            )
            if res.returncode != 0 or not res.stdout.strip():
                diag = diagnose_error(res.stderr, res.returncode)
                if self._should_retry_with_cookies(diag["code"], used_cookies):
                    safe_log(self.logger, logging.INFO, f"fetch_info retrying with cookies after {diag['code']}")
                    res = subprocess.run(
                        _build_cmd(force_cookies=True),
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        env=build_subprocess_env(),
                        timeout=28,
                        creationflags=SUBPROCESS_FLAGS,
                    )
            if res.returncode != 0 or not res.stdout.strip():
                diag = diagnose_error(res.stderr, res.returncode)
                safe_log(self.logger, logging.WARNING, f"fetch_info failed ({diag['code']}): {res.stderr[:400]}")
                return {
                    "ok": False,
                    "is_playlist": info_cls["is_playlist"],
                    "error_code": diag["code"],
                    "message": diag["message"],
                    "hint": diag["hint"],
                }

            info = json.loads(res.stdout.splitlines()[0])
            is_pl = info_cls["is_playlist"] or (info.get("_type") == "playlist")
            raw_id = str(info.get("id") or "")
            source_id = info_cls["source_id"] or (
                f"yt:{raw_id}" if info_cls["is_youtube"] and raw_id else (f"id:{raw_id}" if raw_id else "")
            )

            thumb = info.get("thumbnail") or ""
            if not thumb and info.get("thumbnails"):
                thumb = info["thumbnails"][-1].get("url", "")
            if not thumb and info.get("entries"):
                first = info["entries"][0] or {}
                thumbs = first.get("thumbnails") or []
                thumb = first.get("thumbnail") or (thumbs[-1].get("url", "") if thumbs else "")

            duration = info.get("duration_string") or format_duration(info.get("duration"))
            count = len(info.get("entries") or []) if info_cls["is_pure_playlist"] else 0

            if info_cls["is_pure_playlist"]:
                video_opts = [
                    {"value": "auto", "label": "Auto — Best Preferred", "meta": "Smart Select", "hdr": False, "pr_ae": True},
                    {"value": "2160_0", "label": "4K · 2160p", "meta": "Ultra HD", "hdr": False, "pr_ae": False},
                    {"value": "1440_0", "label": "2K · 1440p", "meta": "QHD", "hdr": False, "pr_ae": False},
                    {"value": "1080_0", "label": "1080p", "meta": "Full HD", "hdr": False, "pr_ae": True},
                    {"value": "720_0", "label": "720p", "meta": "HD", "hdr": False, "pr_ae": True},
                    {"value": "480_0", "label": "480p", "meta": "SD", "hdr": False, "pr_ae": True},
                ]
                audio_opts = [
                    {"value": "auto", "label": "Auto — Best Preferred", "meta": "MP3 320k"},
                    {"value": "mp3_192", "label": "MP3 · 192 kbps", "meta": "High"},
                    {"value": "mp3_128", "label": "MP3 · 128 kbps", "meta": "Compact"},
                    {"value": "m4a", "label": "M4A · Native AAC", "meta": "Fast"},
                    {"value": "wav", "label": "WAV · Studio 48kHz", "meta": "Lossless"},
                    {"value": "flac", "label": "FLAC · Lossless", "meta": "Archive"},
                ]
                audio_langs: list[dict[str, str]] = []
                sub_langs: list[dict[str, Any]] = []
                is_hdr = False
            else:
                formats = info.get("formats") or []
                video_opts = sort_video_options(formats)
                audio_opts = sort_audio_options(formats)
                audio_langs = extract_audio_languages(formats)
                sub_langs = extract_subtitle_languages(info)
                is_hdr = detect_hdr(formats)

            dup = self.db.find_download_by_source_id(source_id) if source_id else None
            if dup and not os.path.exists(dup.get("filepath", "")):
                dup = None

            return {
                "ok": True,
                "url": info_cls["url"],
                "source_id": source_id,
                "title": info.get("title") or "Untitled Media",
                "channel": info.get("uploader") or info.get("channel") or "Media",
                "thumbnail": thumb,
                "duration": f"{count} items" if count else (duration or "Ready"),
                "duration_sec": float(info.get("duration") or 0),
                "is_playlist": is_pl,
                "is_pure_playlist": info_cls["is_pure_playlist"],
                "is_hdr": is_hdr,
                "video_options": video_opts,
                "audio_options": audio_opts,
                "audio_languages": audio_langs,
                "subtitle_languages": sub_langs,
                "duplicate": dup,
            }
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "is_playlist": info_cls["is_playlist"],
                "error_code": "timeout",
                "message": "Metadata scan timed out.",
                "hint": "The site took too long to respond. Try again or check your connection.",
            }
        except Exception as exc:
            safe_log(self.logger, logging.ERROR, f"fetch_info exception: {exc}")
            return {
                "ok": False,
                "is_playlist": info_cls["is_playlist"],
                "error_code": "error",
                "message": "Could not inspect link.",
                "hint": "Verify the URL or enable cookies.txt in Settings.",
            }

    def fetch_playlist_entries(self, url: str, max_items: int = 200) -> dict[str, Any]:
        info_cls = parse_url_info(url)
        if not info_cls["valid"]:
            return {"ok": False, "message": "Enter a valid playlist or channel URL.", "entries": []}

        def _build_cmd(force_cookies: bool) -> list[str]:
            c = [
                *get_ytdlp_base_cmd(),
                "--flat-playlist",
                "--dump-single-json",
                "--no-warnings",
                "--playlist-end",
                str(max(1, min(500, int(max_items)))),
            ]
            c.extend(self._cookies_args(force_cookies=force_cookies))
            c.append(info_cls["url"])
            return c

        try:
            used_cookies = self.settings.get("cookies_mode") == "always" and self.has_default_cookies()
            res = subprocess.run(
                _build_cmd(force_cookies=False),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=build_subprocess_env(),
                timeout=40,
                creationflags=SUBPROCESS_FLAGS,
            )
            if res.returncode != 0 or not res.stdout.strip():
                diag = diagnose_error(res.stderr, res.returncode)
                if self._should_retry_with_cookies(diag["code"], used_cookies):
                    safe_log(self.logger, logging.INFO, f"fetch_playlist_entries retrying with cookies after {diag['code']}")
                    res = subprocess.run(
                        _build_cmd(force_cookies=True),
                        stdin=subprocess.DEVNULL,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        env=build_subprocess_env(),
                        timeout=40,
                        creationflags=SUBPROCESS_FLAGS,
                    )
            if res.returncode != 0 or not res.stdout.strip():
                diag = diagnose_error(res.stderr, res.returncode)
                safe_log(self.logger, logging.WARNING, f"fetch_playlist_entries failed ({diag['code']}): {res.stderr[:400]}")
                return {"ok": False, "message": diag["message"], "hint": diag["hint"], "entries": []}

            data = json.loads(res.stdout.splitlines()[0])
            raw_entries = data.get("entries") or []
            existing_ids = self.db.get_all_source_ids()
            playlist_title = str(data.get("title") or data.get("uploader") or "Playlist")

            entries: list[dict[str, Any]] = []
            for idx, e in enumerate(raw_entries, start=1):
                if not isinstance(e, dict):
                    continue
                vid_id = str(e.get("id") or "")
                entry_url = str(e.get("url") or e.get("webpage_url") or "")
                if entry_url and not entry_url.startswith("http") and info_cls["is_youtube"] and vid_id:
                    entry_url = f"https://www.youtube.com/watch?v={vid_id}"
                if not is_safe_http_url(entry_url):
                    continue
                source_id = extract_source_id(entry_url) or (
                    f"yt:{vid_id}" if info_cls["is_youtube"] and vid_id else (f"id:{vid_id}" if vid_id else "")
                )
                thumbs = e.get("thumbnails") or []
                thumb = e.get("thumbnail") or (thumbs[-1].get("url", "") if thumbs else "")
                dur_sec = float(e.get("duration") or 0)
                is_short = ("/shorts/" in entry_url.lower()) or (0 < dur_sec <= 61)
                entries.append(
                    {
                        "index": idx,
                        "id": vid_id,
                        "source_id": source_id,
                        "url": entry_url,
                        "title": str(e.get("title") or f"Item {idx}"),
                        "channel": str(e.get("uploader") or e.get("channel") or data.get("uploader") or ""),
                        "duration_sec": dur_sec,
                        "duration": format_duration(dur_sec) or "—",
                        "upload_date": str(e.get("upload_date") or ""),
                        "thumbnail": thumb,
                        "is_short": is_short,
                        "already_downloaded": bool(source_id and source_id in existing_ids),
                    }
                )

            return {
                "ok": True,
                "title": playlist_title,
                "channel": str(data.get("uploader") or data.get("channel") or ""),
                "count": len(entries),
                "entries": entries,
            }
        except subprocess.TimeoutExpired:
            return {"ok": False, "message": "Playlist scan timed out.", "entries": []}
        except Exception as exc:
            safe_log(self.logger, logging.ERROR, f"fetch_playlist_entries error: {exc}")
            return {"ok": False, "message": "Could not load playlist entries.", "entries": []}

    # ── Format Selectors & Command Builders ───────────────────────────────────
    def _video_format_str(self, quality: str, codec: str, audio_lang: str = "") -> str:
        lang_f = f"[language={audio_lang}]" if audio_lang else ""
        ba_m4a = f"ba{lang_f}[ext=m4a]/ba[ext=m4a]" if lang_f else "ba[ext=m4a]"
        ba_any = f"ba{lang_f}/ba" if lang_f else "ba"

        if not quality or quality == "auto":
            if codec == "h264":
                return f"bv*[vcodec^=avc1]+{ba_m4a}/bv*[ext=mp4]+{ba_m4a}/bv*+{ba_any}/b"
            return f"bv*+{ba_any}/b"

        parts = str(quality).split("_")
        h = parts[0]
        if not h.isdigit():
            return f"bv*+{ba_any}/b"
        fps = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
        fps_f = f"[fps<={fps + 1}]" if fps > 0 else ""

        if codec == "h264":
            return (
                f"bv*[height={h}]{fps_f}[vcodec^=avc1]+{ba_m4a}/"
                f"bv*[height={h}]{fps_f}[ext=mp4]+{ba_m4a}/"
                f"bv*[height={h}]{fps_f}+{ba_m4a}/"
                f"bv*[height<={h}][vcodec^=avc1]+{ba_m4a}/"
                f"bv*[height<={h}]+{ba_any}/b"
            )
        return f"bv*[height={h}]{fps_f}+{ba_any}/bv*[height<={h}]+{ba_any}/b"

    def _audio_format_str(self, quality: str, audio_lang: str = "") -> str:
        if quality.startswith("fmt:"):
            return quality.split(":", 1)[1]
        lang_f = f"[language={audio_lang}]" if audio_lang else ""
        return f"ba{lang_f}[ext=m4a]/ba[ext=m4a]/ba{lang_f}/ba"

    def _compute_target_dir(self, item: dict[str, Any]) -> Path:
        base_out = self.output_dir
        mode = str(item.get("mode") or "video")
        auto_sub = self.settings.get("auto_subfolder", "none")

        subdir_parts: list[str] = []
        explicit_sub = str(item.get("output_subdir") or "").strip()
        if explicit_sub:
            subdir_parts.append(sanitize_subfolder(explicit_sub))
        elif item.get("playlist_title"):
            subdir_parts.append(sanitize_subfolder(str(item["playlist_title"])))
        elif auto_sub == "mode":
            subdir_parts.append(sanitize_subfolder(mode.title()))
        elif auto_sub == "channel" and item.get("channel"):
            subdir_parts.append(sanitize_subfolder(str(item["channel"])))

        return base_out.joinpath(*subdir_parts) if subdir_parts else base_out

    def _compute_output_template(
        self,
        item: dict[str, Any],
        staging_dir: Path | None = None,
        clip_tag: str = "",
        fixed_stem: str = "",
    ) -> str:
        target_dir = staging_dir if staging_dir is not None else self._compute_target_dir(item)
        if fixed_stem:
            return str(target_dir / f"{fixed_stem}.%(ext)s")

        tpl = (self.settings.get("filename_template") or "%(title)s.%(ext)s").strip()
        tpl = tpl.replace("..", "").lstrip("/\\") or "%(title)s.%(ext)s"
        if clip_tag:
            if ".%(ext)s" in tpl:
                tpl = tpl.replace(".%(ext)s", f"{clip_tag}.%(ext)s", 1)
            else:
                tpl = f"{tpl}{clip_tag}"

        pl_idx = int(item.get("playlist_index") or 0)
        if pl_idx > 0 and "%(playlist_index)" not in tpl:
            tpl = f"{pl_idx:02d} - {tpl}"
        return str(target_dir / tpl)

    def _clip_output_ext(self, item: dict[str, Any]) -> str:
        mode = str(item.get("mode") or "video")
        s = self.settings
        container = str(item.get("container") or s.get("default_container") or "mp4").lower()
        studio_audio = bool(item.get("studio_audio", s.get("studio_audio", False)))
        quality = str(item.get("quality") or "auto")
        if mode == "audio":
            if studio_audio or quality == "wav" or container == "wav":
                return "wav"
            if quality == "flac" or container == "flac":
                return "flac"
            if quality == "m4a" or container == "m4a":
                return "m4a"
            return "mp3"
        return container if container in ("mp4", "mkv", "webm") else "mp4"

    def _codec_args_for_clip(
        self,
        item: dict[str, Any],
        target_ext: str,
        acodec_in: str,
        exact_cut: bool,
        prefer_nvenc: bool = True,
    ) -> list[str]:
        mode = str(item.get("mode") or "video")
        studio_audio = bool(item.get("studio_audio", self.settings.get("studio_audio", False)))
        quality = str(item.get("quality") or "auto")

        if mode == "audio":
            if studio_audio:
                return ["-vn", "-ar", "48000", "-ac", "2", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "pcm_s16le"]
            if target_ext == "wav":
                return ["-vn", "-c:a", "pcm_s16le"]
            if target_ext == "flac":
                return ["-vn", "-c:a", "flac"]
            if target_ext == "m4a":
                if not exact_cut and _audio_codec_is_mp4_safe(acodec_in) and (acodec_in or "").lower().startswith("mp4a"):
                    return ["-vn", "-c:a", "copy"]
                return ["-vn", "-c:a", "aac", "-b:a", "256k"]
            br = "192k" if quality == "mp3_192" else ("128k" if quality == "mp3_128" else "320k")
            return ["-vn", "-c:a", "libmp3lame", "-b:a", br]

        # Video mode
        if exact_cut:
            if target_ext == "webm":
                return ["-c:v", "libvpx-vp9", "-crf", "28", "-b:v", "0", "-c:a", "libopus", "-b:a", "128k"]
            nvenc_ok = prefer_nvenc and bool(self.get_tool_health(False).get("nvenc"))
            v_args = (
                ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20"]
                if nvenc_ok
                else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
            )
            extra = ["-movflags", "+faststart"] if target_ext == "mp4" else []
            return [*v_args, "-c:a", "aac", "-b:a", "192k", *extra]

        # Fast keyframe copy mode
        if target_ext == "mp4":
            if acodec_in and not _audio_codec_is_mp4_safe(acodec_in):
                return ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
            return ["-c", "copy", "-movflags", "+faststart"]
        return ["-c", "copy"]

    def build_download_command(
        self,
        item: dict[str, Any],
        staging_dir: Path | None = None,
        fixed_stem: str = "",
        force_cookies: bool = False,
    ) -> list[str]:
        """Build a clean native yt-dlp command (never uses --download-sections)."""
        s = self.settings
        url = str(item.get("url") or "").strip()
        mode = str(item.get("mode") or "video")
        quality = str(item.get("quality") or "auto")
        codec = str(item.get("codec") or s.get("default_codec") or "h264")
        container = str(item.get("container") or s.get("default_container") or "mp4").lower()
        audio_lang = str(item.get("audio_lang") or "").strip()
        sub_mode = str(item.get("sub_mode") or "none").lower()
        sub_langs = str(item.get("sub_langs") or "en").strip() or "en"
        embed_chapters = bool(item.get("embed_chapters", s.get("embed_chapters", True)))
        embed_art = bool(item.get("embed_art", s.get("embed_art", True)))
        sponsorblock = bool(item.get("sponsorblock", s.get("sponsorblock", False)))
        studio_audio = bool(item.get("studio_audio", s.get("studio_audio", False)))
        if s.get("parallel_fragments_enabled", True):
            conc_frags = max(1, min(16, int(s.get("concurrent_fragments") or 4)))
        else:
            conc_frags = 1
        force_ipv4 = bool(s.get("force_ipv4", True))

        out_template = self._compute_output_template(item, staging_dir=staging_dir, fixed_stem=fixed_stem)

        cmd = [
            *get_ytdlp_base_cmd(),
            "--no-quiet",
            "--no-simulate",
            "--newline",
            "--no-colors",
            "--progress",
            "--windows-filenames",
            "--continue",
            "--part",
            "--concurrent-fragments",
            str(conc_frags),
            "--buffer-size",
            "16K",
            "--retries",
            "5",
            "--fragment-retries",
            "5",
            "--print",
            f"before_dl:{META_MARKER}%(title)s\t%(uploader)s\t%(channel)s",
            "--print",
            f"after_move:{META_MARKER}%(title)s\t%(uploader)s\t%(channel)s",
            "--print",
            f"after_move:{FINAL_PATH_MARKER}%(filepath)s",
            "-o",
            out_template,
        ]

        if force_ipv4:
            cmd.append("--force-ipv4")

        ff_dir = find_ffmpeg_dir()
        if ff_dir:
            cmd.extend(["--ffmpeg-location", ff_dir])

        speed_kbps = int(s.get("speed_limit_kbps") or 0)
        if speed_kbps > 0:
            cmd.extend(["--limit-rate", f"{speed_kbps}K"])

        cmd.extend(self._cookies_args(force_cookies=force_cookies))

        if sponsorblock and mode in ("video", "playlist", "audio") and not fixed_stem:
            cmd.extend(["--sponsorblock-remove", "sponsor,intro,outro,selfpromo"])

        if mode in ("video", "playlist"):
            cmd.append("--yes-playlist" if mode == "playlist" else "--no-playlist")
            cmd.extend(["-f", self._video_format_str(quality, codec, audio_lang)])
            if container not in ("mp4", "mkv", "webm"):
                container = "mp4"
            cmd.extend(["--merge-output-format", container])
            if embed_chapters and not fixed_stem:
                cmd.append("--embed-chapters")
            if not fixed_stem:
                if sub_mode == "embed":
                    cmd.extend(["--write-subs", "--write-auto-subs", "--sub-langs", sub_langs, "--embed-subs"])
                elif sub_mode == "sidecar":
                    cmd.extend(["--write-subs", "--write-auto-subs", "--sub-langs", sub_langs, "--convert-subs", "srt"])
        elif mode == "audio":
            cmd.append("--no-playlist")
            if fixed_stem:
                # Tier 2 staging downloads best native audio; local FFmpeg trims & encodes cleanly
                cmd.extend(["-f", self._audio_format_str(quality, audio_lang)])
            elif studio_audio:
                cmd.extend(
                    [
                        "-x",
                        "--audio-format",
                        "wav",
                        "--postprocessor-args",
                        "ExtractAudio:-ar 48000 -af loudnorm=I=-14:TP=-1.5:LRA=11",
                    ]
                )
            elif quality.startswith("fmt:"):
                cmd.extend(["-f", quality.split(":", 1)[1]])
            elif quality == "wav" or container == "wav":
                cmd.extend(["-x", "--audio-format", "wav"])
            elif quality == "flac" or container == "flac":
                cmd.extend(["-x", "--audio-format", "flac"])
            elif quality == "mp3_192":
                cmd.extend(["-x", "--audio-format", "mp3", "--audio-quality", "192K"])
            elif quality == "mp3_128":
                cmd.extend(["-x", "--audio-format", "mp3", "--audio-quality", "128K"])
            elif quality == "m4a" or container == "m4a":
                lang_f = f"[language={audio_lang}]" if audio_lang else ""
                cmd.extend(["-f", f"ba{lang_f}[ext=m4a]/ba[ext=m4a]/ba", "-x", "--audio-format", "m4a"])
            else:
                cmd.extend(["-x", "--audio-format", "mp3", "--audio-quality", "320K"])

            if not fixed_stem and embed_art and not studio_audio and quality not in ("wav",):
                cmd.append("--embed-thumbnail")
            if not fixed_stem and embed_chapters and not studio_audio:
                cmd.append("--embed-chapters")
        elif mode == "subs":
            cmd.extend(
                [
                    "--no-playlist",
                    "--skip-download",
                    "--write-subs",
                    "--write-auto-subs",
                    "--sub-langs",
                    sub_langs or "en.*,hi.*,gu.*",
                    "--convert-subs",
                    "srt",
                ]
            )
        elif mode == "thumbnail":
            cmd.extend(
                [
                    "--no-playlist",
                    "--skip-download",
                    "--write-thumbnail",
                    "--convert-thumbnails",
                    "png",
                ]
            )

        cmd.append(url)
        return cmd

    def build_tier1_ffmpeg_command(
        self,
        streams: list[dict[str, Any]],
        out_path: Path,
        item: dict[str, Any],
        clip_info: dict[str, Any],
        prefer_nvenc: bool = True,
    ) -> list[str]:
        """Build direct FFmpeg fast-seek command with -progress pipe:1 and per-input headers."""
        mode = str(item.get("mode") or "video")
        exact_cut = bool(item.get("exact_clip_cut", self.settings.get("exact_clip_cut", False)))
        target_ext = out_path.suffix.lstrip(".").lower() or self._clip_output_ext(item)
        start_sec = float(clip_info.get("start_sec") or 0.0)
        duration_sec = clip_info.get("duration_sec")

        ffmpeg_exe = _resolve_ffmpeg_exe()
        cmd = [
            ffmpeg_exe,
            "-hide_banner",
            "-nostdin",
            "-y",
            "-loglevel",
            "warning",
            "-progress",
            "pipe:1",
            "-stats_period",
            "0.5",
        ]

        # Select inputs cleanly
        if mode == "audio":
            audio_s = next((s for s in streams if s.get("acodec") not in (None, "none", "")), streams[0])
            inputs = [audio_s]
            acodec_in = str(audio_s.get("acodec") or "")
        else:
            inputs = streams[:2]
            acodec_in = ""
            for s in inputs:
                if s.get("acodec") not in (None, "none", ""):
                    acodec_in = str(s.get("acodec") or "")

        for s in inputs:
            url = str(s.get("url") or "")
            proto = str(s.get("protocol") or "").lower()
            if url.lower().startswith(("http://", "https://")) and "m3u8" not in proto:
                cmd.extend(["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5"])
            hdr_blob = _format_ffmpeg_headers(s.get("http_headers"))
            if hdr_blob:
                cmd.extend(["-headers", hdr_blob])
            if start_sec > 0:
                cmd.extend(["-ss", f"{start_sec:.3f}"])
            if duration_sec is not None:
                cmd.extend(["-t", f"{float(duration_sec):.3f}"])
            cmd.extend(["-i", url])

        if mode == "audio":
            cmd.extend(["-map", "0:a:0"])
        elif len(inputs) >= 2:
            cmd.extend(["-map", "0:v:0", "-map", "1:a:0"])
        else:
            cmd.extend(["-map", "0:v:0", "-map", "0:a:0?"])

        cmd.extend(self._codec_args_for_clip(item, target_ext, acodec_in, exact_cut, prefer_nvenc=prefer_nvenc))
        cmd.append(str(out_path))
        return cmd

    def build_local_trim_command(
        self,
        src_path: Path,
        out_path: Path,
        item: dict[str, Any],
        clip_info: dict[str, Any],
        acodec_in: str = "",
        prefer_nvenc: bool = True,
    ) -> list[str]:
        """Build local SSD FFmpeg trim command for Tier 2 fallback."""
        mode = str(item.get("mode") or "video")
        exact_cut = bool(item.get("exact_clip_cut", self.settings.get("exact_clip_cut", False)))
        target_ext = out_path.suffix.lstrip(".").lower() or self._clip_output_ext(item)
        start_sec = float(clip_info.get("start_sec") or 0.0)
        duration_sec = clip_info.get("duration_sec")

        cmd = [
            _resolve_ffmpeg_exe(),
            "-hide_banner",
            "-nostdin",
            "-y",
            "-loglevel",
            "warning",
            "-progress",
            "pipe:1",
            "-stats_period",
            "0.5",
        ]
        if start_sec > 0:
            cmd.extend(["-ss", f"{start_sec:.3f}"])
        cmd.extend(["-i", str(src_path)])
        if duration_sec is not None:
            cmd.extend(["-t", f"{float(duration_sec):.3f}"])
        if mode == "audio":
            cmd.extend(["-map", "0:a:0"])
        else:
            cmd.extend(["-map", "0:v:0", "-map", "0:a:0?"])

        cmd.extend(self._codec_args_for_clip(item, target_ext, acodec_in, exact_cut, prefer_nvenc=prefer_nvenc))
        cmd.append(str(out_path))
        return cmd

    # ── Clip Stream Resolution & Two-Tier Execution ───────────────────────────
    def _resolve_clip_streams(
        self,
        item: dict[str, Any],
        cancel_event: threading.Event,
        register_proc: Callable[[Any], None],
    ) -> dict[str, Any]:
        mode = str(item.get("mode") or "video")
        quality = str(item.get("quality") or "auto")
        codec = str(item.get("codec") or self.settings.get("default_codec") or "h264")
        audio_lang = str(item.get("audio_lang") or "").strip()
        fmt = self._audio_format_str(quality, audio_lang) if mode == "audio" else self._video_format_str(quality, codec, audio_lang)

        def _build_resolve_cmd(force_cookies: bool) -> list[str]:
            c = [
                *get_ytdlp_base_cmd(),
                "--dump-single-json",
                "--no-warnings",
                "--no-playlist",
                "-f",
                fmt,
            ]
            c.extend(self._cookies_args(force_cookies=force_cookies))
            c.append(str(item.get("url") or "").strip())
            return c

        used_cookies = self.settings.get("cookies_mode") == "always" and self.has_default_cookies()
        stdout_lines: list[str] = []
        res = self._runner.run(
            _build_resolve_cmd(force_cookies=False),
            cancel_event=cancel_event,
            register_proc=register_proc,
            on_stdout=lambda ln: (stdout_lines.append(ln), False)[1],
            idle_timeout_sec=35.0,
        )
        if res["cancelled"]:
            return {"ok": False, "cancelled": True}
        if res["returncode"] != 0 or not stdout_lines:
            diag = diagnose_error("\n".join(res["stderr_tail"]), res["returncode"])
            if self._should_retry_with_cookies(diag["code"], used_cookies):
                safe_log(self.logger, logging.INFO, f"_resolve_clip_streams retrying with cookies after {diag['code']}")
                stdout_lines.clear()
                res = self._runner.run(
                    _build_resolve_cmd(force_cookies=True),
                    cancel_event=cancel_event,
                    register_proc=register_proc,
                    on_stdout=lambda ln: (stdout_lines.append(ln), False)[1],
                    idle_timeout_sec=35.0,
                )
                if res["cancelled"]:
                    return {"ok": False, "cancelled": True}
        if res["returncode"] != 0 or not stdout_lines:
            diag = diagnose_error("\n".join(res["stderr_tail"]), res["returncode"])
            safe_log(self.logger, logging.WARNING, f"Stream resolve failed ({diag['code']}): {' | '.join(res['stderr_tail'][-4:])}")
            return {"ok": False, "diag": diag}

        try:
            info = json.loads(stdout_lines[0])
        except Exception as exc:
            safe_log(self.logger, logging.WARNING, f"Stream JSON parse failed: {exc}")
            return {"ok": False, "diag": diagnose_error(str(exc))}

        req_fmts = info.get("requested_formats") or []
        top_headers = info.get("http_headers") or {}
        streams: list[dict[str, Any]] = []
        if req_fmts:
            for rf in req_fmts:
                if rf.get("url"):
                    streams.append(
                        {
                            "url": rf["url"],
                            "http_headers": rf.get("http_headers") or top_headers,
                            "vcodec": rf.get("vcodec") or "",
                            "acodec": rf.get("acodec") or "",
                            "ext": rf.get("ext") or "",
                            "protocol": rf.get("protocol") or "",
                        }
                    )
        elif info.get("url"):
            streams.append(
                {
                    "url": info["url"],
                    "http_headers": top_headers,
                    "vcodec": info.get("vcodec") or "",
                    "acodec": info.get("acodec") or "",
                    "ext": info.get("ext") or "",
                    "protocol": info.get("protocol") or "",
                }
            )

        return {
            "ok": True,
            "streams": streams,
            "title": str(info.get("title") or item.get("title") or "Clip"),
            "channel": str(info.get("uploader") or info.get("channel") or item.get("channel") or ""),
            "duration_sec": float(info.get("duration") or 0),
        }

    def _run_ffmpeg_with_kv_progress(
        self,
        cmd: list[str],
        clip_dur: float | None,
        stage_prefix: str,
        on_progress: Callable[[dict[str, Any]], None],
        cancel_event: threading.Event,
        register_proc: Callable[[Any], None],
        startup_timeout_sec: float | None,
        idle_timeout_sec: float,
        pct_scale: tuple[float, float] = (0.0, 99.0),
    ) -> dict[str, Any]:
        """Run FFmpeg with structured -progress pipe:1 key=value parsing."""
        kv_buf: dict[str, str] = {}
        last_bytes = 0.0
        last_ts = 0.0
        lo, hi = pct_scale

        def _on_stdout(line: str) -> bool:
            nonlocal last_bytes, last_ts
            if "=" not in line:
                return False
            k, v = line.split("=", 1)
            key = k.strip()
            kv_buf[key] = v.strip()
            if key != "progress":
                return False

            prog = parse_ffmpeg_progress_kv(kv_buf, clip_dur)
            kv_buf.clear()

            now = time.monotonic()
            bps = prog["speed_bps"]
            tot_sz = prog["total_size"]
            if tot_sz > 0 and last_ts > 0 and (now - last_ts) >= 0.2:
                delta_b = tot_sz - last_bytes
                if delta_b > 0:
                    bps = delta_b / (now - last_ts)
            if tot_sz > 0:
                last_bytes = tot_sz
                last_ts = now

            raw_pct = prog["percent"]
            scaled_pct = lo + ((hi - lo) * (raw_pct / 100.0))
            el_lbl = format_duration(prog["elapsed_sec"]) or "0:00"
            tot_lbl = format_duration(clip_dur) if clip_dur else "?"
            spd_lbl = format_speed(bps) if bps > 0 else prog["speed"]
            on_progress(
                {
                    "status": "processing",
                    "percent": round(min(hi, max(lo, scaled_pct)), 1),
                    "speed": spd_lbl,
                    "speed_bps": bps,
                    "eta": prog["eta"],
                    "status_text": f"{stage_prefix} ({el_lbl} / {tot_lbl})...",
                }
            )
            return prog["elapsed_sec"] > 0 or tot_sz > 0

        return self._runner.run(
            cmd,
            cancel_event=cancel_event,
            register_proc=register_proc,
            on_stdout=_on_stdout,
            startup_timeout_sec=startup_timeout_sec,
            idle_timeout_sec=idle_timeout_sec,
        )

    def _run_clip_download(
        self,
        item: dict[str, Any],
        clip_info: dict[str, Any],
        target_dir: Path,
        staging_dir: Path,
        on_progress: Callable[[dict[str, Any]], None],
        cancel_event: threading.Event,
        register_proc: Callable[[Any], None],
        has_other_active_tasks_fn: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        """Two-Tier Clip Slicer: Tier 1 direct FFmpeg fast-seek -> Tier 2 native yt-dlp + local trim."""
        t0 = time.monotonic()
        mode = str(item.get("mode") or "video")
        exact_cut = bool(item.get("exact_clip_cut", self.settings.get("exact_clip_cut", False)))
        target_ext = self._clip_output_ext(item)
        start_sec = float(clip_info.get("start_sec") or 0.0)
        end_sec = clip_info.get("end_sec")
        clip_dur = clip_info.get("duration_sec")
        clip_tag = format_clip_tag(start_sec, end_sec)

        on_progress(
            {
                "status": "resolving",
                "percent": 0.0,
                "speed": "—",
                "speed_bps": 0.0,
                "eta": "—",
                "status_text": "Resolving streams...",
            }
        )
        resolved = self._resolve_clip_streams(item, cancel_event, register_proc)
        if resolved.get("cancelled"):
            return {"status": "cancelled"}
        if not resolved.get("ok"):
            diag = resolved.get("diag") or diagnose_error("resolve failed")
            return {
                "status": "failed",
                "error_code": diag["code"],
                "error_message": diag["message"],
                "error_hint": diag["hint"],
                "retryable": bool(diag.get("retryable")),
            }

        resolved_title = resolved["title"]
        resolved_channel = resolved["channel"]
        resolved_dur = float(resolved.get("duration_sec") or 0)
        if resolved_dur > 0:
            recheck = validate_clip_range(
                str(item.get("start_time") or ""),
                str(item.get("end_time") or ""),
                max_duration_sec=resolved_dur,
            )
            if not recheck.get("ok"):
                self.cleanup_task_artifacts(item.get("id"), staging_dir=staging_dir, output_dir=target_dir)
                return {
                    "status": "failed",
                    "error_code": "invalid_clip_range",
                    "error_message": str(recheck.get("message") or "Invalid clip range."),
                    "error_hint": "Adjust From / To timestamps within the video duration.",
                    "retryable": False,
                }
        if clip_dur is None and resolved_dur > start_sec:
            clip_dur = resolved_dur - start_sec
        base_stem = sanitize_windows_filename(f"{resolved_title}{clip_tag}", max_len=150)
        staged_out = staging_dir / f"{base_stem}.{target_ext}"
        item_enriched = {**item, "title": resolved_title, "channel": resolved_channel}

        should_cleanup = True
        try:

            # ── TIER 1: Direct Controlled FFmpeg Fast-Seek (non-YT or HLS m3u8 only) ──
            streams = resolved.get("streams") or []
            allow_t1 = _should_attempt_tier1(str(item.get("url") or ""), streams)
            tier1_reason = "no_direct_stream_url" if not streams else "youtube_direct_skipped"
            if allow_t1:
                on_progress(
                    {
                        "status": "processing",
                        "percent": 0.0,
                        "speed": "—",
                        "speed_bps": 0.0,
                        "eta": "—",
                        "status_text": "Slicing clip (fast-seek)...",
                    }
                )
                t1_cmd = self.build_tier1_ffmpeg_command(
                    streams,
                    staged_out,
                    item_enriched,
                    {**clip_info, "duration_sec": clip_dur},
                    prefer_nvenc=exact_cut,
                )
                safe_log(self.logger, logging.INFO, f"Clip {item.get('id')}: starting Tier 1 direct ffmpeg fast-seek")
                t1_res = self._run_ffmpeg_with_kv_progress(
                    t1_cmd,
                    clip_dur=clip_dur,
                    stage_prefix="Slicing clip",
                    on_progress=on_progress,
                    cancel_event=cancel_event,
                    register_proc=register_proc,
                    startup_timeout_sec=12.0,
                    idle_timeout_sec=30.0,
                    pct_scale=(0.0, 99.0),
                )
                if t1_res["cancelled"]:
                    should_cleanup = False
                    return {"status": "cancelled"}

                if t1_res["returncode"] == 0 and staged_out.is_file() and staged_out.stat().st_size > 0:
                    on_progress({"status": "processing", "percent": 99.0, "status_text": f"Finalizing {target_ext.upper()}..."})
                    moved = self._finalize_staged_files(staging_dir, target_dir, str(staged_out), item_enriched)
                    elapsed = round(time.monotonic() - t0, 2)
                    safe_log(
                        self.logger,
                        logging.INFO,
                        f"Completed clip {item.get('id')} via Tier 1 in {elapsed}s -> {moved['output_filename']}",
                    )
                    return {
                        "status": "completed",
                        "tier": 1,
                        "elapsed_sec": elapsed,
                        "output_path": moved["output_path"],
                        "output_filename": moved["output_filename"],
                        "was_renamed": moved["was_renamed"],
                        "percent": 100.0,
                    }

                # Clean failed Tier 1 partial artifact before falling back
                if staged_out.exists():
                    staged_out.unlink(missing_ok=True)
                tier1_reason = (
                    "startup_timeout_12s"
                    if t1_res["startup_timeout"]
                    else ("idle_timeout_30s" if t1_res["idle_timeout"] else f"rc={t1_res['returncode']}")
                )
                safe_log(
                    self.logger,
                    logging.WARNING,
                    f"Clip {item.get('id')}: Tier 1 fell back ({tier1_reason}). Tail: {' | '.join(t1_res['stderr_tail'][-4:])}",
                )

            # ── TIER 2: Guaranteed Native yt-dlp + Local FFmpeg Trim ──────────────
            t2_status = (
                "Downloading & trimming locally..."
                if tier1_reason == "youtube_direct_skipped"
                else "Fast-seek unavailable • Downloading & trimming locally..."
            )
            on_progress(
                {
                    "status": "downloading",
                    "percent": 0.0,
                    "speed": "—",
                    "speed_bps": 0.0,
                    "eta": "—",
                    "status_text": t2_status,
                }
            )
            safe_log(self.logger, logging.INFO, f"Clip {item.get('id')}: starting Tier 2 native download + local trim ({tier1_reason})")
            detected_src = ""
            last_dest = ""
            t2_idle_ref = [60.0]

            def _on_t2_stdout(line: str) -> bool:
                nonlocal detected_src, last_dest
                if line.startswith(FINAL_PATH_MARKER):
                    detected_src = line[len(FINAL_PATH_MARKER):].strip()
                    return True
                if _is_post_proc_line(line):
                    t2_idle_ref[0] = 600.0
                    on_progress({"status": "processing", "percent": 85.0, "speed": "—", "speed_bps": 0.0, "eta": "—", "status_text": "Merging streams..."})
                    return True
                m = PROGRESS_RE.search(line)
                if m:
                    pct_dl = float(m.group(1))
                    spd = m.group(3)
                    eta = m.group(4)
                    bps = parse_speed_to_bps(spd)
                    on_progress(
                        {
                            "status": "downloading",
                            "percent": round(pct_dl * 0.85, 1),
                            "speed": spd,
                            "speed_bps": bps,
                            "eta": eta,
                            "status_text": t2_status,
                        }
                    )
                    return True
                md = DEST_RE.search(line)
                if md:
                    last_dest = md.group(1).strip()
                mm = MERGER_RE.search(line)
                if mm:
                    last_dest = mm.group(1).strip()
                return False

            used_cookies = self.settings.get("cookies_mode") == "always" and self.has_default_cookies()
            t2_cmd = self.build_download_command(item_enriched, staging_dir=staging_dir, fixed_stem="src", force_cookies=False)
            dl_res = self._runner.run(
                t2_cmd,
                cancel_event=cancel_event,
                register_proc=register_proc,
                on_stdout=_on_t2_stdout,
                idle_timeout_sec=60.0,
                idle_timeout_ref=t2_idle_ref,
            )
            if dl_res["cancelled"]:
                should_cleanup = False
                return {"status": "cancelled"}

            if dl_res["returncode"] != 0:
                t2_diag = diagnose_error("\n".join(dl_res["stderr_tail"]), dl_res["returncode"])
                if self._should_retry_with_cookies(t2_diag["code"], used_cookies):
                    safe_log(self.logger, logging.INFO, f"Clip {item.get('id')}: Tier 2 retrying with cookies after {t2_diag['code']}")
                    t2_idle_ref[0] = 60.0
                    t2_cmd = self.build_download_command(item_enriched, staging_dir=staging_dir, fixed_stem="src", force_cookies=True)
                    dl_res = self._runner.run(
                        t2_cmd,
                        cancel_event=cancel_event,
                        register_proc=register_proc,
                        on_stdout=_on_t2_stdout,
                        idle_timeout_sec=60.0,
                        idle_timeout_ref=t2_idle_ref,
                    )
                    if dl_res["cancelled"]:
                        should_cleanup = False
                        return {"status": "cancelled"}

            src_file = Path(detected_src or last_dest) if (detected_src or last_dest) else None
            if not (src_file and src_file.is_file()):
                cands = [p for p in staging_dir.glob("src.*") if p.is_file() and p.suffix.lower() not in PART_EXTS]
                src_file = cands[0] if cands else None

            if dl_res["returncode"] != 0 or src_file is None:
                diag = diagnose_error("\n".join(dl_res["stderr_tail"]), dl_res["returncode"])
                if diag.get("retryable"):
                    should_cleanup = False
                safe_log(
                    self.logger,
                    logging.ERROR,
                    f"Clip {item.get('id')}: Tier 2 download failed ({diag['code']}): {' | '.join(dl_res['stderr_tail'][-5:])}",
                )
                return {
                    "status": "failed",
                    "error_code": diag["code"],
                    "error_message": diag["message"],
                    "error_hint": diag["hint"],
                    "retryable": bool(diag.get("retryable")),
                }

            on_progress(
                {
                    "status": "processing",
                    "percent": 86.0,
                    "speed": "—",
                    "speed_bps": 0.0,
                    "eta": "00:02",
                    "status_text": "Trimming locally...",
                }
            )
            trim_cmd = self.build_local_trim_command(
                src_file,
                staged_out,
                item_enriched,
                {**clip_info, "duration_sec": clip_dur},
                prefer_nvenc=exact_cut,
            )
            trim_res = self._run_ffmpeg_with_kv_progress(
                trim_cmd,
                clip_dur=clip_dur,
                stage_prefix="Trimming locally",
                on_progress=on_progress,
                cancel_event=cancel_event,
                register_proc=register_proc,
                startup_timeout_sec=30.0,
                idle_timeout_sec=120.0,
                pct_scale=(86.0, 99.0),
            )
            if trim_res["cancelled"]:
                should_cleanup = False
                return {"status": "cancelled"}

            # Retry local trim with libx264 if NVENC exact-cut failed
            if trim_res["returncode"] != 0 and exact_cut and mode == "video" and target_ext != "webm":
                trim_cmd_cpu = self.build_local_trim_command(
                    src_file,
                    staged_out,
                    item_enriched,
                    {**clip_info, "duration_sec": clip_dur},
                    prefer_nvenc=False,
                )
                trim_res = self._run_ffmpeg_with_kv_progress(
                    trim_cmd_cpu,
                    clip_dur=clip_dur,
                    stage_prefix="Trimming locally",
                    on_progress=on_progress,
                    cancel_event=cancel_event,
                    register_proc=register_proc,
                    startup_timeout_sec=30.0,
                    idle_timeout_sec=120.0,
                    pct_scale=(86.0, 99.0),
                )
                if trim_res["cancelled"]:
                    should_cleanup = False
                    return {"status": "cancelled"}

            # Remove full source file before finalizing the trimmed clip
            try:
                if src_file.exists():
                    src_file.unlink(missing_ok=True)
            except OSError:
                pass

            if trim_res["returncode"] != 0 or not staged_out.is_file() or staged_out.stat().st_size == 0:
                diag = diagnose_error("\n".join(trim_res["stderr_tail"]), trim_res["returncode"])
                safe_log(
                    self.logger,
                    logging.ERROR,
                    f"Clip {item.get('id')}: Tier 2 local trim failed ({diag['code']}): {' | '.join(trim_res['stderr_tail'][-5:])}",
                )
                return {
                    "status": "failed",
                    "error_code": diag["code"],
                    "error_message": f"Local trim failed: {diag['message']}",
                    "error_hint": diag["hint"],
                    "retryable": False,
                }

            on_progress({"status": "processing", "percent": 99.0, "status_text": f"Finalizing {target_ext.upper()}..."})
            moved = self._finalize_staged_files(staging_dir, target_dir, str(staged_out), item_enriched)
            elapsed = round(time.monotonic() - t0, 2)
            safe_log(
                self.logger,
                logging.INFO,
                f"Completed clip {item.get('id')} via Tier 2 ({tier1_reason}) in {elapsed}s -> {moved['output_filename']}",
            )
            return {
                "status": "completed",
                "tier": 2,
                "tier1_reason": tier1_reason,
                "elapsed_sec": elapsed,
                "output_path": moved["output_path"],
                "output_filename": moved["output_filename"],
                "was_renamed": moved["was_renamed"],
                "percent": 100.0,
            }
        finally:
            if should_cleanup:
                self.cleanup_task_artifacts(
                    item.get("id"),
                    staging_dir=staging_dir,
                    output_dir=target_dir,
                    has_other_active_tasks=bool(has_other_active_tasks_fn() if has_other_active_tasks_fn else False),
                )

    # ── Main Download Entry Point ─────────────────────────────────────────────
    def _finalize_staged_files(
        self,
        staging_dir: Path,
        target_dir: Path,
        detected_path: str,
        item: dict[str, Any],
    ) -> dict[str, Any]:
        # Re-evaluate destination directory if uploader/channel was discovered during batch download
        resolved_channel = str(item.get("channel") or "").strip()
        if (
            resolved_channel
            and self.settings.get("auto_subfolder") == "channel"
            and not item.get("output_subdir")
            and not item.get("playlist_title")
        ):
            target_dir = self._compute_target_dir(item)

        target_dir.mkdir(parents=True, exist_ok=True)
        final_primary = ""
        final_title = ""
        was_renamed = False
        moved_files: list[str] = []

        candidates: list[Path] = []
        if staging_dir.exists():
            candidates = [p for p in staging_dir.rglob("*") if p.is_file() and p.suffix.lower() not in PART_EXTS]

        primary_src: Path | None = None
        if detected_path and os.path.isfile(detected_path):
            primary_src = Path(detected_path)
            if primary_src not in candidates:
                candidates.insert(0, primary_src)
        elif candidates:
            candidates.sort(
                key=lambda p: (
                    0 if p.suffix.lower() in VIDEO_EXTS else (1 if p.suffix.lower() in AUDIO_EXTS else 2),
                    -p.stat().st_size,
                )
            )
            primary_src = candidates[0]

        with self._move_lock:
            for src in candidates:
                if not src.is_file():
                    continue
                dest = resolve_unique_filepath(target_dir, src.stem, src.suffix)
                if dest.name.lower() != src.name.lower():
                    was_renamed = True
                try:
                    os.replace(str(src), str(dest))
                except OSError:
                    shutil.move(str(src), str(dest))
                enriched = dict(item)
                if _is_url_placeholder(enriched.get("title")):
                    enriched["title"] = _clean_title_from_stem(src.stem)
                self._index_completed_file(str(dest), enriched)
                moved_files.append(str(dest))
                if primary_src is not None and src.resolve() == primary_src.resolve():
                    final_primary = str(dest)
                    final_title = str(enriched.get("title") or _clean_title_from_stem(dest.stem))

        if not final_primary and moved_files:
            final_primary = moved_files[0]
            final_title = _clean_title_from_stem(Path(final_primary).stem)
        if not final_title and not _is_url_placeholder(item.get("title")):
            final_title = str(item.get("title") or "")

        try:
            if staging_dir.exists():
                shutil.rmtree(str(staging_dir), ignore_errors=True)
        except Exception:
            pass

        return {
            "output_path": final_primary,
            "output_filename": Path(final_primary).name if final_primary else "",
            "title": final_title,
            "channel": resolved_channel,
            "was_renamed": was_renamed,
            "files": moved_files,
        }

    def run_download(
        self,
        item: dict[str, Any],
        on_progress: Callable[[dict[str, Any]], None],
        cancel_event: threading.Event,
        register_proc: Callable[[Any], None],
        has_other_active_tasks_fn: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        """Run a full download or Two-Tier Clip Slicer job cleanly with zero hangs."""
        mode = str(item.get("mode") or "video")
        start_time = str(item.get("start_time") or "").strip()
        end_time = str(item.get("end_time") or "").strip()
        max_dur_val = float(item.get("duration_sec") or 0) or None
        clip_info = (
            validate_clip_range(start_time, end_time, max_duration_sec=max_dur_val)
            if mode in ("video", "audio")
            else {"ok": True, "active": False, "duration_sec": None}
        )
        if not clip_info.get("ok"):
            return {
                "status": "failed",
                "error_code": "invalid_clip_range",
                "error_message": str(clip_info.get("message") or "Invalid clip range."),
                "error_hint": "Use SS, MM:SS, or HH:MM:SS within video duration.",
                "retryable": False,
            }

        self.ensure_output_dir()
        disk = check_disk_space(self.output_dir, min_free_mb=150)
        if not disk["ok"]:
            return {
                "status": "failed",
                "error_code": "disk_full",
                "error_message": f"Low disk space ({disk['free_gb']} GB free).",
                "error_hint": "Free up SSD space or change the download directory in Settings.",
                "retryable": False,
            }

        target_dir = self._compute_target_dir(item)
        target_dir.mkdir(parents=True, exist_ok=True)
        item_id = re.sub(r"[^A-Za-z0-9_-]", "", str(item.get("id") or "job"))[:24] or "job"
        staging_dir = target_dir / f".ingest_tmp_{item_id}"
        staging_dir.mkdir(parents=True, exist_ok=True)

        if clip_info.get("active"):
            return self._run_clip_download(
                item=item,
                clip_info=clip_info,
                target_dir=target_dir,
                staging_dir=staging_dir,
                on_progress=on_progress,
                cancel_event=cancel_event,
                register_proc=register_proc,
                has_other_active_tasks_fn=has_other_active_tasks_fn,
            )

        # Standard non-clip download via SubprocessRunner + native yt-dlp
        target_container = str(item.get("container") or self.settings.get("default_container") or "mp4").upper()
        used_cookies = self.settings.get("cookies_mode") == "always" and self.has_default_cookies()
        cmd = self.build_download_command(item, staging_dir=staging_dir, force_cookies=False)
        safe_log(self.logger, logging.INFO, f"Starting download {item.get('id')}: mode={mode}")

        on_progress(
            {
                "status": "downloading",
                "percent": float(item.get("percent") or 0.0),
                "speed": "—",
                "speed_bps": 0.0,
                "eta": "—",
                "status_text": "Downloading...",
            }
        )

        detected_path = ""
        last_dest = ""
        meta_title = str(item.get("title") or "").strip()
        meta_channel = str(item.get("channel") or "").strip()
        idle_timeout_ref = [60.0]

        def _parse_meta_line(raw: str) -> None:
            nonlocal meta_title, meta_channel
            parts = raw.split("\t")
            t_cand = (parts[0] if len(parts) > 0 else "").strip()
            u_cand = (parts[1] if len(parts) > 1 else "").strip()
            c_cand = (parts[2] if len(parts) > 2 else "").strip()
            upd: dict[str, Any] = {}
            if t_cand and t_cand != "NA" and _is_url_placeholder(meta_title):
                meta_title = t_cand
                upd["title"] = t_cand
            ch_best = u_cand if (u_cand and u_cand != "NA") else (c_cand if (c_cand and c_cand != "NA") else "")
            if ch_best and not meta_channel:
                meta_channel = ch_best
                upd["channel"] = ch_best
            if upd:
                on_progress(upd)

        def _on_stdout(line: str) -> bool:
            nonlocal detected_path, last_dest
            if line.startswith(META_MARKER):
                _parse_meta_line(line[len(META_MARKER):])
                return True
            if line.startswith(FINAL_PATH_MARKER):
                cand = line[len(FINAL_PATH_MARKER):].strip()
                if cand:
                    detected_path = cand
                return True
            if _is_post_proc_line(line):
                idle_timeout_ref[0] = 600.0
            m = PROGRESS_RE.search(line)
            if m:
                pct = float(m.group(1))
                spd = m.group(3)
                eta = m.group(4)
                bps = parse_speed_to_bps(spd)
                on_progress(
                    {
                        "status": "downloading",
                        "percent": pct,
                        "speed": spd,
                        "speed_bps": bps,
                        "eta": eta,
                        "status_text": "Downloading...",
                    }
                )
                return True
            ms = PROGRESS_SIMPLE_RE.search(line)
            if ms and "[download]" in line:
                on_progress({"status": "downloading", "percent": float(ms.group(1)), "status_text": "Downloading..."})
                return True
            if "[Merger]" in line or "Merging formats" in line:
                mm = MERGER_RE.search(line)
                if mm:
                    last_dest = mm.group(1).strip()
                on_progress({"status": "processing", "percent": 99.0, "speed": "—", "speed_bps": 0.0, "eta": "00:01", "status_text": f"Finalizing {target_container}..."})
                return True
            if "[ExtractAudio]" in line or "loudnorm" in line:
                me = EXTRACT_AUDIO_RE.search(line)
                if me:
                    last_dest = me.group(1).strip()
                on_progress({"status": "processing", "percent": 99.0, "speed": "—", "speed_bps": 0.0, "eta": "00:01", "status_text": "Processing audio..."})
                return True
            if "[EmbedSubtitle]" in line or "[EmbedThumbnail]" in line:
                on_progress({"status": "processing", "percent": 99.0, "speed": "—", "speed_bps": 0.0, "eta": "00:01", "status_text": f"Finalizing {target_container}..."})
                return True
            md = DEST_RE.search(line)
            if md:
                last_dest = md.group(1).strip()
            ma = ALREADY_RE.search(line)
            if ma:
                last_dest = ma.group(1).strip()
            return False

        res = self._runner.run(
            cmd,
            cancel_event=cancel_event,
            register_proc=register_proc,
            on_stdout=_on_stdout,
            idle_timeout_sec=60.0,
            idle_timeout_ref=idle_timeout_ref,
        )
        if res["cancelled"]:
            # Caller (QueueManager) cleans staging dir on cancel/remove; preserves on Pause for Resume.
            return {"status": "cancelled"}

        if res["returncode"] != 0 and not res["idle_timeout"]:
            first_diag = diagnose_error("\n".join(res["stderr_tail"]), res["returncode"])
            if self._should_retry_with_cookies(first_diag["code"], used_cookies):
                safe_log(self.logger, logging.INFO, f"Download {item.get('id')}: retrying with cookies after {first_diag['code']}")
                idle_timeout_ref[0] = 60.0
                cmd = self.build_download_command(item, staging_dir=staging_dir, force_cookies=True)
                res = self._runner.run(
                    cmd,
                    cancel_event=cancel_event,
                    register_proc=register_proc,
                    on_stdout=_on_stdout,
                    idle_timeout_sec=60.0,
                    idle_timeout_ref=idle_timeout_ref,
                )
                if res["cancelled"]:
                    return {"status": "cancelled"}

        if res["idle_timeout"]:
            waited = int(idle_timeout_ref[0])
            safe_log(self.logger, logging.ERROR, f"Download stalled {item.get('id')} ({waited}s): {' | '.join(res['stderr_tail'][-5:])}")
            return {
                "status": "failed",
                "error_code": "network",
                "error_message": f"Download stalled with no output for {waited}s.",
                "error_hint": "Check connection or cookies.txt, then click Retry.",
                "retryable": True,
            }

        if res["returncode"] == 0:
            item_enriched = {
                **item,
                "title": meta_title,
                "channel": meta_channel,
            }
            try:
                moved = self._finalize_staged_files(staging_dir, target_dir, detected_path or last_dest, item_enriched)
            finally:
                self.cleanup_task_artifacts(
                    item.get("id"),
                    staging_dir=staging_dir,
                    output_dir=target_dir,
                    has_other_active_tasks=bool(has_other_active_tasks_fn() if has_other_active_tasks_fn else False),
                )
            if not moved["output_path"]:
                return {
                    "status": "failed",
                    "error_code": "no_output",
                    "error_message": "No media file was saved.",
                    "error_hint": "Check logs/ingest.log for details.",
                    "retryable": False,
                }
            safe_log(self.logger, logging.INFO, f"Completed download {item.get('id')} -> {moved['output_filename']}")
            return {
                "status": "completed",
                "output_path": moved["output_path"],
                "output_filename": moved["output_filename"],
                "title": moved.get("title") or meta_title,
                "channel": moved.get("channel") or meta_channel,
                "was_renamed": moved["was_renamed"],
                "percent": 100.0,
            }

        diag = diagnose_error("\n".join(res["stderr_tail"]), res["returncode"])
        if not diag.get("retryable"):
            self.cleanup_task_artifacts(
                item.get("id"),
                staging_dir=staging_dir,
                output_dir=target_dir,
                has_other_active_tasks=bool(has_other_active_tasks_fn() if has_other_active_tasks_fn else False),
            )
        safe_log(self.logger, logging.ERROR, f"Download failed {item.get('id')} ({diag['code']}): {' | '.join(res['stderr_tail'][-5:])}")
        return {
            "status": "failed",
            "error_code": diag["code"],
            "error_message": diag["message"],
            "error_hint": diag["hint"],
            "retryable": bool(diag.get("retryable")),
        }

    # ── Zero-Leftover Cache & Temp Cleanup ────────────────────────────────────
    def cleanup_task_artifacts(
        self,
        task_id: str | None,
        staging_dir: Path | str | None = None,
        output_dir: Path | str | None = None,
        include_ytdlp_cache: bool = False,
        cache_dirs: list[Path] | None = None,
        temp_root: Path | None = None,
        has_other_active_tasks: bool = False,
    ) -> dict[str, Any]:
        """Strictly clean ONLY this task's .ingest_tmp_<id> and %TEMP%\\ingest_<id> dirs.

        Never walks the outer output_dir deleting unrelated *.part files, and never
        deletes yt-dlp's player/n-sig cache directory.
        """
        removed_files = 0
        removed_dirs = 0
        freed_bytes = 0

        # 1. Remove THIS task's own staging folder .ingest_tmp_<task_id>
        safe_id = re.sub(r"[^A-Za-z0-9_-]", "", str(task_id or ""))[:24]
        out_root = Path(output_dir) if output_dir else self.output_dir
        cand_staging: list[Path] = []
        if staging_dir:
            cand_staging.append(Path(staging_dir))
        if safe_id and out_root.exists():
            derived = out_root / f".ingest_tmp_{safe_id}"
            if derived not in cand_staging:
                cand_staging.append(derived)

        for sd in cand_staging:
            if not sd.exists() or not sd.name.startswith(".ingest_tmp_"):
                continue
            if not is_path_within(sd, out_root) and not is_path_within(sd, self.output_dir):
                continue
            for p in list(sd.rglob("*")):
                if p.is_file():
                    try:
                        freed_bytes += p.stat().st_size
                        removed_files += 1
                    except OSError:
                        pass
            if _remove_dir_with_retry(sd):
                removed_dirs += 1

        t_root = Path(temp_root) if temp_root is not None else Path(tempfile.gettempdir())

        # 2. Remove THIS task's own %TEMP%\ingest_<task_id> folder if present
        if safe_id and t_root.exists():
            own_tmp = t_root / f"ingest_{safe_id}"
            if own_tmp.is_dir():
                for p in list(own_tmp.rglob("*")):
                    if p.is_file():
                        try:
                            freed_bytes += p.stat().st_size
                        except OSError:
                            pass
                if _remove_dir_with_retry(own_tmp, retries=2, delay=0.1):
                    removed_dirs += 1

        return {
            "ok": True,
            "removed_files": removed_files,
            "removed_dirs": removed_dirs,
            "freed_bytes": freed_bytes,
            "freed": format_bytes(freed_bytes) or "0 B",
        }

    def sweep_orphan_artifacts(
        self,
        paused_task_ids: set[str] | None = None,
        live_task_ids: set[str] | None = None,
        active_tool_ids: set[str] | None = None,
        cache_dirs: list[Path] | None = None,
        temp_root: Path | None = None,
    ) -> dict[str, Any]:
        """Sweep stale .ingest_tmp_* and %TEMP%\\ingest_* dirs while protecting live jobs.

        Never deletes staging/temp folders for live queue IDs or running Media Tools jobs,
        never walks outer output_dir deleting unrelated *.part files, and never wipes yt-dlp cache.
        """
        out = self.output_dir
        raw_keep = {str(i) for i in (paused_task_ids or set()) if i} | {
            str(i) for i in (live_task_ids or set()) if i
        }
        raw_tools = {str(i) for i in (active_tool_ids or set()) if i}
        safe_keep = {re.sub(r"[^A-Za-z0-9_-]", "", i)[:24] for i in raw_keep if i}
        safe_tools = {re.sub(r"[^A-Za-z0-9_-]", "", i)[:24] for i in raw_tools if i}
        keep_staging_dirs = {f".ingest_tmp_{sid}" for sid in safe_keep if sid}
        keep_temp_dirs = (
            {f"ingest_{sid}" for sid in (safe_keep | safe_tools) if sid}
            | {f"ingest_{rid}" for rid in (raw_keep | raw_tools) if rid}
        )
        removed_dirs = 0
        removed_files = 0
        freed_bytes = 0

        if out.exists():
            for root, dirs, _files in os.walk(str(out)):
                for d in list(dirs):
                    if not d.startswith(".ingest_tmp_"):
                        continue
                    if d in keep_staging_dirs:
                        dirs.remove(d)
                        continue
                    dp = Path(root) / d
                    if not is_path_within(dp, out):
                        dirs.remove(d)
                        continue
                    for p in list(dp.rglob("*")):
                        if p.is_file():
                            try:
                                freed_bytes += p.stat().st_size
                                removed_files += 1
                            except OSError:
                                pass
                    if _remove_dir_with_retry(dp, retries=2, delay=0.1):
                        removed_dirs += 1
                    dirs.remove(d)

        t_root = Path(temp_root) if temp_root is not None else Path(tempfile.gettempdir())
        if t_root.exists():
            try:
                for entry in t_root.iterdir():
                    if not entry.is_dir() or not entry.name.startswith("ingest_"):
                        continue
                    if entry.name in keep_temp_dirs:
                        continue
                    for p in list(entry.rglob("*")):
                        if p.is_file():
                            try:
                                freed_bytes += p.stat().st_size
                            except OSError:
                                pass
                    if _remove_dir_with_retry(entry, retries=2, delay=0.1):
                        removed_dirs += 1
            except OSError:
                pass

        return {
            "ok": True,
            "removed": removed_files,
            "removed_dirs": removed_dirs,
            "freed_bytes": freed_bytes,
            "freed": format_bytes(freed_bytes) or "0 B",
        }

    # ── Library Indexing, Cleanup & Updater ───────────────────────────────────
    def _index_completed_file(self, filepath: str, item: dict[str, Any]) -> None:
        p = Path(filepath)
        if not p.is_file():
            return
        st = p.stat()
        ext = p.suffix.lstrip(".").upper()
        mtype = _media_type_for_ext(p.suffix)
        if item.get("mode") in ("subs", "thumbnail") and mtype == "other":
            mtype = item["mode"]
        base_sid = str(item.get("source_id") or extract_source_id(item.get("url", "")) or "")
        is_clip = bool(str(item.get("start_time") or "").strip() or str(item.get("end_time") or "").strip())
        stored_sid = f"{base_sid}#clip" if base_sid and is_clip else base_sid
        self.db.upsert_download(
            {
                "source_id": stored_sid,
                "title": item.get("title") or p.stem,
                "channel": item.get("channel") or "",
                "filepath": str(p),
                "filename": p.name,
                "ext": ext,
                "size_bytes": st.st_size,
                "media_type": mtype,
                "thumbnail_url": item.get("thumbnail") or "",
                "created_at": st.st_ctime,
                "modified_at": st.st_mtime,
            }
        )

    def sync_library_with_disk(self, probe_new: bool = False) -> dict[str, Any]:
        out = self.ensure_output_dir()
        existing_paths: set[str] = set()
        indexed = 0
        allowed_exts = VIDEO_EXTS | AUDIO_EXTS | SUB_EXTS | IMG_EXTS

        for root, dirs, files in os.walk(str(out)):
            dirs[:] = [d for d in dirs if not d.startswith(".ingest_tmp_")]
            for fname in files:
                p = Path(root) / fname
                if p.suffix.lower() not in allowed_exts or fname.endswith((".part", ".ytdl")):
                    continue
                try:
                    st = p.stat()
                except OSError:
                    continue
                spath = str(p)
                existing_paths.add(spath)
                self.db.upsert_download(
                    {
                        "title": p.stem,
                        "filepath": spath,
                        "filename": p.name,
                        "ext": p.suffix.lstrip(".").upper(),
                        "size_bytes": st.st_size,
                        "media_type": _media_type_for_ext(p.suffix),
                        "created_at": st.st_ctime,
                        "modified_at": st.st_mtime,
                    }
                )
                indexed += 1

        pruned = self.db.prune_missing_downloads(existing_paths)
        return {
            "ok": True,
            "indexed": indexed,
            "pruned": pruned,
            "stats": self.db.get_library_stats(),
            "disk": check_disk_space(out),
        }

    def list_part_files(self) -> list[dict[str, Any]]:
        out = self.output_dir
        if not out.exists():
            return []
        found: list[dict[str, Any]] = []
        for root, _, files in os.walk(str(out)):
            for fname in files:
                p = Path(root) / fname
                if p.suffix.lower() in PART_EXTS or TEMP_ARTIFACT_RE.search(fname):
                    try:
                        st = p.stat()
                        found.append(
                            {
                                "name": p.name,
                                "path": str(p),
                                "size_bytes": st.st_size,
                                "size": format_bytes(st.st_size) or "0 B",
                            }
                        )
                    except OSError:
                        continue
        return found

    def cleanup_part_files(
        self,
        active_paths: set[str] | None = None,
        paused_task_ids: set[str] | None = None,
        live_task_ids: set[str] | None = None,
        active_tool_ids: set[str] | None = None,
        temp_root: Path | None = None,
    ) -> dict[str, Any]:
        """Manual Library cleaner protecting all live queue items and active Media Tools jobs."""
        keep_live = set(live_task_ids) if live_task_ids is not None else set()
        if live_task_ids is None:
            try:
                keep_live |= self.db.get_live_queue_ids()
            except Exception:
                pass
        return self.sweep_orphan_artifacts(
            paused_task_ids=paused_task_ids,
            live_task_ids=keep_live,
            active_tool_ids=active_tool_ids,
            temp_root=temp_root,
        )

    def find_duplicates(self) -> list[dict[str, Any]]:
        out = self.output_dir
        if not out.exists():
            return []
        by_size: dict[int, list[Path]] = {}
        allowed = VIDEO_EXTS | AUDIO_EXTS
        for root, dirs, files in os.walk(str(out)):
            dirs[:] = [d for d in dirs if not d.startswith(".ingest_tmp_")]
            for fname in files:
                p = Path(root) / fname
                if p.suffix.lower() not in allowed:
                    continue
                try:
                    sz = p.stat().st_size
                except OSError:
                    continue
                if sz > 0:
                    by_size.setdefault(sz, []).append(p)

        groups: list[dict[str, Any]] = []
        for sz, paths in by_size.items():
            if len(paths) < 2:
                continue
            by_hash: dict[str, list[Path]] = {}
            for p in paths:
                try:
                    digest = _file_sha256_fast(p, full=(sz <= 64 * 1024 * 1024))
                    by_hash.setdefault(digest, []).append(p)
                except OSError:
                    continue
            for digest, dup_paths in by_hash.items():
                if len(dup_paths) >= 2:
                    groups.append(
                        {
                            "hash": digest[:12],
                            "size_bytes": sz,
                            "size": format_bytes(sz),
                            "files": [
                                {"name": p.name, "path": str(p)}
                                for p in sorted(dup_paths, key=lambda x: x.stat().st_mtime)
                            ],
                        }
                    )
        return groups

    def delete_local_file(self, filepath: str) -> dict[str, Any]:
        if not filepath:
            return {"ok": False, "message": "Invalid file path."}
        p = Path(filepath)
        if not is_path_within(p, self.output_dir):
            return {"ok": False, "message": "Refused: file is outside the Downloads folder."}
        try:
            if p.is_file():
                p.unlink()
            self.db.delete_download_record(str(p))
            return {"ok": True, "message": "Deleted file."}
        except OSError as exc:
            safe_log(self.logger, logging.WARNING, f"delete_local_file failed: {exc}")
            return {"ok": False, "message": "Could not delete file."}

    def update_ytdlp(self) -> dict[str, Any]:
        if self.db.list_queue_items("active"):
            return {
                "ok": False,
                "message": "Pause or wait for active downloads to finish before updating yt-dlp.",
            }
        if not is_frozen():
            cmd = [sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default]"]
        else:
            cmd = [resolve_tool_path("yt-dlp"), "-U"]
        try:
            res = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=build_subprocess_env(),
                timeout=300,
                creationflags=SUBPROCESS_FLAGS,
            )
            output = (res.stdout or res.stderr or "").strip()
            ok = res.returncode == 0
            last_line = (
                output.splitlines()[-1]
                if output
                else ("yt-dlp updated." if ok else "yt-dlp update failed.")
            )
            payload: dict[str, Any] = {"ok": ok, "message": last_line[:220]}
            if ok:
                self._tool_cache = None
                payload["health"] = self.get_tool_health(force_refresh=True)
            safe_log(
                self.logger,
                logging.INFO if ok else logging.WARNING,
                f"yt-dlp update rc={res.returncode}: {last_line}",
            )
            return payload
        except subprocess.TimeoutExpired:
            safe_log(self.logger, logging.ERROR, "update_ytdlp timed out after 300s")
            return {"ok": False, "message": "yt-dlp update timed out after 300s."}
        except Exception as exc:
            safe_log(self.logger, logging.ERROR, f"update_ytdlp failed: {exc}")
            return {"ok": False, "message": "Could not run yt-dlp update."}
