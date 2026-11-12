"""人生轨迹推演：骨架节点 → 未来时刻排盘 → 宗师精解 → 分身决策 → 主线+岔路 → 综述。

可靠性：节点年份来自确定性引擎时间轴（nodes.py）；每节点排盘以未来时刻调用确定性引擎；
LLM 只做解读/出题/决策/叙事。决策产生的状态（carry_state）在节点间传递，
让"分身的选择"真正改变后续节点的语境。全部事件流式落库，前端轮询渐进渲染。
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..engines import EngineError, run_engine
from ..llm import MysticLLM
from ..models import CouncilInput, SchoolReading
from ..schools.registry import SCHOOL_MAP, check_requirements
from .nodes import KIND_CN, extract_skeleton
from .persona import DOMAIN_CN, PersonaAgent
from .profile import AvatarProfile

ARCHIVE_DIR = Path("archives")

# 各问题类型的优先门派（确定性；缺输入自动降级）
_PREFERRED = {
    "career": ["bazi", "ziwei", "heluo", "jiuxing", "taiyi", "tarot"],
    "wealth": ["bazi", "ziwei", "taiyi", "cartomancy", "tarot"],
    "marriage": ["bazi", "ziwei", "qiuqian", "tarot", "meihua"],
    "health": ["bazi", "ziwei", "ogham", "qiuqian", "tarot"],
    "education": ["bazi", "ziwei", "mayan", "numerology", "tarot"],
    "timing": ["bazi", "jiuxing", "vedic", "tarot"],
    "event": ["liuyao", "meihua", "qimen", "liuren", "tarot"],
    "general": ["bazi", "ziwei", "tarot", "qiuqian"],
}

_NODE_READ_INSTRUCTION = """【节点精解要求】为用户的人生轨迹节点做本派解读（简明版，供多流派会诊汇总用）：
- stance_summary：60~150字，直接回答该节点问题，给出该时段的吉凶与性质；若你派盘面对
  事业/感情/健康/人际等其他面向也有明确信号，顺带一句点到；
- key_findings：2~4条，必须引用盘面具体条目；
- timing_note：该节点前后更精确的时机窗口（如适用）；
- advice：1~2条本派风格建议。"""

# 全域六面：每个关键节点都逐面裁决，保证健康/人际等"乱七八糟的角度"不被漏掉
FACETS = ["事业", "财运", "感情婚姻", "健康", "人际关系", "心性成长"]

_CONSENSUS_SYSTEM = f"""你是轨迹节点综合判官，主持一场"多流派会诊"。多个不同范式的门派
（命理格局派/卜筮断事派/三式/西方占星等）对同一人生节点（同一未来时刻）给出了各自的盘面解读。
你的职责不是求平均，而是像专家团一样综合：
1. facet_verdicts：按六个面向逐项裁决——{FACETS}。每个面向给 grade + summary（60~120字）+ timing，
   并在 supporting_schools 列出支持该判断的门派名；若所有门派盘面都不涉及某面向，grade 用"平"、
   summary 写明"诸派盘面未及此域"，不许硬编；
2. grade / summary / timing：该节点的整体结论（多数派倾向）；
3. dissent：流派之间的真实分歧——谁与谁结论不一致、差在哪个判断上；分歧不许和稀泥抹平，
   少数派意见完整保留；诸派一致则写"诸派结论一致"。
