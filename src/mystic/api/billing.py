"""商业化 API：套餐目录 / 钱包 / Checkout / 真实 HMAC Webhook / Mock 完单 + 每日一签。

支付入账统一走 `_credit_paid_order`：先幂等标记订单 paid，再幂等 grant_credits，
因此 Webhook 重放与 Mock 重复确认都不会把余额翻倍。
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..billing import credits as wallet
from ..billing.catalog import (ACTION_COSTS, ACTION_LABELS, PACKS, council_action_for_count,
                               pack_public, recommend_pack)
from ..billing.payments import (creem_event_order_id, get_provider, mock_enabled,
                                stripe_event_order_id, verify_creem_signature,
                                verify_stripe_signature)
from . import memory_store
from .auth import current_user
from .rate_limit import checkout_limiter, client_ip

router = APIRouter(prefix="/api/billing", tags=["billing"])
daily_router = APIRouter(prefix="/api", tags=["daily-oracle"])

ORDER_PREFIX = "ord-"


# ---------------- 扣费门禁辅助（供 app/solo/avatar 复用） ----------------

def billing_enforced() -> bool:
    return os.getenv("MYSTIC_BILLING_ENFORCED", "false").strip().lower() in {
        "1", "true", "yes", "on"}


def payment_required_payload(error: wallet.InsufficientCreditsError) -> dict:
    return {
        "error_code": "INSUFFICIENT_CREDITS",
        "required": error.required,
        "balance": error.balance,
        "recommended_pack": error.recommended_pack,
    }


def payment_required_response(error: wallet.InsufficientCreditsError) -> JSONResponse:
    return JSONResponse(payment_required_payload(error), status_code=402)


def try_reserve(user_id: str, action: str, ref_id: str,
                amount: int | None = None) -> bool:
    """仅在商业化强门禁开启时预占；返回是否真的产生了预占。"""
    if not billing_enforced():
        return False
    charge = ACTION_COSTS.get(action, 0) if amount is None else int(amount)
    if charge <= 0:
        return False
    wallet.reserve_credits(user_id, action, charge, ref_id)
    return True


def try_reserve_council(user_id: str, school_count: int, ref_id: str) -> bool:
    action, amount = council_action_for_count(school_count)
    return try_reserve(user_id, action, ref_id, amount)


def settle_reservation(reserved: bool, user_id: str, ref_id: str, *, ok: bool,
                       reason: str = "") -> None:
    """按结果提交或全额回退；未预占时为空操作。"""
    if not reserved:
        return
    if ok:
        wallet.commit_reservation(user_id, ref_id)
    else:
        wallet.refund_reservation(user_id, ref_id, reason)


# ---------------- 套餐 / 钱包 ----------------

@router.get("/catalog")
async def catalog():
    return {
        "currency": os.getenv("MYSTIC_CURRENCY", "usd").lower(),
        "packs": [pack_public(p) for p in PACKS.values()],
        "actions": [
            {"id": action, "credits": cost,
             "name_zh": ACTION_LABELS.get(action, (action, action))[0],
             "name_en": ACTION_LABELS.get(action, (action, action))[1]}
            for action, cost in ACTION_COSTS.items()
        ],
        "no_subscription": True,
        "mock_enabled": mock_enabled(),
    }


@router.get("/wallet")
async def get_wallet(user: dict = Depends(current_user)):
    wallet_data = wallet.get_wallet(user["user_id"])
    wallet_data["user_id"] = user["user_id"]
    return wallet_data


# ---------------- 下单 ----------------

class CheckoutBody(BaseModel):
    pack_id: str = Field(min_length=2, max_length=32)
    provider: str = Field(default="stripe", max_length=16)


@router.post("/checkout")
async def checkout(body: CheckoutBody, request: Request, user: dict = Depends(current_user)):
    pack = PACKS.get(body.pack_id)
    if not pack:
        raise HTTPException(400, f"未知套餐: {body.pack_id}")
    if not checkout_limiter.allow(f"{client_ip(request)}:{user['user_id']}"):
        raise HTTPException(429, "下单过于频繁，请稍后再试")

    provider_name = (body.provider or "stripe").strip().lower()
    if provider_name == "mock" and not mock_enabled():
        raise HTTPException(403, "Mock 支付未开启")
    try:
        provider = get_provider(provider_name)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc))

    order_id = ORDER_PREFIX + os.urandom(8).hex()
    order = memory_store.create_payment_order(
        order_id, user["user_id"], pack["id"], provider_name,
        pack["credits"], pack["amount_cents"],
        os.getenv("MYSTIC_CURRENCY", "usd").lower())
    try:
        checkout_url = provider.create_checkout(order, pack)
    except Exception as exc:
        memory_store.set_order_checkout(order_id, "")
        raise HTTPException(502, f"支付通道不可用：{type(exc).__name__}: {exc}")
    memory_store.set_order_checkout(order_id, checkout_url)
    return {
        "order_id": order_id,
        "pack_id": pack["id"],
        "credits": pack["credits"],
        "amount_cents": pack["amount_cents"],
        "provider": provider_name,
        "checkout_url": checkout_url,
        "mock": provider_name == "mock",
    }


# ---------------- Webhook（真实 HMAC 验签 + 重放幂等） ----------------

def _credit_paid_order(order: dict, event: dict) -> int:
    """统一入账：幂等标记 + 幂等 grant；返回入账后余额。"""
    memory_store.mark_order_paid(order["order_id"], event)
    return wallet.grant_credits(
        order["user_id"], int(order["credits"]),
        f"purchase:{order['pack_id']}", order["order_id"],
        note=f"支付入账 / purchase via {order['provider']}")


@router.post("/webhook/stripe")
async def stripe_webhook(request: Request):
    payload = await request.body()
    signature = request.headers.get("stripe-signature", "")
    secret = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
    if not verify_stripe_signature(payload, signature, secret):
        return JSONResponse({"error": "invalid signature"}, status_code=400)
    try:
        event = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse({"error": "invalid payload"}, status_code=400)
    if event.get("type") != "checkout.session.completed":
        return {"ok": True, "ignored": event.get("type")}
    order_id = stripe_event_order_id(event)
    order = memory_store.get_payment_order(order_id) if order_id else None
    if not order:
        return JSONResponse({"error": "order not found"}, status_code=404)
    balance = _credit_paid_order(order, event)
    return {"ok": True, "order_id": order_id, "balance": balance}


@router.post("/webhook/creem")
async def creem_webhook(request: Request):
    payload = await request.body()
    signature = (request.headers.get("creem-signature")
                 or request.headers.get("x-creem-signature") or "")
    secret = os.getenv("CREEM_WEBHOOK_SECRET", "").strip()
    if not verify_creem_signature(payload, signature, secret):
        return JSONResponse({"error": "invalid signature"}, status_code=400)
    try:
        event = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse({"error": "invalid payload"}, status_code=400)
    event_type = event.get("type") or event.get("eventType") or ""
    if event_type not in ("checkout.completed", "checkout.paid"):
        return {"ok": True, "ignored": event_type}
    order_id = creem_event_order_id(event)
    order = memory_store.get_payment_order(order_id) if order_id else None
    if not order:
        return JSONResponse({"error": "order not found"}, status_code=404)
    balance = _credit_paid_order(order, event)
    return {"ok": True, "order_id": order_id, "balance": balance}


@router.post("/mock/complete/{order_id}")
async def mock_complete(order_id: str, user: dict = Depends(current_user)):
    if not mock_enabled():
        raise HTTPException(403, "Mock 支付未开启")
    order = memory_store.get_payment_order(order_id)
    if not order or order["user_id"] != user["user_id"]:
        raise HTTPException(404, "订单不存在")
    balance = _credit_paid_order(order, {"mock": True, "order_id": order_id})
    return {"ok": True, "order_id": order_id, "status": "paid",
            "credits": order["credits"], "balance": balance}


# ===========================================================================
# 每日一签 / Daily Oracle：零 LLM、零 Credits、同日幂等
# ===========================================================================

_TAROT_MAJORS_EN = [
    "The Fool", "The Magician", "The High Priestess", "The Empress", "The Emperor",
    "The Hierophant", "The Lovers", "The Chariot", "Strength", "The Hermit",
    "Wheel of Fortune", "Justice", "The Hanged Man", "Death", "Temperance",
    "The Devil", "The Tower", "The Star", "The Moon", "The Sun", "Judgement",
    "The World",
]
_TAROT_MAJORS_ZH = [
    "愚者", "魔术师", "女祭司", "皇后", "皇帝", "教皇", "恋人", "战车", "力量", "隐士",
    "命运之轮", "正义", "倒吊人", "死神", "节制", "恶魔", "高塔", "星星", "月亮", "太阳",
    "审判", "世界",
]
_MINOR_SUITS = [("权杖", "Wands"), ("圣杯", "Cups"), ("宝剑", "Swords"), ("星币", "Pentacles")]
_MINOR_RANKS = [
    ("王牌", "Ace"), ("二", "Two"), ("三", "Three"), ("四", "Four"), ("五", "Five"),
    ("六", "Six"), ("七", "Seven"), ("八", "Eight"), ("九", "Nine"), ("十", "Ten"),
    ("侍从", "Page"), ("骑士", "Knight"), ("王后", "Queen"), ("国王", "King"),
]

_LOTS_GRADES = [("上上签", "Great blessing"), ("上签", "Favorable"),
                ("中签", "Steady"), ("下签", "Caution")]
_LOTS_LINES_ZH = [
    "云开月出照乾坤，守得云开见月明。",
    "水到渠成自有期，莫将心事苦相催。",
    "春种一粒粟，秋收万颗子；耐心候时，自有回响。",
    "山重水复疑无路，柳暗花明又一村。",
    "静水深流，不争一时之先。",
    "风来疏竹，风过而竹不留声；事来则应，事去则空。",
    "积跬步以至千里，今日只走一步。",
    "花开有时，月满有候，强求反失。",
    "守正则吉，行稳致远。",
    "旧叶落尽，新芽方生。",
]
_LOTS_LINES_EN = [
    "The clouds part and the moon lights the world; patience reveals the way.",
    "Water finds its channel in time; do not force the hour.",
    "Sow one seed in spring and harvest in autumn; quiet effort answers in season.",
    "When the path seems lost, a village appears beyond the willows.",
    "Still water runs deep; do not race to be first.",
    "Let the wind pass through the bamboo and leave no echo behind.",
    "A thousand miles begins with the single step you take today.",
    "Flowers open in their own season; forcing the bloom loses it.",
    "Keep to the upright path and steadiness carries you far.",
    "When old leaves fall, new shoots find the light.",
]

_INSIGHTS_ZH = [
    "今日宜顺势而为：先完成最小的一步，再让局势自己展开。",
    "把注意力收回当下，你需要的答案会在安静里浮出水面。",
    "表面停滞之下已有转折，耐心守住你真正看重的东西。",
    "今天适合做减法：删掉一个不必要的承诺，把力气留给关键之事。",
    "旧的模式正在松动，先允许不确定存在，再选择下一步。",
    "别急着证明自己，先听清对方没有说出口的那部分。",
]
_INSIGHTS_EN = [
    "Move with the current today: finish the smallest next step, then let the situation unfold.",
    "Bring your attention back to the present; the answer you need surfaces in quiet.",
    "A turn is already forming beneath the stillness. Patiently protect what truly matters to you.",
    "Today favors subtraction: drop one unnecessary promise and keep your energy for what counts.",
    "An old pattern is loosening. Let uncertainty exist for a moment before choosing the next step.",
    "Do not rush to prove yourself; first hear the part the other person has not said.",
]

_DO_ZH = [
    "把最重要的那件事拆成 15 分钟能完成的第一步",
    "给重要的人发一条不带目的的问候",
    "在付款前多等十分钟",
    "整理桌面或收件箱，让空间先清爽",
    "把今天的想法写下来，不急着发布",
    "出门走一段路，让身体带动思绪",
    "对一个请求温和地说出边界",
    "复盘一件最近让你耗能的小事",
]
_DO_EN = [
    "Break the most important task into a first step you can finish in 15 minutes",
    "Send a greeting to someone who matters, with no agenda attached",
    "Wait ten extra minutes before any purchase",
    "Clear your desk or inbox so the space feels lighter first",
    "Write today's idea down without rushing to publish it",
    "Take a walk and let the body lead your thoughts",
    "Name a boundary gently in response to one request",
    "Review one small thing that recently drained your energy",
]
_AVOID_ZH = [
    "在情绪高点做不可逆的决定",
    "为了讨好而答应超出精力的事",
    "反复刷新消息，等待一个不会来的回复",
    "把别人的焦虑接成自己的任务",
    "用消费解决无聊",
    "在疲惫时争论对错",
    "过度解读一句无心的话",
    "熬夜补做本可以明天做的事",
]
_AVOID_EN = [
    "Making an irreversible decision at an emotional peak",
    "Saying yes beyond your energy just to please someone",
    "Refreshing messages for a reply that will not come",
    "Taking on someone else's anxiety as your own task",
    "Using shopping to solve boredom",
    "Arguing over who is right while exhausted",
    "Over-reading a careless remark",
    "Staying up late to do what could wait until tomorrow",
]


def _pick(pool: list, seed: int, offset: int = 0):
    return pool[(seed + offset) % len(pool)]


def _tarot_name(index: int) -> tuple[str, str]:
    if index < len(_TAROT_MAJORS_ZH):
        return _TAROT_MAJORS_ZH[index], _TAROT_MAJORS_EN[index]
    minor = index - len(_TAROT_MAJORS_ZH)
    suit_zh, suit_en = _MINOR_SUITS[minor // len(_MINOR_RANKS)]
    rank_zh, rank_en = _MINOR_RANKS[minor % len(_MINOR_RANKS)]
    return f"{suit_zh}{rank_zh}", f"{rank_en} of {suit_en}"


def _build_daily_sign(user_id: str, day: str) -> dict:
    """确定性抽取：同一用户同一天永远得到同一张牌/同一支签。"""
    digest = hashlib.sha256(f"{user_id}:{day}:daily".encode("utf-8")).hexdigest()
    kind = "tarot" if int(digest[:2], 16) % 2 == 0 else "guanyin"
    seed = int(digest[2:14], 16)

    dos_idx = [seed % len(_DO_ZH), (seed // 7) % len(_DO_ZH), (seed // 13) % len(_DO_ZH)]
    avoid_idx = [seed % len(_AVOID_ZH), (seed // 11) % len(_AVOID_ZH),
                 (seed // 17) % len(_AVOID_ZH)]
    insight_idx = (seed // 19) % len(_INSIGHTS_ZH)

    if kind == "tarot":
        index = seed % 78
        name_zh, name_en = _tarot_name(index)
        title_zh = f"{name_zh} · 正位指引"
        title_en = f"{name_en} · Upright Guidance"
    else:
        index = seed % 100 + 1
        grade_zh, grade_en = _LOTS_GRADES[index % len(_LOTS_GRADES)]
        name_zh = f"观音灵签 第 {index} 签"
        name_en = f"Guanyin Oracle Lot {index}"
        title_zh = f"{grade_zh} · {name_zh}"
        title_en = f"{grade_en} · {name_en}"
        poem_idx = (index * 7) % len(_LOTS_LINES_ZH)
        # 签诗作为核心启示的首句，再叠加当日建议
        insight_zh = f"{_LOTS_LINES_ZH[poem_idx]} {_INSIGHTS_ZH[insight_idx]}"
        insight_en = f"{_LOTS_LINES_EN[poem_idx]} {_INSIGHTS_EN[insight_idx]}"

    if kind == "tarot":
        insight_zh = _INSIGHTS_ZH[insight_idx]
        insight_en = _INSIGHTS_EN[insight_idx]

    return {
        "id": f"{kind}-{index}",
        "kind": kind,
        "name_zh": name_zh,
        "name_en": name_en,
        "title_zh": title_zh,
        "title_en": title_en,
        "insight_zh": insight_zh,
        "insight_en": insight_en,
        "do_zh": [_DO_ZH[i] for i in dos_idx],
        "do_en": [_DO_EN[i] for i in dos_idx],
        "avoid_zh": [_AVOID_ZH[i] for i in avoid_idx],
        "avoid_en": [_AVOID_EN[i] for i in avoid_idx],
    }


def _streak(user_id: str, today: str) -> int:
    days = set(memory_store.list_daily_oracle_days(user_id))
    cursor = date.fromisoformat(today)
    streak = 0
    while cursor.isoformat() in days:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


@daily_router.get("/daily-oracle")
async def daily_oracle(locale: str = "zh", user: dict = Depends(current_user)):
    locale = locale if locale in ("zh", "en") else "zh"
    today = date.today().isoformat()
    cached = memory_store.get_daily_oracle(user["user_id"], today)
    if cached:
        sign = cached["sign"]
    else:
        sign = _build_daily_sign(user["user_id"], today)
        memory_store.save_daily_oracle(user["user_id"], today, {
            "day": today, "sign": sign})
    return {
        "day": today,
        "kind": sign["kind"],
        "locale": locale,
        "streak": _streak(user["user_id"], today),
        "sign": sign,
        "cost": 0,
    }