"""玄学议会 Web 服务：FastAPI + WebSocket 流式辩论直播 + interrupt 仪式交互。

启动：uvicorn mystic.api.app:app --reload --port 8420
"""

from __future__ import annotations

import json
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
from ..graph.council import build_council_graph
from ..models import CouncilInput
from ..schools.registry import SCHOOLS, auto_select, check_requirements, classify_schools
from . import memory_store
from .auth import COOKIE_NAME, current_user, router as auth_router
from .avatar import router as avatar_router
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


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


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


@app.post("/api/chat/prepare")
async def chat_prepare(body: dict, user: dict = Depends(current_user)):
    """对话入口预处理：识别问题类型 + 结合记忆档案给出起卦方案。"""
    message = (body.get("message") or "").strip()
    if not message:
        return JSONResponse({"error": "message required"}, status_code=400)
    qt = "general"
    for t, kws in _QTYPE_KEYWORDS.items():
        if any(k in message for k in kws):
            qt = t
            break
    profile = memory_store.get_profile(user["user_id"])
    fake_input = CouncilInput(question=message, question_type=qt,
                              birth=profile.get("birth") or {},
                              name=profile.get("name"), extras=profile.get("extras") or {})
    recommended = [s for s in auto_select(fake_input)]
    has_birth = bool((profile.get("birth") or {}).get("date"))
    return {
        "question_type": qt,
        "question_type_cn": {"career": "事业", "wealth": "财运", "marriage": "姻缘", "health": "健康",
                             "education": "学业", "event": "事件成败", "timing": "时机应期",
                             "general": "综合"}[qt],
        "profile_ready": has_birth,
        "recommended_count": len(recommended),
        "recommended": recommended[:24],
        "quick_count": len([i for i in recommended if i in
                            {"liuyao", "meihua", "qimen", "liuren", "taiyi", "tarot",
                             "cartomancy", "runes", "ogham", "qiuqian", "cezi"}]),
    }



@app.get("/api/schools")
async def list_schools():
    return [
        {
            "id": s.id, "name": s.name, "faction": s.faction, "avatar": s.avatar,
            "notes": s.notes, "requires": sorted(s.requires), "ritual": s.ritual,
        }
        for s in SCHOOLS
    ]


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
        return
    except Exception as e:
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
