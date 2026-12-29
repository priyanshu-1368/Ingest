"""Thread-safe local SQLite storage with migrations, FTS5 search, queue, library, and presets."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any
import uuid

from .paths import is_mount_accessible

SCHEMA_VERSION = 1

BUILTIN_PRESETS: list[dict[str, Any]] = [
    {
        "id": "preset_prae_1080",
        "name": "PR/AE Clean 1080p",
        "description": "H.264 + AAC in MP4 for instant timeline editing",
        "mode": "video",
        "quality": "1080_0",
        "codec": "h264",
        "container": "mp4",
        "studio_audio": 0,
        "sponsorblock": 0,
        "embed_chapters": 1,
        "embed_art": 0,
        "sub_mode": "none",
        "sub_langs": "en",
        "is_builtin": 1,
    },
    {
        "id": "preset_raw_4k",
        "name": "Raw 4K Archive",
        "description": "Best native 4K VP9/AV1 stream in MKV with chapters",
        "mode": "video",
        "quality": "2160_0",
        "codec": "raw",
        "container": "mkv",
        "studio_audio": 0,
        "sponsorblock": 0,
        "embed_chapters": 1,
        "embed_art": 0,
        "sub_mode": "none",
        "sub_langs": "en",
        "is_builtin": 1,
    },
    {
        "id": "preset_studio_wav",
        "name": "Studio Audio 48kHz",
        "description": "Normalized -14 LUFS 48kHz WAV for Premiere / AE",
        "mode": "audio",
        "quality": "wav",
        "codec": "raw",
        "container": "wav",
        "studio_audio": 1,
        "sponsorblock": 0,
        "embed_chapters": 0,
        "embed_art": 0,
        "sub_mode": "none",
        "sub_langs": "en",
        "is_builtin": 1,
    },
    {
        "id": "preset_podcast_mp3",
        "name": "Podcast MP3",
        "description": "Clean MP3 192 kbps with embedded cover art",
        "mode": "audio",
        "quality": "mp3_192",
        "codec": "raw",
        "container": "mp3",
        "studio_audio": 0,
        "sponsorblock": 1,
        "embed_chapters": 1,
        "embed_art": 1,
        "sub_mode": "none",
        "sub_langs": "en",
        "is_builtin": 1,
    },
]

ALLOWED_QUEUE_STATUSES = frozenset(
    {
        "queued",
        "resolving",
        "downloading",
        "processing",
        "paused",
        "completed",
        "failed",
        "cancelled",
    }
)


class Database:
    """Thread-safe SQLite database created lazily on instantiation."""

    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._fts_enabled = False
        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            timeout=15.0,
        )
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._migrate()

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    def _migrate(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT
            )
            """
        )
        row = self._conn.execute(
            "SELECT value FROM app_meta WHERE key = 'schema_version'"
        ).fetchone()
        version = int(row["value"]) if row else 0

        if version < 1:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS queue_items (
                    id TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    source_id TEXT DEFAULT '',
                    title TEXT DEFAULT '',
                    channel TEXT DEFAULT '',
                    thumbnail TEXT DEFAULT '',
                    duration TEXT DEFAULT '',
                    mode TEXT DEFAULT 'video',
                    quality TEXT DEFAULT 'auto',
                    codec TEXT DEFAULT 'h264',
                    container TEXT DEFAULT 'mp4',
                    audio_lang TEXT DEFAULT '',
                    sub_mode TEXT DEFAULT 'none',
                    sub_langs TEXT DEFAULT 'en',
                    embed_chapters INTEGER DEFAULT 1,
                    embed_art INTEGER DEFAULT 1,
                    sponsorblock INTEGER DEFAULT 0,
                    studio_audio INTEGER DEFAULT 0,
                    start_time TEXT DEFAULT '',
                    end_time TEXT DEFAULT '',
                    playlist_index INTEGER DEFAULT 0,
                    playlist_title TEXT DEFAULT '',
                    output_subdir TEXT DEFAULT '',
                    force_overwrite INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'queued',
                    percent REAL DEFAULT 0.0,
                    speed TEXT DEFAULT '—',
                    speed_bps REAL DEFAULT 0.0,
                    eta TEXT DEFAULT '—',
                    downloaded_bytes INTEGER DEFAULT 0,
                    total_bytes INTEGER DEFAULT 0,
                    priority INTEGER DEFAULT 0,
                    attempts INTEGER DEFAULT 0,
                    max_attempts INTEGER DEFAULT 3,
                    next_retry_at REAL DEFAULT 0.0,
                    error_code TEXT DEFAULT '',
                    error_message TEXT DEFAULT '',
                    error_hint TEXT DEFAULT '',
                    output_path TEXT DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    started_at REAL DEFAULT 0.0,
                    completed_at REAL DEFAULT 0.0
                );

                CREATE INDEX IF NOT EXISTS idx_queue_status_priority
                    ON queue_items(status, priority DESC, created_at ASC);

                CREATE TABLE IF NOT EXISTS downloads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_id TEXT DEFAULT '',
                    title TEXT NOT NULL,
                    channel TEXT DEFAULT '',
                    filepath TEXT NOT NULL UNIQUE,
                    filename TEXT NOT NULL,
                    ext TEXT DEFAULT '',
                    size_bytes INTEGER DEFAULT 0,
                    duration_sec REAL DEFAULT 0.0,
                    resolution TEXT DEFAULT '',
                    fps REAL DEFAULT 0.0,
                    vcodec TEXT DEFAULT '',
                    acodec TEXT DEFAULT '',
                    is_hdr INTEGER DEFAULT 0,
                    media_type TEXT DEFAULT 'video',
                    thumbnail_url TEXT DEFAULT '',
                    favorite INTEGER DEFAULT 0,
                    tags TEXT DEFAULT '',
                    created_at REAL NOT NULL,
                    modified_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_downloads_source_id ON downloads(source_id);
                CREATE INDEX IF NOT EXISTS idx_downloads_media_type ON downloads(media_type);
                CREATE INDEX IF NOT EXISTS idx_downloads_favorite ON downloads(favorite);

                CREATE TABLE IF NOT EXISTS presets (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT DEFAULT '',
                    mode TEXT DEFAULT 'video',
                    quality TEXT DEFAULT 'auto',
                    codec TEXT DEFAULT 'h264',
                    container TEXT DEFAULT 'mp4',
                    studio_audio INTEGER DEFAULT 0,
                    sponsorblock INTEGER DEFAULT 0,
                    embed_chapters INTEGER DEFAULT 1,
                    embed_art INTEGER DEFAULT 0,
                    sub_mode TEXT DEFAULT 'none',
                    sub_langs TEXT DEFAULT 'en',
                    is_builtin INTEGER DEFAULT 0
                );
                """
            )
            self._conn.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )

        # Defensive column migrations for older SQLite DBs
        existing_cols = {
            r["name"] for r in self._conn.execute("PRAGMA table_info(queue_items)").fetchall()
        }
        for col_name, col_def in (
            ("start_time", "TEXT DEFAULT ''"),
            ("end_time", "TEXT DEFAULT ''"),
            ("status_text", "TEXT DEFAULT ''"),
            ("exact_clip_cut", "INTEGER DEFAULT 0"),
            ("duration_sec", "REAL DEFAULT 0.0"),
        ):
            if col_name not in existing_cols:
                self._conn.execute(f"ALTER TABLE queue_items ADD COLUMN {col_name} {col_def}")

        # Ensure FTS5 table exists when supported by Python's SQLite build
        try:
            self._conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS library_fts
                USING fts5(title, channel, filename, tags, content='downloads', content_rowid='id')
                """
            )
            self._conn.executescript(
                """
                CREATE TRIGGER IF NOT EXISTS downloads_ai AFTER INSERT ON downloads BEGIN
                    INSERT INTO library_fts(rowid, title, channel, filename, tags)
                    VALUES (new.id, new.title, new.channel, new.filename, new.tags);
                END;
                CREATE TRIGGER IF NOT EXISTS downloads_ad AFTER DELETE ON downloads BEGIN
                    INSERT INTO library_fts(library_fts, rowid, title, channel, filename, tags)
                    VALUES('delete', old.id, old.title, old.channel, old.filename, old.tags);
                END;
                CREATE TRIGGER IF NOT EXISTS downloads_au AFTER UPDATE ON downloads BEGIN
                    INSERT INTO library_fts(library_fts, rowid, title, channel, filename, tags)
                    VALUES('delete', old.id, old.title, old.channel, old.filename, old.tags);
                    INSERT INTO library_fts(rowid, title, channel, filename, tags)
                    VALUES (new.id, new.title, new.channel, new.filename, new.tags);
                END;
                """
            )
            self._fts_enabled = True
        except sqlite3.OperationalError:
            self._fts_enabled = False

        # Seed built-in presets idempotently
        for p in BUILTIN_PRESETS:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO presets
                (id, name, description, mode, quality, codec, container, studio_audio,
                 sponsorblock, embed_chapters, embed_art, sub_mode, sub_langs, is_builtin)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    p["id"],
                    p["name"],
                    p["description"],
                    p["mode"],
                    p["quality"],
                    p["codec"],
                    p["container"],
                    p["studio_audio"],
                    p["sponsorblock"],
                    p["embed_chapters"],
                    p["embed_art"],
                    p["sub_mode"],
                    p["sub_langs"],
                    p["is_builtin"],
                ),
            )
        self._conn.commit()

    # ── Meta helpers ──────────────────────────────────────────────────────────
    def get_meta(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row and row["value"] is not None else default

    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)",
                (key, str(value)),
            )
            self._conn.commit()

    # ── Queue operations ──────────────────────────────────────────────────────
    def add_queue_item(self, data: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        item_id = data.get("id") or f"q_{uuid.uuid4().hex[:12]}"
        status = data.get("status", "queued")
        if status not in ALLOWED_QUEUE_STATUSES:
            status = "queued"

        row_data = {
            "id": item_id,
            "url": str(data["url"]).strip(),
            "source_id": str(data.get("source_id") or ""),
            "title": str(data.get("title") or data["url"]),
            "channel": str(data.get("channel") or ""),
            "thumbnail": str(data.get("thumbnail") or ""),
            "duration": str(data.get("duration") or ""),
            "mode": str(data.get("mode") or "video"),
            "quality": str(data.get("quality") or "auto"),
            "codec": str(data.get("codec") or "h264"),
            "container": str(data.get("container") or "mp4"),
            "audio_lang": str(data.get("audio_lang") or ""),
            "sub_mode": str(data.get("sub_mode") or "none"),
            "sub_langs": str(data.get("sub_langs") or "en"),
            "embed_chapters": int(bool(data.get("embed_chapters", True))),
            "embed_art": int(bool(data.get("embed_art", True))),
            "sponsorblock": int(bool(data.get("sponsorblock", False))),
            "studio_audio": int(bool(data.get("studio_audio", False))),
            "start_time": str(data.get("start_time") or ""),
            "end_time": str(data.get("end_time") or ""),
            "duration_sec": float(data.get("duration_sec") or 0.0),
            "exact_clip_cut": int(bool(data.get("exact_clip_cut", False))),
            "playlist_index": int(data.get("playlist_index") or 0),
            "playlist_title": str(data.get("playlist_title") or ""),
            "output_subdir": str(data.get("output_subdir") or ""),
            "force_overwrite": int(bool(data.get("force_overwrite", False))),
            "status": status,
            "priority": int(data.get("priority") or 0),
            "max_attempts": int(data.get("max_attempts") or 3),
            "created_at": now,
            "updated_at": now,
        }
        cols = list(row_data.keys())
        placeholders = ",".join("?" for _ in cols)
        with self._lock:
            self._conn.execute(
                f"INSERT INTO queue_items ({','.join(cols)}) VALUES ({placeholders})",
                [row_data[c] for c in cols],
            )
            self._conn.commit()
            return self.get_queue_item(item_id) or row_data

    def get_queue_item(self, item_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM queue_items WHERE id = ?", (item_id,)
            ).fetchone()
            return dict(row) if row else None

    def list_queue_items(self, status_filter: str = "all") -> list[dict[str, Any]]:
        with self._lock:
            if status_filter == "active":
                rows = self._conn.execute(
                    """
                    SELECT * FROM queue_items
                    WHERE status IN ('resolving', 'downloading', 'processing')
                    ORDER BY priority DESC, created_at ASC
                    """
                ).fetchall()
            elif status_filter in ALLOWED_QUEUE_STATUSES:
                rows = self._conn.execute(
                    """
                    SELECT * FROM queue_items
                    WHERE status = ?
                    ORDER BY priority DESC, created_at ASC
                    """,
                    (status_filter,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM queue_items
                    ORDER BY
                        CASE status
                            WHEN 'downloading' THEN 0
                            WHEN 'processing' THEN 1
                            WHEN 'resolving' THEN 2
                            WHEN 'queued' THEN 3
                            WHEN 'paused' THEN 4
                            WHEN 'failed' THEN 5
                            WHEN 'cancelled' THEN 6
                            WHEN 'completed' THEN 7
                            ELSE 8
                        END,
                        priority DESC,
                        created_at DESC
                    """
                ).fetchall()
            return [dict(r) for r in rows]

    def update_queue_item(self, item_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {
            "source_id",
            "title",
            "channel",
            "thumbnail",
            "duration",
            "status",
            "percent",
            "speed",
            "speed_bps",
            "eta",
            "downloaded_bytes",
            "total_bytes",
            "priority",
            "attempts",
            "next_retry_at",
            "error_code",
            "error_message",
            "error_hint",
            "status_text",
            "output_path",
            "exact_clip_cut",
            "duration_sec",
            "started_at",
            "completed_at",
            "output_subdir",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return self.get_queue_item(item_id)
        if "status" in updates and updates["status"] not in ALLOWED_QUEUE_STATUSES:
            raise ValueError(f"Invalid queue status: {updates['status']}")
        updates["updated_at"] = time.time()
        sets = ", ".join(f"{k} = ?" for k in updates.keys())
        with self._lock:
            self._conn.execute(
                f"UPDATE queue_items SET {sets} WHERE id = ?",
                [*updates.values(), item_id],
            )
            self._conn.commit()
            return self.get_queue_item(item_id)

    def remove_queue_item(self, item_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM queue_items WHERE id = ?", (item_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def clear_finished_queue(self) -> int:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM queue_items WHERE status IN ('completed', 'cancelled')"
            )
            self._conn.commit()
            return cur.rowcount

    def get_next_queued_item(self, now: float | None = None) -> dict[str, Any] | None:
        ts = now if now is not None else time.time()
        with self._lock:
            row = self._conn.execute(
                """
                SELECT * FROM queue_items
                WHERE status = 'queued' AND (next_retry_at IS NULL OR next_retry_at <= ?)
                ORDER BY priority DESC, created_at ASC
                LIMIT 1
                """,
                (ts,),
            ).fetchone()
            return dict(row) if row else None

    def claim_next_queued_item(self, now: float | None = None) -> dict[str, Any] | None:
        """Atomically select and transition the next queued item to downloading."""
        ts = now if now is not None else time.time()
        with self._lock:
            row = self._conn.execute(
                """
                SELECT * FROM queue_items
                WHERE status = 'queued' AND (next_retry_at IS NULL OR next_retry_at <= ?)
                ORDER BY priority DESC, created_at ASC
                LIMIT 1
                """,
                (ts,),
            ).fetchone()
            if not row:
                return None
            item_id = row["id"]
            new_attempts = int(row["attempts"] or 0) + 1
            self._conn.execute(
                """
                UPDATE queue_items
                SET status = 'downloading',
                    started_at = ?,
                    attempts = ?,
                    error_code = '',
                    error_message = '',
                    error_hint = '',
                    updated_at = ?
                WHERE id = ? AND status = 'queued'
                """,
                (ts, new_attempts, ts, item_id),
            )
            self._conn.commit()
            updated = self._conn.execute(
                "SELECT * FROM queue_items WHERE id = ?", (item_id,)
            ).fetchone()
            return dict(updated) if updated else None

    def recover_interrupted_queue(self) -> int:
        """Mark previously in-flight jobs as paused on startup for clean .part resumption."""
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE queue_items
                SET status = 'paused', speed = '—', speed_bps = 0, eta = '—',
                    error_message = 'Paused after previous session closed. Click Resume.',
                    updated_at = ?
                WHERE status IN ('resolving', 'downloading', 'processing')
                """,
                (time.time(),),
            )
            self._conn.commit()
            return cur.rowcount

    def bump_priority(self, item_id: str, delta: int) -> dict[str, Any] | None:
        with self._lock:
            item = self.get_queue_item(item_id)
            if not item:
                return None
            new_p = max(-50, min(100, int(item["priority"]) + int(delta)))
            return self.update_queue_item(item_id, priority=new_p)

    def get_paused_queue_ids(self) -> set[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id FROM queue_items WHERE status = 'paused'"
            ).fetchall()
            return {str(r["id"]) for r in rows}

    def get_live_queue_ids(self) -> set[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id FROM queue_items WHERE status IN ('queued', 'resolving', 'downloading', 'processing', 'paused')"
            ).fetchall()
            return {str(r["id"]) for r in rows}

    def get_queue_counts(self) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM queue_items GROUP BY status"
            ).fetchall()
            counts = {k: 0 for k in ALLOWED_QUEUE_STATUSES}
            for r in rows:
                counts[r["status"]] = int(r["cnt"])
            counts["active"] = (
                counts["resolving"] + counts["downloading"] + counts["processing"]
            )
            counts["all"] = sum(
                counts[k] for k in ALLOWED_QUEUE_STATUSES
            )
            return counts

    # ── Downloads / Media Library operations ──────────────────────────────────
    def upsert_download(self, record: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        filepath = str(record["filepath"])
        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM downloads WHERE filepath = ?", (filepath,)
            ).fetchone()
            if existing:
                fields = {
                    "source_id": record.get("source_id") or existing["source_id"],
                    "title": record.get("title") or existing["title"],
                    "channel": record.get("channel") or existing["channel"],
                    "filename": record.get("filename") or existing["filename"],
                    "ext": record.get("ext") or existing["ext"],
                    "size_bytes": int(record.get("size_bytes", existing["size_bytes"]) or 0),
                    "duration_sec": float(record.get("duration_sec", existing["duration_sec"]) or 0),
                    "resolution": record.get("resolution") or existing["resolution"],
                    "fps": float(record.get("fps", existing["fps"]) or 0),
                    "vcodec": record.get("vcodec") or existing["vcodec"],
                    "acodec": record.get("acodec") or existing["acodec"],
                    "is_hdr": int(bool(record.get("is_hdr", existing["is_hdr"]))),
                    "media_type": record.get("media_type") or existing["media_type"],
                    "thumbnail_url": record.get("thumbnail_url") or existing["thumbnail_url"],
                    "modified_at": float(record.get("modified_at") or now),
                }
                sets = ", ".join(f"{k} = ?" for k in fields)
                self._conn.execute(
                    f"UPDATE downloads SET {sets} WHERE id = ?",
                    [*fields.values(), existing["id"]],
                )
                self._conn.commit()
                row = self._conn.execute(
                    "SELECT * FROM downloads WHERE id = ?", (existing["id"],)
                ).fetchone()
                return dict(row)

            self._conn.execute(
                """
                INSERT INTO downloads
                (source_id, title, channel, filepath, filename, ext, size_bytes,
                 duration_sec, resolution, fps, vcodec, acodec, is_hdr, media_type,
                 thumbnail_url, favorite, tags, created_at, modified_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(record.get("source_id") or ""),
                    str(record.get("title") or Path(filepath).stem),
                    str(record.get("channel") or ""),
                    filepath,
                    str(record.get("filename") or Path(filepath).name),
                    str(record.get("ext") or Path(filepath).suffix.lstrip(".").upper()),
                    int(record.get("size_bytes") or 0),
                    float(record.get("duration_sec") or 0.0),
                    str(record.get("resolution") or ""),
                    float(record.get("fps") or 0.0),
                    str(record.get("vcodec") or ""),
                    str(record.get("acodec") or ""),
                    int(bool(record.get("is_hdr", False))),
                    str(record.get("media_type") or "video"),
                    str(record.get("thumbnail_url") or ""),
                    int(bool(record.get("favorite", False))),
                    str(record.get("tags") or ""),
                    float(record.get("created_at") or now),
                    float(record.get("modified_at") or now),
                ),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM downloads WHERE filepath = ?", (filepath,)
            ).fetchone()
            return dict(row)

    def find_download_by_source_id(self, source_id: str) -> dict[str, Any] | None:
        if not source_id:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM downloads WHERE source_id = ? ORDER BY modified_at DESC LIMIT 1",
                (source_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_all_source_ids(self) -> set[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT source_id FROM downloads WHERE source_id != ''"
            ).fetchall()
            return {r["source_id"] for r in rows}

    def list_downloads(
        self,
        query: str = "",
        media_filter: str = "all",
        sort_by: str = "recent",
        limit: int = 300,
    ) -> list[dict[str, Any]]:
        sort_sql = {
            "recent": "d.modified_at DESC",
            "name": "LOWER(d.title) ASC",
            "size": "d.size_bytes DESC",
            "duration": "d.duration_sec DESC",
            "resolution": "d.resolution DESC, d.size_bytes DESC",
        }.get(sort_by, "d.modified_at DESC")

        clauses: list[str] = []
        params: list[Any] = []

        if media_filter == "video":
            clauses.append("d.media_type = 'video'")
        elif media_filter == "audio":
            clauses.append("d.media_type = 'audio'")
        elif media_filter == "favorites":
            clauses.append("d.favorite = 1")
        elif media_filter == "4k":
            clauses.append("(d.resolution LIKE '2160%' OR d.resolution LIKE '4K%' OR d.resolution LIKE '3840%')")
        elif media_filter == "hdr":
            clauses.append("d.is_hdr = 1")
        elif media_filter == "tools":
            clauses.append("d.media_type = 'tool_output'")

        q = (query or "").strip()
        join_fts = False
        if q:
            if self._fts_enabled:
                # Escape double quotes and build safe prefix tokens for FTS5
                tokens = [t.replace('"', "") for t in q.split() if t.strip()]
                fts_q = " ".join(f'"{t}"*' for t in tokens if t.replace('"', ""))
                if fts_q:
                    join_fts = True
                    clauses.append("library_fts MATCH ?")
                    params.append(fts_q)
            else:
                like = f"%{q}%"
                clauses.append(
                    "(d.title LIKE ? OR d.channel LIKE ? OR d.filename LIKE ? OR d.tags LIKE ?)"
                )
                params.extend([like, like, like, like])

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        if join_fts:
            sql = (
                f"SELECT d.* FROM downloads d "
                f"JOIN library_fts ON d.id = library_fts.rowid "
                f"{where} ORDER BY {sort_sql} LIMIT ?"
            )
        else:
            sql = f"SELECT d.* FROM downloads d {where} ORDER BY {sort_sql} LIMIT ?"
        params.append(int(limit))

        with self._lock:
            try:
                rows = self._conn.execute(sql, params).fetchall()
            except sqlite3.OperationalError:
                # Fallback LIKE query if FTS input contained unexpected syntax
                like = f"%{q}%"
                rows = self._conn.execute(
                    """
                    SELECT d.* FROM downloads d
                    WHERE d.title LIKE ? OR d.channel LIKE ? OR d.filename LIKE ? OR d.tags LIKE ?
                    ORDER BY d.modified_at DESC LIMIT ?
                    """,
                    (like, like, like, like, int(limit)),
                ).fetchall()
            return [dict(r) for r in rows]

    def toggle_favorite(self, download_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM downloads WHERE id = ?", (int(download_id),)
            ).fetchone()
            if not row:
                return None
            new_val = 0 if row["favorite"] else 1
            self._conn.execute(
                "UPDATE downloads SET favorite = ? WHERE id = ?",
                (new_val, int(download_id)),
            )
            self._conn.commit()
            updated = self._conn.execute(
                "SELECT * FROM downloads WHERE id = ?", (int(download_id),)
            ).fetchone()
            return dict(updated)

    def set_download_tags(self, download_id: int, tags: str) -> dict[str, Any] | None:
        cleaned = ", ".join(
            dict.fromkeys(t.strip() for t in (tags or "").split(",") if t.strip())
        )
        with self._lock:
            self._conn.execute(
                "UPDATE downloads SET tags = ? WHERE id = ?",
                (cleaned, int(download_id)),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM downloads WHERE id = ?", (int(download_id),)
            ).fetchone()
            return dict(row) if row else None

    def delete_download_record(self, filepath: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM downloads WHERE filepath = ?", (str(filepath),)
            )
            self._conn.commit()
            return cur.rowcount > 0

    def prune_missing_downloads(self, existing_paths: set[str]) -> int:
        with self._lock:
            rows = self._conn.execute("SELECT id, filepath FROM downloads").fetchall()
            missing_ids = [r["id"] for r in rows if r["filepath"] not in existing_paths]
            if not missing_ids:
                return 0
            placeholders = ",".join("?" for _ in missing_ids)
            self._conn.execute(
                f"DELETE FROM downloads WHERE id IN ({placeholders})", missing_ids
            )
            self._conn.commit()
            return len(missing_ids)

    def prune_missing_library_entries(self) -> dict[str, Any]:
        """Remove ghost rows whose files were deleted on disk while keeping unplugged-drive rows."""
        with self._lock:
            rows = self._conn.execute("SELECT id, filepath FROM downloads").fetchall()
            missing_ids: list[int] = []
            missing_paths: list[str] = []
            for r in rows:
                fp = str(r["filepath"] or "").strip()
                if not fp:
                    continue
                p = Path(fp)
                try:
                    # Unplugged-drive / unmounted-volume guard (Windows & Linux)
                    if not is_mount_accessible(fp):
                        continue
                    if not p.exists():
                        missing_ids.append(int(r["id"]))
                        missing_paths.append(fp)
                except OSError:
                    continue
            if not missing_ids:
                return {"removed": 0, "removed_paths": []}
            placeholders = ",".join("?" for _ in missing_ids)
            with self._conn:
                self._conn.execute(
                    f"DELETE FROM downloads WHERE id IN ({placeholders})", missing_ids
                )
            return {"removed": len(missing_ids), "removed_paths": missing_paths}

    def get_library_stats(self) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT
                    COUNT(*) AS count,
                    COALESCE(SUM(size_bytes), 0) AS total_bytes,
                    COALESCE(SUM(CASE WHEN media_type = 'video' THEN 1 ELSE 0 END), 0) AS video_count,
                    COALESCE(SUM(CASE WHEN media_type = 'audio' THEN 1 ELSE 0 END), 0) AS audio_count,
                    COALESCE(SUM(CASE WHEN favorite = 1 THEN 1 ELSE 0 END), 0) AS favorite_count
                FROM downloads
                """
            ).fetchone()
            return dict(row) if row else {
                "count": 0,
                "total_bytes": 0,
                "video_count": 0,
                "audio_count": 0,
                "favorite_count": 0,
            }

    # ── Presets ───────────────────────────────────────────────────────────────
    def list_presets(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM presets ORDER BY is_builtin DESC, name ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def save_preset(self, data: dict[str, Any]) -> dict[str, Any]:
        preset_id = data.get("id") or f"preset_{uuid.uuid4().hex[:10]}"
        name = str(data.get("name") or "").strip()[:48]
        if not name:
            raise ValueError("Preset name is required.")
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO presets
                (id, name, description, mode, quality, codec, container, studio_audio,
                 sponsorblock, embed_chapters, embed_art, sub_mode, sub_langs, is_builtin)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    preset_id,
                    name,
                    str(data.get("description") or "")[:120],
                    str(data.get("mode") or "video"),
                    str(data.get("quality") or "auto"),
                    str(data.get("codec") or "h264"),
                    str(data.get("container") or "mp4"),
                    int(bool(data.get("studio_audio", False))),
                    int(bool(data.get("sponsorblock", False))),
                    int(bool(data.get("embed_chapters", True))),
                    int(bool(data.get("embed_art", True))),
                    str(data.get("sub_mode") or "none"),
                    str(data.get("sub_langs") or "en"),
                ),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM presets WHERE id = ?", (preset_id,)
            ).fetchone()
            return dict(row)

    def delete_preset(self, preset_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM presets WHERE id = ? AND is_builtin = 0", (preset_id,)
            )
            self._conn.commit()
            return cur.rowcount > 0

    def export_custom_presets(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM presets WHERE is_builtin = 0 ORDER BY name ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def rebuild_fts(self) -> None:
        if not self._fts_enabled:
            return
        with self._lock:
            self._conn.execute("INSERT INTO library_fts(library_fts) VALUES('rebuild')")
            self._conn.commit()
