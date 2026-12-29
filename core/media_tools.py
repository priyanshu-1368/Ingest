"""Lightweight FFmpeg/ffprobe media tools wrapper with temp staging and atomic rename."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import subprocess
import threading
import time
from typing import Any, Callable
import uuid

from .db import Database
from .diagnostics import (
    SUBPROCESS_FLAGS,
    format_bytes,
    format_duration,
    parse_timestamp,
    sanitize_windows_filename,
    validate_clip_range,
    validate_single_timestamp,
)
from .engine import terminate_process_tree
from .logger import safe_log
from .paths import build_subprocess_env, resolve_tool_path

SUPPORTED_CONVERT_FORMATS = frozenset({"mp4", "mkv", "mov", "webm", "mp3", "m4a", "wav", "flac"})


def _unique_output_path(src: Path, out_dir: Path, suffix_tag: str, ext: str) -> Path:
    clean_ext = ext.lstrip(".").lower()
    base = sanitize_windows_filename(f"{src.stem}_{suffix_tag}", max_len=140)
    candidate = out_dir / f"{base}.{clean_ext}"
    counter = 1
    while candidate.exists():
        candidate = out_dir / f"{base}_{counter}.{clean_ext}"
        counter += 1
    return candidate


def _temp_stage_path(final_path: Path) -> Path:
    return final_path.with_name(f".ingest_tmp_{uuid.uuid4().hex[:8]}_{final_path.name}")


class MediaTools:
    """Runs trim, Studio Audio WAV, GIF, frame extraction, and remux/convert jobs safely."""

    def __init__(
        self,
        db: Database,
        logger: logging.Logger,
        get_output_dir: Callable[[], Path],
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ):
        self.db = db
        self.logger = logger
        self._get_output_dir = get_output_dir
        self._on_event = on_event
        self._lock = threading.RLock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._procs: dict[str, subprocess.Popen[str]] = {}
        self._cancels: dict[str, threading.Event] = {}
        self._last_emit_ts = 0.0

    def _emit(self, force: bool = False) -> None:
        if not self._on_event:
            return
        now = time.monotonic()
        if not force and (now - self._last_emit_ts) < 0.14:
            return
        self._last_emit_ts = now
        try:
            self._on_event({"event": "tools_updated", "data": self.list_jobs()})
        except Exception:
            pass

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j["created_at"], reverse=True)[:20]

    def get_active_job_ids(self) -> set[str]:
        with self._lock:
            return {jid for jid, j in self._jobs.items() if j.get("status") == "running"}

    def probe_media(self, filepath: str) -> dict[str, Any]:
        """Return lightweight ffprobe metadata for a local media file."""
        p = Path(filepath or "")
        if not p.is_file():
            return {"ok": False, "message": "File not found."}
        cmd = [
            resolve_tool_path("ffprobe"),
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(p),
        ]
        try:
            res = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=build_subprocess_env(),
                timeout=12,
                creationflags=SUBPROCESS_FLAGS,
            )
            if res.returncode != 0 or not res.stdout.strip():
                return {"ok": False, "message": "Could not inspect file with ffprobe."}
            data = json.loads(res.stdout)
            fmt = data.get("format") or {}
            streams = data.get("streams") or []
            v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
            a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
            dur = float(fmt.get("duration") or 0)
            size = int(fmt.get("size") or p.stat().st_size)

            fps = 0.0
            if v_stream and v_stream.get("avg_frame_rate") and "/" in str(v_stream["avg_frame_rate"]):
                num, den = v_stream["avg_frame_rate"].split("/", 1)
                if float(den) > 0:
                    fps = round(float(num) / float(den), 2)

            res_label = ""
            if v_stream and v_stream.get("width") and v_stream.get("height"):
                res_label = f"{v_stream['width']}×{v_stream['height']}"

            return {
                "ok": True,
                "path": str(p),
                "name": p.name,
                "ext": p.suffix.lstrip(".").upper(),
                "size_bytes": size,
                "size": format_bytes(size),
                "duration_sec": dur,
                "duration": format_duration(dur) or "0:00",
                "has_video": v_stream is not None,
                "has_audio": a_stream is not None,
                "resolution": res_label,
                "fps": fps,
                "vcodec": (v_stream or {}).get("codec_name", ""),
                "acodec": (a_stream or {}).get("codec_name", ""),
                "sample_rate": (a_stream or {}).get("sample_rate", ""),
            }
        except Exception as exc:
            safe_log(self.logger, logging.WARNING, f"probe_media failed: {exc}")
            return {"ok": False, "message": "Media inspection failed."}

    def build_ffmpeg_command(
        self,
        tool: str,
        input_path: Path,
        stage_path: Path,
        params: dict[str, Any],
    ) -> tuple[list[str], float]:
        """Build a safe FFmpeg argument list (shell=False) and expected duration seconds."""
        base = [resolve_tool_path("ffmpeg"), "-hide_banner", "-y", "-nostdin", "-progress", "pipe:1", "-loglevel", "error"]
        expected_dur = float(params.get("duration_sec") or 0.0)
        max_dur = expected_dur if expected_dur > 0 else None

        if tool == "trim":
            check = validate_clip_range(
                str(params.get("start_time") or ""),
                str(params.get("end_time") or ""),
                max_duration_sec=max_dur,
            )
            if not check.get("ok"):
                raise ValueError(str(check.get("message") or "Invalid trim range."))
            start_s = float(check["start_sec"]) if check["active"] else 0.0
            end_s = check["end_sec"] if check["active"] else None
            accurate = bool(params.get("accurate", False))
            if end_s is not None:
                expected_dur = end_s - start_s
            elif expected_dur > start_s:
                expected_dur -= start_s

            cmd = [*base]
            if not accurate:
                # Fast lossless stream copy
                cmd.extend(["-ss", f"{start_s:.3f}", "-i", str(input_path)])
                if end_s is not None:
                    cmd.extend(["-t", f"{(end_s - start_s):.3f}"])
                cmd.extend(["-c", "copy", "-avoid_negative_ts", "make_zero", str(stage_path)])
            else:
                use_nvenc = bool(params.get("use_nvenc", False))
                v_enc = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20"] if use_nvenc else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
                cmd.extend(["-i", str(input_path), "-ss", f"{start_s:.3f}"])
                if end_s is not None:
                    cmd.extend(["-t", f"{(end_s - start_s):.3f}"])
                cmd.extend([*v_enc, "-c:a", "aac", "-b:a", "192k", str(stage_path)])
            return cmd, expected_dur

        if tool == "studio_audio":
            cmd = [
                *base,
                "-i",
                str(input_path),
                "-vn",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-af",
                "loudnorm=I=-14:TP=-1.5:LRA=11",
                "-c:a",
                "pcm_s16le",
                str(stage_path),
            ]
            return cmd, expected_dur

        if tool == "gif":
            st_check = validate_single_timestamp(
                str(params.get("start_time") or "0"),
                max_duration_sec=max_dur,
                label="GIF start time",
                allow_equal_end=False,
            )
            if not st_check.get("ok"):
                raise ValueError(str(st_check["message"]))
            start_s = float(st_check["sec"])
            dur_s = max(0.5, min(30.0, float(params.get("gif_duration") or 5.0)))
            if max_dur and (start_s + dur_s) > max_dur:
                dur_s = max(0.5, max_dur - start_s)
            fps = max(5, min(24, int(params.get("gif_fps") or 12)))
            width = max(160, min(1280, int(params.get("gif_width") or 480)))
            vf = (
                f"fps={fps},scale={width}:-1:flags=lanczos,"
                f"split[s0][s1];[s0]palettegen=max_colors=128[p];[s1][p]paletteuse=dither=bayer"
            )
            cmd = [
                *base,
                "-ss",
                f"{start_s:.3f}",
                "-t",
                f"{dur_s:.3f}",
                "-i",
                str(input_path),
                "-vf",
                vf,
                "-loop",
                "0",
                str(stage_path),
            ]
            return cmd, dur_s

        if tool == "frame":
            ts_check = validate_single_timestamp(
                str(params.get("timestamp") or "0"),
                max_duration_sec=max_dur,
                label="Frame timestamp",
                allow_equal_end=False,
            )
            if not ts_check.get("ok"):
                raise ValueError(str(ts_check["message"]))
            ts = float(ts_check["sec"])
            cmd = [
                *base,
                "-ss",
                f"{ts:.3f}",
                "-i",
                str(input_path),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(stage_path),
            ]
            return cmd, 1.0

        if tool == "convert":
            target_fmt = str(params.get("target_format") or "mp4").lower()
            if target_fmt not in SUPPORTED_CONVERT_FORMATS:
                raise ValueError(f"Unsupported format: {target_fmt}")
            use_nvenc = bool(params.get("use_nvenc", False))
            reencode = bool(params.get("reencode", False))

            cmd = [*base, "-i", str(input_path)]
            if target_fmt in ("mp3", "m4a", "wav", "flac"):
                cmd.append("-vn")
                if target_fmt == "mp3":
                    cmd.extend(["-c:a", "libmp3lame", "-b:a", "320k"])
                elif target_fmt == "m4a":
                    cmd.extend(["-c:a", "aac", "-b:a", "256k"])
                elif target_fmt == "wav":
                    cmd.extend(["-c:a", "pcm_s16le", "-ar", "48000"])
                elif target_fmt == "flac":
                    cmd.extend(["-c:a", "flac"])
            elif not reencode and target_fmt in ("mp4", "mkv", "mov"):
                # Fast remux without quality loss
                cmd.extend(["-c", "copy"])
            elif target_fmt == "webm":
                cmd.extend(["-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0", "-c:a", "libopus", "-b:a", "128k"])
            elif use_nvenc:
                cmd.extend(["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20", "-c:a", "aac", "-b:a", "192k"])
            else:
                cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "192k"])

            cmd.append(str(stage_path))
            return cmd, expected_dur

        raise ValueError(f"Unknown tool: {tool}")

    def start_job(self, tool: str, input_path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        src = Path(input_path or "")
        if not src.is_file():
            return {"ok": False, "message": "Source file not found."}
        params = dict(params or {})

        out_dir = self._get_output_dir()
        out_dir.mkdir(parents=True, exist_ok=True)

        if tool == "trim":
            ext = src.suffix.lstrip(".") or "mp4"
            tag = "trim"
        elif tool == "studio_audio":
            ext = "wav"
            tag = "studio_48k"
        elif tool == "gif":
            ext = "gif"
            tag = "clip"
        elif tool == "frame":
            ext = str(params.get("image_format") or "png").lower()
            if ext not in ("png", "jpg"):
                ext = "png"
            tag = "frame"
        elif tool == "convert":
            ext = str(params.get("target_format") or "mp4").lower()
            if ext not in SUPPORTED_CONVERT_FORMATS:
                return {"ok": False, "message": f"Unsupported target format: {ext}"}
            tag = "converted"
        else:
            return {"ok": False, "message": f"Unknown tool: {tool}"}

        final_path = _unique_output_path(src, out_dir, tag, ext)
        stage_path = _temp_stage_path(final_path)

        # Probe source duration lazily if not passed
        if not params.get("duration_sec"):
            probe = self.probe_media(str(src))
            if probe.get("ok"):
                params["duration_sec"] = probe.get("duration_sec", 0.0)

        try:
            cmd, expected_dur = self.build_ffmpeg_command(tool, src, stage_path, params)
        except ValueError as exc:
            return {"ok": False, "message": str(exc)}

        job_id = f"tool_{uuid.uuid4().hex[:10]}"
        cancel_ev = threading.Event()
        job = {
            "id": job_id,
            "tool": tool,
            "source_name": src.name,
            "source_path": str(src),
            "output_name": final_path.name,
            "output_path": str(final_path),
            "status": "running",
            "percent": 0.0,
            "message": "Processing...",
            "created_at": time.time(),
        }
        with self._lock:
            self._jobs[job_id] = job
            self._cancels[job_id] = cancel_ev

        self._emit(force=True)
        threading.Thread(
            target=self._run_ffmpeg_job,
            args=(job_id, cmd, stage_path, final_path, expected_dur, cancel_ev, tool),
            daemon=True,
            name=f"ingest-{job_id}",
        ).start()
        return {"ok": True, "job": dict(job)}

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            ev = self._cancels.get(job_id)
            proc = self._procs.get(job_id)
            if ev:
                ev.set()
            if proc:
                terminate_process_tree(proc)
        return {"ok": True}

    def _run_ffmpeg_job(
        self,
        job_id: str,
        cmd: list[str],
        stage_path: Path,
        final_path: Path,
        expected_dur: float,
        cancel_ev: threading.Event,
        tool: str,
    ) -> None:
        proc: subprocess.Popen[str] | None = None
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=build_subprocess_env(),
                creationflags=SUBPROCESS_FLAGS,
            )
            with self._lock:
                self._procs[job_id] = proc

            assert proc.stdout is not None
            for raw_line in proc.stdout:
                if cancel_ev.is_set():
                    terminate_process_tree(proc)
                    break
                line = raw_line.strip()
                if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                    try:
                        us = float(line.split("=", 1)[1])
                        sec = us / 1_000_000.0
                        if expected_dur > 0:
                            pct = min(99.0, max(0.0, (sec / expected_dur) * 100.0))
                            with self._lock:
                                if job_id in self._jobs:
                                    self._jobs[job_id]["percent"] = round(pct, 1)
                            self._emit()
                    except ValueError:
                        pass

            stderr_out = proc.stderr.read() if proc.stderr else ""
            rc = proc.wait(timeout=15)

            if cancel_ev.is_set():
                if stage_path.exists():
                    stage_path.unlink(missing_ok=True)
                with self._lock:
                    self._jobs[job_id]["status"] = "cancelled"
                    self._jobs[job_id]["message"] = "Cancelled."
                self._emit(force=True)
                return

            if rc == 0 and stage_path.is_file() and stage_path.stat().st_size > 0:
                os.replace(str(stage_path), str(final_path))
                st = final_path.stat()
                mtype = "audio" if tool == "studio_audio" else ("thumbnail" if tool == "frame" else "tool_output")
                self.db.upsert_download(
                    {
                        "title": final_path.stem,
                        "filepath": str(final_path),
                        "filename": final_path.name,
                        "ext": final_path.suffix.lstrip(".").upper(),
                        "size_bytes": st.st_size,
                        "media_type": mtype,
                        "created_at": st.st_ctime,
                        "modified_at": st.st_mtime,
                    }
                )
                with self._lock:
                    self._jobs[job_id]["status"] = "completed"
                    self._jobs[job_id]["percent"] = 100.0
                    self._jobs[job_id]["message"] = f"Saved ({format_bytes(st.st_size)})"
                safe_log(self.logger, logging.INFO, f"Tool job completed ({tool}): {final_path.name}")
            else:
                if stage_path.exists():
                    stage_path.unlink(missing_ok=True)
                err_line = stderr_out.strip().splitlines()[-1] if stderr_out.strip() else f"FFmpeg exited with code {rc}"
                safe_log(self.logger, logging.ERROR, f"Tool job failed ({tool}): {err_line}")
                with self._lock:
                    self._jobs[job_id]["status"] = "failed"
                    self._jobs[job_id]["message"] = err_line[:140]
            self._emit(force=True)
        except Exception as exc:
            if stage_path.exists():
                stage_path.unlink(missing_ok=True)
            safe_log(self.logger, logging.ERROR, f"Tool job error ({tool}): {exc}")
            with self._lock:
                self._jobs[job_id]["status"] = "failed"
                self._jobs[job_id]["message"] = "Processing failed."
            self._emit(force=True)
        finally:
            try:
                if stage_path.exists():
                    stage_path.unlink(missing_ok=True)
                for pal in stage_path.parent.glob(f".ingest_tmp_*palette*.png"):
                    pal.unlink(missing_ok=True)
                for pal in stage_path.parent.glob("palette*.png"):
                    if pal.stat().st_mtime >= self._jobs.get(job_id, {}).get("created_at", 0) - 1:
                        pal.unlink(missing_ok=True)
            except OSError:
                pass
            with self._lock:
                self._procs.pop(job_id, None)
                self._cancels.pop(job_id, None)
