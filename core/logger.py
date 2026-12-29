"""Rotating local logger with strict redaction of cookies, tokens, and signed URLs."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re
import threading
from typing import Optional

_REDACT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Query parameters carrying signatures, auth tokens, session keys, or IP bindings
    (
        re.compile(
            r"([?&](?:sig|signature|lsig|token|access_token|id_token|api_key|key|pot|po_token|"
            r"sid|sapisid|hsid|ssid|apisid|cookie|auth|authuser|x-amz-signature|x-amz-credential|"
            r"x-amz-security-token|expire|expires|sparams|ip|ei|mh)=)[^&\s\"'<>]+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
    # Authorization / Cookie headers
    (
        re.compile(
            r"((?:authorization|proxy-authorization|cookie|set-cookie)\s*:\s*)[^\r\n]+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
    # Bearer tokens
    (
        re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
        r"\1[REDACTED]",
    ),
    # --cookies <path> value redaction (avoid leaking personal folder details in logs)
    (
        re.compile(r"(--cookies(?:-from-browser)?\s+)(?:\"[^\"]+\"|'[^']+'|\S+)", re.IGNORECASE),
        r"\1[REDACTED_PATH]",
    ),
    # Inline cookie pairs if yt-dlp ever echoes them
    (
        re.compile(
            r"\b((?:SAPISID|HSID|SSID|APISID|SID|__Secure-1PSID|__Secure-3PSID|LOGIN_INFO)=)[^;\s\"']+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
    # Direct signed media playback host URLs (googlevideo.com)
    (
        re.compile(r"https?://[^\s\"'<>]*googlevideo\.com/videoplayback[^\s\"'<>]*", re.IGNORECASE),
        "https://[REDACTED_MEDIA_URL]",
    ),
]


def redact_sensitive(text: object) -> str:
    """Redact cookies, auth headers, tokens, and signed URLs from arbitrary text."""
    if text is None:
        return ""
    out = str(text)
    for pattern, replacement in _REDACT_PATTERNS:
        out = pattern.sub(replacement, out)
    return out


class RedactingFormatter(logging.Formatter):
    """Logging formatter that redacts secrets before writing to disk."""

    def format(self, record: logging.LogRecord) -> str:
        formatted = super().format(record)
        return redact_sensitive(formatted)


_LOCK = threading.Lock()
_INITIALIZED_PATHS: set[Path] = set()


def get_logger(log_path: Optional[Path] = None, name: str = "ingest") -> logging.Logger:
    """Return a logger that writes rotating redacted logs lazily when configured."""
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if log_path is None:
        return logger

    resolved = Path(log_path).resolve()
    with _LOCK:
        if resolved not in _INITIALIZED_PATHS:
            try:
                resolved.parent.mkdir(parents=True, exist_ok=True)
                handler = RotatingFileHandler(
                    str(resolved),
                    maxBytes=2 * 1024 * 1024,
                    backupCount=3,
                    encoding="utf-8",
                )
                handler.setFormatter(
                    RedactingFormatter(
                        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S",
                    )
                )
                # Replace any existing handlers pointing to the same file
                logger.handlers = [
                    h
                    for h in logger.handlers
                    if not (
                        isinstance(h, RotatingFileHandler)
                        and Path(h.baseFilename).resolve() == resolved
                    )
                ]
                logger.addHandler(handler)
                _INITIALIZED_PATHS.add(resolved)
            except OSError:
                # Never crash the desktop app if log file cannot be opened
                pass
    return logger


def safe_log(logger: logging.Logger, level: int, msg: str) -> None:
    """Emit a redacted log message safely."""
    try:
        logger.log(level, redact_sensitive(msg))
    except Exception:
        pass
