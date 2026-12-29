"""Ingest — Thin pywebview RPC bridge over modular core/ backend."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import threading
import webview

from core.db import Database
from core.diagnostics import extract_urls_from_text, is_path_within, validate_clip_range
from core.engine import IngestEngine, get_theme_canvas_color
from core.logger import get_logger
from core.media_tools import MediaTools
from core.paths import get_app_data_dir, get_resource_dir
from core.queue_manager import QueueManager

RESOURCE_DIR = get_resource_dir()
APP_DATA_DIR = get_app_data_dir()
UI_FILE = RESOURCE_DIR / "ui" / "index.html"
ICON_ICO = RESOURCE_DIR / "ui" / "ingest.ico"
ICON_PNG = RESOURCE_DIR / "ui" / "ingest.png"
SETTINGS_FILE = APP_DATA_DIR / "settings.json"
DB_FILE = APP_DATA_DIR / "data" / "ingest.db"
LOG_FILE = APP_DATA_DIR / "logs" / "ingest.log"


class Api:
    """Thin JSON-RPC bridge exposed to ui/app.js via window.pywebview.api."""

    def __init__(self) -> None:
        self._window = None
        self._js_lock = threading.Lock()
        self.logger = get_logger(LOG_FILE)
        self.db = Database(DB_FILE)
        self.engine = IngestEngine(SETTINGS_FILE, self.db, self.logger, on_notice=self._push_event)
        self.queue = QueueManager(
            self.db,
            self.engine,
            self.logger,
            on_event=self._push_event,
            recover_on_init=True,
        )
        self.tools = MediaTools(
            self.db,
            self.logger,
            get_output_dir=lambda: self.engine.output_dir,
            on_event=self._push_event,
        )
        self.queue.start_orphan_sweep(get_active_tool_ids=self.tools.get_active_job_ids)
        self._saved_size = (1220, 780)
        self._compact_mode = False

    def set_window(self, window) -> None:
        self._window = window

    def shutdown(self) -> None:
        self.queue.shutdown()
        self.db.close()

    def _push_event(self, event_obj: dict) -> None:
        win = self._window
        if not win:
            return
        payload = json.dumps(event_obj)
        with self._js_lock:
            try:
                win.evaluate_js(f"window.onIngestEvent && window.onIngestEvent({payload});")
            except Exception:
                pass

    # ── Settings & Health ─────────────────────────────────────────────────────
    def get_settings(self) -> dict:
        return self.engine.get_settings()

    def save_settings(self, patch: dict) -> dict:
        updated = self.engine.save_settings(patch)
        if "always_on_top" in patch and self._window is not None:
            try:
                self._window.on_top = bool(updated.get("always_on_top"))
            except Exception:
                pass
        if any(k in patch for k in ("multi_download_enabled", "max_concurrent_downloads", "max_concurrent")):
            self.queue.wake()
        return updated

    def get_tool_health(self, force_refresh: bool = False) -> dict:
        return self.engine.get_tool_health(force_refresh=bool(force_refresh))

    def has_cookies(self) -> bool:
        return self.engine.has_default_cookies()

    def update_ytdlp(self) -> dict:
        return self.engine.update_ytdlp()

    def pick_output_dir(self) -> dict:
        if not self._window:
            return {"ok": False, "message": "Window unavailable."}
        try:
            res = self._window.create_file_dialog(
                webview.FOLDER_DIALOG,
                directory=str(self.engine.output_dir),
            )
            if res and len(res) > 0:
                chosen = res[0]
                updated = self.engine.save_settings({"output_dir": chosen})
                return {"ok": True, "path": updated["output_dir"], "settings": updated}
            return {"ok": False, "cancelled": True}
        except Exception:
            return {"ok": False, "message": "Folder picker unavailable."}

    def export_settings_dialog(self) -> dict:
        if not self._window:
            return {"ok": False, "message": "Window unavailable."}
        try:
            dest = self._window.create_file_dialog(
                webview.SAVE_DIALOG,
                save_filename="ingest-settings.json",
                file_types=("JSON Files (*.json)",),
            )
            if not dest:
                return {"ok": False, "cancelled": True}
            target = dest[0] if isinstance(dest, (list, tuple)) else dest
            payload = self.engine.export_settings()
            Path(target).write_text(json.dumps(payload, indent=2), encoding="utf-8")
            return {"ok": True, "message": f"Exported settings to {Path(target).name}."}
        except Exception:
            return {"ok": False, "message": "Failed to export settings."}

    def import_settings_dialog(self) -> dict:
        if not self._window:
            return {"ok": False, "message": "Window unavailable."}
        try:
            chosen = self._window.create_file_dialog(
                webview.OPEN_DIALOG,
                file_types=("JSON Files (*.json)",),
            )
            if not chosen:
                return {"ok": False, "cancelled": True}
            raw = Path(chosen[0]).read_text(encoding="utf-8")
            payload = json.loads(raw)
            return self.engine.import_settings(payload)
        except Exception:
            return {"ok": False, "message": "Could not import settings JSON."}

    # ── Window controls ───────────────────────────────────────────────────────
    def toggle_compact_mode(self) -> dict:
        win = self._window
        if not win:
            return {"ok": False}
        self._compact_mode = not self._compact_mode
        try:
            if self._compact_mode:
                self._saved_size = (win.width, win.height)
                win.resize(440, 210)
                win.on_top = True
            else:
                w, h = self._saved_size
                win.resize(max(920, w), max(640, h))
                win.on_top = bool(self.engine.get_settings().get("always_on_top"))
        except Exception:
            pass
        return {"ok": True, "compact": self._compact_mode}

    def set_always_on_top(self, enabled: bool) -> dict:
        win = self._window
        flag = bool(enabled)
        self.engine.save_settings({"always_on_top": flag})
        if win:
            try:
                win.on_top = flag
            except Exception:
                pass
        return {"ok": True, "always_on_top": flag}

    # ── Clipboard & File helpers ──────────────────────────────────────────────
    def get_clipboard_url(self) -> str:
        return self.engine.get_clipboard_url()

    def get_clipboard_text(self) -> str:
        return self.engine.get_clipboard_text()

    def parse_batch_urls(self, text: str) -> dict:
        urls = extract_urls_from_text(text or "")
        return {"ok": True, "urls": urls, "count": len(urls)}

    def open_output_folder(self) -> dict:
        return self.engine.open_output_folder()

    def reveal_file(self, filepath: str) -> dict:
        return self.engine.reveal_file(filepath)

    def copy_file(self, filepath: str) -> dict:
        return self.engine.copy_file_to_clipboard(filepath)

    def copy_text(self, text: str) -> dict:
        return self.engine.copy_text_to_clipboard(text)

    def validate_clip_range(
        self,
        start_time: str = "",
        end_time: str = "",
        max_duration_sec: float | None = None,
    ) -> dict:
        return validate_clip_range(start_time, end_time, max_duration_sec=max_duration_sec)

    def delete_local_file(self, filepath: str) -> dict:
        return self.engine.delete_local_file(filepath)

    def get_preview_uri(self, filepath: str) -> dict:
        p = Path(filepath or "")
        if not p.is_file() or not is_path_within(p, self.engine.output_dir):
            return {"ok": False, "message": "Preview is limited to files inside Downloads."}
        return {"ok": True, "uri": p.resolve().as_uri(), "name": p.name, "ext": p.suffix.lstrip(".").lower()}

    # ── Probing & Playlists ───────────────────────────────────────────────────
    def fetch_info(self, url: str) -> dict:
        return self.engine.fetch_info(url)

    def fetch_playlist_entries(self, url: str, max_items: int = 200) -> dict:
        return self.engine.fetch_playlist_entries(url, max_items=max_items)

    # ── Queue operations ──────────────────────────────────────────────────────
    def get_queue(self, status_filter: str = "all") -> dict:
        return self.queue.get_snapshot(status_filter)

    def enqueue_downloads(self, items: list) -> dict:
        if not isinstance(items, list):
            return {"ok": False, "message": "Invalid queue payload."}
        return self.queue.enqueue(items)

    def queue_pause(self, item_id: str) -> dict:
        return self.queue.pause(item_id)

    def queue_resume(self, item_id: str) -> dict:
        return self.queue.resume(item_id)

    def queue_retry(self, item_id: str) -> dict:
        return self.queue.retry(item_id)

    def queue_cancel(self, item_id: str) -> dict:
        return self.queue.cancel(item_id)

    def queue_remove(self, item_id: str) -> dict:
        return self.queue.remove(item_id)

    def queue_move_priority(self, item_id: str, direction: str) -> dict:
        return self.queue.move_priority(item_id, direction)

    def queue_pause_all(self) -> dict:
        return self.queue.pause_all()

    def queue_resume_all(self) -> dict:
        return self.queue.resume_all()

    def queue_clear_finished(self) -> dict:
        return self.queue.clear_finished()

    # ── Presets ───────────────────────────────────────────────────────────────
    def list_presets(self) -> list:
        return self.db.list_presets()

    def save_preset(self, data: dict) -> dict:
        try:
            preset = self.db.save_preset(data)
            return {"ok": True, "preset": preset}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def delete_preset(self, preset_id: str) -> dict:
        return {"ok": self.db.delete_preset(preset_id)}

    # ── Media Library ─────────────────────────────────────────────────────────
    def sync_library(self) -> dict:
        return self.engine.sync_library_with_disk()

    def prune_missing_library_entries(self) -> dict:
        return self.db.prune_missing_library_entries()

    def search_library(self, query: str = "", media_filter: str = "all", sort_by: str = "recent") -> dict:
        pruned = self.db.prune_missing_library_entries()
        items = self.db.list_downloads(query=query, media_filter=media_filter, sort_by=sort_by)
        stats = self.db.get_library_stats()
        return {"ok": True, "items": items, "stats": stats, "pruned": pruned["removed"]}

    def toggle_favorite(self, download_id: int) -> dict:
        updated = self.db.toggle_favorite(int(download_id))
        return {"ok": bool(updated), "item": updated}

    def set_download_tags(self, download_id: int, tags: str) -> dict:
        updated = self.db.set_download_tags(int(download_id), tags)
        return {"ok": bool(updated), "item": updated}

    def find_duplicates(self) -> dict:
        return {"ok": True, "groups": self.engine.find_duplicates()}

    def list_part_files(self) -> dict:
        files = self.engine.list_part_files()
        return {"ok": True, "files": files, "count": len(files)}

    def cleanup_part_files(self) -> dict:
        return self.engine.cleanup_part_files(
            live_task_ids=self.db.get_live_queue_ids(),
            active_tool_ids=self.tools.get_active_job_ids(),
        )

    # ── Media Tools (FFmpeg) ──────────────────────────────────────────────────
    def pick_media_file(self) -> dict:
        if not self._window:
            return {"ok": False, "message": "Window unavailable."}
        try:
            chosen = self._window.create_file_dialog(
                webview.OPEN_DIALOG,
                directory=str(self.engine.output_dir),
                file_types=(
                    "Media Files (*.mp4;*.mkv;*.mov;*.webm;*.avi;*.mp3;*.m4a;*.wav;*.flac)",
                    "All Files (*.*)",
                ),
            )
            if chosen and len(chosen) > 0:
                return self.tools.probe_media(chosen[0])
            return {"ok": False, "cancelled": True}
        except Exception:
            return {"ok": False, "message": "File picker unavailable."}

    def probe_media(self, filepath: str) -> dict:
        return self.tools.probe_media(filepath)

    def start_tool_job(self, tool: str, input_path: str, params: dict | None = None) -> dict:
        return self.tools.start_job(tool, input_path, params or {})

    def cancel_tool_job(self, job_id: str) -> dict:
        return self.tools.cancel_job(job_id)

    def list_tool_jobs(self) -> list:
        return self.tools.list_jobs()


def _set_windows_app_id() -> None:
    """Assign explicit AppUserModelID on Windows so taskbar groups/pins Ingest's own icon."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Ingest.LocalMediaPipeline.1")
    except Exception:
        pass


