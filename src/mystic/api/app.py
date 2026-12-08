"""玄学议会 Web 服务：FastAPI + WebSocket 流式辩论直播 + interrupt 仪式交互。

启动：uvicorn mystic.api.app:app --reload --port 8420
"""

from __future__ import annotations

import html as html_lib
import json
import re
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from ..config import get_settings
from ..billing.credits import InsufficientCreditsError
from ..graph.council import build_council_graph
from ..models import QUESTION_TYPE_CN, QUESTION_TYPE_EN, CouncilInput
from ..safety import blocked_payload, check_safety
from ..schools.registry import (
    SCHOOLS,
    auto_select,
    check_requirements,
    classify_schools,
    preset_catalog,
    select_preset,
)
from . import memory_store
from .auth import COOKIE_NAME, current_user, local_mode_enabled, router as auth_router
from .avatar import router as avatar_router
from .billing import (billing_enforced, daily_router, payment_required_payload,
                      router as billing_router, settle_reservation, try_reserve_council)
from .solo import router as solo_router

DB_PATH = Path("archives/sessions.db")
STATIC_DIR = Path(__file__).parent.parent.parent.parent / "web" / "static"
APP_VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    DB_PATH.parent.mkdir(exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(DB_PATH)) as checkpointer:
        app.state.graph = build_council_graph(checkpointer=checkpointer)
        yield


app = FastAPI(title="玄学议会 Mystic Council", lifespan=lifespan)
app.include_router(solo_router)
app.include_router(avatar_router)
app.include_router(auth_router)
app.include_router(billing_router)
app.include_router(daily_router)


@app.get("/")
async def landing():
    """品牌落地页（免登录）。"""
    return FileResponse(STATIC_DIR / "landing.html")


@app.get("/demo")
async def demo():
    """免登录交互成品演示馆（零后端 LLM 消耗）。"""
    return FileResponse(STATIC_DIR / "demo.html")


@app.get("/pricing")
async def pricing():
    """套餐充值与钱包流水页（登录后展示余额/订单）。"""
    return FileResponse(STATIC_DIR / "pricing.html")


@app.get("/legal/{doc}")
async def legal(doc: str):
    """合规三件套：服务条款 / 隐私 / 退款政策（同一双语页面）。"""
    if doc not in ("terms", "privacy", "refund"):
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(STATIC_DIR / "legal.html")


@app.get("/app")
async def app_root():
    """统一工作台入口：默认打开问事开议。"""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/app/{view}")
async def app_view(view: str):
    """统一语义路由：council/oracles/vault → 主站；twin → 赛博分身。"""
    if view == "twin":
        return FileResponse(STATIC_DIR / "avatar.html")
    if view in ("council", "oracles", "vault"):
        return FileResponse(STATIC_DIR / "index.html")
    return JSONResponse({"error": "not found"}, status_code=404)


# ---------------- 记忆系统 ----------------

class ProfileBody(BaseModel):
    birth: dict = {}
    name: str | None = None
    extras: dict = {}


@app.get("/api/memory/profile")
async def get_profile(user: dict = Depends(current_user)):
    return memory_store.get_profile(user["user_id"])


@app.post("/api/memory/profile")
async def save_profile(body: ProfileBody, user: dict = Depends(current_user)):
    return memory_store.save_profile(body.model_dump(), user["user_id"])


@app.get("/api/memory/sessions")
async def list_sessions(kind: str | None = None, limit: int = 50,
                        user: dict = Depends(current_user)):
    return memory_store.list_sessions(limit=limit, kind=kind, user_id=user["user_id"])


@app.get("/api/memory/sessions/{sid}")
async def get_session(sid: str, user: dict = Depends(current_user)):
    s = memory_store.get_session(sid, user_id=user["user_id"])
    if not s:
        return JSONResponse({"error": "not found"}, status_code=404)
    return s


# ---------------- 对话预处理（一键卜卦入口） ----------------

