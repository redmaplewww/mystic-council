"""轻量内存滑动窗口限流器（M2）：OTP 请求、支付下单等敏感接口使用。

- 以进程内 dict 记录时间戳，单机部署足够；多实例部署时应换成 Redis
- `MYSTIC_RATE_LIMIT_DISABLED=1` 可整体关闭（测试/本地调试）
- 每个限流器可用环境变量覆盖阈值，例如 `MYSTIC_OTP_RATE_LIMIT=5`
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque


def _disabled() -> bool:
    return os.getenv("MYSTIC_RATE_LIMIT_DISABLED", "").strip().lower() in {"1", "true", "yes", "on"}


class SlidingWindowLimiter:
    """按 key（IP / user_id / email）统计窗口内命中次数。"""

    def __init__(self, name: str, limit: int, window_sec: float):
        self.name = name
        self.default_limit = max(1, int(limit))
        self.window_sec = float(window_sec)
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _limit(self) -> int:
        raw = os.getenv(f"MYSTIC_{self.name.upper()}_RATE_LIMIT", "").strip()
        if raw:
            try:
                return max(1, int(raw))
            except ValueError:
                pass
        return self.default_limit

    def allow(self, key: str) -> bool:
        """记录一次命中；超限返回 False。"""
        if _disabled():
            return True
        now = time.monotonic()
        limit = self._limit()
        with self._lock:
            bucket = self._hits.setdefault(key or "anonymous", deque())
            cutoff = now - self.window_sec
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)


# 共享实例（阈值可用环境变量按需放大/缩小）
otp_request_limiter = SlidingWindowLimiter("otp_request", 5, 60)
checkout_limiter = SlidingWindowLimiter("checkout", 10, 60)


def client_ip(request) -> str:
    """取真实客户端 IP：优先 X-Forwarded-For 第一段（仅用于限流，不用于鉴权）。"""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip() or "unknown"
    if request.client and request.client.host:
        return request.client.host
    return "unknown"
