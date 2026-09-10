"""玄学议会 Web 服务：FastAPI + WebSocket 流式辩论直播 + interrupt 仪式交互。

启动：uvicorn mystic.api.app:app --reload --port 8420
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from ..config import get_settings
from ..graph.council import build_council_graph
from ..models import CouncilInput
from ..schools.registry import SCHOOLS, check_requirements

DB_PATH = Path("archives/sessions.db")
STATIC_DIR = Path(__file__).parent.parent.parent.parent / "web" / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    DB_PATH.parent.mkdir(exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(DB_PATH)) as checkpointer:
        app.state.graph = build_council_graph(checkpointer=checkpointer)
        yield


app = FastAPI(title="玄学议会 Mystic Council", lifespan=lifespan)


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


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
    """返回每个门派的就绪状态与缺失输入。"""
    result = []
    for s in SCHOOLS:
        missing = check_requirements(s, inp)
        applicable = s.applies is None or inp.question_type in s.applies
        result.append({"id": s.id, "name": s.name, "avatar": s.avatar, "faction": s.faction,
                       "ready": not missing, "missing": missing, "applicable": applicable,
                       "ritual": s.ritual, "notes": s.notes})
    return result


@app.get("/api/config")
async def config_info():
    s = get_settings()
    return {"fake_llm": s.fake_llm or not s.has_api_key, "model": s.llm_model if s.has_api_key else None,
            "max_rounds": s.max_rounds}


@app.websocket("/ws/{session_id}")
async def council_ws(websocket: WebSocket, session_id: str):
    """议会 WebSocket：start → 流式事件 → 仪式请求/回复 → 终局报告。"""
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
async def get_report(sid: str):
    """从 checkpoint 恢复某场议会的最终状态（回放/分享）。"""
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
