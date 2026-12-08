"""账号系统：注册 / 登录 / 登出 / 当前用户 / Email OTP 无密码登录 / GDPR。

- 密码：PBKDF2-SHA256（20 万轮）+ 随机盐，仅存哈希
- 登录态：服务端 token（30 天），HttpOnly Cookie `mc_session`；同时支持 Bearer token
- 多用户隔离：所有业务数据按 user_id 归属（首个注册账号自动继承旧的 local 数据）
- 公网模式：`MYSTIC_LOCAL_MODE=false` 时禁用本机免登接口
- Email OTP：6 位数字验证码，10 分钟有效，单码最多错 5 次；`MYSTIC_OTP_DEV_ECHO=1`
  时才在响应中返回 dev_code（默认与公网模式绝不返回明文验证码）
"""

from __future__ import annotations

import hashlib
import logging
import os
import secrets
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..billing import credits as wallet
from . import memory_store
from .rate_limit import client_ip, otp_request_limiter

router = APIRouter(prefix="/api/auth", tags=["auth"])
COOKIE_NAME = "mc_session"
SESSION_DAYS = 30
OTP_TTL_SECONDS = 600
OTP_MAX_ATTEMPTS = 5
OTP_COOLDOWN_SECONDS = 60

logger = logging.getLogger("mystic.auth")


class Credentials(BaseModel):
    username: str = Field(min_length=2, max_length=32)
    password: str = Field(min_length=6, max_length=128)


class OtpRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    locale: str = "zh"


class OtpVerify(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    code: str = Field(min_length=4, max_length=12)


def _token_from(request: Request) -> Optional[str]:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        return token
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:].strip() or None
    return None


def current_user(request: Request) -> dict:
    """FastAPI 依赖：必须登录，否则 401。"""
    token = _token_from(request)
    if not token:
        raise HTTPException(401, "未登录")
    user = memory_store.get_user_by_token(token)
    if not user:
        raise HTTPException(401, "登录已过期，请重新登录")
    return user


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(COOKIE_NAME, token, max_age=SESSION_DAYS * 86400,
                        httponly=True, samesite="lax", path="/")


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


# ---------------- 公网模式 / Email OTP 辅助 ----------------

def local_mode_enabled() -> bool:
    """`MYSTIC_LOCAL_MODE` 默认 true；公网部署必须显式设为 false。"""
    return os.getenv("MYSTIC_LOCAL_MODE", "true").strip().lower() not in {
        "0", "false", "no", "off"}


def _otp_dev_echo() -> bool:
    return os.getenv("MYSTIC_OTP_DEV_ECHO", "").strip() == "1"


def _mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    if len(local) <= 2:
        masked = local[:1] + "*"
    else:
        masked = local[:2] + "***"
    return f"{masked}@{domain}" if domain else masked


def _hash_otp(email: str, code: str) -> str:
    return hashlib.sha256(f"{email}:{code}".encode("utf-8")).hexdigest()


def send_otp_email(email: str, code: str, locale: str = "zh") -> None:
    """发信：配置 RESEND_API_KEY 时走 Resend HTTP API，否则脱敏日志。"""
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    subject = ("Your Mystic Council verification code" if locale == "en"
               else "玄学议会登录验证码")
    text = (f"Your Mystic Council verification code is {code}. "
            f"It expires in 10 minutes." if locale == "en"
            else f"你的玄学议会登录验证码是 {code}，10 分钟内有效。请勿转发给他人。")
    if not api_key:
        logger.info("OTP for %s: %s (Resend 未配置，仅日志)", _mask_email(email),
                    "******" if not _otp_dev_echo() else code)
        return
    try:
        import httpx

        sender = os.getenv("RESEND_FROM_EMAIL", "Mystic Council <onboarding@resend.dev>")
        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"from": sender, "to": [email], "subject": subject, "text": text},
            timeout=15,
        )
        resp.raise_for_status()
    except Exception as exc:  # 发信失败不泄露明文，也不阻断请求（用户可重试）
        logger.warning("OTP 邮件发送失败 %s: %s", _mask_email(email), type(exc).__name__)


@router.get("/providers")
async def providers():
    """前端据此决定展示哪些登录方式（公网模式隐藏本机免登入口）。"""
    return {
        "local_mode": local_mode_enabled(),
        "email_otp": True,
        "google_oauth": bool(os.getenv("GOOGLE_CLIENT_ID", "").strip()),
    }