只依据给出的各派解读，不新增断语；流派间置信度差异可在 summary 中体现。"""


class _NodeQuestion(BaseModel):
    question: str = Field(description="以分身口吻对该节点的具体关切，30~80字")
    question_type: Literal["career", "wealth", "marriage", "health", "education",
                           "event", "timing", "general"] = "general"


class FacetVerdict(BaseModel):
    """节点在单一面向（事业/健康/人际…）上的会诊裁决。"""

    facet: str
    grade: Literal["大吉", "吉", "小吉", "平", "小凶", "凶", "条件性"] = "平"
    summary: str = ""
    timing: str = ""
    supporting_schools: list[str] = Field(default_factory=list)


class _Consensus(BaseModel):
    grade: Literal["大吉", "吉", "小吉", "平", "小凶", "凶", "条件性"] = "平"
    summary: str = ""
    timing: str = ""
    key_points: list[str] = Field(default_factory=list)
    facet_verdicts: list[FacetVerdict] = Field(default_factory=list)
    dissent: str = ""


class _BranchOut(BaseModel):
    narrative: str = Field(description="这条支线此后2~3年的走向叙事（120~250字）")
    outcome: str = Field(description="一句话结局概括")
    risk: str = Field(description="这条支线最大的风险点")


class TrajectoryNode(BaseModel):
    node_id: str
    year: int
    age: Optional[int] = None
    kind: str
    kind_cn: str
    label: str
    sources: list[str] = Field(default_factory=list)
    question: str
    question_type: str
    school_ids: list[str] = Field(default_factory=list)
    readings: list[dict] = Field(default_factory=list)     # SchoolReading dumps（含盘面，审计可复现）
    consensus: dict = Field(default_factory=dict)
    decision: dict = Field(default_factory=dict)
    carry_state: dict = Field(default_factory=dict)


class ForkBranch(BaseModel):
    parent_node_id: str
    parent_year: int
    option: dict = Field(default_factory=dict)   # {id, label, choice}
    year: int
    school_id: str = ""
    reading: Optional[dict] = None
    narrative: str = ""
    outcome: str = ""
    risk: str = ""


class TrajectoryConfig(BaseModel):
    domains: list[str] = Field(default_factory=lambda: ["general"])
    horizon_years: int = 10
    node_budget: int = 6
    schools_per_node: int = 4
    fork: bool = True


# ---------------- 门派选择（领域擅长打底 + 范式多样性会诊） ----------------

# 跨范式池：同一范式内结论高度相关（如八字/紫微同出命理格局观），
# 会诊必须跨范式取样，避免"一家之言"被当成综合意见
_FACTION_POOLS: list[tuple[str, list[str]]] = [
    ("卜筮", ["liuyao", "meihua", "qiuqian"]),
    ("西方", ["astrology", "vedic", "tarot", "numerology"]),
    ("三式", ["qimen", "liuren", "taiyi"]),
    ("命理", ["bazi", "ziwei", "chenggu", "heluo"]),
    ("世界", ["jiuxing", "mayan"]),
    ("现代", ["humandesign"]),
]


def pick_schools(question_type: str, inp: CouncilInput, limit: int = 4) -> list[str]:
    """先取该领域最擅长的门派（至多两位打底），再跨范式补位，最后兜底零要求门派。"""
    def ready(sid: str) -> bool:
        spec = SCHOOL_MAP.get(sid)
        return bool(spec) and not check_requirements(spec, inp)

    pref = [sid for sid in _PREFERRED.get(question_type, _PREFERRED["general"]) if ready(sid)]
    out: list[str] = pref[:max(1, limit // 2)]  # 领域打底至多占半数名额，余量留给跨范式
    for _, pool in _FACTION_POOLS:
        if len(out) >= limit:
            break
        for sid in pool:  # 每范式最多补一位
            if ready(sid) and sid not in out:
                out.append(sid)
                break
    for sid in pref:  # 领域擅长剩余补位
        if len(out) >= limit:
            break
        if sid not in out:
            out.append(sid)
    for sid in ("liuyao", "meihua", "tarot", "qiuqian", "cartomancy", "runes"):
        if len(out) >= limit:
            break
        if ready(sid) and sid not in out:
            out.append(sid)
    return out[:limit]


def _future_moment(year: int) -> datetime:
    return datetime(year, 6, 15, 12, 0, tzinfo=timezone(timedelta(hours=8)))


# ---------------- 单节点推演 ----------------

async def _read_one_school(llm: MysticLLM, school_id: str, inp: CouncilInput,
                           question: str, question_type: str, moment: datetime,
                           seed: str) -> dict:
    spec = SCHOOL_MAP[school_id]
    board = run_engine(school_id, inp, moment, None, seed)
    reading = SchoolReading(school_id=school_id, school_name=spec.name,
                            engine_name=spec.engine_id or "", stance_summary="")
    if llm.fake:
        reading.stance_summary = f"（离线模拟）{spec.name}：该时段盘面平稳，宜谋定后动，机会与风险并存。"
        reading.key_findings = ["盘面已成，关键条目如上", "时机以节点前后半年为要"]
        reading.verdict_grade, reading.confidence = "平", 0.5
        reading.timing_note, reading.advice = "节点前后半年", "（模拟）先备后动"
    else:
        sys_prompt = f"{spec.persona}\n\n{_NODE_READ_INSTRUCTION}"
        user_prompt = f"""节点问题：{question}（类型：{question_type}）
