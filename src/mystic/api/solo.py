"""单流派详卦服务：起卦 → 详细解读 → 多轮追问（带记忆）。

与议会共用排盘引擎与门派人设；详卦 prompt 要求分节长文输出；
追问对话历史存 memory.db，同一 session_id 内有上下文记忆。

M2：`MYSTIC_BILLING_ENFORCED=true` 时 `/cast` 预占 10 Credits；
余额不足返回 402；执行异常（排盘/LLM/熔断）自动全额回退。
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..billing.credits import InsufficientCreditsError
from ..engines import run_engine
from ..llm import MysticLLM
from ..models import CouncilInput, SchoolReading
from ..prompts.protocol import INTAKE_NOTE, anti_anxiety_directive, language_directive
from ..safety import blocked_payload, check_safety
from ..schools.registry import SCHOOL_MAP, check_requirements
from . import memory_store
from .auth import current_user
from .billing import payment_required_response, settle_reservation, try_reserve

router = APIRouter(prefix="/api/solo", tags=["solo"])


class SoloRequest(BaseModel):
    school_id: str
    question: str
    question_type: str = "general"
    birth: dict = Field(default_factory=dict)
    name: Optional[str] = None
    extras: dict = Field(default_factory=dict)
    ritual: Optional[dict] = None          # 仪式数据（前端先收集：铜钱/选牌/报数/字/摇签）
    deep: bool = True                       # 详卦模式（False 为快断）
    locale: str = "zh"                      # 输出语言：zh | en


class SoloChatRequest(BaseModel):
    session_id: str
    message: str
    locale: str = "zh"


SOLO_DETAIL_INSTRUCTION = """【详卦输出要求】
为用户做本派详卦，输出 markdown 结构（不要调用工具外的寒暄）：
## 盘面总览 —— 用本派术语简述盘面关键（3~5条）
## 核心论断 —— 直接回答用户所问（明确吉凶成败与条件）
## 分项详断 —— 按用户所问展开（性格/时机/方位/人物等，依派别所长）
## 应期与时机 —— 何时动作为宜（如本派有此概念）
## 行动建议 —— 3~5条可执行建议（本派风格）
依据必须来自真实盘面，引用具体条目；术语后用括号给人话解释。"""


@router.post("/cast")
async def solo_cast(req: SoloRequest, user: dict = Depends(current_user)):
    spec = SCHOOL_MAP.get(req.school_id)
    if not spec:
        raise HTTPException(404, f"未知门派: {req.school_id}")
    if not req.question.strip():
        raise HTTPException(400, "问题不能为空")

    locale = req.locale if req.locale in ("zh", "en") else "zh"
    safety = check_safety(req.question, locale)
    if not safety.allowed:
        return JSONResponse(blocked_payload(safety, locale), status_code=400)

    inp = CouncilInput(question=req.question, question_type=req.question_type,
                       birth=req.birth, name=req.name, extras=req.extras, locale=locale)
    missing = check_requirements(spec, inp)
    if missing:
        raise HTTPException(400, f"缺少必需输入：{missing}")

    ref_id = f"solo:{uuid.uuid4().hex}"
    try:
        reserved = try_reserve(user["user_id"], "solo_cast", ref_id)
    except InsufficientCreditsError as exc:
        return payment_required_response(exc)

    try:
        result = await _solo_cast_impl(req, user, locale, inp)
    except Exception:
        settle_reservation(reserved, user["user_id"], ref_id, ok=False,
                           reason="solo cast failed")
        raise
    settle_reservation(reserved, user["user_id"], ref_id, ok=True)
    return result


async def _solo_cast_impl(req: SoloRequest, user: dict, locale: str, inp: CouncilInput):
    spec = SCHOOL_MAP[req.school_id]
    moment = datetime.now().astimezone()
    seed = uuid.uuid4().hex[:10]

    # 1) 确定性排盘（含仪式随机源）
    try:
        board = run_engine(req.school_id, inp, moment, req.ritual, seed)
    except Exception as e:
        raise HTTPException(500, f"排盘失败：{type(e).__name__}: {e}")

    # 2) 详细解读（失败硬失败，无兜底）
    llm = MysticLLM()
    sys_prompt = (f"{spec.persona}\n\n{INTAKE_NOTE}\n\n{SOLO_DETAIL_INSTRUCTION}\n\n"
                  f"{language_directive(locale)}\n\n{anti_anxiety_directive(locale)}")
    if locale == "en":
        user_prompt = f"""User question: {req.question} (type: {req.question_type})
Birth data: {json.dumps(req.birth, ensure_ascii=False)}  Name: {req.name or 'not provided'}
Moment: {moment.isoformat(timespec='seconds')}

Your board (JSON; cite concrete entries):
{json.dumps(board, ensure_ascii=False, default=str)}"""
    else:
        user_prompt = f"""用户问题：{req.question}（类型：{req.question_type}）
出生信息：{json.dumps(req.birth, ensure_ascii=False)}　姓名：{req.name or '未提供'}
占问时刻：{moment.isoformat(timespec='seconds')}

