"""人格分身 API：画像 / 访谈 / 命理层 / 校准 / 对话 / 方向 / 轨迹推演 / 纠错。

单用户模式（profile_id="local"，与生辰档案一致）。校准会话状态与补丁建议
经 avatar_events 存取（断点续作、全链路审计）。
"""

from __future__ import annotations

import json
from typing import List, Optional
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..avatar import bank, builder, calibrate, decision_tree, interview, mystic_layer, panorama, trajectory
from ..avatar.nodes import extract_skeleton
from ..avatar.persona import DOMAIN_CN, PersonaAgent
from ..avatar.profile import AvatarProfile, apply_updates, summarize
from ..billing.credits import InsufficientCreditsError
from ..llm import MysticLLM
from ..safety import blocked_payload, check_safety
from . import memory_store
from .auth import current_user
from .billing import payment_required_response, settle_reservation, try_reserve

router = APIRouter(prefix="/api/avatar", tags=["avatar"])


# ---------------- 画像存取 ----------------

def _load(profile_id: str = "local") -> AvatarProfile:
    data = memory_store.get_avatar_profile(profile_id)
    if data:
        try:
            return AvatarProfile.model_validate(data)
        except Exception:
            pass
    return AvatarProfile()


def _save(profile: AvatarProfile, profile_id: str = "local") -> None:
    memory_store.save_avatar_profile(profile.model_dump(), profile_id)


def _ev(profile_id: str, kind: str, payload: dict) -> None:
    memory_store.append_avatar_event(kind, payload, profile_id=profile_id)


def _events(profile_id: str, kind: str | None = None, limit: int = 100) -> list[dict]:
    return memory_store.list_avatar_events(kind=kind, limit=limit, profile_id=profile_id)


def _get_run(profile_id: str, run_id: str) -> dict | None:
    run = memory_store.get_avatar_run(run_id)
    if not run or run.get("profile_id") != profile_id:
        return None
    return run


def _profile_response(profile: AvatarProfile, extra: dict | None = None) -> dict:
    out = {"profile": summarize(profile), "interview": interview.interview_progress(profile),
           "events_recent": 0,
           "ready": bool(profile.facts.birth.get("date") and profile.mystic.generated_at)}
    if extra:
        out.update(extra)
    return out


@router.get("/profile")
async def get_profile(user: dict = Depends(current_user)):
    return _profile_response(_load(user["user_id"]))


@router.post("/profile/seed")
async def seed_profile(user: dict = Depends(current_user)):
    """存量挖掘：从生辰档案/历史卦例/对话样本提炼画像初稿。"""
    profile = _load(user["user_id"])
    try:
        result = await builder.run_seed(profile, user["user_id"])
    except Exception as error:
        raise HTTPException(502, "AI 画像生成暂时不可用，请稍后重试。") from error
    _save(profile, user["user_id"])
    _ev(user["user_id"], "seed", result)
    return _profile_response(profile, extra={"seed": result})


@router.post("/profile/mystic")
async def gen_mystic(user: dict = Depends(current_user)):
    """生成/刷新命理层（确定性引擎）+ 张力分析（需已有自评）。"""
    profile = _load(user["user_id"])
    result = mystic_layer.generate_facets(profile)
    tensions = await mystic_layer.analyze_tensions(profile)
    _save(profile, user["user_id"])
    _ev(user["user_id"], "mystic", {**result, "tensions": tensions})
    return _profile_response(profile, extra={"mystic": result, "tensions": tensions})


# ---------------- 访谈 ----------------

class AnswerBody(BaseModel):
    question_id: str
    option_id: Optional[str] = None
    text: str = ""
    tag: Optional[str] = None
    age: Optional[int] = None
    flush: bool = False
    replace_existing: bool = False


@router.get("/interview/next")
async def interview_next(target: str = "L2_standard", user: dict = Depends(current_user)):
    profile = _load(user["user_id"])
    q = interview.next_question(profile, target)
    return {"question": q, "progress": interview.interview_progress(profile),
            "target": target}


@router.post("/interview/answer")
async def interview_answer(body: AnswerBody, user: dict = Depends(current_user)):
    profile = _load(user["user_id"])
    try:
        result = interview.apply_answer(profile, body.question_id, body.option_id,
                                        body.text, body.tag, body.age,
                                        replace_existing=body.replace_existing)
    except (KeyError, ValueError) as e:
        raise HTTPException(400, str(e))
    if result.pop("flush_suggested", False):
        result["extract"] = await interview.flush_extracts(profile)
    _save(profile, user["user_id"])
    _ev(user["user_id"], "interview",
        {"question_id": body.question_id, **{k: v for k, v in
         body.model_dump().items() if v is not None}})
    return _profile_response(profile, extra={"answer": result})


