"""玄学议会主图（LangGraph StateGraph）。

流程：intake → rituals(起卦仪式 interrupt) → fan_out_readings(Send×N门派)
      → set_agenda(议长提炼议题) → [start_round → fan_out_debate(Send×N) → converge]×R轮
      → fan_out_votes(Send×N) → tally(计票聚类) → synthesize(综述+存档) → END
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from langgraph.config import get_stream_writer


def safe_writer():
    """图上下文外（测试）返回静默 writer。"""
    try:
        return get_stream_writer()
    except Exception:
        return lambda *_args, **_kw: None

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send

from ..config import get_settings
from ..models import CouncilInput
from ..schools.registry import SCHOOL_MAP, auto_select, check_requirements, ritual_schools
from .moderator import converge_node, set_agenda_node, synthesize_node, tally_node, _latest_positions
from .school_agent import debate_node, reading_node, vote_node
from .state import CouncilState

RITUAL_PROMPTS = {
    "coin_toss": "六爻纳甲：请掷三枚铜钱六次。每次记录背面数（0~3），依次数出六次。",
    "draw_cards": "塔罗：请从牌堆（78张，编号0~77）中抽取5张，返回所选编号数组。",
    "numbers": "梅花易数：请随口报两个正整数（逗号分隔），作为起卦之数。",
    "char": "测字：请写下一个汉字交给测字先生。",
    "shake": "求签：请摇动签筒，稍候落签。",
}

RITUAL_TITLES = {
    "coin_toss": "💰 六爻·铜钱摇卦",
    "draw_cards": "🃏 塔罗·亲手抽牌",
    "numbers": "🌸 梅花·报数起卦",
    "char": "✍️ 测字·写一个字",
    "shake": "🎋 求签·摇签筒",
}

RITUAL_PROMPTS_EN = {
    "coin_toss": "Liu Yao: toss three coins six times. Record the number of heads (0-3) for each toss.",
    "draw_cards": "Tarot: draw five cards from the 78-card deck and return their indices (0-77).",
    "numbers": "Plum Blossom: say two positive integers separated by a comma.",
    "char": "Ce Zi: write one Chinese character for the diviner.",
    "shake": "Oracle lots: shake the bamboo cup and draw a lot.",
}

RITUAL_TITLES_EN = {
    "coin_toss": "💰 Liu Yao · Coin Toss",
    "draw_cards": "🃏 Tarot · Draw Your Cards",
    "numbers": "🌸 Plum Blossom · Pick Two Numbers",
    "char": "✍️ Ce Zi · Write One Character",
    "shake": "🎋 Oracle Lots · Shake the Cup",
}


def _locale(state: dict) -> str:
    return (state.get("user_input") or {}).get("locale") or "zh"


async def intake_node(state: CouncilState) -> dict:
    """校验输入、确定参战门派、锚定占问时刻与审计seed。

    点将规则：默认只选"输入就绪 且 擅长此题"的门派（缺输入者不启动，避免降级出场）；
    用户显式点将时尊重选择，但缺必需输入的门派会被剔除并记录警告。
    """
    writer = safe_writer()
    settings = get_settings()
    inp = CouncilInput.model_validate(state["user_input"])
    errors: list[dict] = []
    if not inp.question.strip():
        return {"errors": [{"where": "intake", "msg": "问题为空"}]}

    if inp.school_ids:  # 用户显式点将：剔除缺输入者并告知
        chosen = [i for i in inp.school_ids if i in SCHOOL_MAP]
        dropped, kept = [], []
        for i in chosen:
            if check_requirements(SCHOOL_MAP[i], inp):
                dropped.append(SCHOOL_MAP[i].name)
            else:
                kept.append(i)
        if dropped:
            errors.append({"where": "intake", "msg": "因缺少必需输入未启动：" + "、".join(dropped)})
        school_ids = kept or auto_select(inp, limit=settings.max_schools)
    else:  # 自动点将：就绪 ∩ 擅长
        school_ids = auto_select(inp, limit=settings.max_schools)

    if not school_ids:
        school_ids = ["tarot"]  # 极端兜底：无任何就绪门派时至少塔罗出席
        errors.append({"where": "intake", "msg": "无可参战门派，仅塔罗出席（补充生辰可解锁更多门派）"})

    moment = state.get("moment") or datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    seed = state.get("seed") or f"{state.get('session_id', uuid.uuid4().hex[:8])}"
    locale = inp.locale

    writer({
        "type": "council_open", "school_ids": school_ids,
        "names": [(SCHOOL_MAP[i].name_en if locale == "en" else SCHOOL_MAP[i].name)
                  for i in school_ids],
        "moment": moment, "seed": seed,
    })
    out = {"school_ids": school_ids, "moment": moment, "seed": seed, "round_num": 0,
           "max_rounds": settings.max_rounds}
    if errors:
        out["errors"] = errors
    return out


def _have_set(inp: CouncilInput) -> set[str]:
    have = set()
    b = inp.birth
    if b.has_date:
        have.add("birth_date")
    if b.has_time:
        have.add("birth_time")
    if b.gender:
        have.add("gender")
    if b.birthplace or (b.lon is not None and b.lat is not None):
        have.add("birthplace")
    if inp.name:
        have.add("name")
    for k in ("char", "sitting", "build_year"):
        if inp.extras.get(k):
            have.add(k)
    return have


async def rituals_node(state: CouncilState):
    """依次向用户收集起卦仪式数据（interrupt 暂停，前端恢复）。"""
    writer = safe_writer()
    locale = _locale(state)
    collected: dict = dict(state.get("ritual_inputs") or {})
    payload_out: dict = {}
    for spec in ritual_schools(state["school_ids"]):
        if spec.id in collected:
            continue
        if locale == "en":
            name = spec.name_en
            title = RITUAL_TITLES_EN.get(spec.ritual, name)
            prompt = RITUAL_PROMPTS_EN.get(spec.ritual, "")
        else:
            name = spec.name
            title = RITUAL_TITLES.get(spec.ritual, name)
            prompt = RITUAL_PROMPTS.get(spec.ritual, "")
        req = interrupt({
            "school": spec.id, "name": name,
            "kind": spec.ritual, "title": title,
            "prompt": prompt,
        })
        payload_out[spec.id] = _normalize_ritual(spec.ritual, req)
    merged = {**collected, **payload_out}
    writer({"type": "rituals_done", "schools": list(merged.keys())})
    return {"ritual_inputs": merged}


def interrupt(payload: dict):
    """封装 langgraph.interrupt（便于测试时 monkeypatch）。"""
    from langgraph.types import interrupt as _interrupt

    return _interrupt(payload)


def _normalize_ritual(kind: str, req) -> dict | None:
    """容错归一化用户仪式回传。"""
    if not isinstance(req, dict):
        return {"raw": req}
    return req


def fan_out_readings(state: CouncilState):
    return [
        Send("reading", {
            "school_id": sid,
            "user_input": state["user_input"],
            "moment": state["moment"],
            "seed": state["seed"],
            "rituals": state.get("ritual_inputs") or {},
        })
        for sid in state["school_ids"]
    ]


async def set_agenda_node_wrapped(state: CouncilState):
    out = await set_agenda_node(state)
    # 永远以 Command 路由：无议题直接计票收场，否则开辩
    return Command(update=out, goto="start_round" if out.get("agenda") else "tally")


async def start_round_node(state: CouncilState) -> dict:
    writer = safe_writer()
    rnd = state.get("round_num", 0) + 1
    writer({"type": "round_start", "round": rnd, "max_rounds": state.get("max_rounds", 2)})
    return {"round_num": rnd}


def fan_out_debate(state: CouncilState):
    rnd = state["round_num"]
    readings = {r["school_id"]: r for r in state.get("readings", [])}
    latest = _latest_positions(state)
    title_map = {t["id"]: t["title"] for t in state.get("agenda", [])}
    question = state["user_input"].get("question", "")
    locale = _locale(state)
    sends = []
    # 只让实际完成解读（出席）的门派发言
    for sid in [i for i in state["school_ids"] if i in readings]:
        own = readings.get(sid, {})
        others = [
            {
                "school_id": p["school_id"],
                "name": ((SCHOOL_MAP[p["school_id"]].name_en if locale == "en" else SCHOOL_MAP[p["school_id"]].name)
                         if p["school_id"] in SCHOOL_MAP else p["school_id"]),
                "topic_id": p["topic_id"],
                "title": title_map.get(p["topic_id"], p["topic_id"]),
                "direction": p["direction"],
                "confidence": p.get("confidence", 0.5),
                "key_reason": p.get("key_reason", ""),
            }
            for p in latest if p["school_id"] != sid
        ]
        sends.append(Send("debate", {
            "school_id": sid, "round": rnd, "agenda": state["agenda"],
            "own": own, "others": others, "question": question, "locale": locale,
            "peer_ids": [i for i in state["school_ids"] if i in readings],
        }))
    return sends


async def converge_node_wrapped(state: CouncilState):
    out = await converge_node(state)
    if out["convergence"].get("overall") == "continue":
        return Command(update=out, goto="start_round")
    return Command(update=out, goto=fan_out_votes(state))


def fan_out_votes(state: CouncilState):
    latest = _latest_positions(state)
    agenda = state.get("agenda", [])
    by_topic: dict[str, list[dict]] = {}
    for p in latest:
        by_topic.setdefault(p["topic_id"], []).append(p)
    topics = [
        {
            "id": t["id"], "title": t["title"], "focus": t.get("focus", ""),
            "claims": [p.get("key_reason", "") for p in by_topic.get(t["id"], [])],
        }
        for t in agenda
    ]
    question = state["user_input"].get("question", "")
    locale = _locale(state)
    attended = {r["school_id"] for r in state.get("readings", [])}
    return [
        Send("vote", {
            "school_id": sid, "topics": topics, "question": question, "locale": locale,
            "my_positions": [p for p in latest if p["school_id"] == sid],
        })
        for sid in state["school_ids"] if sid in attended
    ]


def build_council_graph(checkpointer=None):
    g = StateGraph(CouncilState)
    g.add_node("intake", intake_node)
    g.add_node("rituals", rituals_node)
    g.add_node("reading", reading_node)
    g.add_node("set_agenda", set_agenda_node_wrapped)
    g.add_node("start_round", start_round_node)
    g.add_node("debate", debate_node)
    g.add_node("converge", converge_node_wrapped)
    g.add_node("vote", vote_node)
    g.add_node("tally", tally_node)
    g.add_node("synthesize", synthesize_node)

    g.add_edge(START, "intake")
    g.add_edge("intake", "rituals")
    g.add_conditional_edges("rituals", fan_out_readings, ["reading"])
    g.add_edge("reading", "set_agenda")
    # set_agenda / converge 的出边由节点返回的 Command(goto=...) 控制，不挂静态边
    g.add_conditional_edges("start_round", fan_out_debate, ["debate"])
    g.add_edge("debate", "converge")
    g.add_edge("vote", "tally")
    g.add_edge("tally", "synthesize")
    g.add_edge("synthesize", END)

    return g.compile(checkpointer=checkpointer)