你的排盘盘面（JSON，解读必须引用其中条目）：
{json.dumps(board, ensure_ascii=False, default=str)}"""

    if llm.fake:
        if locale == "en":
            detail_md = ("[Offline simulation]\n\n## Board Overview\n- The board is cast; key entries are shown above.\n\n"
                         "## Core Reading\nThis is workable rather than fated: prepare first, then move in bounded steps.\n\n"
                         "## Actionable Advice\n- Prepare the ground before committing.\n- Keep a fallback plan and re-check timing next quarter.")
            grade, confidence, summary = "平", 0.5, ("[Offline simulation] The board is steady; plan before acting and keep the timing flexible.")
        else:
            detail_md = ("（离线模拟详卦）\n\n## 盘面总览\n- 盘面已成，关键条目如上\n\n## 核心论断\n"
                         "（模拟）依本派盘面，此事平稳可图，宜谋定后动。\n\n## 行动建议\n-（模拟）先备后动")
            grade, confidence, summary = "平", 0.5, "（离线模拟）盘面平稳，宜谋定后动。"
    else:
        try:
            reading = await llm.json(
                sys_prompt,
                user_prompt + "\n\n输出结构化结果：stance_summary(50字内总结)、grade、confidence、"
                              "detail_markdown(分节详文)。", _SoloReading)
            grade = reading.verdict_grade
            confidence = reading.confidence
            summary = reading.stance_summary
            detail_md = reading.detail_markdown
        except Exception as e:
            raise HTTPException(502, f"解读调用失败：{type(e).__name__}: {e}")

    session_id = f"solo-{uuid.uuid4().hex[:10]}"
    memory_store.save_session(session_id, "solo", req.question, req.question_type,
                              [req.school_id], summary, user_id=user["user_id"])
    memory_store.append_chat(session_id, "user", req.question)
    memory_store.append_chat(session_id, "assistant", detail_md)

    return {
        "session_id": session_id,
        "school": {"id": spec.id, "name": spec.name, "name_en": spec.name_en,
                   "display_name": spec.name_en if locale == "en" else spec.name,
                   "avatar": spec.avatar,
                   "faction": spec.faction, "faction_en": spec.faction_en,
                   "expertise": spec.expertise, "expertise_en": spec.expertise_en},
        "locale": locale,
        "board": board,
        "grade": grade, "confidence": confidence, "summary": summary,
        "detail_markdown": detail_md,
        "moment": moment.isoformat(timespec="seconds"),
        "seed": seed,
    }


class _SoloReading(SchoolReading):
    """详卦结构化输出：在议会 Reading 基础上加 markdown 长文。"""

    detail_markdown: str = ""


@router.post("/chat")
async def solo_chat(req: SoloChatRequest, user: dict = Depends(current_user)):
    """与门派宗师追问对话（同一 session 有记忆）。"""
    sess = memory_store.get_session(req.session_id, user_id=user["user_id"])
    if not sess:
        raise HTTPException(404, "详卦会话不存在")
    spec = SCHOOL_MAP.get(sess["school_ids"][0])
    if not spec:
        raise HTTPException(404, "门派不存在")

    locale = req.locale if req.locale in ("zh", "en") else "zh"
    safety = check_safety(req.message, locale)
    if not safety.allowed:
        return JSONResponse(blocked_payload(safety, locale), status_code=400)

    history = memory_store.get_chat(req.session_id)

    llm = MysticLLM()
    sys_prompt = (f"{spec.persona}\n\n{INTAKE_NOTE}\n\n你正在为用户做本派详卦的追问解答：只依本派理论与已排盘面作答，"
                  "不越派别边界（可提示用户去议会听多派意见）；保持门派语气。\n\n"
                  f"{language_directive(locale)}\n\n{anti_anxiety_directive(locale)}")
    if llm.fake:
        reply = ("[Offline simulation] Based on the previous board, hold steady rather than rushing; "
                 "ask a narrower question if you need a fresh cast." if locale == "en"
                 else "（离线模拟）依前盘所断，此事宜守不宜急，再问细节可再起一卦。")
    else:
        msgs_text = "\n".join(f"[{m['role']}] {m['content'][:600]}" for m in history[-12:])
        if locale == "en":
            user_prompt = f"""Conversation history (including the original reading):
{msgs_text}

Follow-up question: {req.message}
Answer as this school's master in English (200-400 words), citing board evidence."""
        else:
            user_prompt = f"""历史对话（含原始详卦）：
{msgs_text}

用户追问：{req.message}
请以本派宗师身份作答（200~400字，引用盘面依据）。"""
        try:
            reply = await llm.text(sys_prompt, user_prompt)
        except Exception as e:
            raise HTTPException(502, f"追问调用失败：{type(e).__name__}: {e}")

    memory_store.append_chat(req.session_id, "user", req.message)
    memory_store.append_chat(req.session_id, "assistant", reply)
    return {"reply": reply, "school": {"id": spec.id, "name": spec.name, "avatar": spec.avatar}}


@router.get("/session/{session_id}")
async def solo_session(session_id: str, user: dict = Depends(current_user)):
    """恢复详卦会话（追问历史）。"""
    sess = memory_store.get_session(session_id, user_id=user["user_id"])
    if not sess:
        raise HTTPException(404, "会话不存在")
    return {"session": sess, "chat": memory_store.get_chat(session_id)}
