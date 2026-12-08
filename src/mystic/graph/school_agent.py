"""门派 Agent 节点：解读（排盘→立论）、对抗辩论、投票。

每个节点是异步函数，由主图经 Send 动态分发（并行）。
严格模式：引擎或 LLM 调用失败 → 该派退场并记录错误，绝不伪造数据出席。
"""

from __future__ import annotations

import json
from datetime import datetime

from langgraph.config import get_stream_writer


def safe_writer():
    """图上下文外（测试）返回静默 writer。"""
    try:
        return get_stream_writer()
    except Exception:
        return lambda *_args, **_kw: None


from ..config import get_settings
from ..engines import run_engine
from ..llm import MysticLLM
from ..models import SchoolReading, DebateAction, Vote
from ..schools.registry import SCHOOL_MAP
from ..prompts.protocol import (
    DEBATE_PROTOCOL,
    INTAKE_NOTE,
    VOTE_INSTRUCTION,
    anti_anxiety_directive,
    language_directive,
)


def _llm() -> MysticLLM:
    return MysticLLM()


async def reading_node(state: dict) -> dict:
    """门派解读节点：确定性排盘 → LLM 依本派人设解读（结构化）。

    严格模式（无降级兜底）：排盘引擎或解读调用失败 → 本派退场，
    错误写入 state.errors，绝不以残缺/伪造数据出席议会。
    """
    writer = safe_writer()
    school_id = state["school_id"]
    spec = SCHOOL_MAP[school_id]
    user_input = state["user_input"]
    from ..models import CouncilInput

    inp = CouncilInput.model_validate(user_input)
    locale = inp.locale
    display_name = spec.name_en if locale == "en" else spec.name
    moment = datetime.fromisoformat(state["moment"])
    ritual = (state.get("rituals") or {}).get(school_id)
    seed = state["seed"]

    # 1) 确定性排盘（失败即退场）
    writer({"type": "engine_start", "school": school_id, "name": display_name})
    try:
        board = run_engine(school_id, inp, moment, ritual, seed)
    except Exception as e:
        writer({"type": "school_dropped", "school": school_id, "name": display_name,
                "reason": f"排盘引擎失败：{type(e).__name__}: {e}"})
        return {
            "errors": [{"where": "reading", "school": display_name,
                        "msg": f"排盘引擎失败退场：{type(e).__name__}: {e}"}],
        }

    # 2) LLM 解读（重试耗尽仍失败即退场）
    llm = _llm()
    sys_prompt = (f"{spec.persona}\n\n{INTAKE_NOTE}\n\n"
                  f"{language_directive(locale)}\n\n{anti_anxiety_directive(locale)}")
    board_text = json.dumps(board, ensure_ascii=False, default=str)
    if locale == "en":
        user_prompt = f"""User question: {inp.question} (type: {inp.question_type})
Birth data: {inp.birth.model_dump_json()}  Name: {inp.name or 'not provided'}
Moment of consultation: {state['moment']}

Your deterministic board (JSON). Cite concrete entries from it:
{board_text}

Return: stance_summary (80-200 English words, this school's answer), key_findings (3-6 bullets citing board entries),
verdict_grade (one of 大吉/吉/小吉/平/小凶/凶/条件性), confidence (0-1), timing_note (if applicable), advice (actionable)."""
    else:
        user_prompt = f"""用户问题：{inp.question}（类型：{inp.question_type}）
出生信息：{inp.birth.model_dump_json()}  姓名：{inp.name or '未提供'}
占问时刻：{state['moment']}

你的排盘引擎输出如下盘面（JSON），请严格依据盘面与本派理论作答：
{board_text}

要求输出：对用户问题的本派结论（stance_summary，80~200字）、盘面关键依据（key_findings 3~6条，须引用盘面具体条目）、
verdict_grade（大吉/吉/小吉/平/小凶/凶/条件性）、confidence(0~1)、timing_note（应期或时机，如适用）、advice（行动建议）。"""

    writer({"type": "reading_start", "school": school_id, "name": display_name})
    try:
        reading: SchoolReading = await llm.json(sys_prompt, user_prompt, SchoolReading)
    except Exception as e:
        writer({"type": "school_dropped", "school": school_id, "name": display_name,
                "reason": f"解读调用失败：{type(e).__name__}"})
        return {
            "errors": [{"where": "reading", "school": display_name,
                        "msg": f"解读调用失败退场：{type(e).__name__}: {e}"}],
        }
    reading.school_id = school_id
    reading.school_name = display_name
    reading.engine_name = spec.engine_id or ""
    reading.board = board

    writer({
        "type": "reading_done", "school": school_id, "name": display_name,
        "stance": reading.stance_summary, "grade": reading.verdict_grade,
        "confidence": reading.confidence,
    })
    return {"readings": [reading.model_dump()]}


