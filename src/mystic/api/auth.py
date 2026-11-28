"""账号系统：注册 / 登录 / 登出 / 当前用户。

- 密码：PBKDF2-SHA256（20 万轮）+ 随机盐，仅存哈希
- 登录态：服务端 token（30 天），HttpOnly Cookie `mc_session`；同时支持 Bearer token
- 多用户隔离：所有业务数据按 user_id 归属（首个注册账号自动继承旧的 local 数据）
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import memory_store

router = APIRouter(prefix="/api/auth", tags=["auth"])
COOKIE_NAME = "mc_session"
SESSION_DAYS = 30


class Credentials(BaseModel):
    username: str = Field(min_length=2, max_length=32)
    password: str = Field(min_length=6, max_length=128)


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


@router.post("/register")
async def register(body: Credentials, response: Response):
    try:
        user = memory_store.create_user(body.username, body.password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    token = memory_store.create_auth_session(user["user_id"], days=SESSION_DAYS)
    _set_cookie(response, token)
    return {"user": user}


@router.post("/local")
async def local_session(request: Request, response: Response):
    """打开本地工作区，自动恢复档案与 HTTP/WebSocket 使用的会话。"""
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
        return {"user": user}
    user = memory_store.get_local_user()
    token = memory_store.create_auth_session(user["user_id"], days=SESSION_DAYS)
    _set_cookie(response, token)
    return {"user": user}


@router.post("/login")
async def login(body: Credentials, response: Response):
    user = memory_store.verify_user(body.username, body.password)
    if not user:
        raise HTTPException(401, "用户名或密码错误")
    token = memory_store.create_auth_session(user["user_id"], days=SESSION_DAYS)
    _set_cookie(response, token)
    return {"user": user}


@router.post("/logout")
async def logout(request: Request, response: Response):
    token = _token_from(request)
    if token:
        memory_store.delete_auth_session(token)
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
async def me(user: dict = Depends(current_user)):
    return {"user": user}
