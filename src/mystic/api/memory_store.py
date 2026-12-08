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
        c = sqlite3.connect(str(DB_PATH), timeout=15)
        c.row_factory = sqlite3.Row
        # M2：WAL 提升读写并发；busy_timeout 避免多线程/多进程下的瞬时锁冲突
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=5000")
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
            CREATE TABLE IF NOT EXISTS email_otp_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL,
                code_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                used INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_otp_email ON email_otp_codes(email, id);
            CREATE TABLE IF NOT EXISTS user_wallets (
                user_id TEXT PRIMARY KEY,
                balance INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS credit_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                delta INTEGER NOT NULL,
                action TEXT NOT NULL,
                ref_id TEXT NOT NULL,
                note TEXT,
                balance_after INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(user_id, action, ref_id)
            );
            CREATE INDEX IF NOT EXISTS idx_ledger_user ON credit_ledger(user_id, id DESC);
            CREATE TABLE IF NOT EXISTS credit_reservations (
                ref_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                action TEXT NOT NULL,
                amount INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',   -- pending/committed/refunded
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS payment_orders (
                order_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                pack_id TEXT NOT NULL,
                provider TEXT NOT NULL,
                credits INTEGER NOT NULL,
                amount_cents INTEGER NOT NULL,
                currency TEXT NOT NULL DEFAULT 'usd',
                status TEXT NOT NULL DEFAULT 'pending',   -- pending/paid/failed
                checkout_url TEXT,
                provider_payload TEXT,
                created_at TEXT NOT NULL,
                paid_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_orders_user ON payment_orders(user_id, created_at DESC);
            CREATE TABLE IF NOT EXISTS daily_oracle_logs (
                user_id TEXT NOT NULL,
                day TEXT NOT NULL,
                payload TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY(user_id, day)
            );
            """
        )
        cols = {r[1] for r in c.execute("PRAGMA table_info(sessions)").fetchall()}
        if "user_id" not in cols:
            c.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT NOT NULL DEFAULT 'local'")
        user_cols = {r[1] for r in c.execute("PRAGMA table_info(users)").fetchall()}
        if "email" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN email TEXT")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email "
                  "ON users(email) WHERE email IS NOT NULL")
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


def get_user_email(user_id: str) -> str | None:
    """返回用户绑定邮箱（无邮箱/账号不存在返回 None）。"""
    with _conn() as c:
        row = c.execute("SELECT email FROM users WHERE user_id=?", (user_id,)).fetchone()
    return (row["email"] or None) if row else None


# ---------------- 推演完成通知偏好（M3） ----------------

def get_notify_preference(profile_id: str = "local") -> bool:
    """完成后邮件通知开关；默认关闭（用户显式开启才发送）。"""
    events = list_avatar_events(kind="notify_pref", limit=1, profile_id=profile_id)
    if not events:
        return False
    return bool((events[-1].get("payload") or {}).get("enabled"))


def set_notify_preference(profile_id: str, enabled: bool) -> bool:
    append_avatar_event("notify_pref", {"enabled": bool(enabled)}, profile_id=profile_id)
    return bool(enabled)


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


# ---------------- Email OTP 无密码登录（M2） ----------------

import re as _re

EMAIL_RE = _re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def get_user_by_email(email: str) -> dict | None:
    with _conn() as c:
        row = c.execute("SELECT user_id,username,email,created_at,last_login "
                        "FROM users WHERE email=?", (normalize_email(email),)).fetchone()
    return dict(row) if row else None


def find_or_create_email_user(email: str) -> dict:
    """按 email 查找用户，不存在则创建（无密码，随机占位凭据）。"""
    email = normalize_email(email)
    existing = get_user_by_email(email)
    if existing:
        return existing
    salt = _secrets.token_hex(16)
    uid = "u-" + _secrets.token_hex(6)
    username = email
    with _conn() as c:
        if c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            username = "email:" + email
        c.execute(
            "INSERT OR IGNORE INTO users(user_id,username,password_hash,salt,email,created_at) "
            "VALUES(?,?,?,?,?,?)",
            (uid, username, _hash_password(_secrets.token_urlsafe(32), salt), salt, email, _now()),
        )
    user = get_user_by_email(email)
    if not user:
        raise RuntimeError("创建邮箱账号失败")
    if count_users() == 1:
        migrate_legacy_data(user["user_id"])
    return user


def create_otp_code(email: str, code_hash: str, expires_at: str) -> None:
    with _conn() as c:
        c.execute("INSERT INTO email_otp_codes(email,code_hash,expires_at,attempts,used,created_at) "
                  "VALUES(?,?,?,0,0,?)", (normalize_email(email), code_hash, expires_at, _now()))


def latest_otp(email: str) -> dict | None:
    with _conn() as c:
        row = c.execute(
            "SELECT * FROM email_otp_codes WHERE email=? AND used=0 ORDER BY id DESC LIMIT 1",
            (normalize_email(email),)).fetchone()
    return dict(row) if row else None


def recent_otp_created_within(email: str, since_iso: str) -> bool:
    with _conn() as c:
        row = c.execute(
            "SELECT 1 FROM email_otp_codes WHERE email=? AND created_at>=? LIMIT 1",
            (normalize_email(email), since_iso)).fetchone()
    return bool(row)


def bump_otp_attempts(otp_id: int) -> int:
    with _conn() as c:
        c.execute("UPDATE email_otp_codes SET attempts=attempts+1 WHERE id=?", (otp_id,))
        row = c.execute("SELECT attempts FROM email_otp_codes WHERE id=?", (otp_id,)).fetchone()
    return int(row["attempts"]) if row else 0


def mark_otp_used(otp_id: int) -> None:
    with _conn() as c:
        c.execute("UPDATE email_otp_codes SET used=1 WHERE id=?", (otp_id,))


# ---------------- 支付订单（M2） ----------------

def create_payment_order(order_id: str, user_id: str, pack_id: str, provider: str,
                         credits: int, amount_cents: int, currency: str = "usd",
                         checkout_url: str = "") -> dict:
    with _conn() as c:
        c.execute(
            "INSERT INTO payment_orders(order_id,user_id,pack_id,provider,credits,amount_cents,"
            "currency,status,checkout_url,created_at) VALUES(?,?,?,?,?,?,?, 'pending', ?,?)",
            (order_id, user_id, pack_id, provider, int(credits), int(amount_cents),
             currency, checkout_url, _now()))
    return get_payment_order(order_id) or {}


def get_payment_order(order_id: str) -> dict | None:
    with _conn() as c:
        row = c.execute("SELECT * FROM payment_orders WHERE order_id=?",
                        (order_id,)).fetchone()
    return dict(row) if row else None


def set_order_checkout(order_id: str, checkout_url: str) -> None:
    with _conn() as c:
        c.execute("UPDATE payment_orders SET checkout_url=? WHERE order_id=?",
                  (checkout_url, order_id))


def mark_order_paid(order_id: str, provider_payload: dict | None = None) -> tuple[dict | None, bool]:
    """幂等地把订单标记为 paid；返回 (订单, 是否本次首次标记)。"""
    payload_json = json.dumps(provider_payload, ensure_ascii=False) if provider_payload else None
    with _conn() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM payment_orders WHERE order_id=?", (order_id,)).fetchone()
        if not row:
            c.rollback()
            return None, False
        if row["status"] == "paid":
            c.rollback()
            return dict(row), False
        c.execute("UPDATE payment_orders SET status='paid', paid_at=?, provider_payload=? "
                  "WHERE order_id=?", (_now(), payload_json, order_id))
        c.commit()
    return get_payment_order(order_id), True


# ---------------- 每日一签缓存（M2） ----------------

def get_daily_oracle(user_id: str, day: str) -> dict | None:
    with _conn() as c:
        row = c.execute("SELECT payload, created_at FROM daily_oracle_logs "
                        "WHERE user_id=? AND day=?", (user_id, day)).fetchone()
    if not row:
        return None
    data = json.loads(row["payload"])
    data["created_at"] = row["created_at"]
    return data


def save_daily_oracle(user_id: str, day: str, payload: dict) -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO daily_oracle_logs(user_id,day,payload,created_at) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id,day) DO NOTHING",
            (user_id, day, json.dumps(payload, ensure_ascii=False), _now()))


def list_daily_oracle_days(user_id: str, limit: int = 400) -> list[str]:
    with _conn() as c:
        rows = c.execute(
            "SELECT day FROM daily_oracle_logs WHERE user_id=? ORDER BY day DESC LIMIT ?",
            (user_id, limit)).fetchall()
    return [r["day"] for r in rows]


# ---------------- GDPR：导出与删档（M2） ----------------

def export_user_data(user_id: str) -> dict:
    """导出该用户全部可携带数据（档案/会话/分身/钱包流水/订单）。"""
    with _conn() as c:
        user = c.execute("SELECT user_id,username,email,created_at,last_login FROM users "
                         "WHERE user_id=?", (user_id,)).fetchone()
        profile = c.execute("SELECT data, updated_at FROM profiles WHERE user_id=?",
                            (user_id,)).fetchone()
        sessions = c.execute("SELECT * FROM sessions WHERE user_id=? ORDER BY created_at",
                             (user_id,)).fetchall()
        avatar_profile = c.execute("SELECT * FROM avatar_profiles WHERE profile_id=?",
                                   (user_id,)).fetchone()
        avatar_events = c.execute("SELECT * FROM avatar_events WHERE profile_id=? ORDER BY id",
                                  (user_id,)).fetchall()
        avatar_runs = c.execute("SELECT * FROM avatar_runs WHERE profile_id=? ORDER BY created_at",
                                (user_id,)).fetchall()
        wallet = c.execute("SELECT balance,updated_at FROM user_wallets WHERE user_id=?",
                           (user_id,)).fetchone()
        ledger = c.execute("SELECT delta,action,ref_id,note,balance_after,created_at "
                           "FROM credit_ledger WHERE user_id=? ORDER BY id", (user_id,)).fetchall()
        orders = c.execute("SELECT order_id,pack_id,provider,credits,amount_cents,currency,"
                           "status,created_at,paid_at FROM payment_orders WHERE user_id=? "
                           "ORDER BY created_at", (user_id,)).fetchall()

    def _json_row(row) -> dict:
        d = dict(row)
        for key in ("data", "school_ids", "direction", "progress", "timeline", "payload"):
            if key in d and isinstance(d[key], str) and d[key]:
                try:
                    d[key] = json.loads(d[key])
                except Exception:
                    pass
        return d

    return {
        "user": dict(user) if user else None,
        "profile": _json_row(profile) if profile else None,
        "sessions": [_json_row(r) for r in sessions],
        "avatar_profile": _json_row(avatar_profile) if avatar_profile else None,
        "avatar_events": [_json_row(r) for r in avatar_events],
        "avatar_runs": [_json_row(r) for r in avatar_runs],
        "wallet": dict(wallet) if wallet else {"balance": 0},
        "ledger": [dict(r) for r in ledger],
        "orders": [dict(r) for r in orders],
    }


def delete_user_account(user_id: str) -> None:
    """彻底删除该用户全部记录（GDPR 被遗忘权）。"""
    with _conn() as c:
        email_row = c.execute("SELECT email FROM users WHERE user_id=?", (user_id,)).fetchone()
        email = email_row["email"] if email_row else None
        c.execute("DELETE FROM chat_messages WHERE session_id IN "
                  "(SELECT session_id FROM sessions WHERE user_id=?)", (user_id,))
        c.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM profiles WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM avatar_events WHERE profile_id=?", (user_id,))
        c.execute("DELETE FROM avatar_runs WHERE profile_id=?", (user_id,))
        c.execute("DELETE FROM avatar_profiles WHERE profile_id=?", (user_id,))
        c.execute("DELETE FROM daily_oracle_logs WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM credit_ledger WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM credit_reservations WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM payment_orders WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM user_wallets WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM auth_sessions WHERE user_id=?", (user_id,))
        if email:
            c.execute("DELETE FROM email_otp_codes WHERE email=?", (email,))
        c.execute("DELETE FROM users WHERE user_id=?", (user_id,))