@router.post("/interview/flush")
async def interview_flush(user: dict = Depends(current_user)):
    profile = _load(user["user_id"])
    result = await interview.flush_extracts(profile)
    _save(profile, user["user_id"])
    return _profile_response(profile, extra={"extract": result})


# ---------------- 校准 ----------------

def _calib_session(profile_id: str = "local") -> dict:
    evs = memory_store.list_avatar_events(kind="calibration", limit=1, profile_id=profile_id)
    return evs[-1]["payload"] if evs else {}


def _save_calib_session(profile_id: str, payload: dict) -> None:
    payload["kind"] = "session"
    memory_store.append_avatar_event("calibration", payload, profile_id=profile_id)


class CalibStartBody(BaseModel):
    n: int = 6


class CalibAnswerBody(BaseModel):
    question_id: str
    option_id: str


@router.post("/calibrate/start")
async def calibrate_start(body: CalibStartBody, user: dict = Depends(current_user)):
    profile = _load(user["user_id"])
    if len(profile.answered) < 8:
        raise HTTPException(400, "画像样本不足，请先完成至少 8 道画像问题，再进行校准。")
    qs = [bank.calibration_view(q) for q in calibrate.pick_calibration_set(profile, body.n)]
    _save_calib_session(user["user_id"], {"set": [q["id"] for q in qs], "results": []})
    return {"questions": qs, "progress": {"done": 0, "total": len(qs)}}


@router.post("/calibrate/answer")
async def calibrate_answer(body: CalibAnswerBody, user: dict = Depends(current_user)):
    profile = _load(user["user_id"])
    session = _calib_session(user["user_id"])
    if body.question_id not in session.get("set", []):
        raise HTTPException(400, "该题不在本次校准会话中（或会话未开始）")
    try:
        result = await calibrate.grade_calibration_answer(profile, body.question_id, body.option_id)
    except (KeyError, ValueError) as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"分身作答失败：{type(e).__name__}: {e}")
    session["results"] = [r for r in session.get("results", []) if r["question_id"] != body.question_id]
    session["results"].append(result)
    _save_calib_session(user["user_id"], session)
    return {"result": result, "progress": {"done": len(session["results"]),
                                           "total": len(session["set"])}}


@router.post("/calibrate/finish")
async def calibrate_finish(user: dict = Depends(current_user)):
    profile = _load(user["user_id"])
    session = _calib_session(user["user_id"])
    results = session.get("results", [])
    if not results:
        raise HTTPException(400, "校准会话没有作答记录")
    backtest = await calibrate.run_backtest(profile)
    report = calibrate.finalize(profile, results, backtest)
    _save(profile, user["user_id"])
    _ev(user["user_id"], "calibration",
        {"kind": "report", "score": report["score"],
         "qa": report["qa_score"], "backtest": report["backtest_score"]})
    return _profile_response(profile, extra={"calibration": report})


# ---------------- 分身对话 ----------------

class ChatBody(BaseModel):
    message: str
    locale: str = "zh"


@router.post("/chat")
async def avatar_chat(body: ChatBody, user: dict = Depends(current_user)):
    locale = body.locale if body.locale in ("zh", "en") else "zh"
    safety = check_safety(body.message, locale)
    if not safety.allowed:
        return JSONResponse(blocked_payload(safety, locale), status_code=400)

    profile = _load(user["user_id"])
    if not profile.answered and profile.version == 0:
        raise HTTPException(400, "分身尚未建立：请先做画像（seed+访谈）再对话")
    history = [{"role": e["payload"].get("role"), "content": e["payload"].get("content", "")}
               for e in _events(user["user_id"], kind="avatar_chat", limit=24)]
    agent = PersonaAgent(profile, locale=locale)
    try:
        reply = await agent.chat(history, body.message, locale=locale)
    except Exception as e:
        raise HTTPException(502, f"分身对话失败：{type(e).__name__}: {e}")
    _ev(user["user_id"], "avatar_chat", {"role": "user", "content": body.message})
    _ev(user["user_id"], "avatar_chat", {"role": "assistant", "content": reply})
    return {"reply": reply}


