"""Credits 钱包与流水账本：基于 SQLite `BEGIN IMMEDIATE` 的原子预占/核销/回退。

- 单一真相源：余额永远来自 user_wallets，任何变动都写 credit_ledger
- 幂等：`grant_credits` 以 (user_id, action, ref_id) 唯一约束去重；
  `refund_reservation` 对同一 ref_id 重复调用只退一次
- 预占：先扣款并登记 credit_reservations；成功 commit，失败 refund
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime

from ..api import memory_store
from .catalog import ACTION_COSTS, recommend_pack

WELCOME_CREDITS = 30

# 跨线程串行化写事务（BEGIN IMMEDIATE 已负责跨进程/连接互斥）
_TX_LOCK = threading.Lock()


class InsufficientCreditsError(Exception):
    """余额不足：携带缺口与推荐套餐，供 402 响应直接使用。"""

    def __init__(self, required: int, balance: int, recommended_pack: str | None = None):
        self.required = int(required)
        self.balance = int(balance)
        missing = max(0, self.required - self.balance)
        self.recommended_pack = recommended_pack or recommend_pack(missing)
        super().__init__(f"Credits 不足：需要 {self.required}，当前 {self.balance}")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _open_tx():
    c = memory_store._conn()
    c.execute("BEGIN IMMEDIATE")
    return c


def _close(c: sqlite3.Connection, commit: bool) -> None:
    try:
        if commit:
            c.commit()
        else:
            c.rollback()
    finally:
        c.close()


def _wallet_balance(c: sqlite3.Connection, user_id: str) -> int:
    row = c.execute("SELECT balance FROM user_wallets WHERE user_id=?", (user_id,)).fetchone()
    return int(row["balance"]) if row else 0


def _ensure_wallet(c: sqlite3.Connection, user_id: str) -> None:
    c.execute("INSERT OR IGNORE INTO user_wallets(user_id,balance,updated_at) VALUES(?,0,?)",
              (user_id, _now()))


def ensure_welcome_credits(user_id: str) -> int:
    """幂等发放 30 点新手欢迎礼；返回当前余额。"""
    with _TX_LOCK:
        c = _open_tx()
        try:
            _ensure_wallet(c, user_id)
            exists = c.execute(
                "SELECT 1 FROM credit_ledger WHERE user_id=? AND action='welcome_bonus'",
                (user_id,)).fetchone()
            if exists:
                balance = _wallet_balance(c, user_id)
                _close(c, commit=False)
                return balance
            balance = _wallet_balance(c, user_id) + WELCOME_CREDITS
            c.execute("UPDATE user_wallets SET balance=?, updated_at=? WHERE user_id=?",
                      (balance, _now(), user_id))
            c.execute(
                "INSERT INTO credit_ledger(user_id,delta,action,ref_id,note,balance_after,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (user_id, WELCOME_CREDITS, "welcome_bonus", "welcome",
                 "新手欢迎礼 / Welcome bonus", balance, _now()))
            _close(c, commit=True)
            return balance
        except Exception:
            _close(c, commit=False)
            raise


def get_wallet(user_id: str) -> dict:
    """余额 + 近期流水 + 近期订单。"""
    with memory_store._conn() as c:
        row = c.execute("SELECT balance,updated_at FROM user_wallets WHERE user_id=?",
                        (user_id,)).fetchone()
        balance = int(row["balance"]) if row else 0
        ledger_rows = c.execute(
            "SELECT delta,action,ref_id,note,balance_after,created_at FROM credit_ledger "
            "WHERE user_id=? ORDER BY id DESC LIMIT 20", (user_id,)).fetchall()
        order_rows = c.execute(
            "SELECT order_id,pack_id,provider,credits,amount_cents,currency,status,"
            "created_at,paid_at FROM payment_orders WHERE user_id=? "
            "ORDER BY created_at DESC, rowid DESC LIMIT 20", (user_id,)).fetchall()
    return {
        "balance": balance,
        "recent_ledger": [dict(r) for r in ledger_rows],
        "recent_orders": [dict(r) for r in order_rows],
    }


def grant_credits(user_id: str, credits: int, action: str, ref_id: str,
                  note: str = "") -> int:
    """幂等加分：同一 (user_id, action, ref_id) 重放不再重复入账。"""
    amount = int(credits)
    if amount <= 0:
        return get_wallet(user_id)["balance"]
    with _TX_LOCK:
        c = _open_tx()
        try:
            _ensure_wallet(c, user_id)
            exists = c.execute(
                "SELECT 1 FROM credit_ledger WHERE user_id=? AND action=? AND ref_id=?",
                (user_id, action, ref_id)).fetchone()
            if exists:
                balance = _wallet_balance(c, user_id)
                _close(c, commit=False)
                return balance
            balance = _wallet_balance(c, user_id) + amount
            c.execute("UPDATE user_wallets SET balance=?, updated_at=? WHERE user_id=?",
                      (balance, _now(), user_id))
            c.execute(
                "INSERT INTO credit_ledger(user_id,delta,action,ref_id,note,balance_after,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (user_id, amount, action, ref_id, note, balance, _now()))
            _close(c, commit=True)
            return balance
        except Exception:
            _close(c, commit=False)
            raise


def reserve_credits(user_id: str, action: str, amount: int, ref_id: str) -> int:
    """原子预占：校验余额并扣减，登记 pending 预占；余额不足抛异常。"""
    charge = int(amount)
    with _TX_LOCK:
        c = _open_tx()
        try:
            _ensure_wallet(c, user_id)
            existing = c.execute("SELECT status FROM credit_reservations WHERE ref_id=?",
                                 (ref_id,)).fetchone()
            if existing:
                balance = _wallet_balance(c, user_id)
                _close(c, commit=False)
                return balance
            if charge > 0:
                balance = _wallet_balance(c, user_id)
                if balance < charge:
                    _close(c, commit=False)
                    raise InsufficientCreditsError(charge, balance)
                new_balance = balance - charge
                c.execute("UPDATE user_wallets SET balance=?, updated_at=? WHERE user_id=?",
                          (new_balance, _now(), user_id))
                c.execute(
                    "INSERT INTO credit_ledger(user_id,delta,action,ref_id,note,balance_after,created_at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (user_id, -charge, action, ref_id, "预占 / reservation", new_balance, _now()))
            else:
                new_balance = _wallet_balance(c, user_id)
            c.execute(
                "INSERT INTO credit_reservations(ref_id,user_id,action,amount,status,created_at,updated_at) "
                "VALUES(?,?,?,?, 'pending', ?, ?)",
                (ref_id, user_id, action, charge, _now(), _now()))
            _close(c, commit=True)
            return new_balance
        except InsufficientCreditsError:
            raise
        except Exception:
            _close(c, commit=False)
            raise


def commit_reservation(user_id: str, ref_id: str) -> int:
    """确认核销（幂等）：预占款不再退回。"""
    with _TX_LOCK:
        c = _open_tx()
        try:
            row = c.execute("SELECT status FROM credit_reservations WHERE ref_id=? AND user_id=?",
                            (ref_id, user_id)).fetchone()
            if row and row["status"] == "pending":
                c.execute("UPDATE credit_reservations SET status='committed', updated_at=? "
                          "WHERE ref_id=?", (_now(), ref_id))
            balance = _wallet_balance(c, user_id)
            _close(c, commit=True)
            return balance
        except Exception:
            _close(c, commit=False)
            raise


def refund_reservation(user_id: str, ref_id: str, reason: str = "") -> int:
    """全额退回预占（幂等）：同一 ref_id 重复调用绝不双倍退款。"""
    with _TX_LOCK:
        c = _open_tx()
        try:
            row = c.execute(
                "SELECT action,amount,status FROM credit_reservations WHERE ref_id=? AND user_id=?",
                (ref_id, user_id)).fetchone()
            if not row or row["status"] == "refunded":
                balance = _wallet_balance(c, user_id)
                _close(c, commit=False)
                return balance
            amount = int(row["amount"])
            balance = _wallet_balance(c, user_id)
            if amount > 0:
                balance += amount
                c.execute("UPDATE user_wallets SET balance=?, updated_at=? WHERE user_id=?",
                          (balance, _now(), user_id))
                c.execute(
                    "INSERT OR IGNORE INTO credit_ledger(user_id,delta,action,ref_id,note,"
                    "balance_after,created_at) VALUES(?,?,?,?,?,?,?)",
                    (user_id, amount, f"refund:{row['action']}", ref_id,
                     reason or "自动回退 / auto refund", balance, _now()))
            c.execute("UPDATE credit_reservations SET status='refunded', updated_at=? "
                      "WHERE ref_id=?", (_now(), ref_id))
            _close(c, commit=True)
            return balance
        except Exception:
            _close(c, commit=False)
            raise


def action_cost(action: str) -> int:
    return int(ACTION_COSTS.get(action, 0))
