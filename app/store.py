import random
import re
import sqlite3
import threading
from datetime import datetime, timezone

from . import config


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


DEFAULTS = {
    "threads_username": "",
    "threads_password": "",
    "tags": "AIThreads\nAI THREADS",
    "min_delay": "60",
    "max_delay": "240",
    "scan_interval": "600",
    "max_per_hour": "12",
    "max_per_scan": "3",
    "enabled": "0",
    "headless": "1",
    "pending_otp": "",
}


class Store:
    def __init__(self, db_path=None):
        self.db_path = str(db_path or config.DB_PATH)
        self._lock = threading.Lock()
        self._init()

    def _conn(self):
        c = sqlite3.connect(self.db_path, timeout=20)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=20000")
        return c

    def _init(self):
        with self._lock:
            c = self._conn()
            try:
                c.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS settings (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS comments (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        text TEXT NOT NULL UNIQUE,
                        used_count INTEGER NOT NULL DEFAULT 0,
                        last_used TEXT
                    );
                    CREATE TABLE IF NOT EXISTS posts (
                        post_key TEXT PRIMARY KEY,
                        url TEXT,
                        author TEXT,
                        tag TEXT,
                        snippet TEXT,
                        status TEXT NOT NULL DEFAULT 'new',
                        comment_text TEXT,
                        comment_at TEXT,
                        error TEXT,
                        created_at TEXT
                    );
                    CREATE TABLE IF NOT EXISTS logs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        ts TEXT,
                        level TEXT NOT NULL DEFAULT 'info',
                        message TEXT NOT NULL
                    );
                    """
                )
                for k, v in DEFAULTS.items():
                    c.execute(
                        "INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)",
                        (k, v),
                    )
                c.commit()
            finally:
                c.close()

    # ---------- settings ----------
    def get(self, key, default=None):
        with self._lock:
            c = self._conn()
            try:
                row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
                if row is not None:
                    return row["value"]
                return DEFAULTS.get(key, default)
            finally:
                c.close()

    def set(self, key, value):
        self.set_many({key: value})

    def set_many(self, mapping):
        with self._lock:
            c = self._conn()
            try:
                for k, v in mapping.items():
                    c.execute(
                        "INSERT INTO settings(key, value) VALUES(?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (k, str(v)),
                    )
                c.commit()
            finally:
                c.close()

    def get_all(self):
        out = dict(DEFAULTS)
        with self._lock:
            c = self._conn()
            try:
                for row in c.execute("SELECT key, value FROM settings"):
                    out[row["key"]] = row["value"]
            finally:
                c.close()
        return out

    # ---------- comments ----------
    def comments_all(self):
        with self._lock:
            c = self._conn()
            try:
                rows = c.execute(
                    "SELECT id, text, used_count, last_used FROM comments ORDER BY id"
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                c.close()

    def set_comments(self, text_block: str, multiline: bool = False) -> int:
        if multiline:
            # Only a standalone separator splits the pasted block.
            normalized = text_block.replace("\r\n", "\n").replace("\r", "\n")
            chunks = re.split(r"(?m)^---[ \t]*$", normalized)
        else:
            chunks = text_block.splitlines()
        lines = [chunk.strip() for chunk in chunks if chunk.strip()]
        seen = set()
        uniq = []
        for ln in lines:
            if ln not in seen:
                seen.add(ln)
                uniq.append(ln)
        with self._lock:
            c = self._conn()
            try:
                existing = {r["text"] for r in c.execute("SELECT text FROM comments")}
                for t in uniq:
                    if t not in existing:
                        c.execute("INSERT OR IGNORE INTO comments(text) VALUES(?)", (t,))
                keep = set(uniq)
                for t in existing - keep:
                    c.execute("DELETE FROM comments WHERE text=?", (t,))
                c.commit()
            finally:
                c.close()
        return len(uniq)

    def next_comment(self):
        """Chọn comment ít dùng nhất để xoay vòng đều."""
        with self._lock:
            c = self._conn()
            try:
                rows = c.execute(
                    "SELECT id, text, used_count FROM comments ORDER BY used_count ASC"
                ).fetchall()
                if not rows:
                    return None
                min_used = rows[0]["used_count"]
                cand = [r for r in rows if r["used_count"] == min_used]
                pick = random.choice(cand)
                c.execute(
                    "UPDATE comments SET used_count = used_count + 1, last_used = ? WHERE id = ?",
                    (_now(), pick["id"]),
                )
                c.commit()
                return pick["text"]
            finally:
                c.close()

    # ---------- posts ----------
    @staticmethod
    def normalize_post_url(url: str) -> str:
        if not url:
            return ""
        base = url.split("?")[0].split("#")[0].rstrip("/")
        base = base.replace("://www.threads.net", "://www.threads.com")
        return base

    @staticmethod
    def author_from_url(url: str) -> str:
        m = re.search(r"/@([^/]+)/post/", url or "")
        return m.group(1) if m else ""

    def post_exists(self, post_key: str) -> bool:
        with self._lock:
            c = self._conn()
            try:
                return (
                    c.execute(
                        "SELECT 1 FROM posts WHERE post_key=?", (post_key,)
                    ).fetchone()
                    is not None
                )
            finally:
                c.close()

    def add_post(self, post_key, url, author, tag, snippet="", status="new"):
        with self._lock:
            c = self._conn()
            try:
                c.execute(
                    "INSERT OR IGNORE INTO posts(post_key, url, author, tag, snippet, status, created_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?)",
                    (post_key, url, author, tag, snippet, status, _now()),
                )
                c.commit()
            finally:
                c.close()

    def mark_post(self, post_key, status, comment_text=None, error=None):
        with self._lock:
            c = self._conn()
            try:
                c.execute(
                    "UPDATE posts SET status=?, comment_text=COALESCE(?, comment_text), "
                    "comment_at=?, error=? WHERE post_key=?",
                    (
                        status,
                        comment_text,
                        _now() if status == "commented" else None,
                        error,
                        post_key,
                    ),
                )
                c.commit()
            finally:
                c.close()

    def count_commented_since(self, since_iso: str) -> int:
        with self._lock:
            c = self._conn()
            try:
                row = c.execute(
                    "SELECT COUNT(*) AS n FROM posts WHERE status='commented' AND comment_at >= ?",
                    (since_iso,),
                ).fetchone()
                return int(row["n"] or 0)
            finally:
                c.close()

    def stats(self):
        with self._lock:
            c = self._conn()
            try:
                row = c.execute(
                    "SELECT COUNT(*) AS total, "
                    "SUM(CASE WHEN status='commented' THEN 1 ELSE 0 END) AS commented, "
                    "SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) AS errors FROM posts"
                ).fetchone()
                return {
                    "posts_seen": int(row["total"] or 0),
                    "commented": int(row["commented"] or 0),
                    "errors": int(row["errors"] or 0),
                }
            finally:
                c.close()

    # ---------- logs ----------
    def log(self, level, message):
        msg = str(message)[:1000]
        with self._lock:
            c = self._conn()
            try:
                c.execute(
                    "INSERT INTO logs(ts, level, message) VALUES(?, ?, ?)",
                    (_now(), level, msg),
                )
                c.commit()
            finally:
                c.close()
        print(f"[{level}] {msg}", flush=True)

    def logs(self, limit=200, since_id=0):
        with self._lock:
            c = self._conn()
            try:
                rows = c.execute(
                    "SELECT id, ts, level, message FROM logs WHERE id > ? ORDER BY id DESC LIMIT ?",
                    (int(since_id), int(limit)),
                ).fetchall()
                return [dict(r) for r in reversed(rows)]
            finally:
                c.close()