_QTYPE_KEYWORDS = {
    "career": ["工作", "事业", "职业", "跳槽", "换工作", "升职", "求职", "岗位", "面试", "官运"],
    "wealth": ["财", "钱", "投资", "生意", "赚", "亏", "破财", "股票", "创业"],
    "marriage": ["婚", "感情", "恋爱", "对象", "姻缘", "伴侣", "复合", "脱单", "分手", "桃花"],
    "health": ["病", "健康", "身体", "体检", "手术", "运势身体", "康复"],
    "education": ["考", "学业", "升学", "高考", "考研", "证书", "读书", "留学", "答辩"],
    "timing": ["何时", "几岁", "哪年", "哪个月", "什么时候", "应期", "多久"],
    "event": ["能不能", "能否", "可否", "成败", "会不会", "是否", "可行"],
}

# 英文关键词（顺序即优先级：career/wealth/marriage 先于通用 event）
_QTYPE_KEYWORDS_EN = {
    "career": ["job", "career", "work", "promotion", "quit", "resign", "startup", "business",
               "interview", "profession", "employ", "office", "boss", "colleague"],
    "wealth": ["money", "wealth", "invest", "finance", "salary", "income", "profit", "stock",
               "crypto", "rich", "debt", "budget", "earn"],
    "marriage": ["marriage", "marry", "relationship", "partner", "love", "ex", "boyfriend",
                 "girlfriend", "divorce", "romance", "soulmate", "date", "dating", "wife", "husband"],
    "health": ["health", "illness", "sick", "body", "wellness", "energy", "sleep", "surgery", "recovery"],
    "education": ["exam", "study", "school", "college", "university", "degree", "education",
                  "thesis", "scholarship", "admission"],
    "timing": ["when", "what year", "which month", "how long", "timing", "how soon"],
    "event": ["should i", "will i", "can i", "whether", "chance", "possible", "succeed", "outcome"],
}

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def _detect_locale(message: str) -> str:
    cjk = len(_CJK_RE.findall(message))
    latin = len(_LATIN_RE.findall(message))
    return "en" if latin > 3 and latin > cjk * 2 else "zh"


def _classify_question(message: str, locale: str) -> str:
    table = _QTYPE_KEYWORDS_EN if locale == "en" else _QTYPE_KEYWORDS
    lowered = message.lower()
    for qtype, keywords in table.items():
        if locale == "en":
            if any(k in lowered for k in keywords):
                return qtype
        elif any(k in message for k in keywords):
            return qtype
    return "general"


@app.post("/api/chat/prepare")
async def chat_prepare(body: dict, user: dict = Depends(current_user)):
    """对话入口预处理：安全护栏 → 识别问题类型 → 结合记忆档案给出起卦方案与预设。"""
    message = (body.get("message") or "").strip()
    if not message:
        return JSONResponse({"error": "message required"}, status_code=400)

    requested = body.get("locale")
    locale = requested if requested in ("zh", "en") else _detect_locale(message)

    safety = check_safety(message, locale)
    if not safety.allowed:
        return JSONResponse(blocked_payload(safety, locale), status_code=400)

    qt = _classify_question(message, locale)
    profile = memory_store.get_profile(user["user_id"])
    fake_input = CouncilInput(question=message, question_type=qt, locale=locale,
                              birth=profile.get("birth") or {},
                              name=profile.get("name"), extras=profile.get("extras") or {})
    recommended = [s for s in auto_select(fake_input)]
    has_birth = bool((profile.get("birth") or {}).get("date"))
    presets = {key: select_preset(fake_input, key, locale)
               for key in ("quick3", "global6", "zh6")}
    return {
        "question_type": qt,
        "question_type_cn": QUESTION_TYPE_CN[qt],
        "question_type_label": QUESTION_TYPE_EN[qt] if locale == "en" else QUESTION_TYPE_CN[qt],
        "locale": locale,
        "presets": presets,
        "preset_catalog": preset_catalog(),
        "profile_ready": has_birth,
        "recommended_count": len(recommended),
        "recommended": recommended[:24],
        "quick_count": len([i for i in recommended if i in
                            {"liuyao", "meihua", "qimen", "liuren", "taiyi", "tarot",
                             "cartomancy", "runes", "ogham", "qiuqian", "cezi"}]),
    }