async def debate_node(state: dict) -> dict:
    """对抗辩论节点：某门派在某一轮的驳斥/坚持/让步 + 更新立场。"""
    writer = safe_writer()
    school_id = state["school_id"]
    spec = SCHOOL_MAP[school_id]
    locale = state.get("locale") or "zh"
    display_name = spec.name_en if locale == "en" else spec.name
    rnd = state["round"]
    agenda = state["agenda"]
    own = state["own"]
    others = state["others"]  # [{school_id,name,direction,confidence,key_reason,topic_id,title}]
    question = state["question"]

    others_digest = "\n".join(
        f"- {o['name']}（对议题「{o['title']}」立场 {o['direction']} 置信{o['confidence']:.2f}）：{o['key_reason']}"
        for o in others
    ) or "（首轮：各派刚完成立论）"

    llm = _llm()
    sys_prompt = (f"{spec.persona}\n\n{INTAKE_NOTE}\n\n{DEBATE_PROTOCOL}\n\n"
                  f"{language_directive(locale)}\n\n{anti_anxiety_directive(locale)}")
    own_board = json.dumps(own.get("board") or {}, ensure_ascii=False, default=str)[:1500]
    if locale == "en":
        user_prompt = f"""User question: {question}
Debate round {rnd}. Agenda:
{json.dumps([{'id': t['id'], 'title': t['title'], 'focus': t.get('focus','')} for t in agenda], ensure_ascii=False)}

Your board excerpt (you must cite concrete entries when arguing):
{own_board}

Your previous stance:
{own.get('stance_summary', '')}
Key findings: {'; '.join(own.get('key_findings', [])[:4])}

Other schools' positions:
{others_digest}

Speak in English:
1. speech: 150-300 words addressed to the user. Round 1: state your positions and challenge the school you most disagree with. Later rounds: answer attacks first, then hold (with new evidence) or concede (explain the revision), and you may attack once more.
2. action: attack / hold / concede; target_school_id required for attack, chosen from: __IDS__.
3. positions: current stance per topic (direction/confidence/key_reason/scope).
   Topic ids must come from: {', '.join(t['id'] for t in agenda)}."""
    else:
        user_prompt = f"""用户问题：{question}
【第 {rnd} 轮辩论】议题：
{json.dumps([{'id': t['id'], 'title': t['title'], 'focus': t.get('focus','')} for t in agenda], ensure_ascii=False)}

你的排盘盘面（节选，立论驳斥必须引用其中具体条目）：
{own_board}

你的初始立论（上一轮立场）：
{own.get('stance_summary', '')}
关键依据：{'；'.join(own.get('key_findings', [])[:4])}

其他门派立场摘要：
{others_digest}

请发言：
1. speech：一段面向用户的当庭发言（150~300字）。若为第1轮：阐述你方对各议题立场并点名你最不认同的一派观点予以驳斥；若非首轮：优先回应针对你的攻击，可坚持（补新盘面证据）或让步（说明为何修正），并可再主动出击一次。
2. action：attack（点名驳斥）/ hold（坚持立场）/ concede（让步修正）；target_school_id：被攻击者（attack 时必填，必须从以下 id 中选：__IDS__）。
3. positions：对每个议题给出你方当前立场（direction/confidence/key_reason/scope），让步时相应调整。
   议题 id 必须取自上面列表：{', '.join(t['id'] for t in agenda)}。"""

    valid_targets = [i for i in state.get("peer_ids", []) if i != school_id]
    user_prompt = user_prompt.replace("__IDS__", ", ".join(valid_targets) or "（无）")

    writer({"type": "debate_start", "school": school_id, "name": display_name, "round": rnd})
    if llm.fake:  # 离线测试脚手架：为真实议题生成模拟立场（生产路径不走此分支）
        import random as _r
        from ..models import DebateAction as _DA, Position as _P
        rng = _r.Random(f"{state['school_id']}:{rnd}")
        speech = ("[Offline simulation] On my board the pattern holds. I press the school that ignores "
                  "timing and keep my position with concrete evidence." if locale == "en"
                  else "（离线模拟发言）依本派盘面，立场如述。")
        reason = ("(simulated) supported by concrete board evidence" if locale == "en"
                  else "（模拟）盘面证据支撑")
        action = _DA(
            school_id=school_id, round=rnd, action="hold", speech=speech,
            positions=[_P(school_id=school_id, topic_id=t["id"], round=rnd,
                          direction=rng.choice(["positive", "negative", "neutral", "conditional"]),
                          confidence=round(rng.uniform(0.4, 0.9), 2),
                          key_reason=reason, scope="") for t in agenda],
        )
        action.school_id, action.round = school_id, rnd
        pos_dicts = [p.model_dump() for p in action.positions]
        writer({"type": "debate_done", "school": school_id, "name": display_name, "round": rnd,
                "action": "hold", "target": None, "speech": action.speech, "positions": pos_dicts})
        return {"debate_log": [{
            "round": rnd, "school_id": school_id, "school_name": spec.name,
            "action": "hold", "target_school_id": None,
            "speech": action.speech, "positions": pos_dicts,
        }], "positions": pos_dicts}
    try:
        action: DebateAction = await llm.json(sys_prompt, user_prompt, DebateAction)
    except Exception as e:
        # 严格模式：发言失败不伪造，记错误并跳过本回合
        writer({"type": "debate_failed", "school": school_id, "name": display_name, "round": rnd})
        return {"errors": [{"where": "debate", "school": display_name, "round": rnd,
                            "msg": f"发言生成失败：{type(e).__name__}: {e}"}]}
    action.school_id = school_id
    action.round = rnd
    valid_ids = {t["id"] for t in agenda}
    action.positions = [p for p in action.positions if p.topic_id in valid_ids]
    if action.target_school_id and action.target_school_id not in valid_targets:
        action.target_school_id = None  # 编造的 id 一律清洗

    pos_dicts = [p.model_dump() for p in action.positions]
    writer({
        "type": "debate_done", "school": school_id, "name": display_name, "round": rnd,
        "action": action.action, "target": action.target_school_id, "speech": action.speech,
        "positions": pos_dicts,
    })
    turn = {
        "round": rnd, "school_id": school_id, "school_name": display_name,
        "action": action.action, "target_school_id": action.target_school_id,
        "speech": action.speech, "positions": pos_dicts,
    }
    return {"debate_log": [turn], "positions": pos_dicts}