@router.get("/chat/history")
async def avatar_chat_history(limit: int = 40, user: dict = Depends(current_user)):
    """分身对话历史（页面重进后恢复聊天记录）。"""
    evs = _events(user["user_id"], kind="avatar_chat", limit=limit)
    return [{"role": e["payload"].get("role", "assistant"),
             "content": e["payload"].get("content", "")} for e in evs]


# ---------------- 方向选择与轨迹推演 ----------------

class DirectionBody(BaseModel):
    user_hint: str = ""
    override_domains: Optional[List[str]] = None
    horizon_years: Optional[int] = None
    locale: str = "zh"


@router.post("/direction")
async def choose_direction(body: DirectionBody, user: dict = Depends(current_user)):
    profile = _load(user["user_id"])
    if profile.version == 0:
        raise HTTPException(400, "分身尚未建立：请先构建画像")
    locale = body.locale if body.locale in ("zh", "en") else "zh"

    hints: dict = {}
    try:
        birth = profile.facts.birth or {}
        skel = extract_skeleton(birth, body.horizon_years or 10,
                                family=str(profile.facts.family.value or ""))
        hints = {"upcoming": [f"{c['year']}年 {c['label']}" for c in skel[:4]]}
    except Exception:
        pass

    if body.override_domains:
        direction = PersonaAgent.DirectionChoice(
            domains=[d for d in body.override_domains if d in DOMAIN_CN][:3] or ["general"],
            horizon_years=body.horizon_years or 10,
            rationale="（用户指定）", key_concerns=[])
    else:
        agent = PersonaAgent(profile, locale=locale)
        try:
            direction = await agent.choose_direction(hints, body.user_hint)
        except Exception as e:
            raise HTTPException(502, f"方向选择失败：{type(e).__name__}: {e}")
        if body.horizon_years:
            direction.horizon_years = body.horizon_years

    out = direction.model_dump()
    _ev(user["user_id"], "direction", out)
    return {"direction": out, "mystic_hints": hints}


class TrajStartBody(BaseModel):
    domains: Optional[List[str]] = None
    horizon_years: int = 10
    node_budget: int = Field(default=6, ge=3, le=10)
    schools_per_node: int = Field(default=4, ge=2, le=6)
    fork: bool = True
    direction: Optional[dict] = None      # 直接复用 /direction 的结果
    auto_direction: bool = True           # 未提供 direction 时让分身自选


@router.post("/trajectory/start")
async def trajectory_start(body: TrajStartBody, tasks: BackgroundTasks, user: dict = Depends(current_user)):
    profile = _load(user["user_id"])
    if profile.version == 0:
        raise HTTPException(400, "分身尚未建立：请先构建画像")
    birth = profile.facts.birth or {}
    if not birth.get("date"):
        raise HTTPException(400, "缺少生辰：轨迹推演需要出生日期（记忆→档案补录）")
    memory_store.expire_stale_runs(profile_id=user["user_id"])
    active = memory_store.find_active_run(profile_id=user["user_id"])
    if active:
        raise HTTPException(409, f"已有推演进行中（{active['run_id']}），请等待完成或恢复该进度，不要重复提交")

    direction = body.direction
    if not direction:
        domains = body.domains
        if not domains and body.auto_direction:
            hints: dict = {}
            try:
                skel = extract_skeleton(birth, body.horizon_years,
                                        family=str(profile.facts.family.value or ""))
                hints = {"upcoming": [f"{c['year']}年 {c['label']}" for c in skel[:4]]}
            except Exception:
                pass
            try:
                chosen = await PersonaAgent(profile).choose_direction(hints)
                domains, rationale = chosen.domains, chosen.rationale
            except Exception:
                domains, rationale = ["general"], "（方向选择失败，回退综合）"
        elif not domains:
            domains = ["general"]
            rationale = "（默认）"
        else:
            rationale = "（用户指定）"
        direction = {"domains": domains, "horizon_years": body.horizon_years,
                     "rationale": rationale, "key_concerns": []}

    config = trajectory.TrajectoryConfig(
        domains=[d for d in direction.get("domains", ["general"]) if d in DOMAIN_CN] or ["general"],
        horizon_years=max(1, min(40, direction.get("horizon_years") or body.horizon_years)),
        node_budget=body.node_budget, schools_per_node=body.schools_per_node, fork=body.fork)

    run_id = trajectory.new_run_id()
    memory_store.save_avatar_run(run_id, direction, "pending",
                                 progress={"events": [], "nodes_done": 0,
                                           "total": config.node_budget, "phase": "queued"},
                                 profile_id=user["user_id"])
    tasks.add_task(trajectory.execute_run, run_id, profile, direction, config)
    return {"run_id": run_id, "direction": direction, "config": config.model_dump()}