@app.get("/api/schools")
async def list_schools(locale: str = "zh"):
    en = locale == "en"
    return [
        {
            "id": s.id, "name": s.name, "faction": s.faction, "avatar": s.avatar,
            "notes": s.notes, "requires": sorted(s.requires), "ritual": s.ritual,
            "expertise": s.expertise,
            "name_en": s.name_en, "faction_en": s.faction_en,
            "notes_en": s.notes_en, "expertise_en": s.expertise_en,
            "display_name": s.name_en if en else s.name,
            "display_faction": s.faction_en if en else s.faction,
            "display_notes": s.notes_en if en else s.notes,
        }
        for s in SCHOOLS
    ]


@app.get("/api/schools/presets")
async def schools_presets(locale: str = "zh"):
    return {"locale": "en" if locale == "en" else "zh", "presets": preset_catalog()}


@app.post("/api/validate")
async def validate(inp: CouncilInput):
    """三档分类：recommended（就绪且擅长）/ optional（就绪非强项）/ unavailable（缺输入，不启动）。"""
    from ..schools.registry import FACTION_ORDER, classify_schools

    result = classify_schools(inp)
    faction_rank = {f: i for i, f in enumerate(FACTION_ORDER)}
    for bucket in result.values():
        bucket.sort(key=lambda x: faction_rank.get(x["faction"], 99))
    return result


@app.get("/api/config")
async def config_info():
    s = get_settings()
    return {"fake_llm": s.fake_llm or not s.has_api_key, "model": s.llm_model if s.has_api_key else None,
            "max_rounds": s.max_rounds}


# ---------------- 健康检查（M3，免登录公开端点） ----------------

def _db_wal_enabled() -> bool:
    """任一业务 SQLite 使用 WAL 即视为开启（缺失数据库时返回 False）。"""
    import sqlite3

    for path in (DB_PATH, memory_store.DB_PATH):
        try:
            if not path.exists():
                continue
            conn = sqlite3.connect(str(path), timeout=2)
            try:
                mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            finally:
                conn.close()
            if str(mode).lower() == "wal":
                return True
        except Exception:
            continue
    return False


def _ephemeris_ready() -> bool:
    """只检查本地 de421.bsp 是否已就绪，绝不触发网络下载。"""
    try:
        from ..engines.ephemeris import _ephemeris_dir

        return (_ephemeris_dir() / "de421.bsp").exists()
    except Exception:
        return False


@app.get("/healthz")
async def healthz():
    """生产健康检查：免登录，供 Docker HEALTHCHECK / 负载均衡探测。"""
    return {
        "status": "ok",
        "version": APP_VERSION,
        "db_wal": _db_wal_enabled(),
        "local_mode": local_mode_enabled(),
        "billing_enforced": billing_enforced(),
        "ephemeris_ready": _ephemeris_ready(),
    }