async def vote_node(state: dict) -> dict:
    """投票节点：每派对每个议题投出自己支持的结论。"""
    writer = safe_writer()
    school_id = state["school_id"]
    spec = SCHOOL_MAP[school_id]
    locale = state.get("locale") or "zh"
    display_name = spec.name_en if locale == "en" else spec.name
    topics = state["topics"]
    my_positions = state["my_positions"]

    llm = _llm()
    sys_prompt = (f"{spec.persona}\n\n{INTAKE_NOTE}\n\n{VOTE_INSTRUCTION}\n\n"
                  f"{language_directive(locale)}\n\n{anti_anxiety_directive(locale)}")
    topics_text = "\n".join(
        f"- 议题{t['id']}「{t['title']}」：各方结论有：{'; '.join(t['claims'])}" for t in topics
    )
    if locale == "en":
        user_prompt = f"""User question: {state['question']}

Topics and final claims:
{topics_text}

Your final positions from the debate:
{json.dumps(my_positions, ensure_ascii=False)}

Vote topic by topic in English (one vote each): claim = the concrete conclusion you endorse; reason = cite your board; confidence = 0-1."""
    else:
        user_prompt = f"""用户问题：{state['question']}

议题与各方最终结论：
{topics_text}

你在辩论中的最终立场：
{json.dumps(my_positions, ensure_ascii=False)}

请逐议题投票（每议题一票）：claim 写你支持的具体结论（可融合他人表述但必须是你真实认可的）、reason 引用本派盘面依据、confidence 置信度。"""

    writer({"type": "vote_start", "school": school_id, "name": display_name})
    if llm.fake:  # 离线测试脚手架
        pos_map = {p.get("topic_id"): p for p in my_positions}
        fake_votes = [Vote(school_id=school_id, topic_id=t["id"],
                           claim=(f"(simulated) conclusion on {t['title']}" if locale == "en"
                                  else f"（模拟）{t['title']}之结论"),
                           reason=("(offline simulated vote)" if locale == "en" else "（离线模拟票）"),
                           confidence=0.5) for t in topics]
        writer({"type": "vote_done", "school": school_id, "name": display_name,
                "votes": [v.model_dump() for v in fake_votes]})
        return {"votes": [v.model_dump() for v in fake_votes]}
    try:
        from ..models import VoteOutput

        out: VoteOutput = await llm.json(sys_prompt, user_prompt, VoteOutput)
        valid_ids = {t["id"] for t in topics}
        votes_out = [v for v in out.votes if v.topic_id in valid_ids]
    except Exception as e:
        # 严格模式：投票失败即明示弃权，不代投
        writer({"type": "vote_failed", "school": school_id, "name": display_name})
        return {"errors": [{"where": "vote", "school": display_name,
                            "msg": f"投票失败弃权：{type(e).__name__}: {e}"}]}
    if not votes_out:
        return {"errors": [{"where": "vote", "school": display_name, "msg": "投票输出为空，弃权"}]}
    for v in votes_out:
        v.school_id = school_id

    writer({"type": "vote_done", "school": school_id, "name": display_name,
            "votes": [v.model_dump() for v in votes_out]})
    return {"votes": [v.model_dump() for v in votes_out]}