推演时刻：{moment.isoformat(timespec='seconds')}（未来时刻确定性排盘）
用户出生：{json.dumps(inp.birth.model_dump(), ensure_ascii=False)}

盘面（解读必须引用其中条目）：
{json.dumps(board, ensure_ascii=False, default=str)}"""
        out = await llm.json(sys_prompt, user_prompt, SchoolReading)
        out.school_id, out.school_name, out.engine_name = school_id, spec.name, spec.engine_id or ""
        reading = out
    reading.board = board
    return reading.model_dump()


async def _formulate_question(agent: PersonaAgent, node: dict, domains: list[str],
                              carry_state: dict) -> _NodeQuestion:
    primary = DOMAIN_CN.get(domains[0] if domains else "general", "综合运势")
    if agent.llm.fake:
        return _NodeQuestion(
            question=f"{node['year']}年（{KIND_CN.get(node['kind'], node['kind'])}）{primary}上该注意什么？",
            question_type=domains[0] if domains else "general")
    sys_prompt = agent.system_prompt("decide") + "\n\n【出题任务】以你（分身）的口吻，把这个命理节点转成你最想弄清楚的具体人生问题。"
    user_prompt = f"""节点：{node['year']}年，{node['label']}（来源：{node['sources']}）
主推演方向：{primary}；此前决策带来的现状：{json.dumps(carry_state, ensure_ascii=False) or '（初始状态）'}
输出一个具体问题（question）与问题类型（question_type）。"""
    return await agent.llm.json(sys_prompt, user_prompt, _NodeQuestion)


_FACET_ALIAS = {"事业": "事业", "工作": "事业", "职业": "事业", "财运": "财运", "财富": "财运",
                "财": "财运", "感情婚姻": "感情婚姻", "感情": "感情婚姻", "婚姻": "感情婚姻",
                "婚恋": "感情婚姻", "健康": "健康", "身体": "健康", "人际关系": "人际关系",
                "人际": "人际关系", "社交": "人际关系", "人缘": "人际关系", "心性成长": "心性成长",
                "心性": "心性成长", "成长": "心性成长", "学业": "心性成长"}


def _sanitize_facets(cons: _Consensus) -> _Consensus:
    """分面裁决后处理：别名归一、去重、缺面补"诸派未及"，保证六面齐全可比。"""
    canonical: dict[str, FacetVerdict] = {}
    for fv in cons.facet_verdicts:
        key = _FACET_ALIAS.get((fv.facet or "").strip())
        if key and key not in canonical:
            fv.facet = key
            canonical[key] = fv
    for f in FACETS:
        if f not in canonical:
            canonical[f] = FacetVerdict(facet=f, grade="平", summary="诸派盘面未及此域")
    cons.facet_verdicts = [canonical[f] for f in FACETS]
    return cons


async def _consensus(llm: MysticLLM, question: str, readings: list[dict]) -> _Consensus:
    if llm.fake:
        return _sanitize_facets(_Consensus(
            grade="平", summary="（离线模拟）各派结论接近：该节点以稳为主，宜蓄势待时。",
            timing="节点前后半年", key_points=["（模拟）多派均示平稳"],
            facet_verdicts=[FacetVerdict(facet=f, grade="平",
                                         summary="（离线模拟）该面向平稳。",
                                         supporting_schools=[r["school_name"] for r in readings][:2])
                            for f in FACETS[:3]],
            dissent="（离线模拟）诸派结论一致"))
    brief = [{"school": r["school_name"], "grade": r["verdict_grade"],
              "summary": r["stance_summary"], "timing": r["timing_note"]} for r in readings]
    cons = await llm.json(_CONSENSUS_SYSTEM,
                          f"节点问题：{question}\n各派解读：\n{json.dumps(brief, ensure_ascii=False)}",
                          _Consensus)
    return _sanitize_facets(cons)


# ---------------- 岔路 ----------------

def _pick_fork_node(nodes: list[TrajectoryNode]) -> Optional[TrajectoryNode]:
    """确定性选分叉点：优先命理级节点（大运/大运切换）且吉凶非平；否则取中间节点。"""
    strong = [n for n in nodes if n.kind in ("dayun", "dasha")
              and (n.consensus or {}).get("grade") not in ("平", "", None)]
    if strong:
        return strong[-1]
    graded = [n for n in nodes if (n.consensus or {}).get("grade") not in ("平", "", None)]
    if graded:
        return graded[len(graded) // 2]
    return nodes[len(nodes) // 2] if len(nodes) >= 3 else None


async def _run_branch(llm: MysticLLM, agent: PersonaAgent, inp: CouncilInput,
                      node: TrajectoryNode, option: dict, question_type: str) -> ForkBranch:
    year = node.year + 2
    branch = ForkBranch(parent_node_id=node.node_id, parent_year=node.year,
                        option=option, year=year)
    readings: list[dict] = []
    try:  # 支线也跨范式双派参断
        for sid in pick_schools(question_type, inp, limit=2):
            readings.append(await _read_one_school(
                llm, sid, inp, node.question, question_type, _future_moment(year),
                f"fork-{node.node_id}-{option['id']}-{sid}"))
    except (EngineError, Exception):
        pass
    if readings:
        branch.school_id = ",".join(r["school_id"] for r in readings)

    if llm.fake:
        branch.narrative = (f"（离线模拟）若在 {node.year} 年选择「{option['label']}」，支线走向以稳中有进为主，"
                            "两年后格局渐开，但需防节奏过快带来的消耗。")
        branch.outcome, branch.risk = "（模拟）稳中有进", "（模拟）节奏风险"
    else:
        sys_prompt = agent.system_prompt("decide") + "\n\n【支线推演任务】假如本人在该节点选择了另一条路，推演这条支线。"
        reading_brief = [{"school": r["school_name"], "grade": r["verdict_grade"],
                          "summary": r["stance_summary"]} for r in readings]
        user_prompt = f"""原节点：{node.year}年 {node.label}（主线综合：{node.consensus}）