@app.websocket("/ws/{session_id}")
async def council_ws(websocket: WebSocket, session_id: str):
    """议会 WebSocket：start → 流式事件 → 仪式请求/回复 → 终局报告。"""
    token = websocket.cookies.get(COOKIE_NAME)
    user = memory_store.get_user_by_token(token) if token else None
    if not user:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        start = await websocket.receive_json()
    except WebSocketDisconnect:
        return
    if start.get("type") != "start":
        await websocket.send_json({"kind": "error", "msg": "first message must be start"})
        return

    sid = session_id or uuid4().hex[:10]
    graph = websocket.app.state.graph
    config = {"configurable": {"thread_id": sid}, "recursion_limit": 150}
    user_input = start.get("input") or {}

    async def send(obj: dict):
        try:
            await websocket.send_json(obj)
        except Exception:
            pass

    locale = user_input.get("locale") if user_input.get("locale") in ("zh", "en") else "zh"
    safety = check_safety(str(user_input.get("question") or ""), locale)
    if not safety.allowed:
        payload = blocked_payload(safety, locale)
        await send({"kind": "safety_blocked", "category": payload["category"],
                    "message": payload["message"], "error_code": payload["error_code"]})
        return

    # M2：商业化强门禁（默认关闭，保证旧测试与本地体验）
    school_ids = user_input.get("school_ids") or []
    ref_id = f"council:{uuid4().hex}"
    try:
        reserved = try_reserve_council(user["user_id"], max(1, len(school_ids)), ref_id)
    except InsufficientCreditsError as exc:
        await send({"kind": "payment_required", **payment_required_payload(exc)})
        return

    pending: dict | Command = {"session_id": sid, "user_input": user_input}
    await send({"kind": "session", "sid": sid})
    try:
        while True:
            interrupted = None
            agen = graph.astream(pending, config, stream_mode=["updates", "custom"])
            async for mode, payload in agen:
                if mode == "custom":
                    await send({"kind": "event", "data": payload})
                else:
                    for node, upd in payload.items():
                        if node == "__interrupt__":
                            intr = upd
                            interrupted = intr[0].value if isinstance(intr, (list, tuple)) and intr else intr
                        elif node == "errors" or (isinstance(upd, dict) and upd.get("errors")):
                            await send({"kind": "error", "data": upd.get("errors")})
            if interrupted is None:
                break
            await send({"kind": "ritual", "data": interrupted})
            try:
                reply = await websocket.receive_json()
            except WebSocketDisconnect:
                settle_reservation(reserved, user["user_id"], ref_id, ok=False,
                                   reason="council ritual disconnected")
                return
            pending = Command(resume=reply.get("value"))

        snap = await graph.aget_state(config)
        v = snap.values
        try:  # 写入记忆（失败不阻断返回）
            inp_saved = CouncilInput.model_validate(user_input)
            memory_store.save_session(
                sid, "council", inp_saved.question, inp_saved.question_type,
                v.get("school_ids") or [],
                headline=(v.get("final_report") or {}).get("headline", ""),
                archive_path=v.get("archive_path") or "", user_id=user["user_id"])
        except Exception:
            pass
        settle_reservation(reserved, user["user_id"], ref_id, ok=True)
        await send({
            "kind": "final",
            "sid": sid,
            "report": v.get("final_report"),
            "tally": v.get("tally"),
            "readings": v.get("readings"),
            "debate_log": v.get("debate_log"),
            "agenda": v.get("agenda"),
            "round_num": v.get("round_num"),
            "archive_path": v.get("archive_path"),
        })
    except WebSocketDisconnect:
        settle_reservation(reserved, user["user_id"], ref_id, ok=False,
                           reason="council websocket disconnected")
        return
    except Exception as e:
        settle_reservation(reserved, user["user_id"], ref_id, ok=False,
                           reason="council run failed")
        await send({"kind": "error", "msg": f"{type(e).__name__}: {e}"})


@app.get("/api/report/{sid}")
async def get_report(sid: str, user: dict = Depends(current_user)):
    """从 checkpoint 恢复某场议会的最终状态（回放/分享）。"""
    if not memory_store.get_session(sid, user_id=user["user_id"]):
        return JSONResponse({"error": "not found"}, status_code=404)
    graph = app.state.graph
    config = {"configurable": {"thread_id": sid}}
    try:
        snap = await graph.aget_state(config)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    if not snap or not snap.values:
        return JSONResponse({"error": "session not found"}, status_code=404)
    v = snap.values
    return {
        "sid": sid, "report": v.get("final_report"), "tally": v.get("tally"),
        "readings": v.get("readings"), "debate_log": v.get("debate_log"),
        "agenda": v.get("agenda"), "archive_path": v.get("archive_path"),
    }


# ---------------- 精装 PDF 命书打印排版（M3） ----------------

