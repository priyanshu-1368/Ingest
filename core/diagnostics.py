"""Diagnostics, Windows filename sanitization, URL parsing, format sorting, and error diagnosis."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any
from urllib.parse import parse_qs, urlparse

from .paths import build_subprocess_env, get_bin_dir, get_creation_flags, is_frozen, resolve_tool_path

WINDOWS_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)
URL_REGEX = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
YOUTUBE_ID_REGEX = re.compile(r"^[A-Za-z0-9_-]{11}$")
TIMESTAMP_REGEX = re.compile(r"^(?:(\d{1,2}):([0-5]\d):([0-5]\d)|([0-5]?\d):([0-5]\d)|(\d{1,5}))$")
MAX_PLAIN_SECONDS = 86400.0

SUBPROCESS_FLAGS = get_creation_flags()


def sanitize_windows_filename(name: str, replacement: str = "_", max_len: int = 180) -> str:
    """Sanitize a filename strictly for Windows filesystems."""
    raw = (name or "").strip()
    if not raw:
        return "untitled"

    # Replace invalid characters and collapse whitespace
    cleaned = WINDOWS_INVALID_CHARS.sub(replacement, raw)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    # Preserve extension if present
    stem, dot, ext = cleaned.rpartition(".")
    if not dot or not stem or len(ext) > 12:
        stem = cleaned
        dot = ""
        ext = ""
    else:
        ext = WINDOWS_INVALID_CHARS.sub("", ext).rstrip(" .")

    # Remove trailing dots and spaces from stem
    stem = stem.rstrip(" .").strip()
    if not stem:
        stem = "untitled"

    # Avoid Windows reserved device names (e.g., CON, PRN, COM1.mp4)
    if stem.upper() in WINDOWS_RESERVED_NAMES:
        stem = f"_{stem}"

    # Enforce safe length while keeping extension
    reserve = len(dot) + len(ext)
    allowed_stem = max(16, max_len - reserve)
    if len(stem) > allowed_stem:
        stem = stem[:allowed_stem].rstrip(" .")
        if stem.upper() in WINDOWS_RESERVED_NAMES:
            stem = f"_{stem}"

    result = f"{stem}{dot}{ext}" if dot and ext else stem
    return result.rstrip(" .") or "untitled"


def resolve_unique_filepath(target_dir: Path | str, stem: str, ext: str) -> Path:
    """Return a Windows-safe unique filepath, appending (1), (2), ... if it already exists."""
    folder = Path(target_dir)
    clean_ext = (ext or "").lstrip(".").strip()
    clean_ext = WINDOWS_INVALID_CHARS.sub("", clean_ext).rstrip(" .")
    raw_stem = (stem or "").strip()
    base = sanitize_windows_filename(raw_stem, max_len=165)
    # Strip extension accidentally passed inside stem only if clean_ext matches
    if clean_ext and base.lower().endswith(f".{clean_ext.lower()}"):
        base = base[: -(len(clean_ext) + 1)].rstrip(" .") or "untitled"

    def _build(suffix: str = "") -> Path:
        full_stem = f"{base}{suffix}"
        full_name = f"{full_stem}.{clean_ext}" if clean_ext else full_stem
        return folder / sanitize_windows_filename(full_name, max_len=185)

    cand = _build()
    if not cand.exists():
        return cand

    idx = 1
    while True:
        cand = _build(f" ({idx})")
        if not cand.exists():
            return cand
        idx += 1


def format_clip_tag(start_sec: float | None, end_sec: float | None) -> str:
    """Build a short Windows-safe clip range tag like '[00-30_to_01-15]'."""
    def _fmt(sec: float) -> str:
        total = max(0, int(round(sec)))
        m, s = divmod(total, 60)
        h, m = divmod(m, 60)
        return f"{h:02d}-{m:02d}-{s:02d}" if h else f"{m:02d}-{s:02d}"

    if start_sec is None and end_sec is None:
        return ""
    if start_sec is not None and end_sec is not None:
        return f" [{_fmt(start_sec)} to {_fmt(end_sec)}]"
    if start_sec is not None:
        return f" [from {_fmt(start_sec)}]"
    return f" [to {_fmt(end_sec)}]"


def validate_single_timestamp(
    value: str,
    max_duration_sec: float | None = None,
    label: str = "Timestamp",
    allow_equal_end: bool = True,
) -> dict[str, Any]:
    """Validate a single strict SS / MM:SS / HH:MM:SS timestamp against optional duration."""
    raw = (value or "").strip()
    if not raw:
        return {"ok": False, "message": f"{label} is required."}
    sec = parse_timestamp(raw)
    if sec is None:
        return {
            "ok": False,
            "message": f'Invalid {label.lower()} "{raw}". Use SS, MM:SS, or HH:MM:SS (00–59).',
        }
    if max_duration_sec is not None and max_duration_sec > 0:
        max_lbl = format_duration(max_duration_sec) or f"{int(max_duration_sec)}s"
        if allow_equal_end and sec > max_duration_sec:
            return {"ok": False, "message": f"{label} cannot exceed media duration ({max_lbl})."}
        if not allow_equal_end and sec >= max_duration_sec:
            return {"ok": False, "message": f"{label} must be less than media duration ({max_lbl})."}
    return {"ok": True, "sec": sec, "raw": raw}


def validate_clip_range(
    start_time: str = "",
    end_time: str = "",
    max_duration_sec: float | None = None,
) -> dict[str, Any]:
    """Validate and normalize optional clip slicer timestamps (strict SS, MM:SS, HH:MM:SS)."""
    st_raw = (start_time or "").strip()
    et_raw = (end_time or "").strip()

    if not st_raw and not et_raw:
        return {
            "ok": True,
            "active": False,
            "start_raw": "",
            "end_raw": "",
            "start_sec": None,
            "end_sec": None,
            "duration_sec": None,
            "section": "",
        }

    # Normalize max duration safely (ignore NaN/inf/<=0)
    max_dur: float | None = None
    if max_duration_sec is not None:
        try:
            cand_max = float(max_duration_sec)
            if cand_max > 0 and cand_max == cand_max and cand_max != float("inf"):
                max_dur = cand_max
        except (TypeError, ValueError):
            max_dur = None

    max_lbl = (format_duration(max_dur) or f"{int(max_dur)}s") if max_dur else ""

    if st_raw:
        st_sec = parse_timestamp(st_raw)
        if st_sec is None:
            return {
                "ok": False,
                "active": True,
                "message": f'Invalid start time "{st_raw}". Use SS, MM:SS, or HH:MM:SS (00–59).',
            }
    else:
        st_sec = 0.0

    if et_raw:
        et_sec = parse_timestamp(et_raw)
        if et_sec is None:
            return {
                "ok": False,
                "active": True,
                "message": f'Invalid end time "{et_raw}". Use SS, MM:SS, or HH:MM:SS (00–59).',
            }
    else:
        et_sec = None

    if max_dur is not None:
        if st_raw and st_sec >= max_dur:
            return {
                "ok": False,
                "active": True,
                "message": f"Start time must be less than video duration ({max_lbl}).",
            }
        if et_sec is not None and et_sec > max_dur:
            return {
                "ok": False,
                "active": True,
                "message": f"End time cannot exceed video duration ({max_lbl}).",
            }

    if et_sec is not None and et_sec <= st_sec:
        return {
            "ok": False,
            "active": True,
            "message": "End time must be greater than Start time.",
        }

    st_tok = str(int(st_sec)) if st_raw else "0"
    et_tok = str(int(et_sec)) if et_sec is not None else "inf"
    dur = (et_sec - st_sec) if et_sec is not None else None

    return {
        "ok": True,
        "active": True,
        "start_raw": st_raw or "0",
        "end_raw": et_raw,
        "start_sec": st_sec,
        "end_sec": et_sec,
        "duration_sec": dur,
        "section": f"*{st_tok}-{et_tok}",
    }


_FFMPEG_TIME_RE = re.compile(r"\btime=\s*(-?\d+):(\d{2}):(\d{2}(?:\.\d+)?)")
_FFMPEG_SPEED_RE = re.compile(r"\bspeed=\s*([^\s]+)")
_FFMPEG_SIZE_RE = re.compile(r"\bsize=\s*([\d.]+)\s*([KMG]?i?B)\b", re.IGNORECASE)
_FFMPEG_BITRATE_RE = re.compile(r"\bbitrate=\s*([\d.]+)\s*([KMG]?bits/s)\b", re.IGNORECASE)


def _size_token_to_bytes(val: float, unit: str) -> float:
    mult = {
        "b": 1,
        "kb": 1000,
        "kib": 1024,
        "mb": 1000 ** 2,
        "mib": 1024 ** 2,
        "gb": 1000 ** 3,
        "gib": 1024 ** 3,
    }.get(unit.lower(), 1)
    return val * mult


def _bitrate_token_to_bps(val: float, unit: str) -> float:
    mult = {
        "bits/s": 1,
        "kbits/s": 1000,
        "mbits/s": 1000 ** 2,
        "gbits/s": 1000 ** 3,
    }.get(unit.lower(), 1000)
    return (val * mult) / 8.0


def parse_ffmpeg_time_progress(line: str, target_duration_sec: float | None) -> dict[str, Any] | None:
    """Parse FFmpeg time=/size=/bitrate=/speed= progress during section slicing."""
    m = _FFMPEG_TIME_RE.search(line or "")
    if not m:
        return None
    hours = int(m.group(1))
    if hours < 0:
        elapsed = 0.0
    else:
        elapsed = hours * 3600 + int(m.group(2)) * 60 + float(m.group(3))

    ms = _FFMPEG_SPEED_RE.search(line)
    speed_x = 0.0
    speed_label = "—"
    if ms:
        raw_spd = ms.group(1).strip()
        if raw_spd.lower() != "n/a":
            speed_label = raw_spd
            try:
                speed_x = float(raw_spd.rstrip("xX"))
            except ValueError:
                speed_x = 0.0

    size_bytes = 0.0
    mz = _FFMPEG_SIZE_RE.search(line)
    if mz:
        size_bytes = _size_token_to_bytes(float(mz.group(1)), mz.group(2))

    speed_bps = 0.0
    mb = _FFMPEG_BITRATE_RE.search(line)
    if mb:
        speed_bps = _bitrate_token_to_bps(float(mb.group(1)), mb.group(2))
        if speed_x > 0:
            speed_bps *= speed_x

    pct = 0.0
    eta = "—"
    if target_duration_sec and target_duration_sec > 0:
        pct = min(99.0, max(0.0, (elapsed / target_duration_sec) * 100.0))
        if speed_x > 0:
            rem = max(0.0, (target_duration_sec - elapsed) / speed_x)
            eta = format_duration(rem) or "00:01"

    return {
        "elapsed_sec": elapsed,
        "percent": round(pct, 1),
        "speed": speed_label,
        "speed_x": speed_x,
        "size_bytes": size_bytes,
        "speed_bps": speed_bps,
        "eta": eta,
    }


def parse_ffmpeg_progress_kv(block: dict[str, str], target_duration_sec: float | None) -> dict[str, Any]:
    """Parse a structured FFmpeg -progress pipe:1 key=value block deterministically."""
    elapsed = 0.0
    raw_us = block.get("out_time_us") or block.get("out_time_ms") or ""
    if raw_us and raw_us.lower() != "n/a":
        try:
            elapsed = max(0.0, float(raw_us) / 1_000_000.0)
        except ValueError:
            elapsed = 0.0
    elif block.get("out_time"):
        m_ot = re.match(r"^\s*(\d+):(\d{2}):(\d{2}(?:\.\d+)?)\s*$", block["out_time"])
        if m_ot:
            elapsed = max(0.0, int(m_ot.group(1)) * 3600 + int(m_ot.group(2)) * 60 + float(m_ot.group(3)))

    total_size = 0.0
    raw_sz = block.get("total_size") or ""
    if raw_sz and raw_sz.lower() != "n/a":
        try:
            total_size = max(0.0, float(raw_sz))
        except ValueError:
            total_size = 0.0

    speed_x = 0.0
    speed_label = "—"
    raw_spd = (block.get("speed") or "").strip()
    if raw_spd and raw_spd.lower() != "n/a":
        speed_label = raw_spd
        try:
            speed_x = max(0.0, float(raw_spd.rstrip("xX")))
        except ValueError:
            speed_x = 0.0

    speed_bps = 0.0
    raw_br = (block.get("bitrate") or "").strip()
    m_br = _FFMPEG_BITRATE_RE.search(f"bitrate={raw_br}") if raw_br and raw_br.lower() != "n/a" else None
    if m_br:
        speed_bps = _bitrate_token_to_bps(float(m_br.group(1)), m_br.group(2))
        if speed_x > 0:
            speed_bps *= speed_x

    pct = 0.0
    eta = "—"
    if target_duration_sec and target_duration_sec > 0:
        pct = min(99.0, max(0.0, (elapsed / target_duration_sec) * 100.0))
        if speed_x > 0:
            rem = max(0.0, (target_duration_sec - elapsed) / speed_x)
            eta = format_duration(rem) or "00:01"

    return {
        "elapsed_sec": elapsed,
        "percent": round(pct, 1),
        "total_size": total_size,
        "speed_x": speed_x,
        "speed": speed_label,
        "speed_bps": speed_bps,
        "eta": eta,
        "progress": (block.get("progress") or "").strip().lower(),
    }


def iter_stream_tokens(stream: Any, chunk_size: int = 256):
    """Yield text lines from a binary stream split immediately on \\r or \\n."""
    buf = bytearray()
    reader = getattr(stream, "read1", None) or stream.read
    while True:
        chunk = reader(chunk_size)
        if not chunk:
            if buf:
                yield buf.decode("utf-8", errors="replace")
            break
        for b in chunk:
            if b in (10, 13):  # \n or \r
                if buf:
                    yield buf.decode("utf-8", errors="replace")
                    buf.clear()
            else:
                buf.append(b)


def find_ffmpeg_dir() -> str:
    """Return directory containing ffmpeg binary (preferring <exe_dir>/bin)."""
    exe = resolve_tool_path("ffmpeg")
    p = Path(exe)
    try:
        if p.is_file():
            return str(p.parent)
    except OSError:
        pass
    found = shutil.which("ffmpeg")
    return str(Path(found).parent) if found else ""


def sanitize_subfolder(name: str, max_len: int = 64) -> str:
    """Sanitize a single subfolder segment for Windows paths."""
    if not name:
        return ""
    cleaned = sanitize_windows_filename(name, max_len=max_len).replace(".", "_").strip(" _")
    if cleaned.upper() in WINDOWS_RESERVED_NAMES:
        cleaned = f"_{cleaned}"
    return cleaned or "Misc"


def parse_timestamp(value: str) -> float | None:
    """Strictly parse integer SS, MM:SS, or HH:MM:SS (digits + colons only, MM/SS 00–59)."""
    text = (value or "").strip()
    if not text:
        return None
    m = TIMESTAMP_REGEX.match(text)
    if not m:
        return None
    if m.group(1) is not None:
        # HH:MM:SS
        hours = int(m.group(1))
        minutes = int(m.group(2))
        seconds = int(m.group(3))
        total = float(hours * 3600 + minutes * 60 + seconds)
    elif m.group(4) is not None:
        # MM:SS
        minutes = int(m.group(4))
        seconds = int(m.group(5))
        total = float(minutes * 60 + seconds)
    else:
        # Plain SS (max 5 digits, capped at 24h to reject overflow like 999999)
        total = float(int(m.group(6)))
        if total > MAX_PLAIN_SECONDS:
            return None
    return max(0.0, total)


def format_duration(seconds: Any) -> str:
    """Format seconds into MM:SS or H:MM:SS."""
    try:
        total = int(round(float(seconds)))
    except (TypeError, ValueError):
        return ""
    if total <= 0:
        return ""
    m, s = divmod(total, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def format_bytes(num_bytes: Any) -> str:
    """Human-readable file size string."""
    try:
        b = float(num_bytes)
    except (TypeError, ValueError):
        return ""
    if b <= 0:
        return ""
    if b >= 1024 ** 3:
        return f"{b / (1024 ** 3):.2f} GB"
    if b >= 1024 ** 2:
        return f"{b / (1024 ** 2):.1f} MB"
    if b >= 1024:
        return f"{b / 1024:.0f} KB"
    return f"{int(b)} B"


def format_speed(bps: float) -> str:
    """Human-readable transfer speed string."""
    if not bps or bps <= 0:
        return "—"
    if bps >= 1024 ** 2:
        return f"{bps / (1024 ** 2):.1f} MB/s"
    if bps >= 1024:
        return f"{bps / 1024:.0f} KB/s"
    return f"{int(bps)} B/s"


def parse_speed_to_bps(speed_str: str) -> float:
    """Convert yt-dlp speed text like '12.4MiB/s' or '850KiB/s' into bytes/sec."""
    if not speed_str:
        return 0.0
    m = re.match(r"([\d.]+)\s*([KMG]?i?B)/s", speed_str.strip(), re.IGNORECASE)
    if not m:
        return 0.0
    val = float(m.group(1))
    unit = m.group(2).lower()
    mult = {
        "b": 1,
        "kb": 1000,
        "kib": 1024,
        "mb": 1000 ** 2,
        "mib": 1024 ** 2,
        "gb": 1000 ** 3,
        "gib": 1024 ** 3,
    }.get(unit, 1)
    return val * mult


def is_safe_http_url(url: str) -> bool:
    """Return True only for syntactically valid http/https URLs."""
    text = (url or "").strip()
    if not text or any(ch in text for ch in ("\r", "\n", "\x00")):
        return False
    try:
        parsed = urlparse(text)
    except Exception:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def is_youtube_url(url: str) -> bool:
    """Return True if URL belongs to YouTube / youtu.be."""
    if not is_safe_http_url(url):
        return False
    host = (urlparse(url).hostname or "").lower()
    return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")


def extract_source_id(url: str) -> str:
    """Extract canonical media/playlist ID when recognizable (e.g., YouTube ID)."""
    text = (url or "").strip()
    if not is_safe_http_url(text):
        return ""
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""
    qs = parse_qs(parsed.query)

    if host == "youtu.be":
        cand = path.strip("/").split("/")[0]
        if YOUTUBE_ID_REGEX.match(cand):
            return f"yt:{cand}"

    if host == "youtube.com" or host.endswith(".youtube.com"):
        if "v" in qs and YOUTUBE_ID_REGEX.match(qs["v"][0]):
            return f"yt:{qs['v'][0]}"
        for prefix in ("/shorts/", "/embed/", "/live/", "/v/"):
            if path.startswith(prefix):
                cand = path[len(prefix):].split("/")[0]
                if YOUTUBE_ID_REGEX.match(cand):
                    return f"yt:{cand}"
        if "/playlist" in path and "list" in qs and qs["list"][0]:
            return f"ytpl:{qs['list'][0]}"

    return ""


def parse_url_info(url: str) -> dict[str, Any]:
    """Classify a media URL safely."""
    clean = (url or "").strip()
    if not is_safe_http_url(clean):
        return {
            "valid": False,
            "url": clean,
            "is_youtube": False,
            "is_playlist": False,
            "is_pure_playlist": False,
            "is_channel": False,
            "is_short": False,
            "source_id": "",
        }
    parsed = urlparse(clean)
    path = parsed.path or ""
    qs = parse_qs(parsed.query)
    yt = is_youtube_url(clean)
    has_list = "list" in qs or "/playlist" in path
    has_video = ("v" in qs) or (parsed.hostname or "").lower() == "youtu.be" or "/shorts/" in path
    is_channel = yt and bool(
        re.match(r"^/(?:@[^/]+|channel/[^/]+|c/[^/]+|user/[^/]+)", path)
    )
    is_short = yt and "/shorts/" in path
    is_pure_playlist = (has_list and not has_video) or is_channel

    return {
        "valid": True,
        "url": clean,
        "is_youtube": yt,
        "is_playlist": has_list or is_channel,
        "is_pure_playlist": is_pure_playlist,
        "is_channel": is_channel,
        "is_short": is_short,
        "source_id": extract_source_id(clean),
    }


def extract_urls_from_text(text: str) -> list[str]:
    """Extract unique valid http/https URLs from pasted text or a .txt batch file."""
    if not text:
        return []
    seen: set[str] = set()
    urls: list[str] = []
    for match in URL_REGEX.findall(text):
        clean = match.rstrip(").,;]}>")
        if is_safe_http_url(clean) and clean not in seen:
            seen.add(clean)
            urls.append(clean)
    return urls


def detect_hdr(formats: list[dict[str, Any]]) -> bool:
    """Return True if any format reports HDR dynamic range."""
    for f in formats or []:
        dr = str(f.get("dynamic_range") or "").upper()
        if dr and dr not in ("SDR", "NONE", "UNKNOWN"):
            return True
    return False


def _codec_tag(vcodec: str) -> str:
    low = (vcodec or "").lower()
    if low.startswith("avc1") or low.startswith("h264"):
        return "H.264"
    if low.startswith("av01") or low.startswith("av1"):
        return "AV1"
    if "vp9" in low or "vp09" in low:
        return "VP9"
    if low.startswith("hev1") or low.startswith("hvc1") or "hevc" in low:
        return "HEVC"
    return low.split(".")[0].upper() if low else "VIDEO"


def sort_video_options(formats: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build sorted custom dropdown options for video resolutions/FPS/codecs/sizes."""
    seen: dict[tuple[int, int], dict[str, Any]] = {}
    for f in formats or []:
        vcodec = f.get("vcodec")
        if vcodec in (None, "none"):
            continue
        h = f.get("height")
        if not h or int(h) < 144:
            continue
        h = int(h)
        fps_raw = f.get("fps") or 0
        fps = int(round(float(fps_raw))) if fps_raw else 0
        size = int(f.get("filesize") or f.get("filesize_approx") or 0)
        c_tag = _codec_tag(str(vcodec))
        dr = str(f.get("dynamic_range") or "").upper()
        is_hdr = bool(dr and dr not in ("SDR", "NONE", "UNKNOWN"))

        key = (h, fps)
        prev = seen.get(key)
        if not prev:
            seen[key] = {
                "size": size,
                "codec": c_tag,
                "hdr": is_hdr,
                "pr_ae": c_tag == "H.264",
            }
        else:
            if c_tag == "H.264" and not prev["pr_ae"]:
                prev["codec"] = c_tag
                prev["pr_ae"] = True
                if size > 0:
                    prev["size"] = size
            elif prev["size"] == 0 and size > 0:
                prev["size"] = size
            if is_hdr:
                prev["hdr"] = True

    sorted_keys = sorted(seen.keys(), key=lambda x: (x[0], x[1]), reverse=True)
    opts: list[dict[str, Any]] = [
        {
            "value": "auto",
            "label": "Auto — Best Preferred",
            "meta": "Smart Select",
            "hdr": False,
            "pr_ae": True,
        }
    ]
    for h, fps in sorted_keys:
        data = seen[(h, fps)]
        prefix = "4K · " if h >= 2160 else ("2K · " if h >= 1440 else "")
        fps_tag = f" · {fps}fps" if fps else ""
        sz = format_bytes(data["size"])
        meta_parts = []
        if sz:
            meta_parts.append(f"~{sz}")
        meta_parts.append(data["codec"])
        if data["hdr"]:
            meta_parts.append("HDR")
        opts.append(
            {
                "value": f"{h}_{fps}",
                "label": f"{prefix}{h}p{fps_tag}",
                "meta": " · ".join(meta_parts),
                "hdr": data["hdr"],
                "pr_ae": data["pr_ae"],
            }
        )
    return opts


