"""Comprehensive offline regression test suite for Ingest core modules."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

from core.db import Database
from core.diagnostics import (
    detect_hdr,
    diagnose_error,
    extract_audio_languages,
    extract_source_id,
    extract_subtitle_languages,
    extract_urls_from_text,
    get_tool_versions,
    get_ytdlp_base_cmd,
    is_path_within,
    iter_stream_tokens,
    parse_ffmpeg_progress_kv,
    parse_ffmpeg_time_progress,
    parse_speed_to_bps,
    parse_timestamp,
    parse_url_info,
    resolve_unique_filepath,
    sanitize_subfolder,
    sanitize_windows_filename,
    sort_audio_options,
    sort_video_options,
    validate_clip_range,
)
from core.engine import IngestEngine, THEME_CANVAS_COLORS, get_theme_canvas_color, normalize_theme
from core.logger import get_logger, redact_sensitive
from core.media_tools import MediaTools
from core.paths import (
    build_subprocess_env,
    get_app_data_dir,
    get_creation_flags,
    get_resource_dir,
    is_mount_accessible,
    resolve_tool_path,
    reveal_file as os_reveal_file,
)
from core.queue_manager import QueueManager


class TestLoggerRedaction(unittest.TestCase):
    def test_redacts_cookies_tokens_and_signed_urls(self) -> None:
        raw = (
            'yt-dlp --cookies "C:\\secret\\cookies.txt"\n'
            "Authorization: Bearer abcDEF12345._-\n"
            "Cookie: SAPISID=xyz123; SID=secret99\n"
            "https://example.com/v?sig=deadbeef&token=tok123&ok=1\n"
            "https://rr1---sn.googlevideo.com/videoplayback?expire=999&signature=abc\n"
        )
        red = redact_sensitive(raw)
        self.assertNotIn("cookies.txt", red)
        self.assertNotIn("abcDEF12345", red)
        self.assertNotIn("xyz123", red)
        self.assertNotIn("secret99", red)
        self.assertNotIn("deadbeef", red)
        self.assertNotIn("tok123", red)
        self.assertNotIn("googlevideo.com", red)
        self.assertIn("[REDACTED]", red)
        self.assertIn("[REDACTED_PATH]", red)
        self.assertIn("[REDACTED_MEDIA_URL]", red)


class TestDiagnostics(unittest.TestCase):
    def test_windows_filename_sanitization(self) -> None:
        self.assertEqual(sanitize_windows_filename('bad<>:"/\\|?*name.mp4'), "bad_________name.mp4")
        self.assertEqual(sanitize_windows_filename("CON.mp4"), "_CON.mp4")
        self.assertEqual(sanitize_windows_filename("nul"), "_nul")
        self.assertEqual(sanitize_windows_filename("com1.wav"), "_com1.wav")
        self.assertEqual(sanitize_windows_filename("trailing dots and spaces . . "), "trailing dots and spaces")
        self.assertEqual(sanitize_windows_filename("   "), "untitled")
        self.assertEqual(sanitize_subfolder("My:Channel/Name..."), "My_Channel_Name")

    def test_timestamp_parsing(self) -> None:
        self.assertEqual(parse_timestamp("00:30"), 30.0)
        self.assertEqual(parse_timestamp("01:02:03"), 3723.0)
        self.assertEqual(parse_timestamp("90"), 90.0)
        self.assertEqual(parse_timestamp("0:05"), 5.0)
        # Strict rejection of letters, symbols, decimals, negatives, overflow, invalid clock segments
        for bad in ("", "invalid", "abcd", "12$3", "999999", "99:99", "01:99", "12:99", "inf", "NaN", "-5", "01:02:03.5", "::", "1:2:3:4"):
            self.assertIsNone(parse_timestamp(bad), f"Expected None for {bad!r}")

    def test_url_parsing_and_batch_extract(self) -> None:
        w = parse_url_info("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertTrue(w["valid"] and w["is_youtube"] and not w["is_pure_playlist"])
        self.assertEqual(w["source_id"], "yt:dQw4w9WgXcQ")

        pl = parse_url_info("https://www.youtube.com/playlist?list=PL123456")
        self.assertTrue(pl["valid"] and pl["is_playlist"] and pl["is_pure_playlist"])
        self.assertEqual(pl["source_id"], "ytpl:PL123456")

        ch = parse_url_info("https://www.youtube.com/@SomeCreator/videos")
        self.assertTrue(ch["is_channel"] and ch["is_pure_playlist"])

        sh = parse_url_info("https://www.youtube.com/shorts/dQw4w9WgXcQ")
        self.assertTrue(sh["is_short"])
        self.assertEqual(extract_source_id("https://youtu.be/dQw4w9WgXcQ?t=10"), "yt:dQw4w9WgXcQ")

        self.assertFalse(parse_url_info("javascript:alert(1)")["valid"])
        self.assertFalse(parse_url_info("file:///C:/Windows/win.ini")["valid"])

        batch = extract_urls_from_text(
            "One: https://youtu.be/dQw4w9WgXcQ, dup https://youtu.be/dQw4w9WgXcQ\n"
            "Two: https://www.youtube.com/watch?v=abcdefghijk)\n"
            "Bad: ftp://nope.example.com/file"
        )
        self.assertEqual(len(batch), 2)

    def test_format_sorting_and_metadata(self) -> None:
        formats = [
            {"format_id": "137", "vcodec": "avc1.640028", "height": 1080, "fps": 30, "filesize": 50_000_000},
            {"format_id": "315", "vcodec": "vp9", "height": 2160, "fps": 60, "filesize": 300_000_000, "dynamic_range": "HDR10"},
            {"format_id": "299", "vcodec": "avc1.64002a", "height": 1080, "fps": 60, "filesize": 80_000_000},
            {"format_id": "140", "vcodec": "none", "acodec": "mp4a.40.2", "ext": "m4a", "abr": 128, "language": "en"},
            {"format_id": "251", "vcodec": "none", "acodec": "opus", "ext": "webm", "abr": 160, "language": "es", "format_note": "Spanish dub"},
        ]
        v_opts = sort_video_options(formats)
        self.assertEqual(v_opts[0]["value"], "auto")
        self.assertEqual(v_opts[1]["value"], "2160_60")
        self.assertTrue(v_opts[1]["hdr"])
        self.assertEqual(v_opts[2]["value"], "1080_60")
        self.assertTrue(v_opts[2]["pr_ae"])

        a_opts = sort_audio_options(formats)
        self.assertEqual(a_opts[0]["value"], "auto")
        self.assertIn("OPUS", a_opts[1]["label"])
        self.assertTrue(any(o["value"] == "wav" for o in a_opts))

        langs = extract_audio_languages(formats)
        self.assertEqual([l["code"] for l in langs], ["en", "es"])
        self.assertTrue(detect_hdr(formats))

        subs = extract_subtitle_languages({"subtitles": {"en": [], "hi": []}, "automatic_captions": {"fr": []}})
        self.assertEqual(subs[0]["code"], "en")
        self.assertFalse(subs[0]["auto"])

    def test_error_diagnosis(self) -> None:
        self.assertEqual(diagnose_error("HTTP Error 403: Forbidden", 1)["code"], "http_403")
        self.assertEqual(diagnose_error("HTTP Error 429: Too Many Requests", 1)["code"], "http_429")
        self.assertTrue(diagnose_error("HTTP Error 429: Too Many Requests", 1)["retryable"])
        self.assertEqual(diagnose_error("Sign in to confirm you're not a bot", 1)["code"], "auth_cookies")
        self.assertEqual(diagnose_error("Private video. Sign in if you've been granted access to this video", 1)["code"], "auth_cookies")
        self.assertEqual(diagnose_error("Join this channel to get access to members-only content", 1)["code"], "auth_cookies")
        self.assertEqual(diagnose_error("This video is available to this channel's members-only", 1)["code"], "auth_cookies")
        self.assertEqual(diagnose_error("Video unavailable", 1)["code"], "unavailable")
        self.assertNotEqual(diagnose_error("Unable to download both formats", 1)["code"], "auth_cookies")
        self.assertEqual(diagnose_error("ffmpeg not found", 1)["code"], "missing_ffmpeg")
        self.assertEqual(diagnose_error("This video is DRM protected", 1)["code"], "drm_protected")
        self.assertTrue(diagnose_error("Connection reset by peer", 1)["retryable"])

    def test_speed_parser_and_path_guard(self) -> None:
        self.assertAlmostEqual(parse_speed_to_bps("10.0MiB/s"), 10 * 1024 * 1024)
        self.assertAlmostEqual(parse_speed_to_bps("500KiB/s"), 500 * 1024)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            child = root / "sub" / "file.mp4"
            outside = root.parent / "outside.mp4"
            self.assertTrue(is_path_within(child, root))
            self.assertFalse(is_path_within(outside, root))


class TestDatabaseAndQueue(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db = Database(self.root / "ingest.db")
        self.logger = get_logger(None, name="test-ingest")
        self.settings_file = self.root / "settings.json"
        self.settings_file.write_text(
            json.dumps({"auto_clipboard": False, "use_cookies": True, "clip_slicer": True}),
            encoding="utf-8",
        )
        self.fake_cookies = self.root / "cookies.txt"
        self.fake_cookies.write_text("# Netscape placeholder\n", encoding="utf-8")
        self.engine = IngestEngine(self.settings_file, self.db, self.logger, cookies_path=self.fake_cookies)
        self.engine.save_settings({"output_dir": str(self.root / "downloads")})

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def test_presets_seeded_and_fts_search(self) -> None:
        presets = self.db.list_presets()
        names = {p["name"] for p in presets}
        self.assertIn("PR/AE Clean 1080p", names)
        self.assertIn("Raw 4K Archive", names)
        self.assertIn("Studio Audio 48kHz", names)
        self.assertIn("Podcast MP3", names)

        rec = self.db.upsert_download(
            {
                "source_id": "yt:abc12345678",
                "title": "Nordic Brutalism Architecture",
                "channel": "DesignLab",
                "filepath": str(self.root / "downloads" / "nordic.mp4"),
                "filename": "nordic.mp4",
                "ext": "MP4",
                "size_bytes": 123456,
                "media_type": "video",
            }
        )
        hits = self.db.list_downloads(query="Brutalism")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["id"], rec["id"])

        self.db.set_download_tags(rec["id"], "b-roll, arch, b-roll")
        hits_tag = self.db.list_downloads(query="b-roll")
        self.assertEqual(len(hits_tag), 1)
        self.assertEqual(hits_tag[0]["tags"], "b-roll, arch")

        fav = self.db.toggle_favorite(rec["id"])
        self.assertEqual(fav["favorite"], 1)
        self.assertEqual(len(self.db.list_downloads(media_filter="favorites")), 1)

    def test_queue_state_transitions_and_recovery(self) -> None:
        a = self.db.add_queue_item({"url": "https://youtu.be/dQw4w9WgXcQ", "title": "First", "priority": 0})
        b = self.db.add_queue_item({"url": "https://youtu.be/abcdefghijk", "title": "Second", "priority": 10})
        nxt = self.db.get_next_queued_item()
        self.assertEqual(nxt["id"], b["id"])

        self.db.bump_priority(a["id"], 20)
        self.assertEqual(self.db.get_next_queued_item()["id"], a["id"])

        self.db.update_queue_item(a["id"], status="downloading")
        recovered = self.db.recover_interrupted_queue()
        self.assertEqual(recovered, 1)
        self.assertEqual(self.db.get_queue_item(a["id"])["status"], "paused")

        self.db.update_queue_item(a["id"], status="completed")
        self.db.update_queue_item(b["id"], status="cancelled")
        self.assertEqual(self.db.clear_finished_queue(), 2)
        self.assertEqual(self.db.get_queue_counts()["all"], 0)

    def test_settings_migration_and_export_excludes_cookies(self) -> None:
        s = self.engine.get_settings()
        self.assertFalse(s["auto_clipboard"])
        self.assertTrue(s["use_cookies"])
        self.assertEqual(s["cookies_mode"], "auto")
        self.assertEqual(s["theme"], "material-indigo")
        self.assertTrue(s["multi_download_enabled"])
        self.assertEqual(s["max_concurrent_downloads"], 2)
        self.assertEqual(s["max_concurrent"], 2)
        self.assertTrue(s["parallel_fragments_enabled"])
        self.assertEqual(s["concurrent_fragments"], 4)
        self.assertTrue(s["force_ipv4"])

        # Legacy skip_duplicates=True without explicit duplicate_policy migrates cleanly to "skip"
        self.settings_file.write_text(
            json.dumps({"skip_duplicates": True, "auto_clipboard": False}),
            encoding="utf-8",
        )
        migrated = IngestEngine(self.settings_file, self.db, self.logger, cookies_path=self.fake_cookies)
        self.assertEqual(migrated.get_settings()["duplicate_policy"], "skip")
        self.assertTrue(migrated.get_settings()["skip_duplicates"])

        exported = self.engine.export_settings()
        self.assertNotIn("use_cookies", exported["settings"])
        self.assertNotIn("cookies_mode", exported["settings"])
        self.assertNotIn("cookies_path", exported["settings"])

    def test_six_themes_validation_and_fallback(self) -> None:
        self.assertEqual(len(THEME_CANVAS_COLORS), 6)
        for tid, hex_bg in THEME_CANVAS_COLORS.items():
            saved = self.engine.save_settings({"theme": tid})
            self.assertEqual(saved["theme"], tid)
            self.assertEqual(self.db.get_meta("theme"), tid)
            self.assertEqual(get_theme_canvas_color(tid), hex_bg)

        # Legacy alias migration to Material 3 tonal presets
        self.assertEqual(normalize_theme("obsidian"), "material-indigo")
        self.assertEqual(normalize_theme("amoled"), "sage-titanium")
        self.assertEqual(normalize_theme("amoled-lime"), "sage-titanium")
        self.assertEqual(normalize_theme("amoled-blue"), "cobalt-glass")
        self.assertEqual(normalize_theme("nordic-slate"), "cobalt-glass")
        self.assertEqual(normalize_theme("crimson-noir"), "rose-quartz")
        self.assertEqual(normalize_theme("monochrome"), "monochrome-slate")

        # Invalid/corrupted theme keys in settings.json fall back safely to "material-indigo"
        self.settings_file.write_text(json.dumps({"theme": "corrupted-xyz-99"}), encoding="utf-8")
        reloaded = IngestEngine(self.settings_file, self.db, self.logger, cookies_path=self.fake_cookies)
        self.assertEqual(reloaded.get_settings()["theme"], "material-indigo")
        self.assertEqual(self.db.get_meta("theme"), "material-indigo")

        # Invalid save_settings patch also falls back safely
        patched = reloaded.save_settings({"theme": "__invalid__"})
        self.assertEqual(patched["theme"], "material-indigo")
        self.assertEqual(get_theme_canvas_color("nonexistent"), "#0B0C10")

    def test_build_command_single_o_and_cookies(self) -> None:
        self.engine.save_settings({"speed_limit_kbps": 2048, "cookies_mode": "auto"})
        cmd = self.engine.build_download_command(
            {
                "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "mode": "playlist",
                "quality": "1080_60",
                "codec": "h264",
                "container": "mkv",
                "playlist_index": 3,
                "playlist_title": "My:Playlist",
                "sub_mode": "sidecar",
                "sub_langs": "en,hi",
                "sponsorblock": True,
            }
        )
        self.assertEqual(cmd.count("-o"), 1)
        # In "auto" mode, cookies are omitted on first attempt for speed
        self.assertNotIn("--cookies", cmd)
        self.assertNotIn("--force-overwrites", cmd)
        self.assertNotIn("--no-overwrites", cmd)
        self.assertNotIn("--no-cache-dir", cmd)
        self.assertIn("--windows-filenames", cmd)
        self.assertIn("--no-quiet", cmd)
        self.assertIn("--continue", cmd)
        self.assertIn("--part", cmd)
        self.assertIn("--concurrent-fragments", cmd)
        self.assertEqual(cmd[cmd.index("--concurrent-fragments") + 1], "4")
        self.assertIn("--force-ipv4", cmd)
        self.assertIn("--buffer-size", cmd)
        self.assertEqual(cmd[cmd.index("--buffer-size") + 1], "16K")
        self.assertIn("--retries", cmd)
        self.assertEqual(cmd[cmd.index("--retries") + 1], "5")
        self.assertIn("--fragment-retries", cmd)
        self.assertEqual(cmd[cmd.index("--fragment-retries") + 1], "5")
        self.assertIn("--limit-rate", cmd)
        self.assertIn("2048K", cmd)
        self.assertIn("--merge-output-format", cmd)
        self.assertIn("mkv", cmd)
        self.assertIn("--embed-chapters", cmd)
        self.assertIn("--sponsorblock-remove", cmd)
        out_tpl = cmd[cmd.index("-o") + 1]
        self.assertIn("03 - ", out_tpl)
        self.assertNotIn(":", Path(out_tpl).parent.name)

        # In "always" mode (or force_cookies=True), --cookies is passed
        self.engine.save_settings({"cookies_mode": "always"})
        cmd_always = self.engine.build_download_command({"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video"})
        self.assertIn("--cookies", cmd_always)
        self.engine.save_settings({"cookies_mode": "auto"})
        cmd_forced = self.engine.build_download_command(
            {"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video"},
            force_cookies=True,
        )
        self.assertIn("--cookies", cmd_forced)

        # Native download command NEVER uses --download-sections (Two-Tier engine handles clips separately)
        acmd = self.engine.build_download_command(
            {
                "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "mode": "audio",
                "quality": "wav",
                "studio_audio": True,
            }
        )
        self.assertNotIn("--download-sections", acmd)
        self.assertTrue(any("loudnorm=I=-14" in x for x in acmd))

        # Tier 1 direct FFmpeg fast-seek command: -ss before -i, -progress pipe:1, Opus->AAC for MP4
        t1_cmd = self.engine.build_tier1_ffmpeg_command(
            streams=[
                {"url": "https://example.com/v", "http_headers": {"User-Agent": "TestUA"}, "vcodec": "vp9", "acodec": "none", "protocol": "https"},
                {"url": "https://example.com/a", "http_headers": {"User-Agent": "TestUA"}, "vcodec": "none", "acodec": "opus", "protocol": "https"},
            ],
            out_path=self.root / "clip.mp4",
            item={"mode": "video", "container": "mp4", "exact_clip_cut": False},
            clip_info={"start_sec": 780.0, "end_sec": 840.0, "duration_sec": 60.0},
            prefer_nvenc=False,
        )
        self.assertIn("-progress", t1_cmd)
        self.assertIn("pipe:1", t1_cmd)
        self.assertIn("-stats_period", t1_cmd)
        self.assertIn("-nostdin", t1_cmd)
        self.assertIn("-headers", t1_cmd)
        self.assertIn("-reconnect", t1_cmd)
        self.assertIn("copy", t1_cmd)
        self.assertIn("aac", t1_cmd)  # Opus transcoded safely to AAC for MP4
        self.assertLess(t1_cmd.index("-ss"), t1_cmd.index("-i"))

        # Exact cut mode enables re-encode (libx264 when prefer_nvenc=False)
        t1_exact = self.engine.build_tier1_ffmpeg_command(
            streams=[{"url": "https://example.com/m", "vcodec": "avc1", "acodec": "mp4a", "protocol": "https"}],
            out_path=self.root / "exact.mp4",
            item={"mode": "video", "container": "mp4", "exact_clip_cut": True},
            clip_info={"start_sec": 10.0, "end_sec": 20.0, "duration_sec": 10.0},
            prefer_nvenc=False,
        )
        self.assertIn("libx264", t1_exact)

    def test_ffmpeg_progress_kv_parser(self) -> None:
        p = parse_ffmpeg_progress_kv(
            {
                "out_time_us": "15000000",
                "total_size": "2048000",
                "bitrate": "1092.3kbits/s",
                "speed": "2.0x",
                "progress": "continue",
            },
            target_duration_sec=30.0,
        )
        self.assertEqual(p["percent"], 50.0)
        self.assertEqual(p["total_size"], 2048000.0)
        self.assertEqual(p["speed"], "2.0x")
        self.assertGreater(p["speed_bps"], 0.0)
        self.assertEqual(p["eta"], "0:08")

    def test_tier1_to_tier2_fallback_and_devnull_stdin(self) -> None:
        events = []
        captured_pops = []
        target_dir = self.engine.output_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        # Seed existing file to verify duplicate auto-rename works on sliced outputs
        (target_dir / "Demo Clip [00-10 to 00-20].mp4").write_bytes(b"existing")

        fake_resolved = {
            "ok": True,
            "streams": [{"url": "https://example.com/v", "vcodec": "avc1", "acodec": "mp4a", "protocol": "m3u8"}],
            "title": "Demo Clip",
            "channel": "Chan",
            "duration_sec": 120.0,
        }

        class FakeProc:
            pid = 42424

            def __init__(self, cmd, **kwargs):
                captured_pops.append((cmd, kwargs))
                self.stderr = io.BytesIO(b"")
                if cmd[0].lower().endswith("ffmpeg") or cmd[0].lower().endswith("ffmpeg.exe"):
                    if "-i" in cmd and cmd[cmd.index("-i") + 1].startswith("http"):
                        # Simulate Tier 1 HTTP 403 failure
                        self.stdout = io.BytesIO(b"")
                        self.stderr = io.BytesIO(b"HTTP error 403 Forbidden\n")
                        self._rc = 1
                    else:
                        # Simulate Tier 2 local ffmpeg trim succeeding
                        out_file = Path(cmd[-1])
                        out_file.write_bytes(b"trimmed_mp4_bytes")
                        self.stdout = io.BytesIO(
                            b"out_time_us=5000000\ntotal_size=102400\nbitrate=800kbits/s\nspeed=5.0x\nprogress=continue\n"
                            b"out_time_us=10000000\ntotal_size=204800\nbitrate=800kbits/s\nspeed=5.0x\nprogress=end\n"
                        )
                        self._rc = 0
                else:
                    # Simulate Tier 2 native yt-dlp download into staging dir
                    out_tpl = cmd[cmd.index("-o") + 1]
                    src_file = Path(out_tpl.replace("%(ext)s", "mp4"))
                    src_file.parent.mkdir(parents=True, exist_ok=True)
                    src_file.write_bytes(b"full_source_bytes")
                    self.stdout = io.BytesIO(
                        b"[download]  50.0% of  10.00MiB at  5.00MiB/s ETA 00:01\n"
                        + f"INGEST_FINAL_PATH:{src_file}\n".encode("utf-8")
                    )
                    self._rc = 0

            def poll(self):
                return self._rc

            def wait(self, timeout=None):
                return self._rc

        with patch.object(self.engine, "_resolve_clip_streams", return_value=fake_resolved), patch(
            "core.engine.subprocess.Popen", FakeProc
        ):
            res = self.engine.run_download(
                {
                    "id": "q_fbtest",
                    "url": "https://youtu.be/dQw4w9WgXcQ",
                    "mode": "video",
                    "quality": "1440_25",
                    "container": "mp4",
                    "start_time": "00:10",
                    "end_time": "00:20",
                },
                on_progress=events.append,
                cancel_event=threading.Event(),
                register_proc=lambda _: None,
            )

        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["tier"], 2)
        self.assertTrue(res["was_renamed"])
        self.assertEqual(res["output_filename"], "Demo Clip [00-10 to 00-20] (1).mp4")
        self.assertTrue(Path(res["output_path"]).is_file())
        self.assertTrue(any("Fast-seek unavailable" in (e.get("status_text") or "") for e in events))
        self.assertTrue(any((e.get("speed_bps") or 0) > 0 for e in events))
        self.assertTrue(any((e.get("percent") or 0) > 0 for e in events))
        # Every spawned subprocess received DEVNULL stdin and PYTHONUNBUFFERED=1
        self.assertGreaterEqual(len(captured_pops), 3)
        for _, kw in captured_pops:
            self.assertEqual(kw.get("stdin"), subprocess.DEVNULL)
            self.assertEqual(kw.get("env", {}).get("PYTHONUNBUFFERED"), "1")
            self.assertEqual(kw.get("bufsize"), 0)

    def test_retry_preserves_exact_task_parameters(self) -> None:
        qm = QueueManager(self.db, self.engine, self.logger, recover_on_init=False)
        item = self.db.add_queue_item(
            {
                "url": "https://youtu.be/dQw4w9WgXcQ",
                "mode": "video",
                "quality": "1440_25",
                "codec": "h264",
                "container": "mp4",
                "start_time": "13:00",
                "end_time": "14:00",
                "exact_clip_cut": True,
                "status": "failed",
                "error_message": "boom",
            }
        )
        with patch.object(qm, "start"):
            qm.retry(item["id"])
        updated = self.db.get_queue_item(item["id"])
        self.assertEqual(updated["status"], "queued")
        self.assertEqual(updated["quality"], "1440_25")
        self.assertEqual(updated["codec"], "h264")
        self.assertEqual(updated["container"], "mp4")
        self.assertEqual(updated["start_time"], "13:00")
        self.assertEqual(updated["end_time"], "14:00")
        self.assertEqual(updated["exact_clip_cut"], 1)
        self.assertEqual(updated["error_message"], "")
        qm.shutdown()

    def test_subprocess_runner_cancel_terminates_tree(self) -> None:
        cancel_ev = threading.Event()
        cancel_ev.set()

        class HangingProc:
            pid = 55555

            def __init__(self, cmd, **kwargs):
                self.stdout = io.BytesIO(b"")
                self.stderr = io.BytesIO(b"")

            def poll(self):
                return None

            def wait(self, timeout=None):
                return -1

        with patch("core.engine.subprocess.Popen", HangingProc), patch(
            "core.engine.terminate_process_tree"
        ) as kill_mock:
            res = self.engine._runner.run(
                ["ffmpeg"],
                cancel_event=cancel_ev,
                register_proc=lambda _: None,
            )
        self.assertTrue(res["cancelled"])
        kill_mock.assert_called()

    def test_cr_stream_tokens_and_ffmpeg_speed_eta(self) -> None:
        raw = (
            b"frame=120 size=1024kB time=00:00:10.00 bitrate=819.2kbits/s speed=2.0x\r"
            b"frame=240 size=2048KiB time=00:00:20.00 bitrate=1638.4kbits/s speed=2.5x\r"
            b"done\n"
        )
        tokens = list(iter_stream_tokens(io.BytesIO(raw), chunk_size=19))
        self.assertEqual(len(tokens), 3)
        p1 = parse_ffmpeg_time_progress(tokens[0], 40.0)
        self.assertIsNotNone(p1)
        self.assertEqual(p1["percent"], 25.0)
        self.assertEqual(p1["speed"], "2.0x")
        self.assertGreater(p1["speed_bps"], 0.0)
        self.assertEqual(p1["eta"], "0:15")

        p2 = parse_ffmpeg_time_progress(tokens[1], 40.0)
        self.assertEqual(p2["percent"], 50.0)
        self.assertAlmostEqual(p2["size_bytes"], 2048 * 1024)
        self.assertGreater(p2["speed_bps"], p1["speed_bps"])

    def test_resolve_unique_filepath_and_reserved_names(self) -> None:
        d = self.root / "uniq"
        d.mkdir(parents=True, exist_ok=True)
        p0 = resolve_unique_filepath(d, "clip", "mp4")
        self.assertEqual(p0.name, "clip.mp4")
        p0.write_bytes(b"0")

        p1 = resolve_unique_filepath(d, "clip", ".mp4")
        self.assertEqual(p1.name, "clip (1).mp4")
        p1.write_bytes(b"1")

        p2 = resolve_unique_filepath(d, "clip", "mp4")
        self.assertEqual(p2.name, "clip (2).mp4")

        # Reserved Windows device names & invalid characters
        r0 = resolve_unique_filepath(d, "CON", "mp4")
        self.assertEqual(r0.name, "_CON.mp4")
        r0.write_bytes(b"r")
        r1 = resolve_unique_filepath(d, "CON", "mp4")
        self.assertEqual(r1.name, "_CON (1).mp4")

    def test_clip_range_validation_and_ffmpeg_progress(self) -> None:
        self.assertFalse(validate_clip_range("", "")["active"])

        v1 = validate_clip_range("45", "")
        self.assertTrue(v1["ok"] and v1["section"] == "*45-inf")

        v2 = validate_clip_range("", "0:30")
        self.assertTrue(v2["ok"] and v2["section"] == "*0-30" and v2["duration_sec"] == 30.0)

        v3 = validate_clip_range("01:15", "1:02:10")
        self.assertTrue(v3["ok"] and v3["start_sec"] == 75.0 and v3["end_sec"] == 3730.0)
        self.assertEqual(v3["section"], "*75-3730")

        # Reject invalid, malformed, reversed, or out-of-bounds timestamps
        self.assertFalse(validate_clip_range("1:00", "0:30")["ok"])
        self.assertFalse(validate_clip_range("0:30", "0:30")["ok"])
        self.assertFalse(validate_clip_range("bad", "0:30")["ok"])
        self.assertFalse(validate_clip_range("abcd", "0:30")["ok"])
        self.assertFalse(validate_clip_range("12$3", "0:30")["ok"])
        self.assertFalse(validate_clip_range("999999", "")["ok"])
        self.assertFalse(validate_clip_range("01:99", "02:00")["ok"])
        self.assertFalse(validate_clip_range("-5", "10")["ok"])
        self.assertFalse(validate_clip_range("inf", "10")["ok"])

        # Duration cap enforcement
        over_end = validate_clip_range("00:10", "01:30", max_duration_sec=60.0)
        self.assertFalse(over_end["ok"])
        self.assertIn("End time cannot exceed video duration (1:00)", over_end["message"])
        over_start = validate_clip_range("01:00", "", max_duration_sec=60.0)
        self.assertFalse(over_start["ok"])
        self.assertTrue(validate_clip_range("00:10", "00:25", max_duration_sec=60.0)["ok"])
        self.assertTrue(validate_clip_range("1:02:10", "1:03:00", max_duration_sec=4000.0)["ok"])

        # Media Tools also enforce duration cap
        mt = MediaTools(self.db, self.logger, get_output_dir=lambda: self.root / "downloads")
        with self.assertRaises(ValueError):
            mt.build_ffmpeg_command("trim", self.root / "a.mp4", self.root / "b.mp4", {"start_time": "00:10", "end_time": "02:00", "duration_sec": 60.0})
        with self.assertRaises(ValueError):
            mt.build_ffmpeg_command("frame", self.root / "a.mp4", self.root / "b.png", {"timestamp": "01:30", "duration_sec": 60.0})
        with self.assertRaises(ValueError):
            mt.build_ffmpeg_command("gif", self.root / "a.mp4", self.root / "b.gif", {"start_time": "abcd", "duration_sec": 60.0})

        # FFmpeg time= progress calculation
        prog = parse_ffmpeg_time_progress("frame=300 fps=60 time=00:00:15.00 bitrate=1200kbits/s speed=2.0x", 30.0)
        self.assertIsNotNone(prog)
        self.assertEqual(prog["percent"], 50.0)
        self.assertEqual(prog["speed"], "2.0x")

    def test_cache_dir_preserved_in_all_ytdlp_commands(self) -> None:
        cmd = self.engine.build_download_command({"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video"})
        self.assertNotIn("--no-cache-dir", cmd)

        seen_cmds = []

        def fake_run(argv, **kwargs):
            seen_cmds.append(argv)
            m = MagicMock()
            m.returncode = 0
            m.stdout = json.dumps({"title": "T", "formats": []})
            m.stderr = ""
            return m

        with patch("core.engine.subprocess.run", fake_run):
            self.engine.fetch_info("https://youtu.be/dQw4w9WgXcQ")
            self.engine.fetch_playlist_entries("https://www.youtube.com/playlist?list=PL123")

        self.assertEqual(len(seen_cmds), 2)
        for argv in seen_cmds:
            self.assertNotIn("--no-cache-dir", argv)

        seen_resolve = []

        def fake_runner_run(argv, **kwargs):
            seen_resolve.append(argv)
            return {"returncode": 1, "cancelled": False, "startup_timeout": False, "idle_timeout": False, "stderr_tail": []}

        with patch.object(self.engine._runner, "run", fake_runner_run):
            self.engine._resolve_clip_streams({"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video"}, threading.Event(), lambda _: None)
        self.assertNotIn("--no-cache-dir", seen_resolve[0])

    def test_smart_cookies_auto_fallback(self) -> None:
        self.engine.save_settings({"cookies_mode": "auto"})
        calls = []

        def fake_run(argv, **kwargs):
            calls.append(argv)
            m = MagicMock()
            if len(calls) == 1:
                m.returncode = 1
                m.stdout = ""
                m.stderr = "ERROR: Sign in to confirm you're not a bot"
            else:
                m.returncode = 0
                m.stdout = json.dumps({"title": "Authed Video", "formats": []})
                m.stderr = ""
            return m

        with patch("core.engine.subprocess.run", fake_run):
            info = self.engine.fetch_info("https://youtu.be/dQw4w9WgXcQ")

        self.assertTrue(info["ok"])
        self.assertEqual(len(calls), 2)
        self.assertNotIn("--cookies", calls[0])
        self.assertIn("--cookies", calls[1])

    def test_tier1_skipped_for_youtube_and_allowed_for_hls_or_direct(self) -> None:
        from core.engine import _should_attempt_tier1

        self.assertFalse(
            _should_attempt_tier1(
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                [{"url": "https://rr1.example/videoplayback", "protocol": "https"}],
            )
        )
        self.assertTrue(
            _should_attempt_tier1(
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                [{"url": "https://manifest.example/index.m3u8", "protocol": "m3u8_native"}],
            )
        )
        self.assertTrue(
            _should_attempt_tier1(
                "https://cdn.example.org/movie.mp4",
                [{"url": "https://cdn.example.org/movie.mp4", "protocol": "https"}],
            )
        )

    def test_cleanup_task_artifacts_zero_leftovers(self) -> None:
        out = self.engine.ensure_output_dir()
        finished_mp4 = out / "Finished Video.mp4"
        finished_wav = out / "Studio Track.wav"
        external_part = out / "movie.mkv.part"
        finished_mp4.write_bytes(b"real_video")
        finished_wav.write_bytes(b"real_audio")
        external_part.write_bytes(b"external_partial")

        staging = out / ".ingest_tmp_q_abc123"
        staging.mkdir(parents=True, exist_ok=True)
        (staging / "src.mp4").write_bytes(b"staged")

        fake_cache = self.root / "ytdlp_cache"
        fake_cache.mkdir()
        (fake_cache / "sig.json").write_text("{}", encoding="utf-8")

        fake_temp_root = self.root / "sys_temp"
        fake_temp_root.mkdir()
        ingest_tmp = fake_temp_root / "ingest_q_abc123"
        ingest_tmp.mkdir()
        (ingest_tmp / "tmp.bin").write_bytes(b"t")
        unrelated_tmp = fake_temp_root / "other_app_tmp"
        unrelated_tmp.mkdir()
        (unrelated_tmp / "keep.txt").write_text("keep", encoding="utf-8")

        res = self.engine.cleanup_task_artifacts(
            "q_abc123",
            staging_dir=staging,
            output_dir=out,
            include_ytdlp_cache=True,
            cache_dirs=[fake_cache],
            temp_root=fake_temp_root,
        )
        self.assertTrue(res["ok"])
        self.assertFalse(staging.exists())
        self.assertFalse(ingest_tmp.exists())
        # External .part files, yt-dlp cache, completed media, & unrelated temp dirs MUST remain untouched
        self.assertTrue(external_part.exists())
        self.assertTrue(fake_cache.exists())
        self.assertTrue(finished_mp4.exists())
        self.assertTrue(finished_wav.exists())
        self.assertTrue(unrelated_tmp.exists())

    def test_startup_orphan_sweep_preserves_paused_tasks(self) -> None:
        out = self.engine.ensure_output_dir()
        crashed = out / ".ingest_tmp_q_crashed"
        crashed.mkdir()
        (crashed / "x.part").write_bytes(b"dead")

        paused = out / ".ingest_tmp_q_paused1"
        paused.mkdir()
        (paused / "resume.mp4.part").write_bytes(b"keep")

        external_part = out / "movie.mkv.part"
        external_part.write_bytes(b"keep_external")

        fake_cache = self.root / "cache_dir"
        fake_cache.mkdir()
        (fake_cache / "entry").write_bytes(b"c")

        fake_temp = self.root / "temp_dir"
        fake_temp.mkdir()
        orphan_t = fake_temp / "ingest_orphan"
        orphan_t.mkdir()

        res = self.engine.sweep_orphan_artifacts(
            paused_task_ids={"q_paused1"},
            cache_dirs=[fake_cache],
            temp_root=fake_temp,
        )
        self.assertTrue(res["ok"])
        self.assertFalse(crashed.exists())
        self.assertTrue(paused.exists())
        self.assertTrue((paused / "resume.mp4.part").exists())
        self.assertTrue(external_part.exists())
        self.assertTrue(fake_cache.exists())
        self.assertFalse(orphan_t.exists())

    def test_real_title_and_channel_subfolder_sync_on_batch(self) -> None:
        self.engine.save_settings({"auto_subfolder": "channel"})
        raw_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        out_root = self.engine.ensure_output_dir()
        events = []

        class FakeProc:
            pid = 77777

            def __init__(self, cmd, **kwargs):
                out_tpl = cmd[cmd.index("-o") + 1]
                staged = Path(out_tpl.replace("%(title)s.%(ext)s", "Actual Video Title.mp4"))
                staged.parent.mkdir(parents=True, exist_ok=True)
                staged.write_bytes(b"real_mp4_payload")
                self.stdout = io.BytesIO(
                    (
                        "INGEST_META:Actual Video Title\tMy:Channel\tFallbackChan\n"
                        f"INGEST_FINAL_PATH:{staged}\n"
                    ).encode("utf-8")
                )
                self.stderr = io.BytesIO(b"")

            def poll(self):
                return 0

            def wait(self, timeout=None):
                return 0

        with patch("core.engine.subprocess.Popen", FakeProc):
            res = self.engine.run_download(
                {
                    "id": "q_batch1",
                    "url": raw_url,
                    "title": raw_url,  # placeholder URL title
                    "channel": "",
                    "mode": "video",
                    "container": "mp4",
                },
                on_progress=events.append,
                cancel_event=threading.Event(),
                register_proc=lambda _: None,
            )

        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["title"], "Actual Video Title")
        self.assertEqual(res["channel"], "My:Channel")
        final_p = Path(res["output_path"])
        self.assertTrue(final_p.is_file())
        # Saved inside sanitized channel subfolder
        self.assertEqual(final_p.parent, out_root / "My_Channel")
        # Media Library stores clean title, NOT raw URL
        lib = self.db.list_downloads(query="Actual Video Title")
        self.assertEqual(len(lib), 1)
        self.assertEqual(lib[0]["title"], "Actual Video Title")
        self.assertNotIn("http", lib[0]["title"].lower())
        # Live progress emitted resolved title/channel
        self.assertTrue(any(e.get("title") == "Actual Video Title" for e in events))

    def test_concurrent_cleanup_protects_active_sibling_tasks(self) -> None:
        out = self.engine.ensure_output_dir()
        st_a = out / ".ingest_tmp_q_taskA"
        st_b = out / ".ingest_tmp_q_taskB"
        st_a.mkdir()
        st_b.mkdir()
        (st_a / "a.part").write_bytes(b"a")
        (st_b / "b.part").write_bytes(b"b")
        loose_frag = out / "other.f137.mp4"
        loose_frag.write_bytes(b"frag")

        fake_cache = self.root / "ytdlp_cache_conc"
        fake_cache.mkdir()
        (fake_cache / "c.json").write_text("{}", encoding="utf-8")

        fake_temp = self.root / "temp_conc"
        fake_temp.mkdir()
        tmp_a = fake_temp / "ingest_q_taskA"
        tmp_b = fake_temp / "ingest_q_taskB"
        tmp_a.mkdir()
        tmp_b.mkdir()

        # Finishing task A while task B is active MUST NOT touch task B, cache, or loose frags
        self.engine.cleanup_task_artifacts(
            "q_taskA",
            staging_dir=st_a,
            output_dir=out,
            include_ytdlp_cache=True,
            cache_dirs=[fake_cache],
            temp_root=fake_temp,
            has_other_active_tasks=True,
        )
        self.assertFalse(st_a.exists())
        self.assertFalse(tmp_a.exists())
        self.assertTrue(st_b.exists())
        self.assertTrue(tmp_b.exists())
        self.assertTrue(fake_cache.exists())
        self.assertTrue(loose_frag.exists())

        # Finishing task B when no other tasks are active cleans task B only (cache & external frags untouched)
        self.engine.cleanup_task_artifacts(
            "q_taskB",
            staging_dir=st_b,
            output_dir=out,
            include_ytdlp_cache=True,
            cache_dirs=[fake_cache],
            temp_root=fake_temp,
            has_other_active_tasks=False,
        )
        self.assertFalse(st_b.exists())
        self.assertFalse(tmp_b.exists())
        self.assertTrue(fake_cache.exists())
        self.assertTrue(loose_frag.exists())

    def test_pause_clip_preserves_staging_while_cancel_removes(self) -> None:
        out = self.engine.ensure_output_dir()
        staging = out / ".ingest_tmp_q_clippause"
        staging.mkdir(parents=True, exist_ok=True)
        (staging / "src.mp4.part").write_bytes(b"partial_clip")

        fake_resolved = {
            "ok": True,
            "streams": [{"url": "https://rr1.example/v", "vcodec": "avc1", "acodec": "mp4a", "protocol": "https"}],
            "title": "Clip",
            "channel": "Chan",
            "duration_sec": 60.0,
        }

        def fake_runner_run(argv, **kwargs):
            return {"returncode": -1, "cancelled": True, "startup_timeout": False, "idle_timeout": False, "stderr_tail": []}

        with patch.object(self.engine, "_resolve_clip_streams", return_value=fake_resolved), patch.object(
            self.engine._runner, "run", fake_runner_run
        ):
            res = self.engine._run_clip_download(
                item={"id": "q_clippause", "url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video", "start_time": "00:05", "end_time": "00:15"},
                clip_info={"ok": True, "active": True, "start_sec": 5.0, "end_sec": 15.0, "duration_sec": 10.0},
                target_dir=out,
                staging_dir=staging,
                on_progress=lambda _: None,
                cancel_event=threading.Event(),
                register_proc=lambda _: None,
            )
        self.assertEqual(res["status"], "cancelled")
        # Pause relies on cancelled status leaving staging intact for Resume
        self.assertTrue(staging.exists())
        self.assertTrue((staging / "src.mp4.part").exists())

        # Explicit QueueManager.cancel() on a paused item deletes its staging dir
        qm = QueueManager(self.db, self.engine, self.logger, recover_on_init=False)
        self.db.add_queue_item({"id": "q_clippause", "url": "https://youtu.be/dQw4w9WgXcQ", "status": "paused"})
        qm.cancel("q_clippause")
        self.assertFalse(staging.exists())
        qm.shutdown()

    def test_duplicate_policy_skip_allows_clip_requests(self) -> None:
        qm = QueueManager(self.db, self.engine, self.logger, recover_on_init=False)
        self.engine.save_settings({"duplicate_policy": "skip"})
        self.db.upsert_download(
            {
                "source_id": "yt:dQw4w9WgXcQ",
                "title": "Already Downloaded",
                "filepath": str(self.root / "downloads" / "already.mp4"),
                "filename": "already.mp4",
                "ext": "MP4",
                "size_bytes": 1000,
                "media_type": "video",
            }
        )
        with patch.object(qm, "start"):
            res = qm.enqueue(
                [
                    {"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video"},
                    {"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video", "start_time": "00:10", "end_time": "00:20"},
                ]
            )
        self.assertEqual(res["added_count"], 1)
        self.assertEqual(res["skipped_duplicates"], 1)
        self.assertEqual(res["added"][0]["start_time"], "00:10")
        self.assertEqual(res["added"][0]["end_time"], "00:20")
        qm.shutdown()

    def test_post_processing_extends_watchdog_timeout(self) -> None:
        seen_refs = []
        events = []

        def fake_runner_run(argv, **kwargs):
            ref = kwargs.get("idle_timeout_ref")
            seen_refs.append((ref[0] if ref else None, ref))
            kwargs["on_stdout"]("[SponsorBlock] Fetching segments...")
            seen_refs.append(("after_sb", ref[0] if ref else None))
            kwargs["on_stdout"]("[Merger] Merging formats into \"out.mp4\"")
            seen_refs.append(("after_merger", ref[0] if ref else None))
            return {"returncode": 0, "cancelled": False, "startup_timeout": False, "idle_timeout": False, "stderr_tail": []}

        with patch.object(self.engine._runner, "run", fake_runner_run):
            self.engine.run_download(
                {"id": "q_wd", "url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video"},
                on_progress=events.append,
                cancel_event=threading.Event(),
                register_proc=lambda _: None,
            )
        self.assertEqual(seen_refs[0][0], 60.0)
        # SponsorBlock runs before download and must NOT extend watchdog or jump to 99% processing
        self.assertEqual(seen_refs[1], ("after_sb", 60.0))
        self.assertEqual(seen_refs[2], ("after_merger", 600.0))
        proc_events = [e for e in events if e.get("status") == "processing"]
        self.assertEqual(len(proc_events), 1)
        self.assertEqual(proc_events[0]["percent"], 99.0)

        # [ExtractAudio] also extends watchdog timeout and enters processing state
        ea_refs = []
        ea_events = []

        def fake_ea_run(argv, **kwargs):
            ref = kwargs.get("idle_timeout_ref")
            kwargs["on_stdout"]("[ExtractAudio] Destination: out.wav")
            ea_refs.append(ref[0] if ref else None)
            return {"returncode": 0, "cancelled": False, "startup_timeout": False, "idle_timeout": False, "stderr_tail": []}

        with patch.object(self.engine._runner, "run", fake_ea_run):
            self.engine.run_download(
                {"id": "q_ea", "url": "https://youtu.be/dQw4w9WgXcQ", "mode": "audio"},
                on_progress=ea_events.append,
                cancel_event=threading.Event(),
                register_proc=lambda _: None,
            )
        self.assertEqual(ea_refs[0], 600.0)
        self.assertTrue(any(e.get("status") == "processing" for e in ea_events))

    def test_clip_index_uses_suffix_so_full_video_not_skipped(self) -> None:
        out = self.engine.ensure_output_dir()
        clip_file = out / "Demo [00-10 to 00-20].mp4"
        clip_file.write_bytes(b"clip_bytes")
        self.engine._index_completed_file(
            str(clip_file),
            {
                "url": "https://youtu.be/dQw4w9WgXcQ",
                "source_id": "yt:dQw4w9WgXcQ",
                "title": "Demo Clip",
                "mode": "video",
                "start_time": "00:10",
                "end_time": "00:20",
            },
        )
        # Stored with #clip suffix
        self.assertIsNotNone(self.db.find_download_by_source_id("yt:dQw4w9WgXcQ#clip"))
        self.assertIsNone(self.db.find_download_by_source_id("yt:dQw4w9WgXcQ"))

        # Full video download is NOT blocked under duplicate_policy == "skip"
        self.engine.save_settings({"duplicate_policy": "skip"})
        qm = QueueManager(self.db, self.engine, self.logger, recover_on_init=False)
        with patch.object(qm, "start"):
            res = qm.enqueue([{"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video"}])
        self.assertEqual(res["added_count"], 1)
        self.assertEqual(res["skipped_duplicates"], 0)
        qm.shutdown()

    def test_no_hardcoded_user_paths_in_python_source(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        py_files = [repo_root / "main.py", *sorted((repo_root / "core").glob("*.py"))]
        pat = re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"']+", re.IGNORECASE)
        for pf in py_files:
            content = pf.read_text(encoding="utf-8")
            self.assertIsNone(pat.search(content), f"Hard-coded Windows user path found in {pf}")

    def test_get_ytdlp_base_cmd_used_everywhere(self) -> None:
        # Non-frozen vs frozen behavior
        with patch.object(sys, "frozen", False, create=True):
            base = get_ytdlp_base_cmd()
            self.assertEqual(base, [sys.executable, "-m", "yt_dlp"])
        with patch.object(sys, "frozen", True, create=True):
            self.assertEqual(get_ytdlp_base_cmd(), ["yt-dlp"])

        expected = get_ytdlp_base_cmd()
        dl_cmd = self.engine.build_download_command({"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video"})
        self.assertEqual(dl_cmd[: len(expected)], expected)

        # diagnostics.get_tool_versions() uses get_ytdlp_base_cmd()
        probed_cmds = []

        def fake_probe(argv):
            probed_cmds.append(argv)
            return True, "2026.12.12"

        with patch("core.diagnostics._probe_binary_version", fake_probe), patch("core.diagnostics.subprocess.run") as enc_mock:
            enc_mock.return_value = MagicMock(stdout="")
            get_tool_versions()
        self.assertEqual(probed_cmds[0], [*expected, "--version"])

        # fetch_info and fetch_playlist_entries use get_ytdlp_base_cmd()
        seen_cmds = []

        def fake_run(argv, **kwargs):
            seen_cmds.append(argv)
            return MagicMock(returncode=0, stdout=json.dumps({"title": "T", "formats": []}), stderr="")

        with patch("core.engine.subprocess.run", fake_run):
            self.engine.fetch_info("https://youtu.be/dQw4w9WgXcQ")
            self.engine.fetch_playlist_entries("https://www.youtube.com/playlist?list=PL123")
        for argv in seen_cmds:
            self.assertEqual(argv[: len(expected)], expected)

        # _resolve_clip_streams uses get_ytdlp_base_cmd()
        seen_resolve = []

        def fake_runner(argv, **kwargs):
            seen_resolve.append(argv)
            return {"returncode": 1, "cancelled": False, "startup_timeout": False, "idle_timeout": False, "stderr_tail": []}

        with patch.object(self.engine._runner, "run", fake_runner):
            self.engine._resolve_clip_streams({"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video"}, threading.Event(), lambda _: None)
        self.assertEqual(seen_resolve[0][: len(expected)], expected)

    def test_update_ytdlp_safety_and_pip_command(self) -> None:
        # Refuses while downloading
        dl_item = self.db.add_queue_item({"url": "https://youtu.be/dQw4w9WgXcQ", "status": "downloading"})
        with patch("core.engine.subprocess.run") as run_mock:
            blocked = self.engine.update_ytdlp()
        self.assertFalse(blocked["ok"])
        self.assertIn("Pause or wait", blocked["message"])
        run_mock.assert_not_called()

        # Refuses while processing
        self.db.update_queue_item(dl_item["id"], status="processing")
        with patch("core.engine.subprocess.run") as run_mock:
            blocked2 = self.engine.update_ytdlp()
        self.assertFalse(blocked2["ok"])
        run_mock.assert_not_called()

        # Clear active item -> non-frozen runs pip install -U yt-dlp[default] with timeout=300
        self.db.update_queue_item(dl_item["id"], status="paused")
        calls = []

        def fake_pip_fail(argv, **kwargs):
            calls.append((argv, kwargs))
            return MagicMock(returncode=1, stdout="", stderr="ERROR: pip failed")

        with patch.object(sys, "frozen", False, create=True), patch(
            "core.engine.subprocess.run", fake_pip_fail
        ), patch.object(self.engine, "get_tool_health") as health_mock:
            res_fail = self.engine.update_ytdlp()
        self.assertFalse(res_fail["ok"])
        self.assertEqual(calls[0][0], [sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default]"])
        self.assertEqual(calls[0][1]["timeout"], 300)
        self.assertEqual(calls[0][1]["stdin"], subprocess.DEVNULL)
        health_mock.assert_not_called()

        # Success refreshes health
        def fake_pip_ok(argv, **kwargs):
            return MagicMock(returncode=0, stdout="Successfully installed yt-dlp-2026.12.12\n", stderr="")

        with patch.object(sys, "frozen", False, create=True), patch(
            "core.engine.subprocess.run", fake_pip_ok
        ), patch.object(self.engine, "get_tool_health", return_value={"ready": True}) as health_mock:
            res_ok = self.engine.update_ytdlp()
        self.assertTrue(res_ok["ok"])
        self.assertEqual(res_ok["health"], {"ready": True})
        health_mock.assert_called_once_with(force_refresh=True)

        # Frozen falls back to [resolved_ytdlp, "-U"] with timeout=300
        frozen_calls = []

        def fake_frozen(argv, **kwargs):
            frozen_calls.append((argv, kwargs))
            return MagicMock(returncode=0, stdout="yt-dlp is up to date\n", stderr="")

        with patch.object(sys, "frozen", True, create=True), patch(
            "core.engine.resolve_tool_path", return_value=r"C:\portable\bin\yt-dlp.exe"
        ), patch(
            "core.engine.subprocess.run", fake_frozen
        ), patch.object(self.engine, "get_tool_health", return_value={"ready": True}):
            res_frz = self.engine.update_ytdlp()
        self.assertTrue(res_frz["ok"])
        self.assertEqual(frozen_calls[0][0], [r"C:\portable\bin\yt-dlp.exe", "-U"])
        self.assertEqual(frozen_calls[0][1]["timeout"], 300)

    def test_live_queue_ids_and_safe_cleanup(self) -> None:
        live_statuses = ("queued", "resolving", "downloading", "processing", "paused")
        live_ids = set()
        for st in live_statuses:
            rec = self.db.add_queue_item({"url": "https://youtu.be/dQw4w9WgXcQ", "status": st})
            live_ids.add(rec["id"])
        done_rec = self.db.add_queue_item({"url": "https://youtu.be/dQw4w9WgXcQ", "status": "completed"})
        cancel_rec = self.db.add_queue_item({"url": "https://youtu.be/dQw4w9WgXcQ", "status": "cancelled"})
        fail_rec = self.db.add_queue_item({"url": "https://youtu.be/dQw4w9WgXcQ", "status": "failed"})

        got_live = self.db.get_live_queue_ids()
        self.assertEqual(got_live, live_ids)
        for dead in (done_rec["id"], cancel_rec["id"], fail_rec["id"]):
            self.assertNotIn(dead, got_live)

        out = self.engine.ensure_output_dir()
        fake_temp = self.root / "live_temp"
        fake_temp.mkdir()

        # Create staging & %TEMP% dirs for live items, running tool job, and stale items
        for lid in live_ids:
            (out / f".ingest_tmp_{lid}").mkdir()
            (fake_temp / f"ingest_{lid}").mkdir()
        tool_id = "tool_abc1234567"
        (fake_temp / f"ingest_{tool_id}").mkdir()
        (out / f".ingest_tmp_{done_rec['id']}").mkdir()
        (fake_temp / f"ingest_{done_rec['id']}").mkdir()
        (out / ".ingest_tmp_q_stale_manual").mkdir()
        (fake_temp / "ingest_q_stale_manual").mkdir()

        # Manual cleanup_part_files protects ALL live queue items AND active tool jobs
        self.engine.cleanup_part_files(active_tool_ids={tool_id}, temp_root=fake_temp)
        for lid in live_ids:
            self.assertTrue((out / f".ingest_tmp_{lid}").exists(), f"Staging lost for live {lid}")
            self.assertTrue((fake_temp / f"ingest_{lid}").exists(), f"Temp lost for live {lid}")
        self.assertTrue((fake_temp / f"ingest_{tool_id}").exists())
        self.assertFalse((out / f".ingest_tmp_{done_rec['id']}").exists())
        self.assertFalse((fake_temp / f"ingest_{done_rec['id']}").exists())
        self.assertFalse((out / ".ingest_tmp_q_stale_manual").exists())
        self.assertFalse((fake_temp / "ingest_q_stale_manual").exists())

        # QueueManager.start_orphan_sweep passes live queue IDs + active tool IDs
        captured = {}
        qm = QueueManager(self.db, self.engine, self.logger, recover_on_init=False)
        done_ev = threading.Event()

        def spy_sweep(**kwargs):
            captured.update(kwargs)
            done_ev.set()
            return {"ok": True, "removed": 0, "removed_dirs": 0, "freed_bytes": 0, "freed": "0 B"}

        with patch.object(self.engine, "sweep_orphan_artifacts", spy_sweep):
            qm.start_orphan_sweep(get_active_tool_ids=lambda: {tool_id})
            self.assertTrue(done_ev.wait(timeout=3.0))
        self.assertEqual(captured["live_task_ids"], live_ids)
        self.assertEqual(captured["active_tool_ids"], {tool_id})
        qm.shutdown()

    def test_runtime_output_dir_fallback_preserves_settings(self) -> None:
        blocker = self.root / "unwritable_blocker"
        blocker.write_text("file, not dir", encoding="utf-8")
        fallback_dir = self.root / "fallback_downloads"
        notices = []
        self.engine._on_notice = notices.append
        self.engine.save_settings({"output_dir": str(blocker)})

        class FakeProc:
            pid = 91919

            def __init__(self, cmd, **kwargs):
                out_tpl = cmd[cmd.index("-o") + 1]
                staged = Path(out_tpl.replace("%(title)s.%(ext)s", "Fallback Video.mp4"))
                staged.parent.mkdir(parents=True, exist_ok=True)
                staged.write_bytes(b"mp4data")
                self.stdout = io.BytesIO(f"INGEST_FINAL_PATH:{staged}\n".encode("utf-8"))
                self.stderr = io.BytesIO(b"")

            def poll(self):
                return 0

            def wait(self, timeout=None):
                return 0

        with patch("core.engine.DEFAULT_OUTPUT_DIR", fallback_dir), patch(
            "core.engine.subprocess.Popen", FakeProc
        ):
            res = self.engine.run_download(
                {"id": "q_fbdir", "url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video", "title": "Fallback Video"},
                on_progress=lambda _: None,
                cancel_event=threading.Event(),
                register_proc=lambda _: None,
            )
            health = self.engine.get_tool_health(force_refresh=False)

        self.assertEqual(res["status"], "completed")
        saved_path = Path(res["output_path"])
        self.assertTrue(saved_path.is_file())
        self.assertEqual(saved_path.parent, fallback_dir)
        self.assertTrue(health["output_dir_fallback"])
        self.assertIn("Using default", health["output_dir_fallback_notice"])
        self.assertTrue(any(n["event"] == "output_dir_fallback" for n in notices))
        # Saved settings.json MUST preserve the original configured output_dir untouched
        disk_settings = json.loads(self.settings_file.read_text(encoding="utf-8"))
        self.assertEqual(disk_settings["output_dir"], str(blocker))
        self.assertEqual(self.engine.get_settings()["output_dir"], str(blocker))

    def test_requirements_ytdlp_default_floor(self) -> None:
        req = (Path(__file__).resolve().parent.parent / "requirements.txt").read_text(encoding="utf-8")
        self.assertRegex(req, r"(?m)^yt-dlp\[default\]>=\d{4}\.\d{2}\.\d{2}")
        self.assertNotRegex(req, r"(?m)^yt-dlp(?:\[[^\]]+\])?==")

    def test_frozen_paths_and_app_data_fallback(self) -> None:
        exe_dir = self.root / "portable_app"
        exe_dir.mkdir()
        exe_path = exe_dir / "Ingest.exe"
        meipass = self.root / "meipass_bundle"
        (meipass / "ui").mkdir(parents=True)
        local_app = self.root / "local_appdata"
        local_app.mkdir()

        with patch.object(sys, "platform", "win32"), patch.object(
            sys, "frozen", True, create=True
        ), patch.object(
            sys, "_MEIPASS", str(meipass), create=True
        ), patch.object(sys, "executable", str(exe_path)), patch.dict(
            os.environ, {"LOCALAPPDATA": str(local_app)}, clear=False
        ):
            self.assertEqual(get_resource_dir(), meipass)
            self.assertEqual(get_resource_dir() / "ui", meipass / "ui")
            # Writable exe_dir -> portable mode
            self.assertEqual(get_app_data_dir(), exe_dir.resolve())
            # Unwritable exe_dir -> falls back cleanly to %LOCALAPPDATA%\Ingest
            with patch("core.paths.is_dir_writable", side_effect=lambda p: Path(p) != exe_dir.resolve()):
                self.assertEqual(get_app_data_dir(), local_app / "Ingest")

    def test_frozen_ytdlp_prefers_bin_dir_and_env_prepends_bin(self) -> None:
        exe_dir = self.root / "portable_bin_app"
        bin_dir = exe_dir / "bin"
        bin_dir.mkdir(parents=True)
        exe_path = exe_dir / "Ingest.exe"
        yt_name = "yt-dlp.exe" if os.name == "nt" else "yt-dlp"
        ff_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"

        with patch.object(sys, "frozen", True, create=True), patch.object(
            sys, "executable", str(exe_path)
        ):
            # Missing bin\yt-dlp.exe -> fallback to ["yt-dlp"]
            self.assertEqual(get_ytdlp_base_cmd(), ["yt-dlp"])

            # Present bin\yt-dlp[.exe] and bin\ffmpeg[.exe] -> preferred (mark executable for POSIX)
            yt_bin = bin_dir / yt_name
            ff_bin = bin_dir / ff_name
            yt_bin.write_bytes(b"yt")
            ff_bin.write_bytes(b"ff")
            os.chmod(yt_bin, 0o755)
            os.chmod(ff_bin, 0o755)
            self.assertEqual(get_ytdlp_base_cmd(), [str(yt_bin.resolve())])
            self.assertEqual(resolve_tool_path("ffmpeg"), str(ff_bin.resolve()))

            # build_subprocess_env prepends <exe_dir>\bin cleanly without duplication
            env1 = build_subprocess_env({"PATH": r"C:\Windows\System32"})
            self.assertTrue(env1["PATH"].startswith(str(bin_dir.resolve())))
            self.assertEqual(env1["PYTHONUNBUFFERED"], "1")
            env2 = build_subprocess_env(env1)
            parts = [os.path.normcase(p) for p in env2["PATH"].split(os.pathsep) if p]
            self.assertEqual(parts.count(os.path.normcase(str(bin_dir.resolve()))), 1)

    def test_prune_missing_library_entries_unplugged_drive_guard(self) -> None:
        out = self.engine.ensure_output_dir()
        existing_file = out / "Alive Video.mp4"
        existing_file.write_bytes(b"alive")
        deleted_file = out / "Ghost Video.mp4"
        unplugged_path = r"Z:\External\Offline Video.mp4"

        self.db.upsert_download(
            {"title": "Alive Video", "filepath": str(existing_file), "filename": existing_file.name, "ext": "MP4", "size_bytes": 5, "media_type": "video"}
        )
        self.db.upsert_download(
            {"title": "Ghost Video", "filepath": str(deleted_file), "filename": deleted_file.name, "ext": "MP4", "size_bytes": 5, "media_type": "video"}
        )
        self.db.upsert_download(
            {"title": "Offline Video", "filepath": unplugged_path, "filename": "Offline Video.mp4", "ext": "MP4", "size_bytes": 5, "media_type": "video"}
        )
        # Keep an active queue item untouched
        q_item = self.db.add_queue_item({"url": "https://youtu.be/dQw4w9WgXcQ", "status": "queued"})

        real_exists = os.path.exists

        def fake_exists(path):
            if str(path).upper().startswith("Z:\\"):
                return False
            return real_exists(path)

        with patch("core.db.os.path.exists", side_effect=fake_exists):
            res = self.db.prune_missing_library_entries()

        self.assertEqual(res["removed"], 1)
        self.assertEqual(res["removed_paths"], [str(deleted_file)])
        remaining_titles = {r["title"] for r in self.db.list_downloads()}
        self.assertEqual(remaining_titles, {"Alive Video", "Offline Video"})
        # FTS index stays in sync (Ghost Video no longer matches search)
        self.assertEqual(len(self.db.list_downloads(query="Ghost")), 0)
        # Unrelated queue items are untouched
        self.assertIsNotNone(self.db.get_queue_item(q_item["id"]))

    def test_reveal_and_copy_missing_file_removes_stale_entry(self) -> None:
        out = self.engine.ensure_output_dir()
        missing1 = out / "RemovedOne.mp4"
        missing2 = out / "RemovedTwo.mp4"
        offline = r"Z:\MissingDrive\KeepMe.mp4"
        for title, fp in (("RemovedOne", str(missing1)), ("RemovedTwo", str(missing2)), ("KeepMe", offline)):
            self.db.upsert_download({"title": title, "filepath": fp, "filename": Path(fp).name, "ext": "MP4", "size_bytes": 10, "media_type": "video"})

        with patch("core.engine.subprocess.Popen") as popen_mock:
            r1 = self.engine.reveal_file(str(missing1))
        self.assertFalse(r1["ok"])
        self.assertTrue(r1["missing"])
        self.assertTrue(r1["removed"])
        self.assertIn("removed from Media Library", r1["message"])
        popen_mock.assert_not_called()

        r2 = self.engine.copy_file_to_clipboard(str(missing2))
        self.assertFalse(r2["ok"])
        self.assertTrue(r2["missing"])
        self.assertTrue(r2["removed"])
        self.assertIn("removed from Media Library", r2["message"])

        real_exists = os.path.exists

        def fake_exists(path):
            if str(path).upper().startswith("Z:\\"):
                return False
            return real_exists(path)

        with patch("core.engine.os.path.exists", side_effect=fake_exists):
            r3 = self.engine.reveal_file(offline)
        self.assertFalse(r3["ok"])
        self.assertTrue(r3["missing"])
        self.assertFalse(r3["removed"])
        self.assertEqual([x["title"] for x in self.db.list_downloads()], ["KeepMe"])

    def test_queue_manager_concurrent_vs_sequential(self) -> None:
        # 1. multi_download_enabled=True, max_concurrent_downloads=2 -> TRUE overlap proven via Barrier(2)
        self.engine.save_settings({"multi_download_enabled": True, "max_concurrent_downloads": 2})
        qm = QueueManager(self.db, self.engine, self.logger, recover_on_init=False)
        barrier = threading.Barrier(2, timeout=3.0)
        both_entered = threading.Event()
        done_all = threading.Event()
        finished = []
        fin_lock = threading.Lock()

        def concurrent_dl(item, on_progress, cancel_ev, register_proc, has_other_active_tasks_fn=None):
            barrier.wait()  # Blocks unless 2 workers run at the exact same moment!
            both_entered.set()
            with fin_lock:
                finished.append(item["id"])
                if len(finished) == 2:
                    done_all.set()
            return {"status": "completed", "output_path": str(self.root / f"{item['id']}.mp4"), "output_filename": f"{item['id']}.mp4"}

        with patch.object(self.engine, "run_download", side_effect=concurrent_dl):
            qm.enqueue(
                [
                    {"url": "https://youtu.be/dQw4w9WgXcQ", "title": "V1"},
                    {"url": "https://youtu.be/abcdefghijk", "title": "V2"},
                ]
            )
            self.assertTrue(both_entered.wait(timeout=4.0), "Expected 2 workers to run concurrently")
            self.assertTrue(done_all.wait(timeout=4.0))
            import time as _t
            deadline = _t.monotonic() + 3.0
            while _t.monotonic() < deadline and qm.get_snapshot()["active_count"] > 0:
                _t.sleep(0.02)
        qm.shutdown()

        # 2. multi_download_enabled=False -> strictly 1 at a time even if max_concurrent_downloads=4
        self.db.clear_finished_queue()
        self.engine.save_settings({"multi_download_enabled": False, "max_concurrent_downloads": 4})
        qm2 = QueueManager(self.db, self.engine, self.logger, recover_on_init=False)
        state_lock = threading.Lock()
        in_flight = 0
        max_seen = 0
        seq_done = threading.Event()
        seq_finished = []

        def sequential_dl(item, on_progress, cancel_ev, register_proc, has_other_active_tasks_fn=None):
            nonlocal in_flight, max_seen
            with state_lock:
                in_flight += 1
                max_seen = max(max_seen, in_flight)
            import time as _t
            _t.sleep(0.08)
            with state_lock:
                in_flight -= 1
                seq_finished.append(item["id"])
                if len(seq_finished) == 2:
                    seq_done.set()
            return {"status": "completed", "output_path": str(self.root / f"{item['id']}.mp4"), "output_filename": f"{item['id']}.mp4"}

        with patch.object(self.engine, "run_download", side_effect=sequential_dl):
            qm2.enqueue(
                [
                    {"url": "https://youtu.be/dQw4w9WgXcQ", "title": "S1"},
                    {"url": "https://youtu.be/abcdefghijk", "title": "S2"},
                ]
            )
            self.assertTrue(seq_done.wait(timeout=4.0))
            import time as _t
            deadline = _t.monotonic() + 3.0
            while _t.monotonic() < deadline and qm2.get_snapshot()["active_count"] > 0:
                _t.sleep(0.02)
        self.assertEqual(max_seen, 1)
        qm2.shutdown()

    def test_pause_or_cancel_one_task_lets_other_finish(self) -> None:
        import time as _t
        self.engine.save_settings({"multi_download_enabled": True, "max_concurrent_downloads": 2})

        for action in ("pause", "cancel"):
            qm = QueueManager(self.db, self.engine, self.logger, recover_on_init=False)
            started_both = threading.Barrier(2, timeout=3.0)
            allow_t2_finish = threading.Event()
            all_done = threading.Event()
            done_ids = []
            dlock = threading.Lock()

            def dl_fn(item, on_progress, cancel_ev, register_proc, has_other_active_tasks_fn=None):
                started_both.wait()
                if item["title"] == "First":
                    cancel_ev.wait(timeout=3.0)
                    with dlock:
                        done_ids.append("First")
                        if len(done_ids) == 2:
                            all_done.set()
                    return {"status": "cancelled"}
                allow_t2_finish.wait(timeout=3.0)
                with dlock:
                    done_ids.append("Second")
                    if len(done_ids) == 2:
                        all_done.set()
                return {"status": "completed", "output_path": str(self.root / "second.mp4"), "output_filename": "second.mp4"}

            with patch.object(self.engine, "run_download", side_effect=dl_fn):
                enq = qm.enqueue(
                    [
                        {"url": "https://youtu.be/dQw4w9WgXcQ", "title": "First"},
                        {"url": "https://youtu.be/abcdefghijk", "title": "Second"},
                    ]
                )
                id_first = enq["added"][0]["id"]
                id_second = enq["added"][1]["id"]
                deadline = _t.monotonic() + 3.0
                while _t.monotonic() < deadline and qm.get_snapshot()["active_count"] < 2:
                    _t.sleep(0.02)
                if action == "pause":
                    qm.pause(id_first)
                else:
                    qm.cancel(id_first)
                allow_t2_finish.set()
                self.assertTrue(all_done.wait(timeout=4.0))
                deadline = _t.monotonic() + 3.0
                while _t.monotonic() < deadline and qm.get_snapshot()["active_count"] > 0:
                    _t.sleep(0.02)

            expected_first = "paused" if action == "pause" else "cancelled"
            self.assertEqual(self.db.get_queue_item(id_first)["status"], expected_first)
            self.assertEqual(self.db.get_queue_item(id_second)["status"], "completed")
            self.db.remove_queue_item(id_first)
            self.db.remove_queue_item(id_second)
            qm.shutdown()

    def test_parallel_fragments_setting_in_build_command(self) -> None:
        self.engine.save_settings({"parallel_fragments_enabled": True, "concurrent_fragments": 8})
        cmd8 = self.engine.build_download_command({"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video"})
        self.assertEqual(cmd8[cmd8.index("--concurrent-fragments") + 1], "8")

        self.engine.save_settings({"parallel_fragments_enabled": True, "concurrent_fragments": 16})
        cmd16 = self.engine.build_download_command({"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video"})
        self.assertEqual(cmd16[cmd16.index("--concurrent-fragments") + 1], "16")

        self.engine.save_settings({"parallel_fragments_enabled": False, "concurrent_fragments": 8})
        cmd_off = self.engine.build_download_command({"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video"})
        self.assertEqual(cmd_off[cmd_off.index("--concurrent-fragments") + 1], "1")

    def test_simulated_linux_cross_platform_helpers(self) -> None:
        exe_dir = self.root / "linux_app"
        bin_dir = exe_dir / "bin"
        bin_dir.mkdir(parents=True)
        exe_path = exe_dir / "Ingest"
        xdg_home = self.root / "xdg_data"
        xdg_home.mkdir()
        yt_bin = bin_dir / "yt-dlp"
        yt_bin.write_bytes(b"#!/bin/sh\n")

        with patch.object(sys, "platform", "linux"), patch.object(
            sys, "frozen", True, create=True
        ), patch.object(sys, "executable", str(exe_path)), patch.dict(
            os.environ, {"XDG_DATA_HOME": str(xdg_home)}, clear=False
        ):
            # XDG fallback when exe_dir is read-only
            with patch("core.paths.is_dir_writable", side_effect=lambda p: Path(p) != exe_dir.resolve()):
                self.assertEqual(get_app_data_dir(), xdg_home / "Ingest")

            # Creation flags must be 0 on Linux
            self.assertEqual(get_creation_flags(), 0)

            # build_subprocess_env uses ":" separator on Linux
            env = build_subprocess_env({"PATH": "/usr/bin:/bin"})
            self.assertTrue(env["PATH"].startswith(f"{bin_dir.resolve()}:"))

            # Non-.exe tool lookup + frozen get_ytdlp_base_cmd() on Linux
            with patch("core.paths.os.access", return_value=True):
                self.assertEqual(resolve_tool_path("yt-dlp"), str(yt_bin.resolve()))
                self.assertEqual(get_ytdlp_base_cmd(), [str(yt_bin.resolve())])

            # Missing executable bit falls back gracefully
            with patch("core.paths.os.access", return_value=False), patch(
                "core.paths.shutil.which", return_value="/usr/local/bin/yt-dlp"
            ):
                self.assertEqual(resolve_tool_path("yt-dlp"), "/usr/local/bin/yt-dlp")

            # reveal_file uses xdg-open with shell=False (parent directory)
            sample = self.root / "video.mp4"
            sample.write_bytes(b"v")
            with patch("core.paths.shutil.which", return_value="/usr/bin/xdg-open"), patch(
                "core.paths.subprocess.Popen"
            ) as popen_mock:
                res = os_reveal_file(sample)
            self.assertTrue(res["ok"])
            popen_mock.assert_called_once()
            args, _kw = popen_mock.call_args
            self.assertEqual(args[0], ["/usr/bin/xdg-open", str(sample.parent)])

            # Missing xdg-open fails gracefully instead of crashing
            with patch("core.paths.shutil.which", return_value=None):
                res_no_xdg = os_reveal_file(sample)
            self.assertFalse(res_no_xdg["ok"])
            self.assertIn("xdg-open", res_no_xdg["message"])

            # Linux unmounted /media/<user>/<drive> and /mnt/<drive> guard
            self.assertFalse(is_mount_accessible("/media/alice/UnmountedUSB/movie.mp4"))
            self.assertFalse(is_mount_accessible("/mnt/NonExistentDrive/movie.mp4"))

    def test_no_hardcoded_username_and_lf_shell_scripts(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        pat = re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"']+", re.IGNORECASE)
        scan_files = [
            repo_root / "main.py",
            repo_root / "packaging" / "Ingest.spec",
            repo_root / "packaging" / "Ingest-Linux.spec",
            repo_root / "packaging" / "build_portable.ps1",
            repo_root / "packaging" / "build_linux.sh",
            repo_root / "packaging" / "build_deb.sh",
            repo_root / "packaging" / "install_desktop.sh",
            repo_root / ".github" / "workflows" / "release.yml",
            *sorted((repo_root / "core").glob("*.py")),
            *sorted((repo_root / "scripts").glob("*.py")),
        ]
        for fp in scan_files:
            if fp.is_file():
                self.assertIsNone(pat.search(fp.read_text(encoding="utf-8")), f"Hard-coded user path in {fp}")

        # Linux shell scripts MUST have pure LF line endings (no \r\n)
        for sh_rel in (
            Path("packaging") / "build_linux.sh",
            Path("packaging") / "build_deb.sh",
            Path("packaging") / "install_desktop.sh",
        ):
            raw = (repo_root / sh_rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {sh_rel}")
            self.assertNotIn(b"\r", raw, f"CR detected in {sh_rel}")

    def test_animations_enabled_setting_and_css_js_zero_motion(self) -> None:
        # Default True
        self.assertTrue(self.engine.get_settings()["animations_enabled"])

        # Persists False and reloads cleanly
        saved = self.engine.save_settings({"animations_enabled": False})
        self.assertFalse(saved["animations_enabled"])
        reloaded = IngestEngine(self.settings_file, self.db, self.logger, cookies_path=self.fake_cookies)
        self.assertFalse(reloaded.get_settings()["animations_enabled"])

        # Backward-compatibility: legacy settings.json lacking animations_enabled defaults True
        self.settings_file.write_text(json.dumps({"auto_clipboard": False}), encoding="utf-8")
        legacy = IngestEngine(self.settings_file, self.db, self.logger, cookies_path=self.fake_cookies)
        self.assertTrue(legacy.get_settings()["animations_enabled"])

        # CSS / JS presence of data-animations="off", prefers-reduced-motion, and scaleX()
        ui_dir = Path(__file__).resolve().parent.parent / "ui"
        css = (ui_dir / "style.css").read_text(encoding="utf-8")
        js = (ui_dir / "app.js").read_text(encoding="utf-8")
        html = (ui_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-animations="off"', css)
        self.assertIn("prefers-reduced-motion: reduce", css)
        self.assertIn("scaleX(0)", css)
        self.assertIn("transform-origin: left center", css)
        self.assertIn("scaleX(", js)
        self.assertIn("dataset.animations", js)
        self.assertIn('data-key="animations_enabled"', html)
        self.assertNotIn("style.width =", js)

    def test_v110_kinetic_motion_system_hooks_and_gpu_rules(self) -> None:
        ui_dir = Path(__file__).resolve().parent.parent / "ui"
        css = (ui_dir / "style.css").read_text(encoding="utf-8")
        js = (ui_dir / "app.js").read_text(encoding="utf-8")
        html = (ui_dir / "index.html").read_text(encoding="utf-8")

        # Motion design tokens & shared accessibility helper
        for token in ("--ease-standard", "--ease-spring", "--ease-smooth", "--ease-exit"):
            self.assertIn(token, css)
        self.assertIn("function isMotionEnabled()", js)
        self.assertIn("prefers-reduced-motion: reduce", js)

        # 1. Tab Pill Glide
        self.assertIn(".nav-glide-pill", css)
        self.assertIn(".tab-glide-pill", css)
        self.assertIn("ResizeObserver", js)
        self.assertIn("translate3d(", js)

        # 2. Search Expand + Auto-Focus
        self.assertIn('id="libSearchWrap"', html)
        self.assertIn('id="libSearchToggleBtn"', html)
        self.assertIn('id="libSearchClearBtn"', html)
        self.assertIn("setLibSearchExpanded", js)

        # 3. Skeleton Handoff (GPU translateX shimmer, NOT background-position)
        self.assertIn('id="previewSkeleton"', html)
        self.assertIn("ingest-skel-shimmer", css)
        self.assertIn("renderLibrarySkeleton", js)
        self.assertIn("renderQueueSkeleton", js)
        self.assertNotIn("background-position:", css)

        # 4. Toggle Squash + Spring
        self.assertIn("is-squashing-on", css)
        self.assertIn("is-squashing-off", css)
        self.assertIn("triggerSwitchSquash", js)

        # 5. Origin-Aware Menus, Dropdowns & Modals
        self.assertIn("--modal-origin", css)
        self.assertIn("open-up", css)
        self.assertIn("is-closing", css)
        self.assertIn("function openModal(", js)
        self.assertIn("function closeModal(", js)

        # 6. Magnetic Tactile Buttons (unified composed --tx / --ty vars)
        self.assertIn(".btn-magnetic", css)
        self.assertIn("--tx", css)
        self.assertIn("--ty", css)
        self.assertIn("attachMagnetic", js)

        # 7. Button to Progress
        self.assertIn(".btn-progress-fill", css)
        self.assertIn("ingest-btn-sweep", css)
        self.assertIn("setBtnBusy", js)
        self.assertIn("setBtnFeedback", js)

        # 8. Velocity Tilt (Preview thumbnail, grid library cards & tool cards via --rx / --ry)
        self.assertIn('id="previewThumbWrap"', html)
        self.assertIn("perspective(900px)", css)
        self.assertIn("--rx", css)
        self.assertIn("--ry", css)
        self.assertIn("attachVelocityTilt", js)

        # 9. Hold to Confirm (destructive buttons only, no native confirm() on library delete)
        self.assertIn(".btn-hold-confirm", css)
        self.assertIn("attachHoldToConfirm", js)
        self.assertNotIn("confirm(`Delete", js)

        # Storage bar uses scaleX(0), zero external animation libs / CDNs
        self.assertIn('id="storageBar" class="progress-fill" style="transform: scaleX(0);"', html)
        for bad in ("gsap", "framer-motion", "anime.min.js", "cdn.tailwindcss", "fonts.googleapis"):
            self.assertNotIn(bad, html)
            self.assertNotIn(bad, js)
            self.assertNotIn(bad, css)

    def test_v120_jelly_ui_setting_physics_and_view_moods(self) -> None:
        # Default True
        self.assertTrue(self.engine.get_settings()["jelly_ui_enabled"])

        # Persists False and reloads cleanly
        saved = self.engine.save_settings({"jelly_ui_enabled": False})
        self.assertFalse(saved["jelly_ui_enabled"])
        reloaded = IngestEngine(self.settings_file, self.db, self.logger, cookies_path=self.fake_cookies)
        self.assertFalse(reloaded.get_settings()["jelly_ui_enabled"])

        # Backward-compatibility with legacy settings.json lacking jelly_ui_enabled
        self.settings_file.write_text(json.dumps({"auto_clipboard": True}), encoding="utf-8")
        legacy = IngestEngine(self.settings_file, self.db, self.logger, cookies_path=self.fake_cookies)
        self.assertTrue(legacy.get_settings()["jelly_ui_enabled"])

        # HTML / CSS / JS hooks
        ui_dir = Path(__file__).resolve().parent.parent / "ui"
        css = (ui_dir / "style.css").read_text(encoding="utf-8")
        js = (ui_dir / "app.js").read_text(encoding="utf-8")
        html = (ui_dir / "index.html").read_text(encoding="utf-8")

        self.assertIn('data-jelly="on"', html)
        self.assertIn('data-key="jelly_ui_enabled"', html)
        self.assertIn('data-theme="material-indigo"', html)

        self.assertIn(':root[data-jelly="on"]', css)
        self.assertIn(".pill-lens", css)
        self.assertIn("--sx", css)
        self.assertIn("--sy", css)
        self.assertIn("card-enter-wrap", css)
        self.assertIn("toast-enter-wrap", css)
        self.assertIn("stroke-dashoffset", css)
        self.assertIn("setting-row-controls", html)
        self.assertIn("check-box", html)
        self.assertIn("STIFFNESS = 420", js)
        self.assertIn("DAMPING = 26", js)
        self.assertIn(':root[data-jelly="on"][data-animations="off"]', css)
        self.assertIn("prefers-reduced-motion: reduce", css)
        self.assertNotIn("background-position:", css)

        # Phase 1: unified Material 3 tonal dark theme (NO per-tab body[data-view] color switching)
        self.assertNotIn("body[data-view=", css)
        self.assertNotIn("document.body.dataset.view", js)
        for theme_id, accent_hex in (
            ("material-indigo", "#8b9bff"),
            ("cobalt-glass", "#60a5fa"),
            ("sage-titanium", "#6ee7b7"),
            ("soft-amethyst", "#b794f6"),
            ("rose-quartz", "#f48fb1"),
            ("monochrome-slate", "#e2e8f0"),
        ):
            self.assertIn(f'data-theme="{theme_id}"', css)
            self.assertIn(accent_hex, css)

        # Phase 1: typography & visual bugfixes
        self.assertIn("Segoe UI Variable Display", css)
        self.assertIn("Cascadia Code", css)
        self.assertNotIn("Source Code Pro", css)
        self.assertIn('id="previewThumbFallback"', html)
        self.assertIn("kpi-strip", html)
        self.assertIn("lib-toolbar-right", html)
        self.assertIn("grid-column: 1 / -1", css)
        self.assertIn("stroke-dasharray", css)

        for sym in (
            "const JellySpring",
            "function triggerJellyBounce",
            "function isJellyMotionActive()",
            "dataset.jelly",
            "JellySpring.stopAll()",
            "--pill-stretch-x",
            "--pill-stretch-y",
            "setPreviewThumb",
        ):
            self.assertIn(sym, js)

        # Zero external jelly libraries / CDNs
        for bad in ("jelly-ui", "jelly-org", "webgl", "three.min.js"):
            self.assertNotIn(bad, html.lower())
            self.assertNotIn(bad, js.lower())

    def test_batch_enqueue_playlist_detection_and_duplicate_counts(self) -> None:
        qm = QueueManager(self.db, self.engine, self.logger, recover_on_init=False)
        self.engine.save_settings({"duplicate_policy": "skip"})
        self.db.upsert_download(
            {
                "source_id": "yt:dQw4w9WgXcQ",
                "title": "Already Here",
                "filepath": str(self.root / "downloads" / "here.mp4"),
                "filename": "here.mp4",
                "ext": "MP4",
                "size_bytes": 100,
                "media_type": "video",
            }
        )
        with patch.object(qm, "start"):
            res = qm.enqueue(
                [
                    {"url": "https://youtu.be/dQw4w9WgXcQ", "mode": "video"},  # dup
                    {"url": "https://www.youtube.com/playlist?list=PL99999", "mode": "video"},  # auto -> playlist
                    {"url": "https://www.youtube.com/playlist?list=PL88888", "mode": "subs"},  # stays subs
                    {"url": "javascript:bad", "mode": "video"},  # invalid
                ]
            )
        self.assertEqual(res["added_count"], 2)
        self.assertEqual(res["skipped_duplicates"], 1)
        self.assertEqual(len(res["skipped"]), 2)
        modes = {item["url"]: item["mode"] for item in res["added"]}
        self.assertEqual(modes["https://www.youtube.com/playlist?list=PL99999"], "playlist")
        self.assertEqual(modes["https://www.youtube.com/playlist?list=PL88888"], "subs")
        qm.shutdown()

    def test_copy_file_payload_format(self) -> None:
        sample = self.root / "sample.mp4"
        sample.write_bytes(b"media")
        mock_res = MagicMock()
        mock_res.returncode = 0
        with patch.object(sys, "platform", "win32"), patch(
            "core.engine.subprocess.run", return_value=mock_res
        ):
            out = self.engine.copy_file_to_clipboard(str(sample))
        self.assertTrue(out["ok"])
        self.assertEqual(out["filename"], "sample.mp4")
        self.assertEqual(out["path"], str(sample))
        self.assertIn("Ctrl+V", out["message"])

        with patch.object(sys, "platform", "linux"), patch("core.engine.pyperclip.copy") as clip_mock:
            out_lx = self.engine.copy_file_to_clipboard(str(sample))
        self.assertTrue(out_lx["ok"])
        clip_mock.assert_called_once_with(os.path.normpath(str(sample)))

    def test_glass_style_and_duplicate_policy_defaults(self) -> None:
        s = self.engine.get_settings()
        self.assertEqual(s["glass_style"], "frosted")
        self.assertEqual(s["duplicate_policy"], "auto_rename")

        self.assertEqual(self.engine.save_settings({"glass_style": "matte"})["glass_style"], "matte")
        self.assertEqual(self.engine.save_settings({"glass_style": "invalid"})["glass_style"], "frosted")
        self.assertEqual(self.engine.save_settings({"duplicate_policy": "ask"})["duplicate_policy"], "ask")
        self.assertEqual(self.engine.save_settings({"duplicate_policy": "invalid"})["duplicate_policy"], "auto_rename")

    def test_queue_manager_pause_resume_skip_duplicates(self) -> None:
        qm = QueueManager(self.db, self.engine, self.logger, recover_on_init=False)
        self.db.upsert_download(
            {
                "source_id": "yt:dQw4w9WgXcQ",
                "title": "Existing",
                "filepath": str(self.root / "downloads" / "existing.mp4"),
                "filename": "existing.mp4",
                "ext": "MP4",
                "size_bytes": 1000,
                "media_type": "video",
            }
        )
        # Default policy (auto_rename) never blocks duplicates (stub worker start for offline test)
        self.engine.save_settings({"duplicate_policy": "auto_rename"})
        with patch.object(qm, "start"):
            res_allow = qm.enqueue([{"url": "https://youtu.be/dQw4w9WgXcQ", "title": "Dup Copy"}])
        self.assertEqual(res_allow["added_count"], 1)
        qm.shutdown()

        # Skip policy skips existing source_id
        qm2 = QueueManager(self.db, self.engine, self.logger, recover_on_init=False)
        self.engine.save_settings({"duplicate_policy": "skip"})
        res_skip = qm2.enqueue([{"url": "https://youtu.be/dQw4w9WgXcQ", "title": "Dup Skip"}])
        self.assertEqual(res_skip["added_count"], 0)
        self.assertEqual(len(res_skip["skipped"]), 1)

        # Invalid clip range rejected before queueing
        res_bad_clip = qm2.enqueue(
            [{"url": "https://youtu.be/abcdefghijk", "mode": "video", "start_time": "2:00", "end_time": "1:00"}]
        )
        self.assertEqual(res_bad_clip["added_count"], 0)
        self.assertEqual(len(res_bad_clip["errors"]), 1)

        # Explicit pause state
        item = self.db.add_queue_item({"url": "https://youtu.be/abcdefghijk", "status": "paused"})
        self.assertEqual(self.db.get_queue_item(item["id"])["status"], "paused")
        qm2.clear_finished()
        qm2.shutdown()

    def test_media_tools_command_builders(self) -> None:
        mt = MediaTools(self.db, self.logger, get_output_dir=lambda: self.root / "downloads")
        src = self.root / "in.mp4"
        dst = self.root / "stage.mp4"

        trim_copy, dur = mt.build_ffmpeg_command("trim", src, dst, {"start_time": "00:10", "end_time": "00:25", "accurate": False})
        self.assertIn("copy", trim_copy)
        self.assertEqual(dur, 15.0)

        trim_nvenc, _ = mt.build_ffmpeg_command("trim", src, dst, {"start_time": "00:00", "end_time": "00:05", "accurate": True, "use_nvenc": True})
        self.assertIn("h264_nvenc", trim_nvenc)

        audio_cmd, _ = mt.build_ffmpeg_command("studio_audio", src, self.root / "out.wav", {"duration_sec": 30})
        self.assertIn("48000", audio_cmd)
        self.assertTrue(any("loudnorm" in a for a in audio_cmd))

        gif_cmd, _ = mt.build_ffmpeg_command("gif", src, self.root / "out.gif", {"start_time": "00:02", "gif_duration": 4, "gif_fps": 12, "gif_width": 480})
        self.assertTrue(any("palettegen" in a for a in gif_cmd))

        frame_cmd, _ = mt.build_ffmpeg_command("frame", src, self.root / "out.png", {"timestamp": "00:05"})
        self.assertIn("-frames:v", frame_cmd)

        remux_cmd, _ = mt.build_ffmpeg_command("convert", src, self.root / "out.mkv", {"target_format": "mkv", "reencode": False})
        self.assertIn("copy", remux_cmd)

        nv_cmd, _ = mt.build_ffmpeg_command("convert", src, self.root / "out.mp4", {"target_format": "mp4", "reencode": True, "use_nvenc": True})
        self.assertIn("h264_nvenc", nv_cmd)

    def test_part_cleanup_scoped_to_output_dir(self) -> None:
        out = self.engine.ensure_output_dir()
        orphan_dir = out / ".ingest_tmp_q_stale"
        orphan_dir.mkdir()
        (orphan_dir / "leftover.mp4.part").write_bytes(b"abc")
        external_part = out / "movie.mkv.part"
        external_part.write_bytes(b"keep_external")
        outside = self.root / "outside.part"
        outside.write_bytes(b"xyz")

        res = self.engine.cleanup_part_files()
        self.assertEqual(res["removed"], 1)
        self.assertFalse(orphan_dir.exists())
        self.assertTrue(external_part.exists())
        self.assertTrue(outside.exists())


if __name__ == "__main__":
    unittest.main()