_PRINT_CSS = """
* { box-sizing: border-box; }
body {
  margin: 0; background: #e9e2d0; color: #2a2418;
  font-family: "Songti SC", "Noto Serif SC", "SimSun", Georgia, serif;
  line-height: 1.85;
}
.toolbar {
  position: sticky; top: 0; z-index: 10; display: flex; justify-content: space-between;
  align-items: center; gap: 16px; padding: 12px 26px; background: #14100a; color: #e9cb92;
  border-bottom: 2px solid #d4b77b;
}
.toolbar strong { letter-spacing: 3px; font-weight: 600; }
.toolbar .actions { display: flex; gap: 10px; align-items: center; }
.toolbar button, .toolbar a {
  background: linear-gradient(135deg, #9a7b34, #d4b77b); color: #14100a; border: 0;
  padding: 9px 20px; border-radius: 6px; font: inherit; font-weight: 700; cursor: pointer;
  text-decoration: none;
}
.toolbar a.ghost { background: transparent; color: #d4b77b; border: 1px solid #d4b77b66; }
.sheet {
  width: min(210mm, 96vw); margin: 24px auto 48px; background: #fffaf0;
  box-shadow: 0 18px 60px rgba(30, 22, 8, .22); padding: 18mm 16mm;
  border: 1px solid #cbb98b;
}
.cover {
  min-height: 246mm; display: flex; flex-direction: column; justify-content: center;
  align-items: center; text-align: center; border: 3px double #a98b4a; padding: 20mm 14mm;
  page-break-after: always;
}
.cover .seal {
  width: 74px; height: 74px; border: 2px solid #8a2f28; color: #8a2f28; border-radius: 50%;
  display: grid; place-items: center; font-size: 26px; letter-spacing: 0; margin-bottom: 22px;
  transform: rotate(-6deg);
}
.cover .brand { color: #8a6d1f; letter-spacing: 6px; font-size: 14px; margin-bottom: 26px; }
.cover h1 { font-size: 40px; letter-spacing: 12px; margin: 0 0 8px; font-weight: 600; }
.cover .sub { color: #7a6a48; letter-spacing: 4px; font-size: 13px; margin-bottom: 40px; }
.cover .question {
  font-size: 19px; line-height: 2; max-width: 150mm; margin: 0 auto 40px;
  border-top: 1px solid #cbb98b; border-bottom: 1px solid #cbb98b; padding: 22px 8px;
}
.cover .meta { color: #7a6a48; font-size: 12px; letter-spacing: 1px; }
h2.section {
  font-size: 18px; letter-spacing: 3px; color: #5c4715; margin: 34px 0 14px;
  padding-bottom: 7px; border-bottom: 1px solid #cbb98b;
}
h3.topic { font-size: 15px; color: #3d3218; margin: 22px 0 8px; }
p { margin: 8px 0; font-size: 13.5px; text-align: justify; }
ul { margin: 6px 0 6px 22px; padding: 0; font-size: 13px; }
li { margin: 4px 0; }
.major {
  background: #f4eeda; border-left: 4px solid #8a6d1f; border-radius: 4px;
  padding: 12px 16px; margin: 12px 0;
}
.major .label { color: #7a5b12; font-weight: 700; letter-spacing: 1px; }
.dissent {
  background: #f7ece6; border: 1px solid #c9a45b; border-left: 6px solid #8a2f28;
  border-radius: 4px; padding: 14px 18px; margin: 12px 0;
}
.dissent .label { color: #8a2f28; font-weight: 700; letter-spacing: 1px; }
.dissent .count { color: #8a2f28; font-size: 12px; }
.school-card {
  border: 1px solid #ded2b1; border-radius: 4px; padding: 12px 16px; margin: 10px 0;
  page-break-inside: avoid;
}
.school-card b { color: #5c4715; }
.school-card .grade { color: #8a2f28; font-size: 12px; margin-left: 8px; }
.school-card .conf { color: #7a6a48; font-size: 11px; margin-left: 6px; }
.facets { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0; }
.facet { border: 1px solid #c9a45b; color: #6b5416; border-radius: 999px; padding: 1px 10px; font-size: 11px; }
.disclaimer {
  margin-top: 42px; padding-top: 16px; border-top: 1px solid #cbb98b;
  color: #7a6a48; font-size: 11.5px; line-height: 1.8;
}
.empty { color: #7a6a48; font-size: 12.5px; }
@media print {
  @page { size: A4; margin: 14mm 12mm; }
  body { background: #fff; }
  .no-print, .toolbar { display: none !important; }
  .sheet { width: auto; margin: 0; padding: 0; border: 0; box-shadow: none; background: #fff; }
  .cover { min-height: auto; page-break-after: always; }
  h2.section { page-break-after: avoid; }
  .dissent, .school-card, .major { page-break-inside: avoid; }
  a { color: inherit; text-decoration: none; }
}
"""


