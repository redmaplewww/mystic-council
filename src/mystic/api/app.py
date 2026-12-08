"""玄学议会 Web 服务：FastAPI + WebSocket 流式辩论直播 + interrupt 仪式交互。

启动：uvicorn mystic.api.app:app --reload --port 8420
"""

from __future__ import annotations

import json
import re
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from fastapi.responses import FileResponse, JSONResponse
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
from .auth import COOKIE_NAME, current_user, router as auth_router
from .avatar import router as avatar_router
from .billing import (daily_router, payment_required_payload, router as billing_router,
                      settle_reservation, try_reserve_council)
from .solo import router as solo_router

DB_PATH = Path("archives/sessions.db")
STATIC_DIR = Path(__file__).parent.parent.parent.parent / "web" / "static"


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


# 静态资源挂载（必须在所有 API 路由之后注册，避免遮蔽）
app.mount("/", StaticFiles(directory=str(STATIC_DIR)), name="static")
