"""Small SQLite persistence layer for accounts, sessions, and job ownership."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time

from app.config import settings

_initialized_path: str | None = None
_initialize_lock = threading.Lock()


def connect() -> sqlite3.Connection:
    settings.data_root.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(settings.data_root / "lecturescribe.sqlite3", timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize() -> None:
    global _initialized_path
    path = str(settings.data_root / "lecturescribe.sqlite3")
    if _initialized_path == path:
        return
    with _initialize_lock:
        if _initialized_path == path:
            return
        with connect() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS sessions_expiry_idx ON sessions(expires_at);
            CREATE TABLE IF NOT EXISTS job_owners (
                job_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS job_owners_user_idx ON job_owners(user_id);
            CREATE TABLE IF NOT EXISTS ask_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL REFERENCES job_owners(job_id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                sources_json TEXT NOT NULL DEFAULT '[]',
                created_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ask_messages_job_idx ON ask_messages(job_id, id);
            CREATE TABLE IF NOT EXISTS login_attempts (
                attempt_key TEXT PRIMARY KEY,
                window_started INTEGER NOT NULL,
                failures INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
            )
            # Enforce the configured session lifetime for sessions issued by
            # earlier app versions too, without extending any shorter expiry.
            session_lifetime = max(1, settings.AUTH_SESSION_DAYS) * 24 * 60 * 60
            db.execute(
                "UPDATE sessions SET expires_at = MIN(expires_at, created_at + ?)",
                (session_lifetime,),
            )
        _initialized_path = path


def create_user(username: str, email: str, password_hash: str) -> tuple[sqlite3.Row, bool]:
    initialize()
    with connect() as db:
        cursor = db.execute(
            "INSERT INTO users(username, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (username, email, password_hash, int(time.time())),
        )
        row = db.execute("SELECT id, username, email FROM users WHERE id = ?", (cursor.lastrowid,)).fetchone()
        is_first = db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        return row, is_first


def find_user_by_email(email: str) -> sqlite3.Row | None:
    initialize()
    with connect() as db:
        return db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()


def find_user_by_id(user_id: int) -> sqlite3.Row | None:
    initialize()
    with connect() as db:
        return db.execute("SELECT id, username, email FROM users WHERE id = ?", (user_id,)).fetchone()


def create_session(token_hash: str, user_id: int, expires_at: int) -> None:
    initialize()
    now = int(time.time())
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        db.execute(
            "INSERT INTO sessions(token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (token_hash, user_id, expires_at, now),
        )


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def find_session_user(token_hash: str) -> sqlite3.Row | None:
    initialize()
    with connect() as db:
        return db.execute(
            "SELECT users.id, users.username, users.email FROM sessions "
            "JOIN users ON users.id = sessions.user_id "
            "WHERE sessions.token_hash = ? AND sessions.expires_at > ?",
            (token_hash, int(time.time())),
        ).fetchone()


def delete_session(token_hash: str) -> None:
    initialize()
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


def login_failures(attempt_key: str, window_seconds: int = 900) -> int:
    initialize()
    now = int(time.time())
    with connect() as db:
        row = db.execute("SELECT window_started, failures FROM login_attempts WHERE attempt_key = ?", (attempt_key,)).fetchone()
        if not row:
            return 0
        if now - row["window_started"] >= window_seconds:
            db.execute("DELETE FROM login_attempts WHERE attempt_key = ?", (attempt_key,))
            return 0
        return row["failures"]


def record_login_failure(attempt_key: str, window_seconds: int = 900) -> None:
    initialize()
    now = int(time.time())
    with connect() as db:
        row = db.execute("SELECT window_started, failures FROM login_attempts WHERE attempt_key = ?", (attempt_key,)).fetchone()
        if not row or now - row["window_started"] >= window_seconds:
            db.execute("INSERT OR REPLACE INTO login_attempts(attempt_key, window_started, failures) VALUES (?, ?, 1)", (attempt_key, now))
        else:
            db.execute("UPDATE login_attempts SET failures = failures + 1 WHERE attempt_key = ?", (attempt_key,))


def clear_login_failures(attempt_key: str) -> None:
    initialize()
    with connect() as db:
        db.execute("DELETE FROM login_attempts WHERE attempt_key = ?", (attempt_key,))


def assign_job(job_id: str, user_id: int) -> None:
    initialize()
    with connect() as db:
        db.execute("INSERT OR REPLACE INTO job_owners(job_id, user_id) VALUES (?, ?)", (job_id, user_id))


def owns_job(job_id: str, user_id: int) -> bool:
    initialize()
    with connect() as db:
        return db.execute("SELECT 1 FROM job_owners WHERE job_id = ? AND user_id = ?", (job_id, user_id)).fetchone() is not None


def remove_job(job_id: str) -> None:
    initialize()
    with connect() as db:
        db.execute("DELETE FROM job_owners WHERE job_id = ?", (job_id,))


def list_owned_job_ids(user_id: int) -> set[str]:
    initialize()
    with connect() as db:
        return {row[0] for row in db.execute("SELECT job_id FROM job_owners WHERE user_id = ?", (user_id,))}


def claim_legacy_jobs(user_id: int, job_ids: list[str]) -> None:
    """One-time transfer of pre-account local recordings to the first account."""
    initialize()
    with connect() as db:
        marker = db.execute("SELECT value FROM app_meta WHERE key = 'legacy_jobs_claimed'").fetchone()
        if marker:
            return
        db.executemany("INSERT OR IGNORE INTO job_owners(job_id, user_id) VALUES (?, ?)", [(job_id, user_id) for job_id in job_ids])
        db.execute("INSERT INTO app_meta(key, value) VALUES ('legacy_jobs_claimed', '1')")


def list_ask_messages(job_id: str, user_id: int, limit: int = 100) -> list[dict]:
    initialize()
    with connect() as db:
        rows = db.execute(
            "SELECT id, role, content, sources_json, created_at FROM ask_messages "
            "WHERE job_id = ? AND user_id = ? ORDER BY id DESC LIMIT ?",
            (job_id, user_id, limit),
        ).fetchall()
    messages = [
        {
            "message_id": row["id"],
            "role": row["role"],
            "content": row["content"],
            "sources": json.loads(row["sources_json"]),
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(row["created_at"])),
        }
        for row in reversed(rows)
    ]
    return messages


def save_ask_turn(job_id: str, user_id: int, question: str, answer: str, sources: list[dict]) -> tuple[dict, dict]:
    initialize()
    created_at = int(time.time())
    with connect() as db:
        cursor = db.execute(
            "INSERT INTO ask_messages(job_id, user_id, role, content, sources_json, created_at) VALUES (?, ?, 'user', ?, '[]', ?)",
            (job_id, user_id, question, created_at),
        )
        user_id_msg = cursor.lastrowid
        cursor = db.execute(
            "INSERT INTO ask_messages(job_id, user_id, role, content, sources_json, created_at) VALUES (?, ?, 'assistant', ?, ?, ?)",
            (job_id, user_id, answer, json.dumps(sources, ensure_ascii=False), created_at),
        )
        assistant_id_msg = cursor.lastrowid
    created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(created_at))
    return (
        {"message_id": user_id_msg, "role": "user", "content": question, "sources": [], "created_at": created},
        {"message_id": assistant_id_msg, "role": "assistant", "content": answer, "sources": sources, "created_at": created},
    )
