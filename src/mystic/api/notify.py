"""推演完成邮件通知（Resend 抽象，M3）。

安全约束：
- 未配置 ``RESEND_API_KEY`` 时只记录**脱敏**日志，绝不抛异常、绝不阻塞主流程；
- 仅当用户已绑定邮箱且主动开启完成通知（``avatar_events`` 中 kind=notify_pref）时才发送；
- 发送失败同样只记日志，调用方无需感知。
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger("mystic.notify")


def _mask_email(email: str) -> str:
    local, _, domain = (email or "").partition("@")
    masked = local[:1] + "*" if len(local) <= 2 else local[:2] + "***"
    return f"{masked}@{domain}" if domain else masked


def _public_base_url() -> str:
    base = os.getenv("MYSTIC_PUBLIC_BASE_URL", "").strip().rstrip("/")
    return base or "https://mystic-council.app"


def send_run_complete_email(email: str, run_id: str, title: str,
                            locale: str = "zh") -> bool:
    """发送推演完成通知；返回是否真正投递成功（失败/未配置均为 False）。"""
    email = (email or "").strip()
    if not email:
        return False
    locale = locale if locale in ("zh", "en") else "zh"
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    link = f"{_public_base_url()}/app/twin#journey"
    if locale == "en":
        subject = "Your Digital Twin simulation is ready"
        text = (
            f"Your simulation “{title}” has finished.\n"
            f"Open the life track to review every year: {link}\n"
            "You are receiving this because you enabled completion notifications."
        )
    else:
        subject = "你的赛博分身推演已完成"
        text = (
            f"你的推演「{title}」已完成。\n"
            f"打开人生轨迹查看逐年记录：{link}\n"
            "你收到这封邮件，是因为你开启了推演完成通知。"
        )
    if not api_key:
        logger.info("推演完成邮件跳过（Resend 未配置）：%s run=%s",
                    _mask_email(email), run_id)
        return False
    try:
        import httpx

        sender = os.getenv("RESEND_FROM_EMAIL",
                           "Mystic Council <onboarding@resend.dev>")
        response = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"from": sender, "to": [email], "subject": subject, "text": text},
            timeout=15,
        )
        response.raise_for_status()
        return True
    except Exception as exc:  # 发信失败只记日志，绝不阻断推演主流程
        logger.warning("推演完成邮件发送失败 %s run=%s: %s",
                       _mask_email(email), run_id, type(exc).__name__)
        return False


def notify_run_complete(profile_id: str, run_id: str, title: str,
                        locale: str = "zh") -> bool:
    """按用户偏好与绑定邮箱安全触发完成通知；任何异常都被吞掉。"""
    try:
        from . import memory_store

        if not memory_store.get_notify_preference(profile_id):
            return False
        email = memory_store.get_user_email(profile_id)
        if not email:
            return False
        return send_run_complete_email(email, run_id, title, locale)
    except Exception as exc:  # 通知属于旁路能力，失败不影响主流程
        logger.warning("推演完成通知流程异常 run=%s: %s", run_id,
                       type(exc).__name__)
        return False
