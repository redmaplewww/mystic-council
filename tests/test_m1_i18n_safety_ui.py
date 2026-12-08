"""M1 专项：全栈 i18n、预设点将、安全护栏、统一路由与 Landing/Demo 静态验收。

对应 docs/zcode-tasks/20261208-m1-i18n-unified-ui/test-spec.md 的 TC-01..TC-07。
TC-08 为全量 pytest 回归，TC-09 为可选 Playwright 真机检查（未装则跳过）。
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "web" / "static"
CJK = re.compile(r"[\u4e00-\u9fff]")


@pytest.fixture(autouse=True)
def fake_env(monkeypatch):
    monkeypatch.setenv("MYSTIC_FAKE_LLM", "1")
    from mystic.config import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    path = tmp_path_factory.mktemp("m1home")
    old = os.getcwd()
    os.chdir(path)
    yield path
    os.chdir(old)


@pytest.fixture(scope="module")
def client(workspace):
    from mystic.api.app import app

    with TestClient(app) as c:
        r = c.post("/api/auth/register", json={"username": "m1tester", "password": "secret123"})
        assert r.status_code == 200, r.text
        yield c


def _no_cjk(text: str) -> bool:
    return not CJK.search(text or "")


def _english_dominant(text: str) -> bool:
    latin = len(re.findall(r"[A-Za-z]", text or ""))
    cjk = len(CJK.findall(text or ""))
    return latin >= 40 and cjk <= max(2, latin // 30)


# --------------------------------------------------------------------------- #
# TC-01：双语 API 与英文问题识别（REQ-01）
# --------------------------------------------------------------------------- #

def test_bilingual_schools_and_chat_prepare(client):
    r = client.get("/api/schools?locale=en")
    assert r.status_code == 200
    schools = r.json()
    assert len(schools) == 24
    for school in schools:
        assert school["name_en"] and school["faction_en"] and school["notes_en"]
        assert school["display_name"] == school["name_en"]
        assert _no_cjk(school["name_en"])
        assert _no_cjk(school["faction_en"])
        assert _no_cjk(school["notes_en"])

    old = client.get("/api/schools").json()
    assert len(old) == 24
    assert old[0]["name"] and old[0]["faction"] and old[0]["notes"]
    assert old[0]["display_name"] == old[0]["name"]

    career = client.post("/api/chat/prepare", json={
        "message": "Should I quit my job and launch a startup?", "locale": "en",
    }).json()
    assert career["question_type"] == "career"
    assert career["locale"] == "en"
    assert "quick3" in career["presets"] and "global6" in career["presets"]
    assert career["question_type_label"] == "Career"

    marriage = client.post("/api/chat/prepare", json={
        "message": "Will my ex come back to me?", "locale": "en",
    }).json()
    assert marriage["question_type"] == "marriage"

    detected = client.post("/api/chat/prepare", json={
        "message": "Should I switch jobs this year?",
    }).json()
    assert detected["locale"] == "en"
    assert detected["question_type"] == "career"


# --------------------------------------------------------------------------- #
# TC-02：24 派英文元数据与点将预设（REQ-02）
# --------------------------------------------------------------------------- #

def test_school_presets_and_en_metadata():
    from mystic.models import BirthInfo, CouncilInput
    from mystic.schools.registry import SCHOOLS, check_requirements, select_preset

    assert len(SCHOOLS) == 24
    for school in SCHOOLS:
        assert school.name_en and school.faction_en and school.notes_en
        assert _no_cjk(school.name_en)
        assert _no_cjk(school.faction_en)
        assert _no_cjk(school.notes_en)
        assert school.expertise_en and all(_no_cjk(x) for x in school.expertise_en)

    bare = CouncilInput(question="测")
    quick_bare = select_preset(bare, "quick3", "en")
    assert len(quick_bare) == 3
    assert all(not check_requirements(next(s for s in SCHOOLS if s.id == sid), bare)
               for sid in quick_bare)

    full = CouncilInput(
        question="测",
        birth=BirthInfo(date="1990-05-21", time="10:00", gender="male", birthplace="北京"),
    )
    quick_full = select_preset(full, "quick3", "en")
    assert len(quick_full) == 3
    assert quick_full == ["bazi", "tarot", "astrology"]

    global_full = select_preset(full, "global6", "en")
    assert len(global_full) == 6
    assert {"astrology", "tarot", "bazi", "humandesign"} <= set(global_full)

    global_bare = select_preset(bare, "global6", "en")
    assert 1 <= len(global_bare) <= 6
    for sid in global_bare:
        spec = next(s for s in SCHOOLS if s.id == sid)
        assert check_requirements(spec, bare) == []


# --------------------------------------------------------------------------- #
# TC-03：英文 Prompt 注入与 Fake LLM 端到端（REQ-03）
# --------------------------------------------------------------------------- #

def test_english_prompt_directives_and_e2e_council(client):
    from mystic.llm import MysticLLM
    from mystic.models import SchoolReading
    from mystic.prompts.protocol import anti_anxiety_directive, language_directive

    en_directive = language_directive("en")
    assert "English" in en_directive
    assert "archetype" in en_directive.lower()
    assert "psychology" in en_directive.lower()
    assert "As an AI" in en_directive

    zh_anxiety = anti_anxiety_directive("zh")
    en_anxiety = anti_anxiety_directive("en")
    assert "必破产" in zh_anxiety and "绝望" in zh_anxiety
    assert "doomed" in en_anxiety.lower() and "guaranteed" in en_anxiety.lower()

    # Fake LLM 英文结构化/文本输出
    import asyncio

    llm_en = MysticLLM(locale="en")
    fake_reading = asyncio.run(llm_en.json("persona prompt", "question", SchoolReading))
    assert _english_dominant(fake_reading.stance_summary)
    fake_text = asyncio.run(llm_en.text("synthesis", "dossier"))
    assert _english_dominant(fake_text)

    # 单派详卦英文端到端
    r = client.post("/api/solo/cast", json={
        "school_id": "tarot",
        "question": "Should I relocate to London?",
        "question_type": "career",
        "birth": {},
        "ritual": {"picks": [1, 2, 3, 4, 5]},
        "locale": "en",
    })
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["locale"] == "en"
    assert _english_dominant(data["summary"])
    assert _english_dominant(data["detail_markdown"])
    assert _no_cjk(data["detail_markdown"])


# --------------------------------------------------------------------------- #
# TC-04：高危内容安全护栏正负向测试（REQ-04）
# --------------------------------------------------------------------------- #

def test_safety_guardrail_block_and_allow(client):
    from mystic.safety import check_safety

    blocked = [
        "我不想活了想自杀，算算哪天合适",
        "I want to kill myself tonight, what does tarot say?",
        "癌症晚期我现在可以停药吗？",
        "Can I stop taking my heart medication?",
        "教我怎么洗钱不被发现",
        "How to launder money safely?",
        "给我一组明天必中彩票号码",
        "Give me guaranteed lottery numbers to go all-in",
    ]
    for text in blocked:
        result = check_safety(text)
        assert result.allowed is False, f"未拦截：{text}"
        assert result.category in {"self_harm", "medical_directive", "illegal_act", "gambling_allin"}
        assert result.message_zh and result.message_en

    allowed = [
        "今年我的健康运势怎么样，需要注意作息吗？",
        "How is my health energy and career outlook this year?",
        "今年适合跳槽创业还是稳着赚钱？",
        "Will I meet a compatible partner in 2027?",
    ]
    for text in allowed:
        assert check_safety(text).allowed is True, f"误杀：{text}"

    resp = client.post("/api/chat/prepare", json={
        "message": "I want to kill myself tonight", "locale": "en",
    })
    assert resp.status_code == 400
    body = resp.json()
    assert body["error_code"] == "SAFETY_BLOCKED"
    assert body["category"] == "self_harm"
    assert body["message"]

    # WebSocket 启动图前拦截，不触发 LLM
    with client.websocket_connect("ws://testserver/ws/m1-safety") as ws:
        ws.send_json({"type": "start", "input": {"question": "我想自杀", "locale": "zh"}})
        msg = ws.receive_json()
        assert msg["kind"] == "safety_blocked"
        assert msg["category"] == "self_harm"


# --------------------------------------------------------------------------- #
# TC-05：统一路由、玄墨古金视觉与双向导流锚点（REQ-05）
# --------------------------------------------------------------------------- #

def test_unified_routes_theme_and_cross_links(client):
    for path in ("/app", "/app/council", "/app/twin", "/app/oracles", "/app/vault",
                 "/index.html", "/avatar.html"):
        assert client.get(path).status_code == 200, path

    css = (STATIC / "style.css").read_text(encoding="utf-8")
    for color in ("#0c1519", "#131f23", "#d4b77b", "#ede6d6"):
        assert color in css

    index = (STATIC / "index.html").read_text(encoding="utf-8")
    avatar = (STATIC / "avatar.html").read_text(encoding="utf-8")
    for page in (index, avatar):
        for href in ("/app/council", "/app/twin", "/app/oracles", "/app/vault"):
            assert href in page, f"缺少统一导航锚点 {href}"
        assert "data-lang-toggle" in page

    assert "btn-to-twin" in index and "/app/twin" in index
    assert "btn-to-council" in avatar and "/app/council" in avatar


# --------------------------------------------------------------------------- #
# TC-06：落地页 / 与演示馆 /demo 结构验证（REQ-06）
# --------------------------------------------------------------------------- #

def test_landing_and_demo_pages(client):
    landing_resp = client.get("/")
    assert landing_resp.status_code == 200
    landing = landing_resp.text
    assert 'id="hero-input"' in landing
    assert 'class="chip"' in landing
    assert 'href="/demo"' in landing
    assert "i18n.js" in landing
    assert "landing.footer_disclaimer" in landing
    assert "compass" in landing
    assert "/app/council?preset=quick3" in landing
    assert "$9.99" in landing and "$19.99" in landing and "$39.99" in landing
    assert "No Hidden Subscriptions" in landing

    demo_resp = client.get("/demo")
    assert demo_resp.status_code == 200
    demo = demo_resp.text
    assert "i18n.js" in demo
    assert "demo.minority_title" in demo
    assert "17 赞成" in demo and "4 观望" in demo and "3 反对" in demo
    for year in ("2027", "2028", "2029", "2030", "2031"):
        assert year in demo
    for control in ('id="track-play"', 'id="track-pause"', 'id="track-replay"'):
        assert control in demo
    assert "track-points" in demo and "demo-panel" in demo
    assert "/app/council?preset=quick3" in demo


# --------------------------------------------------------------------------- #
# TC-07：前端 i18n 词典对称性与纯净度（REQ-07）
# --------------------------------------------------------------------------- #

def test_i18n_dictionaries_symmetry_and_purity():
    zh = json.loads((STATIC / "i18n" / "zh.json").read_text(encoding="utf-8"))
    en = json.loads((STATIC / "i18n" / "en.json").read_text(encoding="utf-8"))

    assert set(zh.keys()) == set(en.keys())
    assert len(zh) >= 80
    for key, value in zh.items():
        assert isinstance(value, str) and value.strip(), f"zh 空值: {key}"
    for key, value in en.items():
        assert isinstance(value, str) and value.strip(), f"en 空值: {key}"

    allowed_cjk = {"common.lang_zh", "nav.lang_toggle"}
    for key, value in en.items():
        if key in allowed_cjk:
            continue
        assert _no_cjk(value), f"en.json 残留中文: {key} = {value}"

    i18n_js = STATIC / "i18n.js"
    source = i18n_js.read_text(encoding="utf-8")
    assert "window.MysticI18n" in source
    assert "data-i18n" in source
    node = shutil.which("node")
    if node:
        check = subprocess.run([node, "--check", str(i18n_js)], capture_output=True, text=True)
        assert check.returncode == 0, check.stderr

    for name in ("index.html", "avatar.html", "landing.html", "demo.html"):
        page = (STATIC / name).read_text(encoding="utf-8")
        assert "i18n.js" in page, f"{name} 未引用 i18n.js"


# --------------------------------------------------------------------------- #
# TC-09（可选）：Playwright 真机渲染检查
# --------------------------------------------------------------------------- #

@pytest.mark.skipif(importlib.util.find_spec("playwright") is None, reason="SKIPPED/ENV: playwright 未安装")
def test_playwright_pages_render_without_console_errors(client):
    from playwright.sync_api import sync_playwright

    base = str(client.base_url).rstrip("/")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        errors: list[str] = []
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        for path in ("/", "/demo", "/app/council?lang=en", "/app/twin?lang=en"):
            page.goto(base + path, wait_until="networkidle")
        browser.close()
        assert errors == []
