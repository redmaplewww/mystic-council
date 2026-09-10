"""门派 Agent 节点：解读（排盘→立论）、对抗辩论、投票。

每个节点是异步函数，由主图经 Send 动态分发（并行）。
LLM 失败时降级：读盘仍完成，解读以模板填充（degraded 标记）。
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
from ..engines import EngineError, run_engine
from ..llm import MysticLLM
from ..models import SchoolReading, DebateAction, Vote
from ..schools.registry import SCHOOL_MAP
from ..prompts.protocol import DEBATE_PROTOCOL, INTAKE_NOTE, VOTE_INSTRUCTION


def _llm() -> MysticLLM:
    return MysticLLM()


async def reading_node(state: dict) -> dict:
    """门派解读节点：确定性排盘 → LLM 依本派人设解读（结构化）。"""
    writer = safe_writer()
    school_id = state["school_id"]
    spec = SCHOOL_MAP[school_id]
    user_input = state["user_input"]
    from ..models import CouncilInput

    inp = CouncilInput.model_validate(user_input)
    moment = datetime.fromisoformat(state["moment"])
    ritual = (state.get("rituals") or {}).get(school_id)
    seed = state["seed"]

    # 1) 确定性排盘
    board: dict = {}
    degraded = False
    engine_err = ""
    writer({"type": "engine_start", "school": school_id, "name": spec.name})
    try:
        board = run_engine(school_id, inp, moment, ritual, seed)
    except EngineError as e:
        degraded = True
        engine_err = str(e)
    except Exception as e:  # 引擎意外异常
        degraded = True
        engine_err = f"{type(e).__name__}: {e}"

    # 2) LLM 解读
    llm = _llm()
    sys_prompt = f"{spec.persona}\n\n{INTAKE_NOTE}"
    board_text = json.dumps(board, ensure_ascii=False, default=str) if board else f"（排盘引擎不可用：{engine_err}）"
    user_prompt = f"""用户问题：{inp.question}（类型：{inp.question_type}）
出生信息：{inp.birth.model_dump_json()}  姓名：{inp.name or '未提供'}
占问时刻：{state['moment']}

你的排盘引擎输出如下盘面（JSON），请严格依据盘面与本派理论作答：
{board_text}

要求输出：对用户问题的本派结论（stance_summary，80~200字）、盘面关键依据（key_findings 3~6条，须引用盘面具体条目）、
verdict_grade（大吉/吉/小吉/平/小凶/凶/条件性）、confidence(0~1)、timing_note（应期或时机，如适用）、advice（行动建议）。"""

    writer({"type": "reading_start", "school": school_id, "name": spec.name})
    try:
        reading: SchoolReading = await llm.json(sys_prompt, user_prompt, SchoolReading)
    except Exception as e:
        degraded = True
        reading = SchoolReading(
            school_id=school_id, school_name=spec.name, ok=False, degraded=True,
            engine_name=spec.engine_id or "", stance_summary=f"（解读生成失败：{e}）",
            key_findings=[], verdict_grade="平", confidence=0.3, board=board,
        )
    reading.school_id = school_id
    reading.school_name = spec.name
    reading.engine_name = spec.engine_id or ""
    if llm.fake:  # fake 模式会随机填簿记字段，强制用真实值
        reading.degraded = degraded
        reading.caveats = []
    reading.degraded = degraded or reading.degraded
    reading.board = board
    if engine_err:
        reading.caveats = list(reading.caveats or []) + [f"引擎降级：{engine_err}（本派以纯理论推演）"]

    writer({
        "type": "reading_done", "school": school_id, "name": spec.name,
        "stance": reading.stance_summary, "grade": reading.verdict_grade,
        "confidence": reading.confidence, "degraded": reading.degraded,
    })
    return {"readings": [reading.model_dump()]}


async def debate_node(state: dict) -> dict:
    """对抗辩论节点：某门派在某一轮的驳斥/坚持/让步 + 更新立场。"""
    writer = safe_writer()
    school_id = state["school_id"]
    spec = SCHOOL_MAP[school_id]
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
    sys_prompt = f"{spec.persona}\n\n{INTAKE_NOTE}\n\n{DEBATE_PROTOCOL}"
    user_prompt = f"""用户问题：{question}