def sort_audio_options(formats: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build sorted custom dropdown options for audio bitrates/codecs."""
    seen: dict[tuple[str, int], dict[str, Any]] = {}
    for f in formats or []:
        if f.get("vcodec") not in (None, "none"):
            continue
        acodec = str(f.get("acodec") or "")
        if not acodec or acodec == "none":
            continue
        abr_raw = f.get("abr") or f.get("tbr") or 0
        abr = int(round(float(abr_raw))) if abr_raw else 0
        fmt_id = str(f.get("format_id") or "")
        ext = str(f.get("ext") or "audio").upper()
        if not fmt_id or abr <= 0:
            continue

        low = acodec.lower()
        if "mp4a" in low or ext == "M4A":
            tag = "M4A (AAC)"
        elif "opus" in low:
            tag = "OPUS"
        elif "flac" in low:
            tag = "FLAC"
        else:
            tag = ext

        size = int(f.get("filesize") or f.get("filesize_approx") or 0)
        key = (tag, abr)
        if key not in seen or (size > 0 and seen[key]["size"] == 0):
            seen[key] = {"fmt_id": fmt_id, "size": size}

    sorted_audio = sorted(seen.items(), key=lambda x: x[0][1], reverse=True)
    opts: list[dict[str, Any]] = [
        {"value": "auto", "label": "Auto — Best Preferred", "meta": "MP3 320k"}
    ]
    for (tag, abr), info in sorted_audio:
        sz = format_bytes(info["size"])
        opts.append(
            {
                "value": f"fmt:{info['fmt_id']}",
                "label": f"{tag} · {abr} kbps",
                "meta": f"~{sz}" if sz else "Native",
            }
        )
    opts.append({"value": "mp3_192", "label": "MP3 · 192 kbps", "meta": "High"})
    opts.append({"value": "wav", "label": "WAV · Studio 48kHz", "meta": "Lossless"})
    opts.append({"value": "flac", "label": "FLAC · Lossless", "meta": "Archive"})
    return opts


def extract_audio_languages(formats: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Extract distinct audio language tracks when multiple languages/dubs exist."""
    langs: dict[str, str] = {}
    for f in formats or []:
        if f.get("vcodec") not in (None, "none"):
            continue
        code = str(f.get("language") or "").strip()
        if not code or code.lower() in ("und", "unknown"):
            continue
        if code not in langs:
            note = str(f.get("format_note") or "").strip()
            label = f"{code.upper()}"
            if note and len(note) <= 28 and code.lower() not in note.lower():
                label = f"{code.upper()} ({note})"
            langs[code] = label
    return [{"code": k, "label": v} for k, v in sorted(langs.items())]


def extract_subtitle_languages(info: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract available manual and auto subtitle languages."""
    manual = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    preferred = ("en", "en-US", "en-GB", "hi", "gu", "es", "fr", "de", "ja", "ko")

    def _add(code: str, is_auto: bool) -> None:
        if code in seen or code == "live_chat":
            return
        seen.add(code)
        result.append(
            {
                "code": code,
                "label": f"{code}{' (auto)' if is_auto else ''}",
                "auto": is_auto,
            }
        )

    for code in preferred:
        if code in manual:
            _add(code, False)
    for code in sorted(manual.keys()):
        _add(code, False)
    for code in preferred:
        if code in auto:
            _add(code, True)
    return result[:24]


def diagnose_error(stderr_text: str, return_code: int | None = None) -> dict[str, Any]:
    """Classify yt-dlp / FFmpeg errors into concise, actionable messages."""
    low = (stderr_text or "").lower()

    if "drm" in low or "widevine" in low or "protected" in low and "password" not in low:
        return {
            "code": "drm_protected",
            "message": "This media appears DRM-protected.",
            "hint": "Ingest does not support DRM-protected content.",
            "retryable": False,
        }
    if any(
        k in low
        for k in (
            "sign in to confirm",
            "sign in",
            "cookies",
            "login required",
            "confirm you're not a bot",
            "not a bot",
            "members-only",
            "join this channel",
        )
    ):
        return {
            "code": "auth_cookies",
            "message": "Cookies missing or session expired.",
            "hint": "Enable cookies.txt in Settings and refresh your local browser export.",
            "retryable": False,
        }
    if "http error 403" in low or "403 forbidden" in low:
        return {
            "code": "http_403",
            "message": "Access denied (HTTP 403).",
            "hint": "Try updating yt-dlp in Settings or refreshing cookies.txt.",
            "retryable": False,
        }
    if "http error 429" in low or "too many requests" in low:
        return {
            "code": "http_429",
            "message": "Rate-limited by host (HTTP 429).",
            "hint": "Will retry automatically after a short cooldown.",
            "retryable": True,
        }
    if "ffmpeg" in low and any(k in low for k in ("not found", "is not installed", "ffprobe")):
        return {
            "code": "missing_ffmpeg",
            "message": "FFmpeg / FFprobe not found on PATH.",
            "hint": "Ensure ffmpeg and ffprobe are installed and available in PATH.",
            "retryable": False,
        }
    if any(k in low for k in ("private video", "video unavailable", "has been removed", "not available")):
        return {
            "code": "unavailable",
            "message": "Media is private or unavailable.",
            "hint": "Verify the URL is publicly accessible or permitted with your cookies.",
            "retryable": False,
        }
    if any(k in low for k in ("no space left", "disk full", "not enough space")):
        return {
            "code": "disk_full",
            "message": "Insufficient disk space.",
            "hint": "Free up SSD space or change the output folder in Settings.",
            "retryable": False,
        }
    if any(
        k in low
        for k in (
            "timed out",
            "connection reset",
            "temporary failure",
            "getaddrinfo failed",
            "name or service not known",
            "urlopen error",
            "network is unreachable",
            "read timed out",
            "ssl",
        )
    ):
        return {
            "code": "network",
            "message": "Network connection interrupted.",
            "hint": "Check your internet connection; partial .part progress will resume.",
            "retryable": True,
        }
    if "unsupported url" in low:
        return {
            "code": "unsupported_url",
            "message": "Unsupported URL.",
            "hint": "Paste a direct link to a supported public video, audio, or playlist.",
            "retryable": False,
        }
    if "requested format is not available" in low:
        return {
            "code": "format_unavailable",
            "message": "Selected quality/codec is unavailable.",
            "hint": "Switch quality to 'Auto — Best Preferred' and retry.",
            "retryable": False,
        }

    code_label = f" (code {return_code})" if return_code is not None else ""
    return {
        "code": "unknown",
        "message": f"Download failed{code_label}.",
        "hint": "Check Settings → Engine Health, cookies.txt, or logs/ingest.log.",
        "retryable": False,
    }


def check_disk_space(target_dir: Path | str, min_free_mb: int = 200) -> dict[str, Any]:
    """Return disk space telemetry for the target directory's drive."""
    path = Path(target_dir)
    probe = path if path.exists() else path.parent
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        usage = shutil.disk_usage(str(probe))
        free_mb = usage.free / (1024 * 1024)
        return {
            "ok": free_mb >= min_free_mb,
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
            "free_gb": round(usage.free / (1024 ** 3), 2),
            "total_gb": round(usage.total / (1024 ** 3), 2),
            "min_free_mb": min_free_mb,
        }
    except OSError:
        return {
            "ok": True,
            "total_bytes": 0,
            "used_bytes": 0,
            "free_bytes": 0,
            "free_gb": 0,
            "total_gb": 0,
            "min_free_mb": min_free_mb,
        }


def _probe_binary_version(cmd: list[str]) -> tuple[bool, str]:
    try:
        res = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=build_subprocess_env(),
            timeout=6,
            creationflags=SUBPROCESS_FLAGS,
        )
        if res.returncode == 0 and res.stdout.strip():
            first_line = res.stdout.splitlines()[0].strip()
            return True, first_line
        return False, "Unavailable"
    except FileNotFoundError:
        return False, "Not found"
    except Exception:
        return False, "Check failed"


def get_ytdlp_base_cmd() -> list[str]:
    """Return the canonical yt-dlp invocation matching the active environment."""
    if not is_frozen():
        return [sys.executable, "-m", "yt_dlp"]
    ext_name = "yt-dlp.exe" if sys.platform == "win32" else "yt-dlp"
    bin_cand = get_bin_dir() / ext_name
    try:
        if bin_cand.is_file():
            if sys.platform == "win32" or os.access(str(bin_cand), os.X_OK):
                return [str(bin_cand)]
    except OSError:
        pass
    return ["yt-dlp"]


def get_tool_versions() -> dict[str, Any]:
    """Probe local yt-dlp, ffmpeg, ffprobe versions and NVENC availability."""
    ffmpeg_exe = resolve_tool_path("ffmpeg")
    ffprobe_exe = resolve_tool_path("ffprobe")
    yt_ok, yt_ver = _probe_binary_version([*get_ytdlp_base_cmd(), "--version"])
    ff_ok, ff_line = _probe_binary_version([ffmpeg_exe, "-version"])
    fp_ok, fp_line = _probe_binary_version([ffprobe_exe, "-version"])

    def _short_ff(line: str) -> str:
        m = re.search(r"version\s+([^\s]+)", line)
        return m.group(1) if m else line

    nvenc = False
    if ff_ok:
        try:
            enc = subprocess.run(
                [ffmpeg_exe, "-hide_banner", "-encoders"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=build_subprocess_env(),
                timeout=6,
                creationflags=SUBPROCESS_FLAGS,
            )
            nvenc = "h264_nvenc" in (enc.stdout or "")
        except Exception:
            nvenc = False

    return {
        "ready": yt_ok and ff_ok and fp_ok,
        "yt_dlp": {"ok": yt_ok, "version": yt_ver},
        "ffmpeg": {"ok": ff_ok, "version": _short_ff(ff_line) if ff_ok else ff_line},
        "ffprobe": {"ok": fp_ok, "version": _short_ff(fp_line) if fp_ok else fp_line},
        "nvenc": nvenc,
    }


def is_path_within(child: Path | str, parent: Path | str) -> bool:
    """Strictly verify that child path resolves inside parent directory."""
    try:
        c = Path(os.path.realpath(str(child)))
        p = Path(os.path.realpath(str(parent)))
        c.relative_to(p)
        return True
    except ValueError:
        return False
