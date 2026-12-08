"""先算各条道路的吉凶，再沿本人选定的道路逐年推演。

与"轨迹推演"（时间轴关键节点）不同，决策树以**用户当下的具体决策**为根：
1. 读决策：多流派会诊给出该决策的吉凶/条件/分歧，并生成 2~3 个具体选项；
2. 用户指定分身选择某个选项（或让分身自己选）；
3. 新会话沿所选路径逐年记录分身的行动、经历及生活状态，前一年的结果进入下一年；
4. 既有分支会话继续使用原来的树状推演结构。
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..engines import EngineError
from ..llm import MysticLLM
from ..models import CouncilInput
from .persona import PersonaAgent
from .profile import AvatarProfile
from .trajectory import (_Consensus, _consensus, _future_moment, _read_one_school,
                         _sanitize_facets, pick_schools)

ARCHIVE_DIR = Path("archives")

_QTYPE_KEYWORDS = {
    "career": ["工作", "事业", "跳槽", "辞职", "创业", "升职", "offer", "外派", "转行", "岗位", "公司"],
    "wealth": ["钱", "投资", "买房", "首付", "理财", "股票", "生意", "收入"],
    "marriage": ["结婚", "婚", "恋爱", "分手", "复合", "感情", "伴侣", "对象"],
    "health": ["健康", "手术", "病", "体检", "身体"],
    "education": ["考研", "留学", "读书", "考试", "学位"],
}


class DecisionOption(BaseModel):
    id: str
    label: str
    description: str = ""
    grade: str = ""
    fortune: str = ""
    opportunity: str = ""
    risk: str = ""


class _OptionsOut(BaseModel):
    options: list[DecisionOption] = Field(default_factory=list)


class _StepOut(BaseModel):
    """一步推演的结构化输出。"""

    event_summary: str = Field(description="这一步（2年内）发生了什么，60~120字")
    new_decision: bool = Field(default=False, description="该阶段是否出现需要做的新决策")
    new_decision_title: str = ""
    options: list[DecisionOption] = Field(default_factory=list)


class _YearOut(BaseModel):
    title: str = Field(description="本年发展的标题，20字以内")
    action: str = Field(description="以分身第一人称描述这一年实际采取的行动及画像依据")
    event_summary: str = Field(description="这一年行动带来的经历与结果，100至180字，承接过去的状态")
    career: str = Field(description="年底事业或学业的发展状态")
    finances: str = Field(description="年底收入、支出与经济压力的变化，不编造精确金额")
    relationships: str = Field(description="年底家庭、伴侣或人际关系的变化")
    wellbeing: str = Field(description="年底身心状态及生活节奏")
    next_focus: str = Field(description="下一年准备如何继续，最后一年写这条路的最终处境")


class TreeNode(BaseModel):
    node_id: str
    year: int
    age: int
    depth: int
    kind: Literal["root", "step", "decision", "side"] = "step"
    title: str
    question: str = ""
    grade: str = "平"
    summary: str = ""
    facets: list[dict] = Field(default_factory=list)
    dissent: str = ""
    options: list[DecisionOption] = Field(default_factory=list)
    chosen_option_id: str = ""
    choice_reason: str = ""
    school_ids: list[str] = Field(default_factory=list)
    reading_summary: str = ""
    development: dict[str, str] = Field(default_factory=dict)
    children: list["TreeNode"] = Field(default_factory=list)


class DecisionTreeDoc(BaseModel):
    kind: Literal["decision_tree"] = "decision_tree"
    decision: str
    horizon_years: int = 6
    simulation_mode: Literal["branching", "selected_path"] = "branching"
    created_at: str = ""
    root: Optional[TreeNode] = None


def _infer_qtype(text: str) -> str:
    for t, kws in _QTYPE_KEYWORDS.items():
        if any(k in text for k in kws):
            return t
    return "general"


def _now_year() -> int:
    return datetime.now().year


def _age(profile: AvatarProfile, year: int) -> int:
    try:
        by = int(str(profile.facts.birth.get("date", ""))[:4])
        return year - by
    except Exception:
        return 0


async def _gen_options(llm: MysticLLM, decision: str, summary: str, dissent: str) -> list[DecisionOption]:
    """由会诊结论生成 2~3 个具体可执行的选项。"""
    if llm.fake:
        return [DecisionOption(id="a", label="接受这个机会", description="进入新的环境发展",
                               grade="小吉", fortune="（离线模拟）主动争取有发展空间。",
                               opportunity="获得新的历练", risk="适应期与家庭陪伴的压力"),
                DecisionOption(id="b", label="留在当前道路", description="继续经营当前工作与生活",
                               grade="平", fortune="（离线模拟）稳步经营，变化较小。",
                               opportunity="维持生活稳定", risk="可能错过新的成长机会")]
    out = await llm.json(
        "你是命理决策分析师。先忠实识别用户面对的2至3条真实、互斥的道路，再根据会诊分析每条路的吉凶。"
        "用户已有明确选项时保留其原意。问要不要接受机会时应涵盖接受与拒绝，不能把所有选项都写成不同时间接受。"
        "label不超过18字，description说明这条道路的实际行动。grade填写吉凶等级，fortune用两句话说明判断和条件，"
        "opportunity写主要收益，risk写主要代价或风险。判断引用会诊依据，资料不足时明确写待确认。",
        f"用户的决策：{decision}\n会诊结论：{summary}\n分歧：{dissent}", _OptionsOut)
    opts = [o for o in out.options if o.label and o.grade and o.fortune][:3]
    if len(opts) < 2:
        raise ValueError("各条道路的吉凶分析不完整，请重新算命")
    for i, option in enumerate(opts):
        option.id = chr(97 + i)
    return opts


async def read_decision(profile: AvatarProfile, decision: str, horizon_years: int,
                        llm: Optional[MysticLLM] = None, locale: str = "zh") -> dict:
    """第一步：对用户的决策做多流派会诊，并生成选项。返回 {doc, readings...}。

    locale="en" 时所有 LLM 调用自动追加英文语言锁与正向赋能护栏。
    """
    locale = locale if locale in ("zh", "en") else "zh"
    llm = llm or MysticLLM(locale=locale)
    birth = profile.facts.birth or {}
    if not birth.get("date"):
        raise ValueError("缺少生辰档案：请先完成建分身（出生日期必填）")
    qtype = _infer_qtype(decision)
    inp = CouncilInput(question=decision, question_type=qtype, birth=birth,
                       name=profile.facts.name, locale=locale)
    moment = datetime.now().astimezone()
    readings = []
    for sid in pick_schools(qtype, inp, 3):
        try:
            readings.append(await _read_one_school(
                llm, sid, inp, decision, qtype, moment, f"dt-{uuid.uuid4().hex[:6]}-{sid}"))
        except (EngineError, Exception):
            continue
    if not readings:
        raise RuntimeError("本次未获得命理解读，请稍后重新算命")
    cons = await _consensus(llm, decision, readings)
    options = await _gen_options(llm, decision, cons.summary, cons.dissent)
    root = TreeNode(
        node_id="root", year=_now_year(), age=_age(profile, _now_year()), depth=0,
        kind="root", title=f"决策：{decision[:40]}", question=decision,
        grade=cons.grade, summary=cons.summary, dissent=cons.dissent,
        facets=[fv.model_dump() for fv in cons.facet_verdicts],
        options=options, school_ids=[r["school_id"] for r in readings])
    doc = DecisionTreeDoc(decision=decision, horizon_years=horizon_years,
                          simulation_mode="selected_path",
                          created_at=datetime.now().isoformat(timespec="seconds"), root=root)
    payload = doc.model_dump()
    payload["locale"] = locale  # 推演完成通知等旁路能力需要语言上下文
    return {"doc": payload, "readings": readings}


async def _side_node(llm: MysticLLM, agent: PersonaAgent, inp: CouncilInput,
                     option: DecisionOption, year: int, depth: int,
                     base_question: str, qtype: str, parent_id: str) -> TreeNode:
    """对照支线：只推演一步，给出结局叙事。"""
    try:
        _by = int(str(inp.birth.date or "")[:4])
        _age = year - _by if _by else 0
    except Exception:
        _age = 0
    node = TreeNode(node_id=f"{parent_id}-alt-{option.id}", year=year, age=_age,
                    depth=depth, kind="side", title=f"若选「{option.label}」",
                    question=base_question)
    readings = []
    try:
        for sid in pick_schools(qtype, inp, 1):
            readings.append(await _read_one_school(
                llm, sid, inp, f"{base_question}（假设选择：{option.label}）", qtype,
                _future_moment(year), f"alt-{parent_id}-{option.id}-{sid}"))
    except Exception:
        pass
    if readings:
        node.school_ids = [r["school_id"] for r in readings]
        node.grade = readings[0].get("verdict_grade", "平")
        node.summary = readings[0].get("stance_summary", "")[:200]
    if llm.fake:
        node.summary = (node.summary or "") + "（离线模拟）该支线两年内以平稳过渡为主。"
    else:
        try:
            from .trajectory import _BranchOut
            out = await llm.json(
                agent.system_prompt("decide") + "\n\n【支线结局任务】",
                f"假设在 {year} 年选择「{option.label}」。盘面：{node.summary}\n"
                f"以分身视角写这条支线两年的走向与结局。", _BranchOut)
            node.summary = f"{node.summary}｜{out.narrative}"[:400]
        except Exception:
            pass
    return node


async def expand_tree(run_id: str, profile: AvatarProfile, doc: dict,
                      chosen_id: Optional[str], config: dict) -> None:
    """第二步：按指定选项推演树。chosen_id=None 时由分身自己选。"""
    from ..api import memory_store

    def save(status: str, progress: Optional[dict] = None) -> None:
        memory_store.save_avatar_run(
            run_id,
            {"domains": ["general"], "horizon_years": doc.get("horizon_years", 6),
             "rationale": doc.get("decision", "")[:80], "key_concerns": []},
            status, timeline=doc, progress=progress)

    def progress(phase: str, event: str, done: int = 0, total: int = 1,
                 status: str = "running",
                 partial_years: Optional[list[dict]] = None) -> None:
        p = memory_store.get_avatar_run(run_id)
        d = (p.get("progress") or {}) if p else {}
        evs = d.get("events", [])
        evs.append({"ts": datetime.now().isoformat(timespec="seconds"), "phase": phase, "event": event})
        payload = {"events": evs[-80:], "nodes_done": done, "total": total, "phase": phase}
        years = partial_years if partial_years is not None else partial_years_cache
        if years:
            # 逐年增量记录：前端轮询到新增年份即可点亮渲染，不必等全部年份跑完。
            payload["partial_years"] = [dict(y) for y in years]
        save(status, payload)

    partial_years_cache: list[dict] = []

    llm = MysticLLM()
    agent = PersonaAgent(profile)
    birth = profile.facts.birth or {}
    qtype = _infer_qtype(doc["decision"])
    inp = CouncilInput(question=doc["decision"], question_type=qtype, birth=birth,
                       name=profile.facts.name)
    horizon = int(doc.get("horizon_years") or 6)
    root = TreeNode.model_validate(doc["root"])
    selected_path = doc.get("simulation_mode") == "selected_path"

    try:
        progress("read", "算命完成，分身开始沿所选道路生活…", 0,
                 horizon if selected_path else horizon // 2 + 1)
        # 选择根选项
        opts = root.options
        if chosen_id is None:  # 分身自己选
            d = await agent.decide(
                node_ctx={"决策": doc["decision"], "年份": root.year,
                          "会诊": {"grade": root.grade, "summary": root.summary}},
                reading_summary={"grade": root.grade, "summary": root.summary,
                                 "dissent": root.dissent},
                options=[{"id": o.id, "label": o.label} for o in opts])
            chosen_id = d.option_id if d.option_id in {o.id for o in opts} else opts[0].id
            root.choice_reason = d.rationale
        chosen = next((o for o in opts if o.id == chosen_id), opts[0])
        root.chosen_option_id = chosen.id
        if not root.choice_reason:
            root.choice_reason = f"本人指定选择：{chosen.label}"
        if selected_path:
            root.children = []
            doc["chosen_option_id"] = chosen.id
            doc["chosen_label"] = chosen.label
            doc["root"] = root.model_dump()

        # 新会话逐年走完所选道路，既有历史会话继续使用原有分支结构。
        interval = 1 if selected_path else 2
        years = list(range(root.year + interval, root.year + horizon + 1, interval))
        if not years:
            years = [_now_year() + max(2, horizon)]
        node = root
        carry = {"已选择": chosen.label, "行动": chosen.description, "年度经历": []}
        total_steps = len(years) if selected_path else len(years) + len(opts) - 1
        done = 0
        for idx, year in enumerate(years):
            progress("nodes", f"{year} 年推演中…", done, total_steps)
            question = (f"沿着「{chosen.label}」这条路走到 {year} 年，"
                        f"这一年会有什么发展与需要应对的事情？（原决策：{doc['decision']}）")
            readings = []
            for sid in pick_schools(qtype, inp, 1 if selected_path else 2):
                try:
                    readings.append(await _read_one_school(
                        llm, sid, inp, question, qtype, _future_moment(year),
                        f"{run_id}-{idx}-{sid}"))
                except (EngineError, Exception):
                    continue
            cons = await _consensus(llm, question, readings) if readings else _sanitize_facets(_Consensus())
            if selected_path:
                if not readings:
                    raise RuntimeError(f"{year} 年命理解读失败，请重试推演")
                if llm.fake:
                    annual = _YearOut(
                        title=f"第 {idx + 1} 年：继续经营所选道路",
                        action=f"（离线模拟）我沿着「{chosen.label}」推进，结合家庭与工作情况调整节奏。",
                        event_summary=f"（离线模拟）承接前 {idx} 年的经历，这一年逐步适应变化，并承担选择带来的责任。",
                        career="积累经验，承担新的任务", finances="投入与回报仍需平衡",
                        relationships="主动安排与家人相处的时间", wellbeing="调整工作与休息的节奏",
                        next_focus="继续经营已选道路，评估新的机会与代价")
                else:
                    annual = await llm.json(
                        agent.system_prompt("decide") +
                        "\n【沿所选道路生活一年】本人已决定起点道路，你必须落实这个初始选择。"
                        "接下来的具体行动由你依据本人的人格、价值观、现实处境和此前经历自行决定。"
                        "只写当前这一年，逐年承接已有结果。可以遭遇阻碍、调整做法、承担损失，不能每年重新回到起点。"
                        "命理是情境素材，输出要呈现具体行动与生活发展。使用假设性叙事，不虚构已知事实或精确收入。"
                        "action用第一人称，event_summary说明行动如何造成这一年的变化。",
                        f"起点决策：{doc['decision']}\n起点年份：{root.year}；共走{horizon}年，当前第{idx + 1}年：{year}\n"
                        f"所选道路与历年状态：{json.dumps(carry, ensure_ascii=False)}\n"
                        f"本年命理解读：{cons.grade}；{cons.summary}\n分歧：{cons.dissent}", _YearOut)
                development = annual.model_dump(exclude={"title", "event_summary"})
                node_child = TreeNode(
                    node_id=f"{run_id}-y{idx + 1}", year=year, age=_age(profile, year),
                    depth=idx + 1, kind="step", title=annual.title, question=question,
                    grade=cons.grade, summary=annual.event_summary, development=development,
                    reading_summary=cons.summary,
                    dissent=cons.dissent, facets=[fv.model_dump() for fv in cons.facet_verdicts],
                    school_ids=[r["school_id"] for r in readings])
                node.children.append(node_child)
                node = node_child
                carry["年度经历"].append({"year": year, "events": annual.event_summary, **development})
                done += 1
                doc["root"] = root.model_dump()
                # 每完成 1 年即把该年结构化数据追加进 progress.partial_years 并落库。
                partial_years_cache.append(node_child.model_dump(exclude={"children"}))
                progress("nodes", f"第 {idx + 1} 年（{year}）已完成：{annual.title}", done, total_steps,
                         partial_years=partial_years_cache)
                continue
            # 是否出现新决策
            step = _StepOut(event_summary=cons.summary)
            if not llm.fake:
                try:
                    step = await llm.json(
                        "你是人生推演师。根据这一阶段的会诊结论，判断该阶段是否出现新的决策点。"
                        "若有，给出 2~3 个具体选项；若没有，new_decision=false。"
                        "event_summary 用 60~120 字概括这两年发生了什么。",
                        f"当前状态：{json.dumps(carry, ensure_ascii=False)}\n"
                        f"阶段会诊：{cons.grade}——{cons.summary}\n分歧：{cons.dissent}",
                        _StepOut)
                except Exception:
                    pass
            node_child = TreeNode(
                node_id=f"{run_id}-n{idx}", year=year, age=_age(profile, year), depth=node.depth + 1,
                kind="decision" if (step.new_decision and step.options) else "step",
                title=(step.new_decision_title or step.event_summary or f"{year} 年阶段")[:40],
                question=question, grade=cons.grade, summary=cons.summary,
                dissent=cons.dissent,
                facets=[fv.model_dump() for fv in cons.facet_verdicts],
                options=step.options if step.new_decision else [],
                school_ids=[r["school_id"] for r in readings])
            node.children.append(node_child)
            done += 1

            if node_child.kind == "decision" and node_child.options:
                # 分身对新决策做选择（指定路径优先用分身人格）
                try:
                    d = await agent.decide(
                        node_ctx={"决策": doc["decision"], "年份": year,
                                  "新决策": node_child.title, "状态": carry},
                        reading_summary={"grade": cons.grade, "summary": cons.summary,
                                         "dissent": cons.dissent},
                        options=[{"id": o.id, "label": o.label} for o in node_child.options])
                    pick = d.option_id if d.option_id in {o.id for o in node_child.options} else node_child.options[0].id
                    node_child.choice_reason = d.rationale
                except Exception:
                    pick = node_child.options[0].id
                node_child.chosen_option_id = pick
                pick_label = next((o.label for o in node_child.options if o.id == pick), "")
                carry["新选择"] = pick_label
                # 对照支线：其他选项各推一步
                for alt in node_child.options:
                    if alt.id == pick:
                        continue
                    node_child.children.append(await _side_node(
                        llm, agent, inp, alt, year + 2, node_child.depth + 1,
                        question, qtype, node_child.node_id))
                    done += 1
                node = node_child
            else:
                node = node_child

        # 根节点对照支线：其他选项各推一步
        for alt in ([] if selected_path else opts):
            if alt.id == chosen.id:
                continue
            root.children.append(await _side_node(
                llm, agent, inp, alt, _now_year() + 2, 1,
                doc["decision"], qtype, root.node_id))
            done += 1

        doc["root"] = root.model_dump()
        doc["chosen_option_id"] = chosen.id
        doc["chosen_label"] = chosen.label
        doc["completed_at"] = datetime.now().isoformat(timespec="seconds")
        md = _tree_markdown(doc)
        archive = ARCHIVE_DIR / "avatar"
        archive.mkdir(parents=True, exist_ok=True)
        path = archive / f"{run_id}.md"
        path.write_text(md, encoding="utf-8")
        save("done")
        memory_store.save_avatar_run(run_id, {"domains": ["general"],
                                              "horizon_years": horizon,
                                              "rationale": doc["decision"][:80],
                                              "key_concerns": []},
                                     "done", timeline=doc, archive_path=str(path))
        progress("done", "决策树推演完成", done, total_steps, status="done")
        memory_store.append_avatar_event("run", {"run_id": run_id, "kind": "decision_tree",
                                                 "status": "done", "chosen": chosen.label})
        # 完成通知：未绑定邮箱/未开启通知/未配置 Resend 时安全跳过，绝不阻塞主流程。
        try:
            from ..api import notify

            completed = memory_store.get_avatar_run(run_id) or {}
            await asyncio.to_thread(
                notify.notify_run_complete,
                completed.get("profile_id") or "local",
                run_id,
                str(doc.get("decision", ""))[:80],
                doc.get("locale", "zh"),
            )
        except Exception:
            pass
    except Exception as e:
        save("failed")
        memory_store.append_avatar_event("run", {"run_id": run_id, "kind": "decision_tree",
                                                 "status": "failed",
                                                 "error": f"{type(e).__name__}: {e}"})
        raise


def _tree_markdown(doc: dict) -> str:
    root = TreeNode.model_validate(doc["root"])
    lines = [f"# 决策树推演：{doc['decision']}", "",
             f"- 推演年限：{doc.get('horizon_years')} 年｜分身选择：{doc.get('chosen_label', '')}", ""]

    def walk(n: TreeNode, depth: int = 0) -> None:
        pad = "  " * depth
        mark = "✅" if n.chosen_option_id and n.kind != "side" else "↳"
        lines.append(f"{pad}- {mark} {n.year}年（{n.age}岁）【{n.grade}】{n.title}")
        if n.summary:
            lines.append(f"{pad}  {n.summary}")
        for field, label in (("action", "分身的行动"), ("career", "事业与学业"),
                             ("finances", "财务"), ("relationships", "关系"),
                             ("wellbeing", "身心"), ("next_focus", "接下来的打算")):
            if n.development.get(field):
                lines.append(f"{pad}  {label}：{n.development[field]}")
        for o in n.options:
            star = " ← 分身选择" if o.id == n.chosen_option_id else ""
            lines.append(f"{pad}  · 选项：{o.label}{star}")
        if n.choice_reason:
            lines.append(f"{pad}  选择理由：{n.choice_reason[:120]}")
        for c in n.children:
            walk(c, depth + 1)

    walk(root)
    return "\n".join(lines)


def new_tree_id() -> str:
    return f"tree-{uuid.uuid4().hex[:10]}"
