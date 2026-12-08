"""支付适配器：Stripe Checkout / Creem / 受控 Mock，以及严格 HMAC Webhook 验签。

所有密钥只从环境变量读取，绝不硬编码：
- STRIPE_SECRET_KEY / STRIPE_WEBHOOK_SECRET
- CREEM_API_KEY / CREEM_API_BASE / CREEM_PRODUCT_MAP / CREEM_WEBHOOK_SECRET
- MYSTIC_PAYMENT_MOCK=1 启用站内模拟支付（仅测试/本地）
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from abc import ABC, abstractmethod

DEFAULT_PUBLIC_BASE = "http://127.0.0.1:8420"


def _public_base() -> str:
    return os.getenv("MYSTIC_PUBLIC_BASE_URL", DEFAULT_PUBLIC_BASE).rstrip("/")


def _env_truthy(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def mock_enabled() -> bool:
    return _env_truthy("MYSTIC_PAYMENT_MOCK")


class PaymentProvider(ABC):
    """支付通道抽象：只负责把订单变成可跳转的 Checkout URL。"""

    name: str = "abstract"

    @abstractmethod
    def create_checkout(self, order: dict, pack: dict) -> str:
        """创建支付会话并返回 checkout_url。"""


class StripeProvider(PaymentProvider):
    name = "stripe"

    def create_checkout(self, order: dict, pack: dict) -> str:
        import httpx

        secret = os.getenv("STRIPE_SECRET_KEY", "").strip()
        if not secret:
            raise RuntimeError("STRIPE_SECRET_KEY 未配置")
        base = os.getenv("STRIPE_API_BASE", "https://api.stripe.com").rstrip("/")
        currency = os.getenv("MYSTIC_CURRENCY", "usd").lower()
        price = f"${pack['amount_cents'] / 100:.2f}"
        data = {
            "mode": "payment",
            "success_url": f"{_public_base()}/pricing?paid=1&order_id={order['order_id']}",
            "cancel_url": f"{_public_base()}/pricing?canceled=1",
            "client_reference_id": order["order_id"],
            "line_items[0][quantity]": "1",
            "line_items[0][price_data][currency]": currency,
            "line_items[0][price_data][unit_amount]": str(pack["amount_cents"]),
            "line_items[0][price_data][product_data][name]":
                f"Mystic Council {pack['name_en']} - {pack['credits']} Credits",
            "line_items[0][price_data][product_data][description]":
                "One-time Credits pack. No subscription, no auto-renewal.",
            "metadata[order_id]": order["order_id"],
            "metadata[user_id]": order["user_id"],
            "metadata[pack_id]": pack["id"],
            "payment_intent_data[statement_descriptor]": "MYSTIC COUNCIL",
        }
        resp = httpx.post(f"{base}/v1/checkout/sessions", data=data,
                          headers={"Authorization": f"Bearer {secret}"}, timeout=20)
        resp.raise_for_status()
        body = resp.json()
        url = body.get("url")
        if not url:
            raise RuntimeError("Stripe 未返回 checkout url")
        # 便于运营核对；金额以本地价目表为准
        order["_price_label"] = price
        return url


class CreemProvider(PaymentProvider):
    name = "creem"

    @staticmethod
    def _product_map() -> dict:
        raw = os.getenv("CREEM_PRODUCT_MAP", "").strip()
        if not raw:
            return {}
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("CREEM_PRODUCT_MAP 不是合法 JSON") from exc
        return data if isinstance(data, dict) else {}

    def create_checkout(self, order: dict, pack: dict) -> str:
        import httpx

        api_key = os.getenv("CREEM_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("CREEM_API_KEY 未配置")
        product_id = self._product_map().get(pack["id"], "")
        if not product_id:
            raise RuntimeError(f"CREEM_PRODUCT_MAP 缺少套餐 {pack['id']}")
        base = os.getenv("CREEM_API_BASE", "https://api.creem.io").rstrip("/")
        payload = {
            "product_id": product_id,
            "request_id": order["order_id"],
            "success_url": f"{_public_base()}/pricing?paid=1&order_id={order['order_id']}",
            "metadata": {
                "order_id": order["order_id"],
                "user_id": order["user_id"],
                "pack_id": pack["id"],
            },
        }
        resp = httpx.post(f"{base}/v1/checkouts", json=payload,
                          headers={"x-api-key": api_key}, timeout=20)
        resp.raise_for_status()
        body = resp.json()
        url = body.get("checkout_url") or body.get("url")
        if not url:
            raise RuntimeError("Creem 未返回 checkout url")
        return url


class MockProvider(PaymentProvider):
    """受控模拟支付：仅在 MYSTIC_PAYMENT_MOCK=1 时允许实例化。"""

    name = "mock"

    def __init__(self) -> None:
        if not mock_enabled():
            raise RuntimeError("MYSTIC_PAYMENT_MOCK 未开启")

    def create_checkout(self, order: dict, pack: dict) -> str:
        return f"/pricing?mock_order={order['order_id']}"


def get_provider(name: str) -> PaymentProvider:
    key = (name or "").strip().lower()
    if key == "stripe":
        return StripeProvider()
    if key == "creem":
        return CreemProvider()
    if key == "mock":
        return MockProvider()
    raise ValueError(f"未知支付通道: {name}")


# ---------------- Webhook 验签 ----------------

def verify_stripe_signature(payload: bytes, sig_header: str, secret: str,
                            tolerance_sec: int = 300) -> bool:
    """Stripe 标准签名：`t=<unix>,v1=<hmac_sha256(secret, "t.payload")>`。

    容忍 300s 时钟偏差；多签名时任一命中即通过；全部使用常量时间比对。
    """
    if not payload or not sig_header or not secret:
        return False
    timestamp: int | None = None
    signatures: list[str] = []
    for item in sig_header.split(","):
        key, _, value = item.strip().partition("=")
        if key == "t":
            try:
                timestamp = int(value)
            except ValueError:
                return False
        elif key == "v1":
            signatures.append(value)
    if timestamp is None or not signatures:
        return False
    if tolerance_sec >= 0 and abs(time.time() - timestamp) > tolerance_sec:
        return False
    signed_payload = f"{timestamp}.".encode("utf-8") + payload
    expected = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, sig) for sig in signatures)


def verify_creem_signature(payload: bytes, sig_header: str, secret: str) -> bool:
    """Creem Webhook：对原始请求体做 HMAC-SHA256（兼容 `sha256=` 前缀）。"""
    if not payload or not sig_header or not secret:
        return False
    provided = sig_header.strip()
    if "=" in provided and not provided.lower().startswith("sha256="):
        # 形如 `t=...,v1=...` 的兼容形态
        parts = []
        for item in provided.split(","):
            key, _, value = item.strip().partition("=")
            if key.lower() in ("v1", "sha256", "signature"):
                parts.append(value)
        provided = parts[0] if parts else provided
    elif provided.lower().startswith("sha256="):
        provided = provided.split("=", 1)[1].strip()
    expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, provided.lower())


def stripe_event_order_id(payload: dict) -> str:
    """从 Stripe 事件中提取本地订单号。"""
    obj = ((payload.get("data") or {}).get("object") or {})
    metadata = obj.get("metadata") or {}
    return str(metadata.get("order_id") or obj.get("client_reference_id") or "").strip()


def creem_event_order_id(payload: dict) -> str:
    """从 Creem 事件中提取本地订单号（兼容 metadata/object 多形态）。"""
    candidates: list = []
    obj = payload.get("object")
    if isinstance(obj, dict):
        metadata = obj.get("metadata") or {}
        candidates += [metadata.get("order_id"), obj.get("order_id"), obj.get("request_id")]
    data = payload.get("data")
    if isinstance(data, dict):
        inner = data.get("object") if isinstance(data.get("object"), dict) else data
        metadata = inner.get("metadata") or {}
        candidates += [metadata.get("order_id"), inner.get("order_id"),
                       inner.get("request_id")]
    candidates += [payload.get("order_id"), payload.get("request_id")]
    for value in candidates:
        if value:
            return str(value).strip()
    return ""