【第 {rnd} 轮辩论】议题：
{json.dumps([{'id': t['id'], 'title': t['title'], 'focus': t.get('focus','')} for t in agenda], ensure_ascii=False)}

你的初始立论（上一轮立场）：
{own.get('stance_summary', '')}
关键依据：{'；'.join(own.get('key_findings', [])[:4])}

其他门派立场摘要：
{others_digest}

请发言：
1. speech：一段面向用户的当庭发言（150~300字）。若为第1轮：阐述你方对各议题立场并点名你最不认同的一派观点予以驳斥；若非首轮：优先回应针对你的攻击，可坚持（补新盘面证据）或让步（说明为何修正），并可再主动出击一次。
2. action：attack（点名驳斥）/ hold（坚持立场）/ concede（让步修正）；target_school_id：被攻击者（attack 时必填）。
3. positions：对每个议题给出你方当前立场（direction/confidence/key_reason/scope），让步时相应调整。
   议题 id 必须取自上面列表：{', '.join(t['id'] for t in agenda)}。"""

    writer({"type": "debate_start", "school": school_id, "name": spec.name, "round": rnd})
    try:
        action: DebateAction = await llm.json(sys_prompt, user_prompt, DebateAction)
    except Exception as e:
        action = DebateAction(
            school_id=school_id, round=rnd, action="hold", speech=f"（发言生成失败：{e}）",
            positions=[],
        )
    action.school_id = school_id
    action.round = rnd
    valid_ids = {t["id"] for t in agenda}
    action.positions = [p for p in action.positions if p.topic_id in valid_ids]

    pos_dicts = [p.model_dump() for p in action.positions]
    writer({
        "type": "debate_done", "school": school_id, "name": spec.name, "round": rnd,
        "action": action.action, "target": action.target_school_id, "speech": action.speech,
        "positions": pos_dicts,
    })
    turn = {
        "round": rnd, "school_id": school_id, "school_name": spec.name,
        "action": action.action, "target_school_id": action.target_school_id,
        "speech": action.speech, "positions": pos_dicts,
    }
    return {"debate_log": [turn], "positions": pos_dicts}


async def vote_node(state: dict) -> dict:
    """投票节点：每派对每个议题投出自己支持的结论。"""
    writer = safe_writer()
    school_id = state["school_id"]
    spec = SCHOOL_MAP[school_id]
    topics = state["topics"]
    my_positions = state["my_positions"]

    llm = _llm()
    sys_prompt = f"{spec.persona}\n\n{INTAKE_NOTE}\n\n{VOTE_INSTRUCTION}"
    topics_text = "\n".join(
        f"- 议题{t['id']}「{t['title']}」：各方结论有：{'; '.join(t['claims'])}" for t in topics
    )
    user_prompt = f"""用户问题：{state['question']}

议题与各方最终结论：
{topics_text}

你在辩论中的最终立场：
{json.dumps(my_positions, ensure_ascii=False)}

请逐议题投票（每议题一票）：claim 写你支持的具体结论（可融合他人表述但必须是你真实认可的）、reason 引用本派盘面依据、confidence 置信度。"""

    writer({"type": "vote_start", "school": school_id, "name": spec.name})
    votes_out: list[Vote] = []
    try:
        from ..models import VoteOutput

        out: VoteOutput = await llm.json(sys_prompt, user_prompt, VoteOutput)
        valid_ids = {t["id"] for t in topics}
        votes_out = [v for v in out.votes if v.topic_id in valid_ids]
    except Exception as e:
        votes_out = []
    if not votes_out:  # 兜底：用自身立场作为投票
        for t in topics:
            pos = next((p for p in my_positions if p.get("topic_id") == t["id"]), None)
            votes_out.append(Vote(
                school_id=school_id, topic_id=t["id"],
                claim=pos["key_reason"] if pos else t["claims"][0] if t["claims"] else "（弃权）",
                reason="（按辩论立场自动落票）", confidence=pos["confidence"] if pos else 0.5,
            ))
    for v in votes_out:
        v.school_id = school_id

    writer({"type": "vote_done", "school": school_id, "name": spec.name,
            "votes": [v.model_dump() for v in votes_out]})
    return {"votes": [v.model_dump() for v in votes_out]}
