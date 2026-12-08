"""M3 专项测试：三幕剧场 / 分身逐年流式与完成通知 / 3:4 海报 / 精装打印页 / 部署包 / i18n。

对应 docs/zcode-tasks/20261209-m3-theater-poster-deploy/test-spec.md 的 TC-01..TC-06；
TC-07（全量 pytest 回归）由 DoD 命令清单执行。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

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
                 "MYSTIC_LOCAL_MODE", "MYSTIC_MAX_CALLS_PER_TASK", "RESEND_API_KEY",
                 "STRIPE_WEBHOOK_SECRET", "CREEM_WEBHOOK_SECRET", "MYSTIC_EPHEMERIS_DIR"):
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


def _register(client: TestClient, username: str = "m3user") -> dict:
    response = client.post("/api/auth/register",
                           json={"username": username, "password": "secret123"})
    assert response.status_code == 200, response.text
    return response.json()


# --------------------------------------------------------------------------- #
# TC-01：议会三幕阶段指示器、动态票仓条、驳斥/附议徽章与少数派卷轴（REQ-01）
# --------------------------------------------------------------------------- #

def test_tc01_three_act_theater_and_stance_tally():
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    app_js = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    en = json.loads((STATIC / "i18n" / "en.json").read_text(encoding="utf-8"))

    # 三幕阶段指示器（中文锚点 + 英文词典）
    assert 'id="act-indicator"' in index
    assert index.count('data-act="') >= 3
    assert "诸派落座起盘" in index
    assert "当庭对抗交锋" in index
    assert "议长落槌定音" in index
    assert en["theater.act1"] == "I. Casting & Seating"
    assert en["theater.act2"] == "II. Live Debate"
    assert en["theater.act3"] == "III. Verdict & Dissent"
    assert "setAct" in app_js and "act-step" in css

    # 动态立场票仓条
    assert 'id="vote-tally-bar"' in index
    assert 'id="vt-bar-yes"' in index and 'id="vt-bar-no"' in index
    assert "updateVoteTally" in app_js and "stanceFromPositions" in app_js
    assert ".vote-tally-bar" in css and ".vote-tally-bar .seg" in css
    assert en["theater.vote_yes"] and en["theater.vote_abstain"] and en["theater.vote_no"]

    # 驳斥 / 附议 / 坚持 语义徽章
    for badge in ("⚔️ 驳斥", "🤝 附议", "⚖️ 坚持"):
        assert badge in app_js, f"缺少语义徽章：{badge}"
    assert "badge-act" in app_js and ".badge-act" in css

    # 少数派警示录卷轴 + 海报/PDF 导出按钮
    assert "少数派警示录" in app_js
    assert 'id="report-dissent"' in index and "dissent-scroll" in index
    assert ".dissent-scroll" in css and ".wax-seal" in css
    assert 'id="btn-poster"' in index and 'id="btn-printable"' in index
    assert "renderCouncilPoster" in app_js


# --------------------------------------------------------------------------- #
# TC-02：逐年写入 progress.partial_years + 完成邮件安全钩子（REQ-02）
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_tc02_partial_years_increment_and_email_hook(monkeypatch):
    from mystic.api import memory_store, notify
    from mystic.avatar import decision_tree
    from mystic.avatar.decision_tree import expand_tree, new_tree_id
    from mystic.avatar.profile import AvatarProfile, Trait

    user = memory_store.create_user("m3notify", "secret123")
    profile = AvatarProfile()
    profile.facts.birth = {"date": "1990-05-21", "time": "10:00", "gender": "male",
                           "calendar": "solar", "time_unknown": False, "birthplace": "北京"}
    profile.facts.name = "流式测试"
    profile.facts.family = Trait(value="已婚未育")
    profile.version = 3

    root_year = 2026
    doc = {
        "kind": "decision_tree", "decision": "要不要接受外派深圳两年的机会",
        "horizon_years": 3, "simulation_mode": "selected_path",
        "created_at": "2026-12-09T10:00:00", "locale": "zh",
        "root": {
            "node_id": "root", "year": root_year, "age": 36, "depth": 0, "kind": "root",
            "title": "决策：外派", "question": "要不要接受外派？", "grade": "平",
            "summary": "会诊综述", "dissent": "", "facets": [], "options": [
                {"id": "a", "label": "接受这个机会", "description": "进入新的环境发展"},
                {"id": "b", "label": "留在当前道路", "description": "继续经营当前工作"},
            ], "children": [],
        },
    }
    run_id = new_tree_id()
    memory_store.save_avatar_run(run_id, {"horizon_years": 3}, "awaiting_choice",
                                 timeline=doc, profile_id=user["user_id"])

    snapshots: list[int] = []

    async def fake_reading(*args, **kwargs):
        run = memory_store.get_avatar_run(run_id)
        partial = ((run or {}).get("progress") or {}).get("partial_years") or []
        snapshots.append(len(partial))
        return {"school_id": "bazi"}

    async def fake_consensus(*args, **kwargs):
        return decision_tree._sanitize_facets(
            decision_tree._Consensus(grade="平", summary="年度盘面"))

    monkeypatch.setattr(decision_tree, "_read_one_school", fake_reading)
    monkeypatch.setattr(decision_tree, "_consensus", fake_consensus)

    hook_calls: list[tuple] = []
    monkeypatch.setattr(notify, "notify_run_complete",
                        lambda *args: hook_calls.append(args) or False)

    await expand_tree(run_id, profile, doc, "a", {})

    run = memory_store.get_avatar_run(run_id)
    assert run["status"] == "done"
    partial_years = run["progress"]["partial_years"]
    assert len(partial_years) == 3, "每完成 1 年必须追加一条 partial_years"
    assert [item["year"] for item in partial_years] == [root_year + 1, root_year + 2, root_year + 3]
    assert all(item["title"] and item["development"]["action"] for item in partial_years)
    assert all("children" not in item for item in partial_years)
    assert run["progress"]["nodes_done"] == run["progress"]["total"] == 3
    # 逐年递增：每年开始推演前，已落库的年份数应为 0、1、2
    assert snapshots[:3] == [0, 1, 2], snapshots

    # 完成钩子以 run 归属用户 / run_id / 标题 / locale 触发
    assert hook_calls, "推演完成后必须调用完成通知钩子"
    assert hook_calls[0][0] == user["user_id"]
    assert hook_calls[0][1] == run_id
    assert hook_calls[0][3] == "zh"

    # 未配置 RESEND_API_KEY：发送器返回 False 且绝不抛异常
    assert notify.send_run_complete_email("user@example.com", run_id, "测试", "zh") is False
    assert notify.send_run_complete_email("", run_id, "测试", "zh") is False
    # 已开通知但未绑定邮箱：安全跳过
    memory_store.set_notify_preference(user["user_id"], True)
    assert notify.notify_run_complete(user["user_id"], run_id, "测试", "zh") is False


def test_tc02_notify_preference_api(client):
    _register(client, "m3pref")
    initial = client.get("/api/avatar/notify")
    assert initial.status_code == 200
    assert initial.json() == {"enabled": False, "email_bound": False, "email_masked": ""}
    enabled = client.post("/api/avatar/notify", json={"enabled": True})
    assert enabled.status_code == 200
    assert enabled.json()["enabled"] is True
    assert client.get("/api/avatar/notify").json()["enabled"] is True
    disabled = client.post("/api/avatar/notify", json={"enabled": False})
    assert disabled.json()["enabled"] is False


# --------------------------------------------------------------------------- #
# TC-03：3:4 海报模块完整性、JS 语法与三页引用（REQ-03）
# --------------------------------------------------------------------------- #

def test_tc03_poster_module_static_and_syntax():
    poster = (STATIC / "poster.js").read_text(encoding="utf-8")
    for token in ("MysticPoster", "1080", "1440", "renderCouncilPoster",
                  "renderStarPathPoster", "downloadPoster"):
        assert token in poster, f"poster.js 缺少 {token}"
    assert "openPosterPreview" in poster
    for page in ("index.html", "avatar.html", "demo.html"):
        text = (STATIC / page).read_text(encoding="utf-8")
        assert "/poster.js" in text, f"{page} 未引用 poster.js"
    assert 'id="btn-poster"' in (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="av-btn-poster"' in (STATIC / "avatar.html").read_text(encoding="utf-8")
    assert "demo-council-poster" in (STATIC / "demo.html").read_text(encoding="utf-8")

    node = shutil.which("node")
    if not node:
        pytest.skip("SKIPPED/ENV: node 未安装")
    check = subprocess.run([node, "--check", str(STATIC / "poster.js")],
                           capture_output=True, text=True)
    assert check.returncode == 0, check.stderr


# --------------------------------------------------------------------------- #
# TC-04：精装打印页归属校验 / @media print（REQ-04）
# --------------------------------------------------------------------------- #

class _FakeSnap:
    values = {
        "final_report": {
            "headline": "有条件接受外派",
            "overall_advice": "先把回任路径与家庭安排写进协议，再签外派协议。",
            "disclaimer": "仅用于传统文化研究与自我探索，不构成现实决策依据。",
            "highlights": ["八字：印星护身"],
        },
        "tally": [{
            "topic_title": "是否接受外派", "majority_claim": "有条件接受",
            "majority_reasons": ["窗口真实存在", "回任条款可谈"],
            "majority_count": 2, "total_votes": 3,
            "dissent": [{"claim": "留守深耕更稳，家庭成本被低估", "count": 1}],
        }],
        "readings": [{
            "school_name": "八字", "school_id": "bazi", "verdict_grade": "吉",
            "confidence": 0.8, "stance_summary": "印星护身，宜先谈后动。",
            "key_findings": ["回任条款决定成败"],
            "facet_verdicts": [{"facet": "事业", "grade": "吉"}],
        }],
        "moment": "2026-12-09T12:00:00+08:00", "seed": "m3-seed",
    }


class _FakeGraph:
    async def aget_state(self, config):
        return SimpleNamespace(values=_FakeSnap.values)


def test_tc04_printable_report_ownership_and_print_css(client):
    owner = _register(client, "m3owner")
    user_id = owner["user"]["user_id"]
    sid = "sess-m3-printable"
    from mystic.api import app as app_module
    from mystic.api import memory_store

    memory_store.save_session(sid, "council", "今年该不该换工作？", "career",
                              ["bazi", "tarot"], headline="有条件接受外派", user_id=user_id)
    app_module.app.state.graph = _FakeGraph()

    zh = client.get(f"/api/report/{sid}/printable?locale=zh")
    assert zh.status_code == 200, zh.text
    html = zh.text
    for token in ("精装命书", "多数派", "少数派", "免责声明",
                  "window.print", "@media print", "Save as PDF"):
        assert token in html, f"精装命书缺少锚点：{token}"

    english = client.get(f"/api/report/{sid}/printable?locale=en")
    assert english.status_code == 200
    for token in ("Deluxe Blueprint", "Dissenting Opinion", "Save as PDF", "@media print"):
        assert token in english.text

    # 他用户不可见
    _register(client, "m3other")
    assert client.get(f"/api/report/{sid}/printable").status_code == 404
    # 未登录 401
    client.post("/api/auth/logout")
    assert client.get(f"/api/report/{sid}/printable").status_code == 401

    # 分身结果页打印样式
    avatar_css = (STATIC / "avatar-theme.css").read_text(encoding="utf-8")
    assert "@media print" in avatar_css
    assert ".print-only" in avatar_css
    assert 'id="av-journey-print"' in (STATIC / "avatar.html").read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# TC-05：/healthz、Dockerfile、docker-compose 与 .env.example（REQ-05）
# --------------------------------------------------------------------------- #

def test_tc05_healthz_docker_and_env_template(client, monkeypatch, tmp_path):
    health = client.get("/healthz")
    assert health.status_code == 200
    data = health.json()
    assert set(data) == {"status", "version", "db_wal", "local_mode",
                         "billing_enforced", "ephemeris_ready"}
    assert data["status"] == "ok"
    assert data["version"] == "0.1.0"
    assert data["local_mode"] is True
    assert data["billing_enforced"] is False
    assert isinstance(data["db_wal"], bool)

    # 星历就绪探测只看本地文件，不触发下载
    eph = tmp_path / "ephemeris"
    eph.mkdir()
    monkeypatch.setenv("MYSTIC_EPHEMERIS_DIR", str(eph))
    assert client.get("/healthz").json()["ephemeris_ready"] is False
    (eph / "de421.bsp").write_bytes(b"stub")
    assert client.get("/healthz").json()["ephemeris_ready"] is True

    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "python:3.12-slim" in dockerfile
    assert re.search(r"(?m)^USER\s+\S+", dockerfile), "必须显式切换到非 root 用户"
    assert "USER root" not in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert "8420" in dockerfile
    assert "ziwei-py" in dockerfile
    assert "/app/archives" in dockerfile and "/app/ephemeris" in dockerfile

    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "MYSTIC_LOCAL_MODE" in compose and '"false"' in compose
    assert "MYSTIC_BILLING_ENFORCED" in compose and '"true"' in compose
    assert "MYSTIC_PAYMENT_MOCK" in compose and '"0"' in compose
    assert "./archives" in compose
    assert "./ephemeris-cache" in compose

    env = (ROOT / ".env.example").read_text(encoding="utf-8")
    for name in ("DEEPSEEK_API_KEY", "LLM_BASE_URL", "LLM_MODEL",
                 "MYSTIC_LOCAL_MODE", "MYSTIC_PUBLIC_BASE_URL", "MYSTIC_RATE_LIMIT_DISABLED",
                 "MYSTIC_OTP_RATE_LIMIT", "MYSTIC_OTP_DEV_ECHO",
                 "RESEND_API_KEY", "RESEND_FROM_EMAIL",
                 "MYSTIC_BILLING_ENFORCED", "MYSTIC_PAYMENT_MOCK", "MYSTIC_CURRENCY",
                 "STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET",
                 "CREEM_API_KEY", "CREEM_WEBHOOK_SECRET", "CREEM_PRODUCT_MAP",
                 "MYSTIC_EPHEMERIS_DIR", "MYSTIC_MAX_CALLS_PER_TASK"):
        assert f"{name}=" in env, f".env.example 缺少 {name}"
    # 全部为占位符，不含真实密钥形态
    assert "your-domain.example" in env
    assert "sk-xxxxxxxx" in env
    assert "whsec_xxxx" in env
    assert "re_xxxx" in env
    assert not re.search(r"AKIA[0-9A-Z]{16}", env)


# --------------------------------------------------------------------------- #
# TC-06：i18n 对称纯净 + 全部前端 JS 语法（REQ-06）
# --------------------------------------------------------------------------- #

def test_tc06_i18n_symmetry_and_frontend_syntax():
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

    # M3 新增词条双端齐备
    for key in ("theater.act1", "theater.vote_title", "theater.poster_btn",
                "theater.pdf_btn", "twin.notify_label", "twin.poster_btn",
                "twin.print_btn", "demo.poster_council_btn", "demo.poster_track_btn"):
        assert key in zh and key in en

    node = shutil.which("node")
    if not node:
        pytest.skip("SKIPPED/ENV: node 未安装")
    for name in ("poster.js", "auth.js", "i18n.js", "app.js", "avatar.js"):
        check = subprocess.run([node, "--check", str(STATIC / name)],
                               capture_output=True, text=True)
        assert check.returncode == 0, f"{name}: {check.stderr}"