@router.get("/trajectory/{run_id}")
async def trajectory_get(run_id: str, user: dict = Depends(current_user)):
    run = _get_run(user["user_id"], run_id)
    if not run:
        raise HTTPException(404, "推演记录不存在")
    return run


# ---------------- 推演完成通知偏好（M3） ----------------

class NotifyPrefBody(BaseModel):
    enabled: bool = False


def _mask_email(email: str) -> str:
    local, _, domain = (email or "").partition("@")
    masked = local[:1] + "*" if len(local) <= 2 else local[:2] + "***"
    return f"{masked}@{domain}" if domain else masked


@router.get("/notify")
async def get_notify(user: dict = Depends(current_user)):
    """完成通知偏好：是否开启 + 是否已绑定邮箱（邮箱脱敏返回）。"""
    email = memory_store.get_user_email(user["user_id"])
    return {
        "enabled": memory_store.get_notify_preference(user["user_id"]),
        "email_bound": bool(email),
        "email_masked": _mask_email(email) if email else "",
    }


@router.post("/notify")
async def set_notify(body: NotifyPrefBody, user: dict = Depends(current_user)):
    enabled = memory_store.set_notify_preference(user["user_id"], body.enabled)
    return {"enabled": enabled,
            "email_bound": bool(memory_store.get_user_email(user["user_id"]))}


class PanoramaStartBody(BaseModel):
    hint: str = ""                      # 附加要求（如"语气更克制一点"）
    start_age: Optional[int] = Field(default=None, ge=18, le=70)
    end_age: Optional[int] = Field(default=None, ge=20, le=90)
    node_budget: int = Field(default=10, ge=5, le=12)
    schools_per_node: int = Field(default=3, ge=2, le=6)
    fork: bool = True


@router.post("/panorama/start")
async def panorama_start(body: PanoramaStartBody, tasks: BackgroundTasks, user: dict = Depends(current_user)):
    """全景人生推演：基于**用户自己的画像**，从当前年龄起推演 N 年。"""
    profile = _load(user["user_id"])
    birth = profile.facts.birth or {}
    if profile.version == 0 or not birth.get("date"):
        raise HTTPException(400, "请先完成赛博分身引导（生辰+画像）再开始全景推演")
    memory_store.expire_stale_runs(profile_id=user["user_id"])
    active = memory_store.find_active_run(profile_id=user["user_id"])
    if active:
        raise HTTPException(409, f"已有推演进行中（{active['run_id']}），请等待完成或恢复该进度，不要重复提交")

    age_now = panorama.current_age(birth) or 22
    start_age = body.start_age or max(18, age_now)
    end_age = body.end_age or (start_age + 18)
    if end_age <= start_age:
        raise HTTPException(400, "end_age 必须大于 start_age")

    ref_id = f"avatar-panorama:{uuid4().hex}"
    try:
        reserved = try_reserve(user["user_id"], "avatar_panorama", ref_id)
    except InsufficientCreditsError as exc:
        return payment_required_response(exc)

    try:
        try:
            character = await panorama.build_character(profile, body.hint)
        except Exception as e:
            raise HTTPException(502, f"人物卡生成失败：{type(e).__name__}: {e}")
        _ev(user["user_id"], "panorama_character",
            {"run_kind": "panorama", "name": character["backbone"]["name"],
             "bio_head": character["bio"][:150]})

        config = panorama.PanoramaConfig(start_age=start_age, end_age=end_age,
                                         node_budget=body.node_budget,
                                         schools_per_node=body.schools_per_node, fork=body.fork)
        run_id = panorama.new_panorama_id()
        memory_store.save_avatar_run(run_id,
                                     {"domains": ["general"],
                                      "horizon_years": end_age - start_age,
                                      "rationale": f"全景人生 {start_age}→{end_age} 岁（基于你的画像）",
                                      "key_concerns": []},
                                     "pending",
                                     progress={"events": [], "nodes_done": 0,
                                               "total": config.node_budget, "phase": "queued"},
                                     profile_id=user["user_id"])
        tasks.add_task(panorama.execute_panorama, run_id, profile, character, config)
    except Exception:
        settle_reservation(reserved, user["user_id"], ref_id, ok=False,
                           reason="avatar panorama failed")
        raise
    settle_reservation(reserved, user["user_id"], ref_id, ok=True)
    return {"run_id": run_id, "kind": "panorama",
            "character": {"name": character["backbone"]["name"],
                          "bio_head": character["bio"][:120]},
            "start_age": start_age, "end_age": end_age}


