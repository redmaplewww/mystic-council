"""记忆系统：本地 SQLite 存储用户档案、会话历史、单流派追问对话、人格分身画像。

- profiles：生辰档案（对话一键卜卦时自动复用）
- sessions：每场议会/详卦的索引（可回看报告）
- chat_messages：单流派 Agent 的多轮追问上下文
- avatar_profiles / avatar_events / avatar_runs：人格分身（画像/全链路审计/轨迹推演）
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
                user_id TEXT NOT NULL DEFAULT 'local',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                created_at TEXT NOT NULL,
                last_login TEXT
            );
            CREATE TABLE IF NOT EXISTS auth_sessions (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,              -- user / assistant
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_chat_session ON chat_messages(session_id, id);
            CREATE TABLE IF NOT EXISTS avatar_profiles (
                profile_id TEXT PRIMARY KEY,
                version INTEGER NOT NULL DEFAULT 0,
                data TEXT NOT NULL,
                completeness TEXT NOT NULL DEFAULT 'L0_none',
                calibration_score REAL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS avatar_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id TEXT NOT NULL,
                kind TEXT NOT NULL,          -- seed/interview/mystic/calibration/backtest/decision/correction/chat/run
                payload TEXT NOT NULL,       -- json
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_avatar_events ON avatar_events(profile_id, id);
            CREATE TABLE IF NOT EXISTS avatar_runs (
                run_id TEXT PRIMARY KEY,
                profile_id TEXT NOT NULL,
                direction TEXT,              -- json：领域+时间窗+理由
                status TEXT NOT NULL,        -- pending/running/done/failed
                progress TEXT,               -- json：事件流+已完成节点数
                timeline TEXT,               -- json：完整轨迹时间线
                archive_path TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        cols = {r[1] for r in c.execute("PRAGMA table_info(sessions)").fetchall()}
        if "user_id" not in cols:
            c.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT NOT NULL DEFAULT 'local'")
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
                 school_ids: list[str], headline: str = "", archive_path: str = "",
                 user_id: str = "local") -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO sessions(session_id,kind,question,question_type,school_ids,headline,archive_path,user_id,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(session_id) DO UPDATE SET "
            "headline=excluded.headline, archive_path=excluded.archive_path",
            (session_id, kind, question, question_type,
             json.dumps(school_ids, ensure_ascii=False), headline, archive_path, user_id, _now()),
        )


def list_sessions(limit: int = 50, kind: str | None = None, user_id: str = "local") -> list[dict]:
    with _conn() as c:
        if kind:
            rows = c.execute(
                "SELECT * FROM sessions WHERE kind=? AND user_id=? ORDER BY created_at DESC LIMIT ?",
                (kind, user_id, limit)).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM sessions WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
                (user_id, limit)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["school_ids"] = json.loads(d["school_ids"] or "[]")
        out.append(d)
    return out


def get_session(session_id: str, user_id: str | None = None) -> dict | None:
    with _conn() as c:
        if user_id:
            row = c.execute("SELECT * FROM sessions WHERE session_id=? AND user_id=?",
                            (session_id, user_id)).fetchone()
        else:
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


# ---------------- 人格分身 ----------------

def get_avatar_profile(profile_id: str = "local") -> dict | None:
    with _conn() as c:
        row = c.execute("SELECT data FROM avatar_profiles WHERE profile_id=?", (profile_id,)).fetchone()
    return json.loads(row["data"]) if row else None


def save_avatar_profile(data: dict, profile_id: str = "local") -> None:
    cal = data.get("calibration") or {}
    with _conn() as c:
        c.execute(
            "INSERT INTO avatar_profiles(profile_id,version,data,completeness,calibration_score,updated_at) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(profile_id) DO UPDATE SET version=excluded.version, "
            "data=excluded.data, completeness=excluded.completeness, "
            "calibration_score=excluded.calibration_score, updated_at=excluded.updated_at",
            (profile_id, data.get("version", 0), json.dumps(data, ensure_ascii=False),
             data.get("completeness", "L0_none"), cal.get("score"), _now()),
        )


def append_avatar_event(kind: str, payload: dict, profile_id: str = "local") -> None:
    with _conn() as c:
        c.execute("INSERT INTO avatar_events(profile_id,kind,payload,created_at) VALUES(?,?,?,?)",
                  (profile_id, kind, json.dumps(payload, ensure_ascii=False), _now()))


def list_avatar_events(kind: str | None = None, limit: int = 100,
                       profile_id: str = "local") -> list[dict]:
    with _conn() as c:
        if kind:
            rows = c.execute(
                "SELECT * FROM (SELECT * FROM avatar_events WHERE profile_id=? AND kind=? "
                "ORDER BY id DESC LIMIT ?) ORDER BY id ASC", (profile_id, kind, limit)).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM (SELECT * FROM avatar_events WHERE profile_id=? "
                "ORDER BY id DESC LIMIT ?) ORDER BY id ASC", (profile_id, limit)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["payload"] = json.loads(d["payload"])
        out.append(d)
    return out


def save_avatar_run(run_id: str, direction: dict | None, status: str,
                    progress: dict | None = None, timeline: dict | None = None,
                    archive_path: str = "", profile_id: str = "local") -> None:
    """upsert；progress/timeline/archive_path 传 None 表示保留原值（增量更新不互相覆盖）。"""
    with _conn() as c:
        c.execute(
            "INSERT INTO avatar_runs(run_id,profile_id,direction,status,progress,timeline,"
            "archive_path,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(run_id) DO UPDATE SET direction=COALESCE(excluded.direction, direction), "
            "status=excluded.status, progress=COALESCE(excluded.progress, progress), "
            "timeline=COALESCE(excluded.timeline, timeline), "
            "archive_path=COALESCE(NULLIF(excluded.archive_path,''), archive_path), "
            "updated_at=excluded.updated_at",
            (run_id, profile_id, json.dumps(direction, ensure_ascii=False) if direction else None,
             status, json.dumps(progress, ensure_ascii=False) if progress else None,
             json.dumps(timeline, ensure_ascii=False) if timeline else None,
             archive_path, _now(), _now()),
        )


def get_avatar_run(run_id: str) -> dict | None:
    with _conn() as c:
        row = c.execute("SELECT * FROM avatar_runs WHERE run_id=?", (run_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    for k in ("direction", "progress", "timeline"):
        d[k] = json.loads(d[k]) if d[k] else None
    return d


def list_avatar_runs(limit: int = 30, profile_id: str = "local") -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT run_id,direction,status,progress,archive_path,created_at,updated_at "
            "FROM avatar_runs WHERE profile_id=? ORDER BY created_at DESC LIMIT ?",
            (profile_id, limit)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["direction"] = json.loads(d["direction"]) if d["direction"] else None
        d["progress"] = json.loads(d["progress"]) if d["progress"] else None
        out.append(d)
    return out


def find_active_run(profile_id: str = "local") -> dict | None:
    """当前是否有排队中/进行中的推演（用于拒绝重复提交）。"""
    with _conn() as c:
        row = c.execute(
            "SELECT run_id,status,created_at FROM avatar_runs "
            "WHERE profile_id=? AND status IN ('pending','running') "
            "ORDER BY created_at DESC LIMIT 1", (profile_id,)).fetchone()
    return dict(row) if row else None


def expire_stale_runs(max_age_minutes: int = 90, profile_id: str = "local") -> int:
    """服务重启/进程崩溃会留下永远 running 的记录：超过时限视为失败，避免门禁误锁。"""
    from datetime import datetime as _dt, timedelta
    cutoff = (_dt.now() - timedelta(minutes=max_age_minutes)).isoformat(timespec="seconds")
    with _conn() as c:
        cur = c.execute(
            "UPDATE avatar_runs SET status='failed', updated_at=? "
            "WHERE profile_id=? AND status IN ('pending','running') AND updated_at < ?",
            (_now(), profile_id, cutoff))
    return cur.rowcount


# ---------------- 账号与登录态 ----------------

import hashlib as _hashlib
import secrets as _secrets
from datetime import datetime as _dt, timedelta as _td


def _hash_password(password: str, salt: str) -> str:
    return _hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                bytes.fromhex(salt), 200_000).hex()


def count_users() -> int:
    with _conn() as c:
        return c.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def create_user(username: str, password: str) -> dict:
    username = username.strip()
    if not (2 <= len(username) <= 32):
        raise ValueError("用户名需 2~32 个字符")
    if len(password) < 6:
        raise ValueError("密码至少 6 位")
    salt = _secrets.token_hex(16)
    uid = "u-" + _secrets.token_hex(6)
    with _conn() as c:
        if c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            raise ValueError("用户名已存在")
        c.execute("INSERT INTO users(user_id,username,password_hash,salt,created_at) VALUES(?,?,?,?,?)",
                  (uid, username, _hash_password(password, salt), salt, _now()))
    if count_users() == 1:
        migrate_legacy_data(uid)
    return get_user(uid)


def get_user(user_id: str) -> dict | None:
    with _conn() as c:
        row = c.execute("SELECT user_id,username,created_at,last_login FROM users WHERE user_id=?",
                        (user_id,)).fetchone()
    return dict(row) if row else None


def get_local_user() -> dict:
    """本机工作区沿用最早的账号，首次使用时建立本地档案。"""
    with _conn() as c:
        row = c.execute(
            "SELECT user_id,username,created_at,last_login FROM users "
            "ORDER BY created_at, rowid LIMIT 1"
        ).fetchone()
    if row:
        return dict(row)
    try:
        return create_user("本地档案", _secrets.token_urlsafe(32))
    except (ValueError, sqlite3.IntegrityError):
        # 两个浏览器同时首次打开时，复用已经建立的档案。
        with _conn() as c:
            row = c.execute(
                "SELECT user_id,username,created_at,last_login FROM users "
                "ORDER BY created_at, rowid LIMIT 1"
            ).fetchone()
        if row:
            return dict(row)
        raise


def verify_user(username: str, password: str) -> dict | None:
    with _conn() as c:
        row = c.execute("SELECT * FROM users WHERE username=?", (username.strip(),)).fetchone()
    if not row:
        return None
    if _hash_password(password, row["salt"]) != row["password_hash"]:
        return None
    with _conn() as c:
        c.execute("UPDATE users SET last_login=? WHERE user_id=?", (_now(), row["user_id"]))
    return get_user(row["user_id"])


def create_auth_session(user_id: str, days: int = 30) -> str:
    token = _secrets.token_urlsafe(32)
    th = _hashlib.sha256(token.encode()).hexdigest()
    exp = (_dt.now() + _td(days=days)).isoformat(timespec="seconds")
    with _conn() as c:
        c.execute("INSERT INTO auth_sessions(token_hash,user_id,created_at,expires_at) VALUES(?,?,?,?)",
                  (th, user_id, _now(), exp))
    return token


def get_user_by_token(token: str) -> dict | None:
    th = _hashlib.sha256(token.encode()).hexdigest()
    with _conn() as c:
        row = c.execute("SELECT user_id,expires_at FROM auth_sessions WHERE token_hash=?",
                        (th,)).fetchone()
        if not row:
            return None
        if row["expires_at"] < _now():
            c.execute("DELETE FROM auth_sessions WHERE token_hash=?", (th,))
            return None
    return get_user(row["user_id"])


def delete_auth_session(token: str) -> None:
    th = _hashlib.sha256(token.encode()).hexdigest()
    with _conn() as c:
        c.execute("DELETE FROM auth_sessions WHERE token_hash=?", (th,))


def migrate_legacy_data(user_id: str) -> None:
    """首个账号继承旧的 local 单用户数据。"""
    with _conn() as c:
        c.execute("UPDATE profiles SET user_id=? WHERE user_id='local'", (user_id,))
        c.execute("UPDATE avatar_profiles SET profile_id=? WHERE profile_id='local'", (user_id,))
        c.execute("UPDATE avatar_runs SET profile_id=? WHERE profile_id='local'", (user_id,))
        c.execute("UPDATE avatar_events SET profile_id=? WHERE profile_id='local'", (user_id,))
        c.execute("UPDATE sessions SET user_id=? WHERE user_id='local'", (user_id,))
