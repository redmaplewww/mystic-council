"""记忆系统：本地 SQLite 存储用户档案、会话历史、单流派追问对话。

- profiles：生辰档案（对话一键卜卦时自动复用）
- sessions：每场议会/详卦的索引（可回看报告）
- chat_messages：单流派 Agent 的多轮追问上下文
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

DB_PATH = Path("archives/memory.db")
_LOCK = threading.Lock()


def _conn() -> sqlite3.Connection:
    _LOCK.acquire()
    try:
        DB_PATH.parent.mkdir(exist_ok=True)
        c = sqlite3.connect(str(DB_PATH))
        c.row_factory = sqlite3.Row
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS profiles (
                user_id TEXT PRIMARY KEY,
                data TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,             -- council / solo
                question TEXT, question_type TEXT,
                school_ids TEXT,                 -- json list
                headline TEXT, archive_path TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,              -- user / assistant
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_chat_session ON chat_messages(session_id, id);
            """
        )
        return c
    finally:
        _LOCK.release()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---------------- 档案 ----------------

def get_profile(user_id: str = "local") -> dict:
    with _conn() as c:
        row = c.execute("SELECT data FROM profiles WHERE user_id=?", (user_id,)).fetchone()
    return json.loads(row["data"]) if row else {}


def save_profile(data: dict, user_id: str = "local") -> dict:
    with _conn() as c:
        c.execute(
            "INSERT INTO profiles(user_id, data, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
            (user_id, json.dumps(data, ensure_ascii=False), _now()),
        )
    return get_profile(user_id)


# ---------------- 会话 ----------------

def save_session(session_id: str, kind: str, question: str, question_type: str,
                 school_ids: list[str], headline: str = "", archive_path: str = "") -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO sessions(session_id,kind,question,question_type,school_ids,headline,archive_path,created_at) "
            "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(session_id) DO UPDATE SET "
            "headline=excluded.headline, archive_path=excluded.archive_path",
            (session_id, kind, question, question_type,
             json.dumps(school_ids, ensure_ascii=False), headline, archive_path, _now()),
        )


def list_sessions(limit: int = 50, kind: str | None = None) -> list[dict]:
    with _conn() as c:
        if kind:
            rows = c.execute(
                "SELECT * FROM sessions WHERE kind=? ORDER BY created_at DESC LIMIT ?",
                (kind, limit)).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM sessions ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["school_ids"] = json.loads(d["school_ids"] or "[]")
        out.append(d)
    return out


def get_session(session_id: str) -> dict | None:
    with _conn() as c:
        row = c.execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["school_ids"] = json.loads(d["school_ids"] or "[]")
    return d


# ---------------- 追问对话 ----------------

def append_chat(session_id: str, role: str, content: str) -> None:
    with _conn() as c:
        c.execute("INSERT INTO chat_messages(session_id,role,content,created_at) VALUES(?,?,?,?)",
                  (session_id, role, content, _now()))


def get_chat(session_id: str, limit: int = 40) -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT role,content FROM (SELECT * FROM chat_messages WHERE session_id=? "
            "ORDER BY id DESC LIMIT ?) ORDER BY id ASC", (session_id, limit)).fetchall()
    return [dict(r) for r in rows]
