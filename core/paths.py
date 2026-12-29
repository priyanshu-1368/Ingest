"""Central cross-platform path, file-manager, and portable bin/ tool helpers."""

from __future__ import annotations

import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
from typing import Any


def is_frozen() -> bool:
    """Return True when running from a PyInstaller frozen executable."""
    return bool(getattr(sys, "frozen", False))


def get_creation_flags() -> int:
    """Return subprocess CREATE_NO_WINDOW on Windows and 0 on Linux/POSIX."""
    if sys.platform == "win32":
        return int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return 0


def get_project_root() -> Path:
    """Return repository root when running from source."""
    return Path(__file__).resolve().parent.parent


def get_exe_dir() -> Path:
    """Return executable directory (frozen) or project root (source)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return get_project_root()


def get_resource_dir() -> Path:
    """Return bundled read-only assets directory (ui/, icons) for source or frozen mode."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", get_exe_dir()))
    return get_project_root()


def is_dir_writable(path: Path) -> bool:
    """Verify real writability using a tiny temp probe file (never os.access)."""
    probe_file: Path | None = None
    try:
        path.mkdir(parents=True, exist_ok=True)
        fd, raw_name = tempfile.mkstemp(prefix=".ingest_write_probe_", dir=str(path))
        os.close(fd)
        probe_file = Path(raw_name)
        return True
    except OSError:
        return False
    finally:
        if probe_file is not None:
            try:
                probe_file.unlink(missing_ok=True)
            except OSError:
                pass


def get_app_data_dir() -> Path:
    """Return writable directory for settings.json, data/ingest.db, and logs/ingest.log.

    In source mode this is the project root. In frozen mode it prefers the executable
    folder (true portable mode on Windows & Linux), falling back to %LOCALAPPDATA%\\Ingest
    on Windows or $XDG_DATA_HOME/Ingest (~/.local/share/Ingest) on Linux/POSIX.
    """
    if not is_frozen():
        return get_project_root()
    exe_dir = get_exe_dir()
    if is_dir_writable(exe_dir):
        return exe_dir
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    fallback = Path(base) / "Ingest"
    is_dir_writable(fallback)
    return fallback


def get_bin_dir() -> Path:
    """Return side-by-side portable bin/ folder adjacent to the exe (or project root)."""
    return get_exe_dir() / "bin"


def resolve_tool_path(tool_name: str) -> str:
    """Resolve <exe_dir>/bin/<tool>[.exe] first, then shutil.which / bare tool name."""
    clean = tool_name[:-4] if tool_name.lower().endswith(".exe") else tool_name
    ext_name = f"{clean}.exe" if sys.platform == "win32" else clean
    bin_cand = get_bin_dir() / ext_name
    try:
        if bin_cand.is_file():
            if sys.platform == "win32" or os.access(str(bin_cand), os.X_OK):
                return str(bin_cand)
    except OSError:
        pass
    found = shutil.which(clean)
    return found if found else clean


def build_subprocess_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Build subprocess env with PYTHONUNBUFFERED=1 and <exe_dir>/bin prepended to PATH."""
    env = dict(base_env if base_env is not None else os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    bin_dir = get_bin_dir()
    try:
        if bin_dir.is_dir():
            bin_str = str(bin_dir)
            sep = ":" if sys.platform != "win32" else ";"
            cur_path = env.get("PATH", "")
            parts = [p for p in cur_path.split(sep) if p]
            cmp_fn = (lambda s: s.lower()) if sys.platform == "win32" else (lambda s: s)
            if not any(cmp_fn(p) == cmp_fn(bin_str) for p in parts):
                env["PATH"] = f"{bin_str}{sep}{cur_path}" if cur_path else bin_str
    except OSError:
        pass
    return env


def is_mount_accessible(filepath: str) -> bool:
    """Check whether the drive/mount root for filepath is currently mounted and accessible."""
    if not filepath:
        return False
    p = Path(filepath)
    if sys.platform == "win32":
        anchor = p.anchor
        if not anchor:
            return False
        try:
            return os.path.exists(anchor)
        except OSError:
            return False

    # POSIX / Linux: guard external mount points under /media/<user>/<drive>,
    # /run/media/<user>/<drive>, and /mnt/<drive> so unmounted drives are not pruned.
    posix_p = PurePosixPath(filepath)
    norm_parts = posix_p.parts
    mount_root: Path | None = None
    if len(norm_parts) >= 4 and norm_parts[:3] == ("/", "run", "media"):
        mount_root = Path(str(PurePosixPath(*norm_parts[:5]))) if len(norm_parts) >= 5 else None
    elif len(norm_parts) >= 4 and norm_parts[:2] == ("/", "media"):
        mount_root = Path(str(PurePosixPath(*norm_parts[:4])))
    elif len(norm_parts) >= 3 and norm_parts[:2] == ("/", "mnt"):
        mount_root = Path(str(PurePosixPath(*norm_parts[:3])))

    if mount_root is not None:
        try:
            if not mount_root.exists():
                return False
            if os.path.ismount(str(mount_root)):
                return True
            with os.scandir(str(mount_root)) as it:
                return any(True for _ in it)
        except OSError:
            return False

    anchor = p.anchor
    if not anchor:
        return False
    try:
        return os.path.exists(anchor)
    except OSError:
        return False


def open_directory(path: Path | str) -> dict[str, Any]:
    """Open a directory in the OS file manager safely (shell=False)."""
    target = str(Path(path))
    try:
        if sys.platform == "win32":
            os.startfile(target)  # type: ignore[attr-defined]
            return {"ok": True}
        if sys.platform == "darwin":
            subprocess.Popen(["open", target], stdin=subprocess.DEVNULL)
            return {"ok": True}
        xdg = shutil.which("xdg-open")
        if not xdg:
            return {
                "ok": False,
                "message": "xdg-open is not available. Install xdg-utils to open folders.",
            }
        subprocess.Popen([xdg, target], stdin=subprocess.DEVNULL)
        return {"ok": True}
    except Exception:
        return {"ok": False, "message": "Could not open Downloads folder."}


def reveal_file(path: Path | str) -> dict[str, Any]:
    """Reveal a file in the OS file manager safely (shell=False)."""
    target_path = Path(path)
    target = os.path.normpath(str(target_path))
    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", target], stdin=subprocess.DEVNULL)
            return {"ok": True}
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(target_path)], stdin=subprocess.DEVNULL)
            return {"ok": True}
        xdg = shutil.which("xdg-open")
        if not xdg:
            return {
                "ok": False,
                "message": "xdg-open is not available. Install xdg-utils to reveal files.",
            }
        parent = str(target_path.parent) if target_path.parent else str(target_path)
        subprocess.Popen([xdg, parent], stdin=subprocess.DEVNULL)
        return {"ok": True}
    except Exception:
        return {"ok": False, "message": "Could not reveal file."}
