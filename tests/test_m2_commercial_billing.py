"""M2 商业化专项测试：公网门禁 / OTP / Credits 账本 / 支付 Webhook / 402 / 每日一签 / 页面与 i18n。

对应 docs/zcode-tasks/20261208-m2-commercial-billing/test-spec.md 的 TC-01..TC-06。
TC-07（全量 pytest 回归）由 DoD 命令清单执行。
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "web" / "static"
CJK = re.compile(r"[\u4e00-\u9fff]")


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    """每个用例独立 SQLite 工作目录 + 默认关闭公网/测试开关。"""
    monkeypatch.setenv("MYSTIC_FAKE_LLM", "1")
    monkeypatch.setenv("MYSTIC_RATE_LIMIT_DISABLED", "1")
    for name in ("MYSTIC_OTP_DEV_ECHO", "MYSTIC_PAYMENT_MOCK", "MYSTIC_BILLING_ENFORCED",
                 "MYSTIC_LOCAL_MODE", "MYSTIC_MAX_CALLS_PER_TASK",
                 "STRIPE_WEBHOOK_SECRET", "CREEM_WEBHOOK_SECRET", "RESEND_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    old = os.getcwd()
    os.chdir(tmp_path)
    from mystic.config import get_settings
    get_settings.cache_clear()
    yield
    os.chdir(old)
    get_settings.cache_clear()


@pytest.fixture
def client():
    from mystic.api.app import app

    with TestClient(app, base_url="http://127.0.0.1:8420",
                    client=("127.0.0.1", 50000)) as test_client:
        yield test_client


def _register(client: TestClient, username: str = "m2user") -> dict:
    response = client.post("/api/auth/register",
                           json={"username": username, "password": "secret123"})
    assert response.status_code == 200, response.text
    return response.json()


def _balance(client: TestClient) -> int:
    response = client.get("/api/billing/wallet")
    assert response.status_code == 200, response.text
    return response.json()["balance"]


def _stripe_signature(secret: str, body: bytes, timestamp: int | None = None) -> str:
    ts = int(time.time()) if timestamp is None else timestamp
    digest = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={digest}"


def _creem_signature(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


# --------------------------------------------------------------------------- #
# TC-01：公网安全门禁、Email OTP 与 GDPR（REQ-01）
# --------------------------------------------------------------------------- #

def test_tc01_public_mode_otp_and_gdpr(client, monkeypatch):
    # 0) 登录方式探测
    providers = client.get("/api/auth/providers")
    assert providers.status_code == 200
    assert set(providers.json()) == {"local_mode", "email_otp", "google_oauth"}
    assert providers.json()["email_otp"] is True

    # 1) 公网模式禁用本机免登
    monkeypatch.setenv("MYSTIC_LOCAL_MODE", "false")
    assert client.post("/api/auth/local").status_code == 403
    assert client.get("/api/auth/providers").json()["local_mode"] is False

    # 2) 默认绝不回显 dev_code
    response = client.post("/api/auth/otp/request", json={"email": "no-echo@example.com"})
    assert response.status_code == 200, response.text
    assert "dev_code" not in response.json()

    # 3) 开启 dev echo 后：防爆破锁定
    monkeypatch.setenv("MYSTIC_OTP_DEV_ECHO", "1")
    locked_email = "locked@example.com"
    issued = client.post("/api/auth/otp/request", json={"email": locked_email})
    assert issued.status_code == 200, issued.text
    real_code = issued.json()["dev_code"]
    wrong_code = "000000" if real_code != "000000" else "111111"
    for _ in range(5):
        wrong = client.post("/api/auth/otp/verify",
                            json={"email": locked_email, "code": wrong_code})
        assert wrong.status_code in (400, 429), wrong.text
    sixth = client.post("/api/auth/otp/verify",
                        json={"email": locked_email, "code": real_code})
    assert sixth.status_code in (400, 429), "第 6 次即使验证码正确也必须因锁定失败"

    # 4) 新邮箱正常登录：Cookie + 30 Credits 新手礼
    email = "welcome@example.com"
    issued = client.post("/api/auth/otp/request", json={"email": email})
    assert issued.status_code == 200, issued.text
    code = issued.json()["dev_code"]
    verified = client.post("/api/auth/otp/verify", json={"email": email, "code": code})
    assert verified.status_code == 200, verified.text
    body = verified.json()
    assert verified.cookies.get("mc_session"), "必须种下 mc_session Cookie"
    assert body["wallet"]["balance"] == 30
    assert client.get("/api/auth/me").status_code == 200

    # 5) GDPR 导出
    client.post("/api/memory/profile",
                json={"birth": {"date": "1990-05-21", "gender": "male"}, "name": "导出测试"})
    exported = client.get("/api/auth/export")
    assert exported.status_code == 200
    payload = exported.json()
    assert payload["user"]["email"] == email
    assert payload["profile"]["data"]["name"] == "导出测试"
    assert payload["wallet"]["balance"] == 30

    user_id = body["user"]["user_id"]

    # 6) 删档：数据归零且 Cookie 失效
    deleted = client.delete("/api/auth/account")
    assert deleted.status_code == 200
    assert client.get("/api/auth/me").status_code == 401
    from mystic.api import memory_store
    from mystic.billing import credits
    assert memory_store.get_user_by_email(email) is None
    assert credits.get_wallet(user_id)["balance"] == 0
    assert memory_store.get_profile(user_id) == {}


# --------------------------------------------------------------------------- #
# TC-02：Credits 原子账本与幂等性（REQ-02）
# --------------------------------------------------------------------------- #

def test_tc02_ledger_idempotency_and_atomicity():
    from mystic.api import memory_store
    from mystic.billing import credits
    from mystic.billing.catalog import (council_action_for_count, recommend_pack)

    user = memory_store.create_user("tc02user", "secret123")
    uid = user["user_id"]

    # 欢迎礼幂等
    assert credits.ensure_welcome_credits(uid) == 30
    assert credits.ensure_welcome_credits(uid) == 30
    assert credits.get_wallet(uid)["balance"] == 30

    # 余额不足：异常携带 required/balance/推荐套餐
    with pytest.raises(credits.InsufficientCreditsError) as excinfo:
        credits.reserve_credits(uid, "council_24", 80, "ref-too-much")
    assert excinfo.value.required == 80
    assert excinfo.value.balance == 30
    assert excinfo.value.recommended_pack == "starter"
    assert credits.get_wallet(uid)["balance"] == 30

    # 预占 → 重复退款只退一次
    assert credits.reserve_credits(uid, "solo_cast", 10, "ref-1") == 20
    assert credits.refund_reservation(uid, "ref-1", "boom") == 30
    assert credits.refund_reservation(uid, "ref-1", "boom") == 30
    assert credits.get_wallet(uid)["balance"] == 30

    # 预占 → 核销后不再退款
    assert credits.reserve_credits(uid, "solo_cast", 10, "ref-2") == 20
    assert credits.commit_reservation(uid, "ref-2") == 20
    assert credits.get_wallet(uid)["balance"] == 20

    # 定点：价目表与推荐套餐
    assert council_action_for_count(3) == ("council_quick3", 10)
    assert council_action_for_count(6) == ("council_6", 40)
    assert council_action_for_count(24) == ("council_24", 80)
    assert recommend_pack(50) == "starter"
    assert recommend_pack(200) == "oracle"
    assert recommend_pack(500) == "blueprint"


# --------------------------------------------------------------------------- #
# TC-03：Stripe & Creem Webhook 验签与重放幂等（REQ-03）
# --------------------------------------------------------------------------- #

def test_tc03_webhooks_signature_and_idempotency(client, monkeypatch):
    monkeypatch.setenv("MYSTIC_PAYMENT_MOCK", "1")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_m2_test")
    monkeypatch.setenv("CREEM_WEBHOOK_SECRET", "creem_m2_test")
    _register(client, "tc03user")
    assert _balance(client) == 30

    # 目录可达
    catalog = client.get("/api/billing/catalog")
    assert catalog.status_code == 200
    assert {p["id"] for p in catalog.json()["packs"]} == {"starter", "oracle", "blueprint"}

    # 1) 创建 oracle 订单
    checkout = client.post("/api/billing/checkout",
                           json={"pack_id": "oracle", "provider": "mock"})
    assert checkout.status_code == 200, checkout.text
    order_id = checkout.json()["order_id"]
    assert checkout.json()["credits"] == 260

    stripe_body = json.dumps({
        "id": "evt_m2", "type": "checkout.session.completed",
        "data": {"object": {"id": "cs_m2", "metadata": {"order_id": order_id}}},
    }).encode()

    # 2) 伪造/缺失签名 → 400 且余额不变
    forged = client.post("/api/billing/webhook/stripe", content=stripe_body,
                         headers={"stripe-signature": f"t={int(time.time())},v1=deadbeef"})
    assert forged.status_code == 400
    missing = client.post("/api/billing/webhook/stripe", content=stripe_body)
    assert missing.status_code == 400
    assert _balance(client) == 30

    # 3) 真实 HMAC → 200 且 +260；原样重放不翻倍
    signature = _stripe_signature("whsec_m2_test", stripe_body)
    paid = client.post("/api/billing/webhook/stripe", content=stripe_body,
                       headers={"stripe-signature": signature})
    assert paid.status_code == 200, paid.text
    assert _balance(client) == 290
    replay = client.post("/api/billing/webhook/stripe", content=stripe_body,
                         headers={"stripe-signature": signature})
    assert replay.status_code == 200
    assert _balance(client) == 290, "同一 Webhook 重放绝不能翻倍入账"

    # 4) Creem：伪造 400 / 真实 HMAC 入账 / 重放幂等
    creem_order = client.post("/api/billing/checkout",
                              json={"pack_id": "starter", "provider": "mock"}).json()["order_id"]
    creem_body = json.dumps({
        "type": "checkout.completed",
        "data": {"object": {"metadata": {"order_id": creem_order}}},
    }).encode()
    bad = client.post("/api/billing/webhook/creem", content=creem_body,
                      headers={"creem-signature": "bad-signature"})
    assert bad.status_code == 400
    assert _balance(client) == 290

    creem_sig = _creem_signature("creem_m2_test", creem_body)
    good = client.post("/api/billing/webhook/creem", content=creem_body,
                       headers={"creem-signature": creem_sig})
    assert good.status_code == 200, good.text
    assert _balance(client) == 390
    again = client.post("/api/billing/webhook/creem", content=creem_body,
                        headers={"creem-signature": creem_sig})
    assert again.status_code == 200
    assert _balance(client) == 390

    # 5) Mock 开关：关闭时 403；开启后幂等入账
    mock_order = client.post("/api/billing/checkout",
                             json={"pack_id": "oracle", "provider": "mock"}).json()["order_id"]
    monkeypatch.delenv("MYSTIC_PAYMENT_MOCK", raising=False)
    assert client.post(f"/api/billing/mock/complete/{mock_order}").status_code == 403
    monkeypatch.setenv("MYSTIC_PAYMENT_MOCK", "1")
    first = client.post(f"/api/billing/mock/complete/{mock_order}")
    assert first.status_code == 200, first.text
    balance_after_first = _balance(client)
    assert balance_after_first == 650
    second = client.post(f"/api/billing/mock/complete/{mock_order}")
    assert second.status_code == 200
    assert _balance(client) == balance_after_first


# --------------------------------------------------------------------------- #
# TC-04：402 付费门禁、异常回退与 LLM 熔断（REQ-04）
# --------------------------------------------------------------------------- #

def test_tc04_402_gate_ws_and_http(client, monkeypatch):
    monkeypatch.setenv("MYSTIC_BILLING_ENFORCED", "true")
    _register(client, "tc04gate")
    assert _balance(client) == 30

    # WS：24 派（80 Credits）→ payment_required，余额不动
    from mystic.schools.registry import SCHOOLS
    school_ids = [school.id for school in SCHOOLS][:24]
    with client.websocket_connect("ws://127.0.0.1:8420/ws/tc04-gate") as websocket:
        websocket.send_json({"type": "start", "input": {
            "question": "今年该不该换工作", "locale": "zh", "school_ids": school_ids}})
        message = websocket.receive_json()
    assert message["kind"] == "payment_required"
    assert message["required"] == 80
    assert message["balance"] == 30
    assert message["recommended_pack"] == "starter"
    assert _balance(client) == 30

    # HTTP：把余额压到 5 后，10 Credits 的详卦返回 402
    from mystic.api import memory_store
    uid = client.get("/api/auth/me").json()["user"]["user_id"]
    from mystic.billing import credits as ledger
    ledger.reserve_credits(uid, "drain", 25, "drain-tc04")
    assert _balance(client) == 5
    denied = client.post("/api/solo/cast", json={
        "school_id": "tarot", "question": "测试余额门禁",
        "ritual": {"picks": [1, 2, 3, 4, 5]},
    })
    assert denied.status_code == 402, denied.text
    body = denied.json()
    assert body["error_code"] == "INSUFFICIENT_CREDITS"
    assert body["required"] == 10
    assert body["balance"] == 5
    assert body["recommended_pack"] == "starter"
    assert _balance(client) == 5
    assert memory_store.get_profile(uid) == {}


def test_tc04_execution_failure_refunds(client, monkeypatch):
    monkeypatch.setenv("MYSTIC_BILLING_ENFORCED", "true")
    _register(client, "tc04refund")
    assert _balance(client) == 30

    import mystic.api.solo as solo_module

    def boom(*args, **kwargs):
        raise RuntimeError("engine boom")

    monkeypatch.setattr(solo_module, "run_engine", boom)
    response = client.post("/api/solo/cast", json={
        "school_id": "tarot", "question": "测试异常回退",
        "ritual": {"picks": [1, 2, 3, 4, 5]},
    })
    assert response.status_code == 500, response.text
    assert _balance(client) == 30, "执行异常必须自动全额回退 Credits"


def test_tc04_llm_call_circuit_breaker(monkeypatch):
    monkeypatch.setenv("MYSTIC_MAX_CALLS_PER_TASK", "2")
    from mystic.llm import CostLimitExceededError, MysticLLM

    async def run_three_calls():
        llm = MysticLLM()
        await llm.text("system", "first")
        await llm.text("system", "second")
        await llm.text("system", "third")

    with pytest.raises(CostLimitExceededError):
        asyncio.run(run_three_calls())


# --------------------------------------------------------------------------- #
# TC-05：免费每日一签（REQ-05）
# --------------------------------------------------------------------------- #

def test_tc05_daily_oracle_free_and_idempotent(client, monkeypatch):
    monkeypatch.setenv("MYSTIC_BILLING_ENFORCED", "true")
    _register(client, "tc05user")
    assert _balance(client) == 30

    first = client.get("/api/daily-oracle?locale=zh")
    second = client.get("/api/daily-oracle?locale=zh")
    assert first.status_code == 200 and second.status_code == 200
    one, two = first.json(), second.json()
    assert one["sign"] == two["sign"], "同一用户同一天签文必须完全一致"
    assert one["streak"] >= 1
    assert one["cost"] == 0
    assert one["kind"] in ("tarot", "guanyin")
    assert len(one["sign"]["do_zh"]) == 3
    assert len(one["sign"]["avoid_zh"]) == 3
    assert _balance(client) == 30, "每日一签绝不能扣 Credits"

    english = client.get("/api/daily-oracle?locale=en").json()
    assert english["sign"]["title_en"]
    assert not CJK.search(english["sign"]["title_en"])
    assert not CJK.search(english["sign"]["insight_en"])
    assert len(english["sign"]["do_en"]) == 3
    assert all(not CJK.search(item) for item in english["sign"]["do_en"])
    assert all(not CJK.search(item) for item in english["sign"]["avoid_en"])


# --------------------------------------------------------------------------- #
# TC-06：页面、i18n 对称性与 JS 语法（REQ-06）
# --------------------------------------------------------------------------- #

def test_tc06_pages_and_i18n_symmetry(client):
    for path in ("/pricing", "/legal/terms", "/legal/privacy", "/legal/refund"):
        response = client.get(path)
        assert response.status_code == 200, path

    pricing = client.get("/pricing").text
    assert "No Hidden Subscriptions" in pricing
    assert "$9.99" in pricing and "$19.99" in pricing and "$39.99" in pricing
    assert "Stripe" in pricing and "Creem" in pricing

    legal = client.get("/legal/terms").text
    assert "No Hidden Subscriptions" in legal
    assert "For entertainment and personal reflection only" in legal
    assert "自动全额退回" in legal
    assert "automatically refunded in full" in legal

    zh = json.loads((STATIC / "i18n" / "zh.json").read_text(encoding="utf-8"))
    en = json.loads((STATIC / "i18n" / "en.json").read_text(encoding="utf-8"))
    assert set(zh.keys()) == set(en.keys()), "zh/en key 必须 100% 对称"
    for key, value in zh.items():
        assert isinstance(value, str) and value.strip(), f"zh 空值: {key}"
    for key, value in en.items():
        assert isinstance(value, str) and value.strip(), f"en 空值: {key}"

    allowed_cjk = {"common.lang_zh", "nav.lang_toggle"}
    for key, value in en.items():
        if key in allowed_cjk:
            continue
        assert not CJK.search(value), f"en.json 残留中文: {key} = {value}"


def test_tc06_frontend_js_syntax():
    node = shutil.which("node")
    if not node:
        pytest.skip("SKIPPED/ENV: node 未安装")
    for name in ("auth.js", "i18n.js", "app.js", "avatar.js"):
        check = subprocess.run([node, "--check", str(STATIC / name)],
                               capture_output=True, text=True)
        assert check.returncode == 0, f"{name}: {check.stderr}"