本人主线选择：{node.decision.get('choice', '')}；现在假设选择：{option['label']}
该选择 {year} 年的盘面（多派）：{json.dumps(reading_brief, ensure_ascii=False)}
以分身视角推演这条支线（结合画像会如何走），并给出最大风险点。"""
        try:
            out = await llm.json(sys_prompt, user_prompt, _BranchOut)
            branch.narrative, branch.outcome, branch.risk = out.narrative, out.outcome, out.risk
        except Exception:
            branch.narrative = "（支线推演调用失败，已跳过）"
    return branch


# ---------------- 综述 ----------------

_SYNTH_SYSTEM = """你是人生轨迹综述官。基于主线各节点的多流派会诊结论（含全域六面裁决与流派分歧）、
分身决策、以及岔路支线，写一份轨迹综述 markdown（不调用工具）：
第一行：一句总标题（不要前缀符号）；
"## 主线脉络"：按时间顺序串起各节点（年份+节点+会诊结论+分身的选择），叙事有因果感；
"## 全域六面走势"：跨节点横向总结六个面向（事业/财运/感情婚姻/健康/人际关系/心性成长）
各自的总体走势与最需注意的年份；
"## 岔路对照"：分叉点两条路的对比（若空则省略本节）；
"## 分身的话"：以分身第一人称写 3~5 句自我对话（像用户本人的语气）；
"## 提醒"：2~3条克制、诚实的注意事项（含"命理推演仅为一种视角"的免责表述）。
要求：忠实呈现凶象节点与流派分歧不回避；分身决策必须与给出的人格依据一致。"""


def _build_markdown(run_id: str, direction: dict, config: TrajectoryConfig,
                    nodes: list[TrajectoryNode], branches: list[ForkBranch]) -> str:
    if not nodes:
        return "（无节点：请检查生辰档案是否完整，或扩大推演时间窗）"
    lines = ["# 人生轨迹推演", "",
             f"- 推演方向：{'、'.join(DOMAIN_CN.get(d, d) for d in config.domains)}"
             f"｜时间窗：未来 {config.horizon_years} 年｜节点数：{len(nodes)}｜会诊范式：多流派跨范式",
             f"- 方向理由：{direction.get('rationale', '')}", ""]
    for n in nodes:
        cons = n.consensus or {}
        lines += [f"## {n.year} 年（约{n.age or '?'}岁）· {n.kind_cn}", f"- 命理锚点：{n.label}",
                  f"- 分身之问：{n.question}", f"- 会诊综合：{cons.get('grade', '?')}——{cons.get('summary', '')}",
                  f"- 分歧记录：{cons.get('dissent', '') or '（未记录）'}",
                  f"- 分身决策：{(n.decision or {}).get('choice', '')}——{(n.decision or {}).get('rationale', '')}",
                  "", "### 全域六面", ""]
        for fv in cons.get("facet_verdicts") or []:
            schools = "、".join(fv.get("supporting_schools") or []) or "—"
            lines.append(f"- **{fv.get('facet')}（{fv.get('grade')}）**：{fv.get('summary', '')}"
                         f"{'（时机：' + fv['timing'] + '）' if fv.get('timing') else ''}〔支持：{schools}〕")
        lines += ["", f"- 参断门派：{'、'.join(n.school_ids)}", ""]
    if branches:
        lines.append("## 岔路支线")
        for b in branches:
            lines += [f"- {b.parent_year}+2 年（{b.year}）选「{b.option.get('label', '')}」〔{b.school_id}〕："
                      f"{b.outcome}——{b.narrative}",
                      f"  - 风险：{b.risk}", ""]
    return "\n".join(lines)


# ---------------- 主流程 ----------------

async def execute_run(run_id: str, profile: AvatarProfile, direction: dict,
                      config: TrajectoryConfig) -> None:
    """后台执行完整推演；进度经 memory_store 增量落库（前端轮询）。"""
    from ..api import memory_store

    def progress(phase: str, event: str, nodes_done: int = 0, status: str = "running") -> None:
        p = memory_store.get_avatar_run(run_id)
        doc = (p.get("progress") or {}) if p else {}
        events = doc.get("events", [])
        events.append({"ts": datetime.now().isoformat(timespec="seconds"),
                       "phase": phase, "event": event})
        memory_store.save_avatar_run(run_id, direction, status,
                                     progress={"events": events[-60:], "nodes_done": nodes_done,
                                               "total": config.node_budget, "phase": phase})

    try:
        memory_store.save_avatar_run(run_id, direction, "running",
                                     progress={"events": [], "nodes_done": 0,
                                               "total": config.node_budget, "phase": "init"})
        llm = MysticLLM()
        agent = PersonaAgent(profile)
        birth = profile.facts.birth or {}
        inp = CouncilInput(question="人生轨迹推演", question_type=config.domains[0],
                           birth=birth, name=profile.facts.name)

        # 1) 骨架
        progress("skeleton", "提取命理时间轴关键节点…")
        skeleton = extract_skeleton(birth, config.horizon_years, family=str(profile.facts.family.value or ""))
        if not skeleton:
            raise RuntimeError("未提取到任何关键节点：请补全生辰档案（出生日期+性别）或扩大时间窗")
        skeleton.sort(key=lambda c: (-{"dayun": 40, "dasha": 35, "transit": 25, "milestone": 10}.get(c["kind"], 0), c["year"]))
        selected = skeleton[:config.node_budget]
        selected.sort(key=lambda c: c["year"])

        # 2) 主线节点循环
        nodes: list[TrajectoryNode] = []
        carry_state: dict[str, str] = {}
        for i, cand in enumerate(selected):
            nq = await _formulate_question(agent, cand, config.domains, carry_state)
            progress("nodes", f"{cand['year']}年：{nq.question[:30]}…", nodes_done=i)
            moment = _future_moment(cand["year"])
            readings: list[dict] = []
            for sid in pick_schools(nq.question_type, inp, config.schools_per_node):
                try:
                    readings.append(await _read_one_school(llm, sid, inp, nq.question,
                                                           nq.question_type, moment,
                                                           f"{run_id}-{i}-{sid}"))
                except (EngineError, Exception):
                    continue  # 单派失败不阻断节点
            cons = await _consensus(llm, nq.question, readings) if readings else _sanitize_facets(_Consensus())
            decision = await agent.decide(
                node_ctx={"year": cand["year"], "label": cand["label"], "kind": cand["kind"],
                          "question": nq.question, "现状": carry_state},
                reading_summary={
                    "grade": cons.grade, "summary": cons.summary, "timing": cons.timing,
                    "key_points": cons.key_points, "dissent": cons.dissent,
                    "各面向裁决": [{"facet": fv.facet, "grade": fv.grade, "summary": fv.summary}
                                   for fv in cons.facet_verdicts]})
            carry_state.update(decision.carry_state or {})
            nodes.append(TrajectoryNode(
                node_id=f"{run_id}-n{i}", year=cand["year"],
                age=(cand["year"] - int(str(birth.get("date", "0:0"))[:4] or 0)) or None,
                kind=cand["kind"], kind_cn=KIND_CN.get(cand["kind"], cand["kind"]),
                label=cand["label"], sources=cand["sources"], question=nq.question,
                question_type=nq.question_type, school_ids=[r["school_id"] for r in readings],
                readings=readings, consensus=cons.model_dump(), decision=decision.model_dump(),
                carry_state=dict(carry_state)))
            timeline = _timeline_doc(run_id, direction, config, nodes, [], "")
            memory_store.save_avatar_run(run_id, direction, "running", archive_path="", timeline=timeline)

        # 3) 岔路
        branches: list[ForkBranch] = []
        if config.fork and len(nodes) >= 3:
            fork_node = _pick_fork_node(nodes)
            if fork_node:
                progress("fork", f"{fork_node.year}年节点分叉推演…", nodes_done=len(nodes))
                for option in ({"id": "seize", "label": "激进推进（抓住）"},
                               {"id": "avoid", "label": "保守回避（守住）"}):
                    branches.append(await _run_branch(llm, agent, inp, fork_node,
                                                      option, fork_node.question_type))

        # 4) 综述
        progress("synthesis", "生成轨迹综述…", nodes_done=len(nodes))
        md = _build_markdown(run_id, direction, config, nodes, branches)
        if not llm.fake:
            try:
                def _node_line(n: TrajectoryNode) -> str:
                    cons = n.consensus or {}
                    facets = "；".join(f"{fv.get('facet')}({fv.get('grade')})"
                                      for fv in cons.get("facet_verdicts", []))
                    return (f"- {n.year}年[{n.kind_cn}] 会诊：{cons.get('grade')}——{cons.get('summary', '')[:100]}"
                            f"｜分歧：{cons.get('dissent', '')[:80]}｜六面：{facets}"
                            f"｜分身选择：{(n.decision or {}).get('choice')}"
                            f"（{(n.decision or {}).get('personality_grounding', '')[:60]}）")

                facts_block = "\n".join(_node_line(n) for n in nodes)
                branch_block = "\n".join(
                    f"- {b.parent_year}年选「{b.option.get('label')}」→ {b.outcome}" for b in branches)
                user_prompt = f"分身画像摘要：\n{_persona_brief(profile)}\n\n主线节点：\n{facts_block}\n\n支线：\n{branch_block}"
                md_llm = MysticLLM(reasoner=True)
                richer = await md_llm.text(_SYNTH_SYSTEM, user_prompt)
                if richer and len(richer) > 120:
                    md = richer
            except Exception:
                pass  # 综述失败退回结构化拼装版

        archive = ARCHIVE_DIR / "avatar"
        archive.mkdir(parents=True, exist_ok=True)
        path = archive / f"{run_id}.md"
        path.write_text(md, encoding="utf-8")

        timeline = _timeline_doc(run_id, direction, config, nodes, branches, str(path))
        memory_store.save_avatar_run(run_id, direction, "done", timeline=timeline, archive_path=str(path))
        progress("done", "推演完成", nodes_done=len(nodes), status="done")
        memory_store.append_avatar_event("run", {"run_id": run_id, "status": "done",
                                                 "nodes": len(nodes), "branches": len(branches)})
    except Exception as e:
        memory_store.save_avatar_run(run_id, direction, "failed")
        memory_store.append_avatar_event("run", {"run_id": run_id, "status": "failed",
                                                 "error": f"{type(e).__name__}: {e}"})
        raise


def _persona_brief(profile: AvatarProfile) -> str:
    from .profile import summarize
    return json.dumps(summarize(profile), ensure_ascii=False)


def _timeline_doc(run_id: str, direction: dict, config: TrajectoryConfig,
                  nodes: list[TrajectoryNode], branches: list[ForkBranch],
                  archive_path: str) -> dict:
    return {
        "run_id": run_id,
        "direction": direction,
        "config": config.model_dump(),
        "nodes": [n.model_dump() for n in nodes],
        "branches": [b.model_dump() for b in branches],
        "archive_path": archive_path,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }


def new_run_id() -> str:
    return f"traj-{uuid.uuid4().hex[:10]}"