def _apply_win32_window_icon(title: str, ico_path: Path) -> None:
    """Best-effort Win32 WM_SETICON fallback for titlebar and taskbar icons."""
    if sys.platform != "win32" or not ico_path.is_file():
        return
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1
        ico_str = str(ico_path)
        h_small = user32.LoadImageW(None, ico_str, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        h_big = user32.LoadImageW(None, ico_str, IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
        if h_small:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, h_small)
        if h_big:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, h_big)
    except Exception:
        pass


def main() -> None:
    if not UI_FILE.exists():
        print(f"[ERROR] UI file not found: {UI_FILE}")
        return

    _set_windows_app_id()

    api = Api()
    settings = api.get_settings()
    bg = get_theme_canvas_color(settings.get("theme"))

    icon_path = ICON_ICO if (sys.platform == "win32" and ICON_ICO.is_file()) else ICON_PNG
    icon_arg = str(icon_path) if icon_path.is_file() else None

    window = webview.create_window(
        title="Ingest",
        url=str(UI_FILE),
        js_api=api,
        width=1220,
        height=780,
        min_size=(920, 620),
        background_color=bg,
        on_top=bool(settings.get("always_on_top")),
    )
    api.set_window(window)

    def _on_shown() -> None:
        _apply_win32_window_icon("Ingest", ICON_ICO)

    def _on_closed() -> None:
        api.shutdown()

    if sys.platform == "win32":
        window.events.shown += _on_shown
    window.events.closed += _on_closed
    webview.start(debug=False, icon=icon_arg)


if __name__ == "__main__":
    main()