@router.get("/trajectory")
async def trajectory_list(limit: int = 30, user: dict = Depends(current_user)):
    return memory_store.list_avatar_runs(limit=limit, profile_id=user["user_id"])


# ---------------- 纠错回路 ----------------

_CORRECTION_SYSTEM = """你是画像维护师。用户指出分身"不像自己"的地方。基于用户陈述，
给出画像补丁建议（最多3条）：field 用画像点分路径（如 personality.risk_appetite / values.weights.自由 /
style.summary），issue 一句话点明偏差，suggested_value 给出修正值（类型与字段一致：枚举字段用
激进|适中|保守 / 理性|直觉|混合 / 我命由我|顺势而为|听天由命；权重字段给 1~5 数字字符串；
列表/文本字段给内容）。只依据用户陈述，不做过度推断。"""


class _PatchSuggestion(BaseModel):
    field: str
    issue: str
    suggested_value: str
    rationale: str


class _PatchOut(BaseModel):
    suggestions: List[_PatchSuggestion] = Field(default_factory=list)


class CorrectionBody(BaseModel):
    statement: str
    context: str = ""   # 触发场景（如某节点决策/某句对话）


@router.post("/correction")
async def correction(body: CorrectionBody, user: dict = Depends(current_user)):
    if not body.statement.strip():
        raise HTTPException(400, "请描述分身哪里不像你")
    llm = MysticLLM()
    if llm.fake:
        out = _PatchOut(suggestions=[_PatchSuggestion(
            field="personality.risk_appetite", issue="（离线模拟）风险偏好可能偏差",
            suggested_value="适中", rationale="模拟建议，真实模式下按陈述生成")])
    else:
        try:
            out = await llm.json(_CORRECTION_SYSTEM,
                                 f"用户陈述：{body.statement}\n触发场景：{body.context or '（未提供）'}", _PatchOut)
        except Exception as e:
            raise HTTPException(502, f"补丁生成失败：{type(e).__name__}: {e}")
    _ev(user["user_id"], "correction",
        {"statement": body.statement, "context": body.context,
         "suggestions": [s.model_dump() for s in out.suggestions]})
    return {"suggestions": out.suggestions}


class PatchBody(BaseModel):
    index: int = 0       # 最近一条 correction 事件的建议序号
    statement: str = ""  # 可选：直接以文本形式带 path=value（; 分隔）


@router.post("/profile/patch")
async def apply_patch(body: PatchBody, user: dict = Depends(current_user)):
    profile = _load(user["user_id"])
    applied: list[str] = []
    if body.statement:
        for kv in body.statement.split(";"):
            if "=" not in kv:
                continue
            path, _, val = kv.partition("=")
            try:
                apply_updates(profile, [{"path": path.strip(), "op": "set", "value": val.strip()}],
                              "correction:manual", quote=body.statement[:80])
                applied.append(path.strip())
            except KeyError as e:
                raise HTTPException(400, f"非法路径: {e}")
    else:
        evs = _events(user["user_id"], kind="correction", limit=1)
        if not evs:
            raise HTTPException(404, "没有待应用的纠错建议")
        suggestions = evs[-1]["payload"].get("suggestions", [])
        if not (0 <= body.index < len(suggestions)):
            raise HTTPException(400, f"建议序号越界：0~{len(suggestions) - 1}")
        s = suggestions[body.index]
        value: object = s["suggested_value"]
        try:
            value = float(s["suggested_value"]) if str(s["field"]).startswith("values.weights") else value
        except ValueError:
            pass
        try:
            apply_updates(profile, [{"path": s["field"], "op": "set", "value": value}],
                          "correction:accepted", quote=s.get("issue", ""))
            applied.append(s["field"])
        except KeyError as e:
            raise HTTPException(400, f"非法路径: {e}")
    profile.bump()
    _save(profile, user["user_id"])
    return _profile_response(profile, extra={"patched": applied})


# ---------------- 决策树推演（用户决策 → 算命 → 指定选择 → 3~10 年影响树） ----------------

class DecisionReadBody(BaseModel):
    decision: str
    horizon_years: int = Field(default=3, ge=3, le=10)
    locale: str = "zh"


class DecisionChooseBody(BaseModel):
    run_id: str
    option_id: Optional[str] = None      # None = 让分身自己选
    horizon_years: Optional[int] = Field(default=None, ge=3, le=5)


