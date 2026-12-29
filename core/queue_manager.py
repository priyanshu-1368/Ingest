"""Thread-safe download queue manager (clean rewrite) preserving task params across retries."""

from __future__ import annotations

from collections import deque
import logging
import re
import shutil
import threading
import time
from typing import Any, Callable

from .db import Database
from .diagnostics import extract_source_id, format_speed, is_safe_http_url, parse_url_info, validate_clip_range
from .engine import IngestEngine, _is_url_placeholder, normalize_duplicate_policy, terminate_process_tree
from .logger import safe_log

RETRY_BACKOFF_SECS = (5, 15, 45)


class QueueManager:
    """Schedules IngestEngine tasks from SQLite with throttled telemetry and exact retry state."""

    def __init__(
        self,
        db: Database,
        engine: IngestEngine,
        logger: logging.Logger,
        on_event: Callable[[dict[str, Any]], None] | None = None,
        recover_on_init: bool = True,
        get_active_tool_ids: Callable[[], set[str]] | None = None,
    ):
        self.db = db
        self.engine = engine
        self.logger = logger
        self._on_event = on_event
        self._get_active_tool_ids = get_active_tool_ids
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._started = False

        self._active_cancel: dict[str, threading.Event] = {}
        self._active_pause_flags: set[str] = set()
        self._active_procs: dict[str, Any] = {}
        self._active_speeds: dict[str, float] = {}
        self._speed_history: deque[float] = deque(maxlen=40)
        self._last_emit_ts = 0.0
        self._dispatcher: threading.Thread | None = None

        if recover_on_init:
            recovered = self.db.recover_interrupted_queue()
            if recovered:
                safe_log(self.logger, logging.INFO, f"Recovered {recovered} interrupted queue item(s) as paused.")

    def start_orphan_sweep(self, get_active_tool_ids: Callable[[], set[str]] | None = None) -> None:
        """Run a non-blocking background sweep of stale temp artifacts on startup."""
        tool_ids_fn = get_active_tool_ids or self._get_active_tool_ids

        def _sweep() -> None:
            try:
                live_ids = self.db.get_live_queue_ids()
                tool_ids = set(tool_ids_fn()) if tool_ids_fn else set()
                res = self.engine.sweep_orphan_artifacts(
                    live_task_ids=live_ids,
                    active_tool_ids=tool_ids,
                )
                if res["removed"] or res["removed_dirs"]:
                    safe_log(
                        self.logger,
                        logging.INFO,
                        f"Startup cleanup removed {res['removed']} temp file(s), {res['removed_dirs']} dir(s) ({res['freed']}).",
                    )
            except Exception as exc:
                safe_log(self.logger, logging.WARNING, f"Startup cleanup skipped: {exc}")

        threading.Thread(target=_sweep, daemon=True, name="ingest-startup-sweep").start()

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._stop.clear()
            self._started = True
            self._dispatcher = threading.Thread(target=self._dispatch_loop, daemon=True, name="ingest-queue")
            self._dispatcher.start()

    def shutdown(self) -> None:
        self._stop.set()
        self._wake.set()
        with self._lock:
            for item_id, ev in list(self._active_cancel.items()):
                self._active_pause_flags.add(item_id)
                ev.set()
                proc = self._active_procs.get(item_id)
                if proc is not None:
                    terminate_process_tree(proc)

    def _emit(self, event_type: str, payload: dict[str, Any] | None = None, force: bool = False) -> None:
        if not self._on_event:
            return
        now = time.monotonic()
        if not force and (now - self._last_emit_ts) < 0.14:  # ~7 Hz throttle
            return
        self._last_emit_ts = now
        try:
            self._on_event({"event": event_type, "data": payload or {}})
        except Exception:
            pass

    def get_snapshot(self, status_filter: str = "all") -> dict[str, Any]:
        with self._lock:
            total_bps = sum(self._active_speeds.values())
            history = list(self._speed_history)
            active_count = len(self._active_cancel)
        return {
            "items": self.db.list_queue_items(status_filter),
            "counts": self.db.get_queue_counts(),
            "active_count": active_count,
            "total_speed_bps": total_bps,
            "total_speed": format_speed(total_bps) if total_bps > 0 else "0 B/s",
            "speed_history": history,
        }

    def _has_other_active_tasks(self, exclude_item_id: str) -> bool:
        with self._lock:
            return any(k != exclude_item_id for k in self._active_cancel.keys())

    def enqueue(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        added: list[dict[str, Any]] = []
        skipped: list[str] = []
        skipped_duplicates = 0
        errors: list[str] = []
        s = self.engine.get_settings()
        dup_policy = normalize_duplicate_policy(s.get("duplicate_policy"))

        for raw in items:
            url = str(raw.get("url") or "").strip()
            if not is_safe_http_url(url):
                skipped.append(url or "(invalid)")
                continue

            mode = str(raw.get("mode") or "video")
            url_info = parse_url_info(url)
            if url_info["is_pure_playlist"] and mode not in ("subs", "thumbnail"):
                mode = "playlist"

            start_time = str(raw.get("start_time") or "").strip()
            end_time = str(raw.get("end_time") or "").strip()
            max_dur_val = float(raw.get("duration_sec") or 0) or None
            if mode in ("video", "audio") and (start_time or end_time):
                clip_check = validate_clip_range(start_time, end_time, max_duration_sec=max_dur_val)
                if not clip_check.get("ok"):
                    errors.append(str(clip_check.get("message") or "Invalid clip range."))
                    continue

            source_id = str(raw.get("source_id") or extract_source_id(url))
            is_clip_req = mode in ("video", "audio") and bool(start_time or end_time)
            force_dup = bool(raw.get("force_overwrite", False)) or bool(raw.get("allow_duplicate", False))
            if dup_policy == "skip" and not force_dup and not is_clip_req and source_id:
                if self.db.find_download_by_source_id(source_id):
                    skipped.append(f"duplicate:{raw.get('title') or url}")
                    skipped_duplicates += 1
                    continue

            record = self.db.add_queue_item(
                {
                    **raw,
                    "url": url,
                    "mode": mode,
                    "source_id": source_id,
                    "start_time": start_time,
                    "end_time": end_time,
                    "exact_clip_cut": bool(raw.get("exact_clip_cut", s.get("exact_clip_cut", False))),
                    "status": "queued",
                }
            )
            added.append(record)

        if added:
            self.start()
            self._wake.set()
            self._emit("queue_updated", self.get_snapshot(), force=True)

        return {
            "ok": len(errors) == 0 or len(added) > 0,
            "added": added,
            "added_count": len(added),
            "skipped": skipped,
            "skipped_duplicates": skipped_duplicates,
            "errors": errors,
            "message": errors[0] if errors and not added else "",
        }

    def pause(self, item_id: str) -> dict[str, Any]:
        with self._lock:
            item = self.db.get_queue_item(item_id)
            if not item:
                return {"ok": False, "message": "Queue item not found."}
            if item_id in self._active_cancel:
                self._active_pause_flags.add(item_id)
                self._active_cancel[item_id].set()
                proc = self._active_procs.get(item_id)
                if proc is not None:
                    terminate_process_tree(proc)
            elif item["status"] == "queued":
                self.db.update_queue_item(item_id, status="paused", speed="—", speed_bps=0.0, eta="—", status_text="")
        self._emit("queue_updated", self.get_snapshot(), force=True)
        return {"ok": True}

    def resume(self, item_id: str) -> dict[str, Any]:
        """Resume without overwriting quality, codec, container, or clip timestamps."""
        item = self.db.get_queue_item(item_id)
        if not item:
            return {"ok": False, "message": "Queue item not found."}
        if item["status"] in ("paused", "failed", "cancelled"):
            self.db.update_queue_item(
                item_id,
                status="queued",
                speed="—",
                speed_bps=0.0,
                eta="—",
                status_text="",
                next_retry_at=0.0,
                error_code="",
                error_message="",
                error_hint="",
            )
            self.start()
            self._wake.set()
            self._emit("queue_updated", self.get_snapshot(), force=True)
        return {"ok": True}

    def retry(self, item_id: str) -> dict[str, Any]:
        """Retry preserving exact quality, codec, container, start_time, end_time, and exact_clip_cut."""
        item = self.db.get_queue_item(item_id)
        if not item:
            return {"ok": False, "message": "Queue item not found."}
        self.db.update_queue_item(
            item_id,
            status="queued",
            percent=0.0,
            attempts=0,
            next_retry_at=0.0,
            speed="—",
            speed_bps=0.0,
            eta="—",
            status_text="",
            error_code="",
            error_message="",
            error_hint="",
        )
        self.start()
        self._wake.set()
        self._emit("queue_updated", self.get_snapshot(), force=True)
        return {"ok": True}

    def cancel(self, item_id: str) -> dict[str, Any]:
        with self._lock:
            item = self.db.get_queue_item(item_id)
            if not item:
                return {"ok": False, "message": "Queue item not found."}
            if item_id in self._active_cancel:
                self._active_pause_flags.discard(item_id)
                self._active_cancel[item_id].set()
                proc = self._active_procs.get(item_id)
                if proc is not None:
                    terminate_process_tree(proc)
            else:
                self.db.update_queue_item(
                    item_id,
                    status="cancelled",
                    speed="—",
                    speed_bps=0.0,
                    eta="—",
                    status_text="",
                )
                try:
                    self.engine.cleanup_task_artifacts(
                        item_id,
                        output_dir=self.engine._compute_target_dir(item),
                        has_other_active_tasks=self._has_other_active_tasks(item_id),
                    )
                except Exception:
                    pass
        self._emit("queue_updated", self.get_snapshot(), force=True)
        return {"ok": True}

    def remove(self, item_id: str) -> dict[str, Any]:
        item = self.db.get_queue_item(item_id)
        self.cancel(item_id)
        removed = self.db.remove_queue_item(item_id)
        if item:
            try:
                target_dir = self.engine._compute_target_dir(item)
                self.engine.cleanup_task_artifacts(
                    item_id,
                    output_dir=target_dir,
                    has_other_active_tasks=self._has_other_active_tasks(item_id),
                )
            except Exception:
                pass
        self._emit("queue_updated", self.get_snapshot(), force=True)
        return {"ok": removed}

    def move_priority(self, item_id: str, direction: str) -> dict[str, Any]:
        delta = 10 if direction == "up" else -10
        updated = self.db.bump_priority(item_id, delta)
        self._emit("queue_updated", self.get_snapshot(), force=True)
        return {"ok": bool(updated), "item": updated}

    def pause_all(self) -> dict[str, Any]:
        for item in self.db.list_queue_items("all"):
            if item["status"] in ("queued", "resolving", "downloading", "processing"):
                self.pause(item["id"])
        return {"ok": True}

    def resume_all(self) -> dict[str, Any]:
        for item in self.db.list_queue_items("paused"):
            self.resume(item["id"])
        return {"ok": True}

    def clear_finished(self) -> dict[str, Any]:
        count = self.db.clear_finished_queue()
        self._emit("queue_updated", self.get_snapshot(), force=True)
        return {"ok": True, "removed": count}

    def wake(self) -> None:
        """Immediately wake the dispatcher (e.g., when concurrency limits increase)."""
        self._wake.set()

    def _effective_max_workers(self) -> int:
        s = self.engine.get_settings()
        if not s.get("multi_download_enabled", True):
            return 1
        raw = s.get("max_concurrent_downloads") or s.get("max_concurrent") or 2
        try:
            return max(1, min(4, int(raw)))
        except (TypeError, ValueError):
            return 2

    def _dispatch_loop(self) -> None:
        while not self._stop.is_set():
            spawned = False
            max_conc = self._effective_max_workers()
            with self._lock:
                available = max_conc - len(self._active_cancel)

            for _ in range(max(0, available)):
                nxt = self.db.claim_next_queued_item()
                if not nxt:
                    break
                item_id = nxt["id"]
                with self._lock:
                    if item_id in self._active_cancel:
                        continue
                    cancel_ev = threading.Event()
                    self._active_cancel[item_id] = cancel_ev
                    self._active_speeds[item_id] = 0.0
                threading.Thread(
                    target=self._run_worker,
                    args=(item_id, cancel_ev),
                    daemon=True,
                    name=f"ingest-dl-{item_id}",
                ).start()
                spawned = True

            with self._lock:
                if self._active_cancel:
                    self._speed_history.append(round(sum(self._active_speeds.values()), 1))
                elif self._speed_history and self._speed_history[-1] != 0.0:
                    self._speed_history.append(0.0)

            if spawned:
                self._emit("queue_updated", self.get_snapshot(), force=True)

            self._wake.wait(timeout=0.5)
            self._wake.clear()

    def _run_worker(self, item_id: str, cancel_ev: threading.Event) -> None:
        item = self.db.get_queue_item(item_id)
        if not item:
            self._cleanup_active(item_id)
            return

        def _on_progress(data: dict[str, Any]) -> None:
            upd: dict[str, Any] = {}
            for k in ("status", "percent", "speed", "speed_bps", "eta", "status_text", "title", "channel"):
                if k in data:
                    upd[k] = data[k]
            if "speed_bps" in data:
                bps = float(data["speed_bps"] or 0.0)
                with self._lock:
                    self._active_speeds[item_id] = bps
                    if bps > 0:
                        self._speed_history.append(round(bps, 1))
            if upd:
                self.db.update_queue_item(item_id, **upd)
            self._emit("queue_progress", self.get_snapshot())

        def _register_proc(proc: Any) -> None:
            with self._lock:
                if proc is None:
                    self._active_procs.pop(item_id, None)
                else:
                    self._active_procs[item_id] = proc

        try:
            res = self.engine.run_download(
                item,
                _on_progress,
                cancel_ev,
                _register_proc,
                has_other_active_tasks_fn=lambda: self._has_other_active_tasks(item_id),
            )
            status = res.get("status")

            with self._lock:
                was_paused = item_id in self._active_pause_flags
                self._active_pause_flags.discard(item_id)

            if status == "completed":
                out_path = str(res.get("output_path") or "")
                out_name = str(res.get("output_filename") or "")
                was_renamed = bool(res.get("was_renamed", False))
                cur_item = self.db.get_queue_item(item_id) or item
                final_title = str(res.get("title") or "").strip()
                if not final_title or _is_url_placeholder(final_title):
                    final_title = str(cur_item.get("title") or "").strip()
                final_channel = str(res.get("channel") or cur_item.get("channel") or "").strip()

                done_fields: dict[str, Any] = {
                    "status": "completed",
                    "percent": 100.0,
                    "speed": "—",
                    "speed_bps": 0.0,
                    "eta": "00:00",
                    "status_text": "",
                    "output_path": out_path,
                    "completed_at": time.time(),
                    "error_code": "",
                    "error_message": "",
                    "error_hint": "",
                }
                if final_title and not _is_url_placeholder(final_title):
                    done_fields["title"] = final_title
                if final_channel:
                    done_fields["channel"] = final_channel
                self.db.update_queue_item(item_id, **done_fields)
                s = self.engine.get_settings()
                if s.get("completion_auto_copy") and out_path:
                    self.engine.copy_file_to_clipboard(out_path)
                if s.get("completion_open_folder"):
                    self.engine.open_output_folder()
                self._emit(
                    "download_completed",
                    {
                        "id": item_id,
                        "title": final_title or out_name or "Download",
                        "output_path": out_path,
                        "output_filename": out_name,
                        "was_renamed": was_renamed,
                        "toast": bool(s.get("completion_toast", True)),
                        "snapshot": self.get_snapshot(),
                    },
                    force=True,
                )
            elif was_paused:
                self.db.update_queue_item(item_id, status="paused", speed="—", speed_bps=0.0, eta="—", status_text="")
                self._emit("queue_updated", self.get_snapshot(), force=True)
            elif status == "cancelled":
                self.db.update_queue_item(item_id, status="cancelled", speed="—", speed_bps=0.0, eta="—", status_text="")
                try:
                    self.engine.cleanup_task_artifacts(
                        item_id,
                        output_dir=self.engine._compute_target_dir(item),
                        has_other_active_tasks=self._has_other_active_tasks(item_id),
                    )
                except Exception:
                    pass
                self._emit("queue_updated", self.get_snapshot(), force=True)
            else:
                latest_item = self.db.get_queue_item(item_id) or item
                attempts = int(latest_item.get("attempts") or 1)
                max_attempts = int(latest_item.get("max_attempts") or 3)
                retryable = bool(res.get("retryable"))

                if retryable and attempts < max_attempts:
                    delay = RETRY_BACKOFF_SECS[min(attempts - 1, len(RETRY_BACKOFF_SECS) - 1)]
                    self.db.update_queue_item(
                        item_id,
                        status="queued",
                        speed="—",
                        speed_bps=0.0,
                        eta=f"Retry in {delay}s",
                        status_text=f"Retrying in {delay}s...",
                        next_retry_at=time.time() + delay,
                        error_code=str(res.get("error_code") or ""),
                        error_message=str(res.get("error_message") or "Temporary error."),
                        error_hint=f"Auto-retrying (attempt {attempts + 1}/{max_attempts}) in {delay}s.",
                    )
                else:
                    try:
                        self.engine.cleanup_task_artifacts(
                            item_id,
                            output_dir=self.engine._compute_target_dir(item),
                            has_other_active_tasks=self._has_other_active_tasks(item_id),
                        )
                    except Exception:
                        pass
                    self.db.update_queue_item(
                        item_id,
                        status="failed",
                        speed="—",
                        speed_bps=0.0,
                        eta="—",
                        status_text="",
                        error_code=str(res.get("error_code") or "error"),
                        error_message=str(res.get("error_message") or "Download failed."),
                        error_hint=str(res.get("error_hint") or ""),
                    )
                    self._emit(
                        "download_failed",
                        {
                            "id": item_id,
                            "title": item.get("title") or "Download",
                            "message": str(res.get("error_message") or "Download failed."),
                            "hint": str(res.get("error_hint") or ""),
                            "snapshot": self.get_snapshot(),
                        },
                        force=True,
                    )
        finally:
            self._cleanup_active(item_id)
            self._emit("queue_updated", self.get_snapshot(), force=True)
            self._wake.set()

    def _cleanup_active(self, item_id: str) -> None:
        with self._lock:
            self._active_cancel.pop(item_id, None)
            self._active_procs.pop(item_id, None)
            self._active_speeds.pop(item_id, None)