def _printable_report_html(sid: str, session: dict, state: dict, locale: str) -> str:
    """生成自包含的精装命书打印页（玄墨/典雅纸质双模式，浏览器另存 PDF）。"""
    en = locale == "en"
    esc = html_lib.escape
    report = state.get("final_report") or {}
    tally = state.get("tally") or []
    readings = state.get("readings") or []
    question = session.get("question") or ""
    created = (session.get("created_at") or "").replace("T", " ")
    qtype = session.get("question_type") or "general"
    qtype_label = (QUESTION_TYPE_EN.get(qtype) if en else QUESTION_TYPE_CN.get(qtype)) or qtype
    moment = state.get("moment") or ""
    seed = state.get("seed") or ""
    school_names = [r.get("school_name") or r.get("school_id") or "" for r in readings]
    headline = report.get("headline") or session.get("headline") or ("No verdict" if en else "（无综述）")
    advice = str(report.get("overall_advice") or "")

    labels = {
        "title": "Deluxe Blueprint" if en else "精装命书",
        "title_sub": "A Printing Edition of the Mystic Council" if en
        else "玄学议会 · 典藏打印版",
        "brand": "MYSTIC COUNCIL · 观星问命" if en else "玄学议会 · 观星问命",
        "question": "The Question" if en else "所问何事",
        "overview": "Chart Overview" if en else "排盘总览",
        "majority": "Majority Synthesis" if en else "议会多数派综述",
        "topic_majority": "Majority Verdict" if en else "多数派结论",
        "dissent": "Dissenting Opinion" if en else "少数派异见书",
        "schools": "All Schools · Essential Readings" if en else "全部门派精华",
        "disclaimer": "Disclaimer" if en else "合规免责声明",
        "save": "Save as PDF" if en else "保存为 PDF / Save as PDF",
        "back": "Back" if en else "返回档案",
        "meta": "Session" if en else "卦例编号",
    }

    def _paras(text: str) -> str:
        out = []
        for raw in str(text or "").split("\n"):
            line = raw.strip().lstrip("#").strip()
            if not line:
                continue
            out.append(f"<p>{esc(line)}</p>")
        return "".join(out) or f'<p class="empty">{"—"}</p>'

    overview_rows = [
        (("Question type" if en else "问题类型"), esc(str(qtype_label))),
        (("Moment" if en else "占问时刻"), esc(str(moment) or "—")),
        (("Seed" if en else "随机种子"), esc(str(seed) or "—")),
        (("Schools" if en else "参战门派"), esc("、".join(school_names) if not en else ", ".join(school_names)) or "—"),
        (("Topics" if en else "议题数"), str(len(tally))),
    ]
    overview_html = "".join(
        f"<p><b>{label}：</b>{value}</p>" if not en else f"<p><b>{label}:</b> {value}</p>"
        for label, value in overview_rows)

    topics_html = ""
    for item in tally:
        title = esc(str(item.get("topic_title") or ""))
        majority = esc(str(item.get("majority_claim") or ""))
        reasons = "".join(f"<li>{esc(str(r))}</li>" for r in (item.get("majority_reasons") or [])[:6])
        topics_html += f'<h3 class="topic">{title}</h3>'
        topics_html += (f'<div class="major"><div class="label">{labels["topic_majority"]}'
                        f'（{int(item.get("majority_count") or 0)}/{int(item.get("total_votes") or 0)}）</div>'
                        f"<p>{majority or '—'}</p>"
                        f"{'<ul>' + reasons + '</ul>' if reasons else ''}</div>")
    if not topics_html:
        topics_html = f'<p class="empty">{"No topic records." if en else "本次议会未留下议题记录。"}</p>'

    dissent_html = ""
    for item in tally:
        for dissent in (item.get("dissent") or []):
            dissent_html += (
                f'<div class="dissent"><div class="label">{labels["dissent"]} · '
                f'<span class="count">{int(dissent.get("count") or 0)} '
                f'{"votes" if en else "票"}</span></div>'
                f'<p><b>{esc(str(item.get("topic_title") or ""))}：</b>'
                f'{esc(str(dissent.get("claim") or ""))}</p></div>')
    if not dissent_html:
        dissent_html = (f'<p class="empty">{"No dissenting opinion was recorded for this council." if en else "本次议会议题未形成少数派异见（或全部议题达成一致）。"}</p>')

    schools_html = ""
    for reading in readings:
        name = esc(str(reading.get("school_name") or reading.get("school_id") or ""))
        grade = esc(str(reading.get("verdict_grade") or ""))
        confidence = reading.get("confidence")
        conf_text = f"{float(confidence):.2f}" if isinstance(confidence, (int, float)) else "—"
        stance = esc(str(reading.get("stance_summary") or ""))
        findings = "".join(f"<li>{esc(str(k))}</li>" for k in (reading.get("key_findings") or [])[:6])
        facets = "".join(
            f'<span class="facet">{esc(str(fv.get("facet") or ""))} {esc(str(fv.get("grade") or ""))}</span>'
            for fv in (reading.get("facet_verdicts") or []))
        facets_html = f'<div class="facets">{facets}</div>' if facets else ""
        schools_html += (
            f'<div class="school-card"><b>{name}</b>'
            f'<span class="grade">{grade}</span>'
            f'<span class="conf">{"confidence" if en else "置信"} {conf_text}</span>'
            f"<p>{stance or '—'}</p>"
            f"{'<ul>' + findings + '</ul>' if findings else ''}"
            f"{facets_html}</div>")
    if not schools_html:
        schools_html = f'<p class="empty">{"No school readings were recorded." if en else "本次议会未留下门派原始断语。"}</p>'

    disclaimer = report.get("disclaimer") or (
        "This document is for traditional-culture research, self-reflection and entertainment only. "
        "It is not medical, legal, or investment advice, and must not be used as the sole basis for real-world decisions."
        if en else
        "本文档仅用于传统文化研究、自我探索与娱乐用途，不构成医疗、法律或投资建议，"
        "不应作为现实决策的唯一依据。命理结论具有不确定性，请结合现实情况独立判断。")

    return (
        f'<!DOCTYPE html><html lang="{"en" if en else "zh-CN"}"><head><meta charset="UTF-8">'
        f'<meta name="viewport" content="width=device-width, initial-scale=1.0">'
        f'<title>{labels["title"]} · {esc(question[:40])}</title>'
        f"<style>{_PRINT_CSS}</style></head><body>"
        f'<div class="toolbar no-print"><strong>☯ {labels["brand"]}</strong>'
        f'<div class="actions"><a class="ghost" href="/app/vault">{labels["back"]}</a>'
        f'<button type="button" onclick="window.print()">🖨 {labels["save"]}</button></div></div>'
        f'<div class="sheet"><section class="cover">'
        f'<div class="seal">命</div>'
        f'<div class="brand">{labels["brand"]}</div>'
        f'<h1>{labels["title"]}</h1><div class="sub">{labels["title_sub"]}</div>'
        f'<div class="question">{esc(question) or "—"}</div>'
        f'<div class="meta">{labels["meta"]} {esc(sid)} · {esc(created)} · '
        f'{len(readings)} {"schools" if en else "派参断"}</div></section>'
        f'<h2 class="section">{labels["overview"]}</h2>{overview_html}'
        f'<h2 class="section">{labels["majority"]}</h2>'
        f'<div class="major"><div class="label">{esc(str(headline))}</div></div>'
        f"{_paras(advice)}{topics_html}"
        f'<h2 class="section">{labels["dissent"]}</h2>{dissent_html}'
        f'<h2 class="section">{labels["schools"]}</h2>{schools_html}'
        f'<div class="disclaimer"><b>{labels["disclaimer"]}：</b>{esc(str(disclaimer))}</div>'
        f"</div></body></html>"
    )


@app.get("/api/report/{sid}/printable")
async def report_printable(sid: str, locale: str = "zh",
                           user: dict = Depends(current_user)):
    """精装 PDF 命书打印排版页：需登录且校验归属，浏览器 window.print() 另存 PDF。"""
    session = memory_store.get_session(sid, user_id=user["user_id"])
    if not session:
        return JSONResponse({"error": "not found"}, status_code=404)
    graph = app.state.graph
    config = {"configurable": {"thread_id": sid}}
    try:
        snap = await graph.aget_state(config)
    except Exception:
        return JSONResponse({"error": "session not found"}, status_code=404)
    if not snap or not snap.values:
        return JSONResponse({"error": "session not found"}, status_code=404)
    return HTMLResponse(_printable_report_html(
        sid, session, snap.values, "en" if locale == "en" else "zh"))


# 静态资源挂载（必须在所有 API 路由之后注册，避免遮蔽）
app.mount("/", StaticFiles(directory=str(STATIC_DIR)), name="static")