@router.post("/decision/read")
async def decision_read(body: DecisionReadBody, user: dict = Depends(current_user)):
    """第一步：对用户提出的决策做多流派会诊，生成选项（不消耗推演时间）。"""
    locale = body.locale if body.locale in ("zh", "en") else "zh"
    if not body.decision.strip():
        raise HTTPException(400, "请描述你面临的决策")
    safety = check_safety(body.decision, locale)
    if not safety.allowed:
        return JSONResponse(blocked_payload(safety, locale), status_code=400)

    profile = _load(user["user_id"])
    if profile.version == 0 or not (profile.facts.birth or {}).get("date"):
        raise HTTPException(400, "请先完成赛博分身引导（生辰+画像）")

    ref_id = f"avatar-read:{uuid4().hex}"
    try:
        reserved = try_reserve(user["user_id"], "avatar_decision_read", ref_id)
    except InsufficientCreditsError as exc:
        return payment_required_response(exc)

    try:
        try:
            out = await decision_tree.read_decision(
                profile, body.decision.strip(), body.horizon_years, locale=locale)
        except ValueError as e:
            raise HTTPException(400, str(e))
        except Exception as e:
            raise HTTPException(502, f"决策会诊失败：{type(e).__name__}: {e}")
        run_id = decision_tree.new_tree_id()
        memory_store.save_avatar_run(
            run_id,
            {"domains": ["general"], "horizon_years": body.horizon_years,
             "rationale": body.decision[:80], "key_concerns": []},
            "awaiting_choice", timeline=out["doc"], profile_id=user["user_id"])
        _ev(user["user_id"], "decision", {
            "run_id": run_id, "decision": body.decision,
            "options": [o["label"] for o in out["doc"]["root"]["options"]]})
    except Exception:
        settle_reservation(reserved, user["user_id"], ref_id, ok=False,
                           reason="avatar decision read failed")
        raise
    settle_reservation(reserved, user["user_id"], ref_id, ok=True)
    return {"run_id": run_id, "doc": out["doc"], "readings": out["readings"]}


@router.post("/decision/choose")
async def decision_choose(body: DecisionChooseBody, tasks: BackgroundTasks, user: dict = Depends(current_user)):
    """第二步：指定分身选择某个选项（或交给分身自选），后台展开决策树。"""
    run = _get_run(user["user_id"], body.run_id)
    if not run or not run.get("timeline") or run["timeline"].get("kind") != "decision_tree":
        raise HTTPException(404, "决策会话不存在")
    if run["status"] not in ("awaiting_choice", "failed"):
        raise HTTPException(409, "该决策已在推演中或已完成")
    memory_store.expire_stale_runs(profile_id=user["user_id"])
    active = memory_store.find_active_run(profile_id=user["user_id"])
    if active:
        raise HTTPException(409, f"已有推演进行中（{active['run_id']}），请等待完成或恢复进度")
    doc = run["timeline"]
    opts = (doc.get("root") or {}).get("options") or []
    if body.option_id and body.option_id not in {o["id"] for o in opts}:
        raise HTTPException(400, "非法选项")
    if doc.get("simulation_mode") == "selected_path" and not body.option_id:
        raise HTTPException(400, "请先选定一条道路，再让分身开始生活")
    if body.horizon_years is not None:
        doc["horizon_years"] = body.horizon_years
    direction = {**run["direction"], "horizon_years": doc.get("horizon_years", 3)}

    ref_id = f"avatar-choose:{uuid4().hex}"
    try:
        reserved = try_reserve(user["user_id"], "avatar_decision_choose", ref_id)
    except InsufficientCreditsError as exc:
        return payment_required_response(exc)

    try:
        memory_store.save_avatar_run(
            body.run_id, direction, "pending", timeline=doc,
            progress={"events": [], "nodes_done": 0,
                      "total": (doc.get("horizon_years", 3) if doc.get("simulation_mode") == "selected_path"
                                else max(1, doc.get("horizon_years", 6) // 2 + 1)), "phase": "queued"},
            profile_id=user["user_id"])
        tasks.add_task(decision_tree.expand_tree, body.run_id, _load(user["user_id"]), doc,
                       body.option_id, {"horizon_years": doc.get("horizon_years", 6)})
    except Exception:
        settle_reservation(reserved, user["user_id"], ref_id, ok=False,
                           reason="avatar decision choose failed")
        raise
    settle_reservation(reserved, user["user_id"], ref_id, ok=True)
    return {"run_id": body.run_id, "status": "started", "option_id": body.option_id}