@router.post("/register")
async def register(body: Credentials, response: Response):
    try:
        user = memory_store.create_user(body.username, body.password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    wallet.ensure_welcome_credits(user["user_id"])
    token = memory_store.create_auth_session(user["user_id"], days=SESSION_DAYS)
    _set_cookie(response, token)
    return {"user": user, "wallet": wallet.get_wallet(user["user_id"])}


@router.post("/local")
async def local_session(request: Request, response: Response):
    """打开本地工作区，自动恢复档案与 HTTP/WebSocket 使用的会话。"""
    if not local_mode_enabled():
        raise HTTPException(403, "公网模式已禁用本机免登，请使用邮箱验证码登录")
    loopback = {"127.0.0.1", "::1"}
    origin = request.headers.get("origin")
    if (
        request.client is None
        or request.client.host not in loopback
        or request.url.hostname not in loopback | {"localhost"}
        or any(header in request.headers for header in ("forwarded", "x-forwarded-for", "x-forwarded-host"))
        or (origin is not None and origin != str(request.base_url).rstrip("/"))
    ):
        raise HTTPException(403, "请在本机浏览器打开本地工作区")
    token = _token_from(request)
    user = memory_store.get_user_by_token(token) if token else None
    if user:
        return {"user": user, "wallet": wallet.get_wallet(user["user_id"])}
    user = memory_store.get_local_user()
    wallet.ensure_welcome_credits(user["user_id"])
    token = memory_store.create_auth_session(user["user_id"], days=SESSION_DAYS)
    _set_cookie(response, token)
    return {"user": user, "wallet": wallet.get_wallet(user["user_id"])}


@router.post("/login")
async def login(body: Credentials, response: Response):
    user = memory_store.verify_user(body.username, body.password)
    if not user:
        raise HTTPException(401, "用户名或密码错误")
    token = memory_store.create_auth_session(user["user_id"], days=SESSION_DAYS)
    _set_cookie(response, token)
    return {"user": user, "wallet": wallet.get_wallet(user["user_id"])}


@router.post("/logout")
async def logout(request: Request, response: Response):
    token = _token_from(request)
    if token:
        memory_store.delete_auth_session(token)
    _clear_cookie(response)
    return {"ok": True}


@router.get("/me")
async def me(user: dict = Depends(current_user)):
    return {"user": user, "wallet": wallet.get_wallet(user["user_id"])}


# ---------------- Email OTP 无密码登录 ----------------

@router.post("/otp/request")
async def otp_request(body: OtpRequest, request: Request):
    email = memory_store.normalize_email(body.email)
    if not memory_store.EMAIL_RE.match(email):
        raise HTTPException(400, "邮箱格式不正确")
    if not otp_request_limiter.allow(f"{client_ip(request)}:{email}"):
        raise HTTPException(429, "请求过于频繁，请稍后再试")

    now = datetime.now()
    since = (now - timedelta(seconds=OTP_COOLDOWN_SECONDS)).isoformat(timespec="seconds")
    if memory_store.recent_otp_created_within(email, since):
        raise HTTPException(429, "验证码发送过于频繁，请 60 秒后再试")

    code = f"{secrets.randbelow(1_000_000):06d}"
    expires_at = (now + timedelta(seconds=OTP_TTL_SECONDS)).isoformat(timespec="seconds")
    memory_store.create_otp_code(email, _hash_otp(email, code), expires_at)
    send_otp_email(email, code, body.locale if body.locale in ("zh", "en") else "zh")

    payload = {"ok": True, "expires_in": OTP_TTL_SECONDS}
    if _otp_dev_echo():
        payload["dev_code"] = code
    return payload


@router.post("/otp/verify")
async def otp_verify(body: OtpVerify, response: Response):
    email = memory_store.normalize_email(body.email)
    if not memory_store.EMAIL_RE.match(email):
        raise HTTPException(400, "邮箱格式不正确")
    code = (body.code or "").strip()

    record = memory_store.latest_otp(email)
    if not record:
        raise HTTPException(400, "验证码不存在或已失效，请重新获取")
    if record["expires_at"] < datetime.now().isoformat(timespec="seconds"):
        raise HTTPException(400, "验证码已过期，请重新获取")
    if int(record["attempts"]) >= OTP_MAX_ATTEMPTS:
        raise HTTPException(429, "验证码错误次数过多，该验证码已锁定，请重新获取")

    if not secrets.compare_digest(record["code_hash"], _hash_otp(email, code)):
        attempts = memory_store.bump_otp_attempts(record["id"])
        if attempts >= OTP_MAX_ATTEMPTS:
            raise HTTPException(429, "验证码错误次数过多，该验证码已锁定，请重新获取")
        raise HTTPException(400, f"验证码不正确，还可尝试 {OTP_MAX_ATTEMPTS - attempts} 次")

    memory_store.mark_otp_used(record["id"])
    user = memory_store.find_or_create_email_user(email)
    wallet.ensure_welcome_credits(user["user_id"])
    token = memory_store.create_auth_session(user["user_id"], days=SESSION_DAYS)
    _set_cookie(response, token)
    return {"user": user, "wallet": wallet.get_wallet(user["user_id"])}


# ---------------- GDPR：导出与删档 ----------------

@router.get("/export")
async def export_account(user: dict = Depends(current_user)):
    return memory_store.export_user_data(user["user_id"])


@router.delete("/account")
async def delete_account(response: Response, user: dict = Depends(current_user)):
    memory_store.delete_user_account(user["user_id"])
    _clear_cookie(response)
    return {"ok": True, "deleted": True}
