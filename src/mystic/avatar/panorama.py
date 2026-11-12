"""全景人生推演：具体人物（完整身份与背景）→ 22 岁毕业 → 40 岁中场，全盘推演。

与轨迹推演（从真实用户画像出发、未来 N 年）不同，全景模式：
1. 先立人物卡：确定性骨架（姓名/出身/家庭/大学/首份工作）+ LLM 补全小传与画像层；
2. 节点规划为"人生里程碑模板 ×（出生盘推得的）命理时间轴"合并——
   毕业入行/立业/恋爱/结婚/生子/置业/分水岭/中年关口/父母养老/40 盘点，
   与八字大运边界、吠陀大运、行运窗互相印证；
3. 每节点复用四派跨范式会诊 + 全域六面裁决 + 分身（人物人格）决策；
   决策产生的 carry_state（单身→订婚→结婚→有孩→买房→…）贯穿后续节点，
   构成一条具体的、有因果的人生历程。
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
from ..models import CouncilInput
from .nodes import extract_skeleton
from .persona import PersonaAgent
from .profile import AvatarProfile
from .trajectory import (FACETS, ForkBranch, TrajectoryNode, _BranchOut,
                         _Consensus, _NodeQuestion, _consensus, _future_moment,
                         _read_one_school, _sanitize_facets, pick_schools)

ARCHIVE_DIR = Path("archives")

# ---------------- 人物卡：由用户自己的画像派生（不再写死虚构人物） ----------------

class PanoramaConfig(BaseModel):
    start_age: int = 22
    end_age: int = 40
    node_budget: int = 10
    schools_per_node: int = 3
    fork: bool = True


_BIO_SYSTEM = """你是人物编剧。基于用户的真实画像资料，写一段 300~500 字的"前半生小传"：
从出身、成长、学业/职业路径写到当前状态，语气克制、像非虚构；
只能使用给出的资料，缺失处不要编造具体事件或人物，可用概括性表述带过；
必须与资料中的家庭、职业、城市、价值观一致。"""


class _CharacterBio(BaseModel):
    bio: str = ""


def current_age(birth: dict) -> Optional[int]:
    try:
        y, m, d = (int(x) for x in str(birth.get("date", "")).split("-"))
        t = datetime.now()
        return t.year - y - ((t.month, t.day) < (m, d))
    except Exception:
        return None


async def build_character(profile: AvatarProfile, hint: str = "") -> dict:
    """从用户已提交的画像派生人物卡（不修改画像本身）。"""
    f = profile.facts
    birth = f.birth or {}
    age = current_age(birth) or 22
    bb = {
        "name": f.name or "你",
        "gender": birth.get("gender"),
        "birth": birth,
        "hometown": birth.get("birthplace") or (f.city.value or "未知"),
        "family": str(f.family.value or "未填写"),
        "university": str(f.education.value or "未填写"),
        "first_job": str(f.occupation.value or "未填写"),
        "city": str(f.city.value or "未填写"),
        "at_now": f"{age} 岁｜{f.family.value or '状态未知'}｜{f.occupation.value or '职业未知'}"
                  f"｜常居{f.city.value or '未知'}",
    }
    events = "；".join(f"{e.age}岁[{e.actual_choice_tag}] {e.title}" for e in f.life_events) or "（未采集）"
    llm = MysticLLM()
    if llm.fake:
        bio = (f"（离线模拟小传）{bb['name']}，{age} 岁，{bb['family']}，{bb['university']}，"
               f"现为{bb['first_job']}，常居{bb['city']}。")
    else:
        payload = {
            "姓名": bb["name"], "年龄": age, "出身地": bb["hometown"], "家庭": bb["family"],
            "教育": bb["university"], "职业": bb["first_job"], "常居": bb["city"],
            "人生关键选择": events,
            "大五": {k: v.value for k, v in profile.personality.big5.items()},
            "价值权重": {k: v.value for k, v in profile.values.weights.items()},
            "目标": profile.values.goals.value, "恐惧": profile.values.fears.value,
        }
        try:
            out = await llm.json(_BIO_SYSTEM,
                                 f"画像资料：{json.dumps(payload, ensure_ascii=False)}\n"
                                 f"附加要求：{hint or '无'}", _CharacterBio)
            bio = out.bio
        except Exception:
            bio = (f"{bb['name']}，{age} 岁，{bb['family']}，{bb['university']}，"
                   f"现为{bb['first_job']}，常居{bb['city']}。")
    return {"bio": bio, "backbone": bb,
            "initial_state": f"{age} 岁｜{bb['family']}｜{bb['first_job']}｜{bb['city']}"}


# ---------------- 人生节点规划（按用户当前年龄动态生成 × 命理时间轴） ----------------

_THEME_LABELS: dict[str, tuple[str, str]] = {
    # theme: (label, question_type)
    "现状": ("当前人生状态盘点：手上有什么牌、最该先解决什么", "general"),
    "入行": ("初入职场：立足、第一年验证与基本盘", "career"),
    "立业": ("职场第一坎：站稳现有平台 or 跳槽换轨", "career"),
    "遇合": ("关键关系窗口：认真关系与现实检验", "marriage"),
    "成家": ("成家议题：规则、预算与双方家庭边界", "marriage"),
    "添丁": ("生育议题：时机、分工与职业连续性", "health"),
    "置业": ("置业决策：城市取舍、时机与杠杆", "wealth"),
    "分水岭": ("事业分水岭：管理线 or 专家线，团队与话语权", "career"),
    "关口": ("中年关口：行业动荡与健康信号", "health"),
    "亲职": ("父母养老：异地照料与家庭分工", "general"),
    "健康": ("健康与节奏：体检信号与生活秩序", "health"),
    "中场": ("阶段盘点：家庭、事业、自我三本账", "general"),
}


def _pools_for(age: int) -> list[str]:
    if age <= 24:
        return ["入行", "立业"]
    if age <= 29:
        return ["立业", "遇合", "成家"]
    if age <= 33:
        return ["成家", "添丁", "置业"]
    if age <= 38:
        return ["置业", "分水岭", "添丁"]
    if age <= 45:
        return ["分水岭", "关口", "亲职"]
    return ["关口", "亲职", "健康"]


def _pick_theme(age: int, start_age: int, facts: dict, used: set[str]) -> str:
    if age == start_age:
        return "现状"
    fam = str(facts.get("family") or "")
    married = "已婚" in fam
    has_kid = "有孩" in fam
    pools = list(_pools_for(age))
    if married:
        pools = [p for p in pools if p not in ("遇合", "成家")] or ["置业"]
    if has_kid:
        pools = [p for p in pools if p != "添丁"] or ["置业"]
    for p in pools:
        if p not in used:
            return p
    for p in ("置业", "健康", "亲职", "分水岭"):
        if p not in used:
            return p
    return pools[0]


def plan_life_course(birth: dict, config: PanoramaConfig,
                     facts: Optional[dict] = None,
                     today: Optional[datetime] = None) -> list[dict]:
    """按用户年龄区间动态规划节点，并与出生盘的命理时间轴互相印证。"""
    today = today or datetime.now().astimezone()
    try:
        birth_year = int(str(birth.get("date", ""))[:4])
    except (TypeError, ValueError):
        birth_year = today.year - config.start_age
    facts = facts or {}

    # 1) 年龄节点（每 2 年一个 + 终点），主题按年龄与家庭状态动态选择
    ages = list(range(config.start_age, config.end_age + 1, 2))
    if ages[-1] != config.end_age:
        ages.append(config.end_age)
    nodes: dict[int, dict] = {}
    used: set[str] = set()
    for age in ages:
        theme = "中场" if age == config.end_age else _pick_theme(age, config.start_age, facts, used)
        used.add(theme)
        label, qtype = _THEME_LABELS.get(theme, (theme, "general"))
        nodes[age] = {"year": birth_year + age, "age": age, "theme": theme,
                      "kind": "milestone", "kind_cn": theme, "label": label,
                      "question_type": qtype, "sources": ["人生历程"]}

    # 2) 命理时间轴并入最近的节点（±1 年互相印证）
    try:
        horizon = config.end_age - (today.year - birth_year) + 2
        skel = extract_skeleton(birth, max(5, horizon), today=today) if birth.get("date") else []
    except Exception:
        skel = []
    for c in skel:
        age = c["year"] - birth_year
        if not (config.start_age <= age <= config.end_age):
            continue
        hit = next((a for a in nodes if abs(a - age) <= 1), None)
        if hit:
            if c["sources"][0] not in nodes[hit]["sources"]:
                nodes[hit]["sources"].append(c["sources"][0])
                nodes[hit]["label"] += f"｜{c['label']}"

    # 3) 预算裁剪：保留首尾，中间均匀采样
    ordered = [nodes[a] for a in sorted(nodes)]
    if len(ordered) > config.node_budget:
        keep = {0, len(ordered) - 1}
        remaining = max(0, config.node_budget - 2)
        step = (len(ordered) - 2) / (remaining + 1) if remaining else 0
        for i in range(remaining):
            keep.add(min(len(ordered) - 2, max(1, int(round(1 + i * step)))))
        ordered = [ordered[i] for i in sorted(keep)][:config.node_budget]
    return ordered


# ---------------- 执行 ----------------

_PANO_SYNH_SYSTEM = """你是人生全景综述官。基于给出的用户画像与节点会诊，为其写生命历程综述 markdown：
第一行：一句总标题（人物名 + 一句人生底色，不要前缀符号）；
"## 阶段划分"：把 22→40 切成 3~4 个阶段（如立业期/成家期/负重期/中场），每阶段 2~3 句，
  写清这期间他完成了什么、失去了什么、性格起了什么变化；
"## 家庭线"：恋爱→结婚→子女→置业的完整时间线与关键取舍（依据各节点决策与状态）；
"## 人际与关系线"：父母/妹妹/伴侣/领导或师父/朋友在他历程中的角色变化；
"## 事业与健康线"：职业路径、身体信号与应对；
"## 四十岁中场"：以他 40 岁的口吻第一人称写 4~6 句自我盘点（像本人，克制不煽情）；
"## 提醒"：2~3 条（含"命理推演仅为一种视角"）。
要求：完全依据给出的节点会诊与决策，保留流派分歧与凶象节点，不编造未发生的事件。"""


async def execute_panorama(run_id: str, profile: AvatarProfile, character: dict,
                           config: PanoramaConfig) -> None:
    from ..api import memory_store

    def progress(phase: str, event: str, nodes_done: int = 0, status: str = "running") -> None:
        p = memory_store.get_avatar_run(run_id)
        doc = (p.get("progress") or {}) if p else {}
        events = doc.get("events", [])
        events.append({"ts": datetime.now().isoformat(timespec="seconds"),
                       "phase": phase, "event": event})
        memory_store.save_avatar_run(run_id, direction, status,
                                     progress={"events": events[-80:], "nodes_done": nodes_done,
                                               "total": config.node_budget, "phase": phase})

    direction = {"domains": ["general"], "horizon_years": config.end_age - config.start_age,
                 "rationale": f"全景人生推演 {config.start_age}→{config.end_age} 岁", "key_concerns": []}
    try:
        memory_store.save_avatar_run(run_id, direction, "running",
                                     progress={"events": [], "nodes_done": 0,
                                               "total": config.node_budget, "phase": "init"})
        llm = MysticLLM()
        agent = PersonaAgent(profile)
        birth = profile.facts.birth or {}
        inp = CouncilInput(question="全景人生推演", question_type="general",
                           birth=birth, name=profile.facts.name)

        progress("plan", "规划 22→40 人生节点（里程碑×命理时间轴）…")
        plan = plan_life_course(birth, config)
        if not plan:
            raise RuntimeError("节点规划为空")

        nodes: list[TrajectoryNode] = []
        carry_state: dict[str, str] = {"当前状态": character["initial_state"]}
        for i, cand in enumerate(plan):
            theme, qtype = cand["theme"], cand["question_type"]
            progress("nodes", f"{cand['age']}岁·{theme}：{cand['label'][:24]}…", nodes_done=i)
            # 出题（人物口吻，带主题与当前人生状态）
            if llm.fake:
                nq_q = f"{cand['year']}年（{cand['age']}岁·{theme}）{cand['label']}，我该怎么走？"
            else:
                user_prompt = (f"人生节点：{cand['age']}岁（{cand['year']}年）·主题[{theme}]：{cand['label']}\n"
                               f"当前人生状态：{json.dumps(carry_state, ensure_ascii=False)}\n"
                               f"以你（本人）的口吻把这个节点转成最想弄清楚的具体问题，"
                               f"question_type 用 {qtype}。")
                nq = await llm.json(agent.system_prompt("decide") + "\n\n【出题任务】",
                                    user_prompt, _NodeQuestion)
                nq_q = nq.question
            moment = _future_moment(cand["year"])
            readings: list[dict] = []
            for sid in pick_schools(qtype, inp, config.schools_per_node):
                try:
                    readings.append(await _read_one_school(
                        llm, sid, inp, nq_q, qtype, moment, f"{run_id}-{i}-{sid}"))
                except (EngineError, Exception):
                    continue
            cons = await _consensus(llm, nq_q, readings) if readings else _sanitize_facets(_Consensus())
            decision = await agent.decide(
                node_ctx={"year": cand["year"], "age": cand["age"], "theme": theme,
                          "label": cand["label"], "question": nq_q, "当前人生状态": carry_state},
                reading_summary={"grade": cons.grade, "summary": cons.summary,
                                 "timing": cons.timing, "dissent": cons.dissent,
                                 "各面向裁决": [{"facet": fv.facet, "grade": fv.grade,
                                                "summary": fv.summary} for fv in cons.facet_verdicts]})
            carry_state.update(decision.carry_state or {})
            nodes.append(TrajectoryNode(
                node_id=f"{run_id}-n{i}", year=cand["year"], age=cand["age"],
                kind=cand["kind"], kind_cn=f"{theme}", label=cand["label"],
                sources=cand["sources"], question=nq_q, question_type=qtype,
                school_ids=[r["school_id"] for r in readings], readings=readings,
                consensus=cons.model_dump(), decision=decision.model_dump(),
                carry_state=dict(carry_state)))
            memory_store.save_avatar_run(
                run_id, direction, "running",
                timeline=_timeline(run_id, direction, config, character, nodes, [], ""))

        # 岔路：优先事业分水岭
        branches: list[ForkBranch] = []
        if config.fork and len(nodes) >= 3:
            fork_node = next((n for n in nodes if "分水岭" in n.kind_cn), None) or \
                next((n for n in nodes if n.kind in ("dayun", "dasha")), nodes[len(nodes) // 2])
            progress("fork", f"{fork_node.year}年·{fork_node.kind_cn} 分叉推演…", nodes_done=len(nodes))
            from .trajectory import _run_branch as _traj_branch
            for option in ({"id": "seize", "label": "激进推进（抓住）"},
                           {"id": "avoid", "label": "保守回避（守住）"}):
                b = await _traj_branch(llm, agent, inp, fork_node, option, fork_node.question_type)
                branches.append(b)

        # 综述
        progress("synthesis", "生成生命历程综述…", nodes_done=len(nodes))
        md = _panorama_markdown(character, config, nodes, branches)
        if not llm.fake:
            try:
                from .profile import summarize as _sum
                node_lines = "\n".join(
                    f"- {n.year}年（{n.age}岁·{n.kind_cn}）会诊{n.consensus.get('grade')}："
                    f"{n.consensus.get('summary', '')[:90]}｜决策：{n.decision.get('choice')}"
                    f"——{n.decision.get('rationale', '')[:70]}｜状态："
                    f"{json.dumps({k: v for k, v in list(n.carry_state.items())[-3:]}, ensure_ascii=False)}"
                    for n in nodes)
                branch_lines = "\n".join(
                    f"- {b.parent_year}年选「{b.option.get('label')}」→ {b.outcome}" for b in branches)
                user_prompt = (f"人物：{character['backbone']['name']}，{character['bio'][:400]}\n\n"
                               f"节点会诊与决策：\n{node_lines}\n\n岔路：\n{branch_lines}\n"
                               f"画像：{json.dumps(_sum(profile), ensure_ascii=False)[:800]}")
                richer = await MysticLLM(reasoner=True).text(_PANO_SYNH_SYSTEM, user_prompt)
                if richer and len(richer) > 150:
                    md = richer
            except Exception:
                pass

        archive = ARCHIVE_DIR / "avatar"
        archive.mkdir(parents=True, exist_ok=True)
        path = archive / f"{run_id}.md"
        path.write_text(md, encoding="utf-8")
        timeline = _timeline(run_id, direction, config, character, nodes, branches, str(path))
        memory_store.save_avatar_run(run_id, direction, "done", timeline=timeline, archive_path=str(path))
        progress("done", "全景推演完成", nodes_done=len(nodes), status="done")
        memory_store.append_avatar_event("run", {"run_id": run_id, "status": "done",
                                                 "kind": "panorama", "nodes": len(nodes)})
    except Exception as e:
        memory_store.save_avatar_run(run_id, direction, "failed")
        memory_store.append_avatar_event("run", {"run_id": run_id, "status": "failed",
                                                 "kind": "panorama",
                                                 "error": f"{type(e).__name__}: {e}"})
        raise


def _panorama_markdown(character: dict, config: PanoramaConfig,
                       nodes: list[TrajectoryNode], branches: list[ForkBranch]) -> str:
    bb = character["backbone"]
    lines = [f"# {bb['name']} · {config.start_age}→{config.end_age} 岁全景人生推演", "",
             "## 人物卡", "", character.get("bio", ""), "",
             f"- 出身：{bb['hometown']}｜{bb['family']}",
             f"- 教育：{bb['university']}", f"- 职业：{bb['first_job']}", f"- 当前状态：{bb['at_now']}", ""]
    for n in nodes:
        cons = n.consensus or {}
        lines += [f"## {n.year} 年 · {n.age} 岁 · {n.kind_cn}", f"- 节点：{n.label}",
                  f"- 本人之问：{n.question}", f"- 会诊：{cons.get('grade')}——{cons.get('summary', '')}",
                  f"- 分歧：{cons.get('dissent', '')}",
                  f"- 决策：{(n.decision or {}).get('choice')}——{(n.decision or {}).get('rationale', '')}",
                  f"- 阶段状态：{json.dumps(n.carry_state, ensure_ascii=False)}", "", "### 六面", ""]
        for fv in cons.get("facet_verdicts") or []:
            lines.append(f"- **{fv.get('facet')}（{fv.get('grade')}）**：{fv.get('summary', '')}")
        lines.append("")
    if branches:
        lines.append("## 岔路")
        for b in branches:
            lines += [f"- {b.parent_year}年选「{b.option.get('label')}」：{b.outcome}——{b.narrative}",
                      f"  - 风险：{b.risk}", ""]
    return "\n".join(lines)


def _timeline(run_id: str, direction: dict, config: PanoramaConfig, character: dict,
              nodes: list[TrajectoryNode], branches: list[ForkBranch], archive_path: str) -> dict:
    return {"run_id": run_id, "kind": "panorama", "direction": direction,
            "config": config.model_dump(),
            "character": {"name": character["backbone"]["name"],
                          "bio": character.get("bio", ""),
                          "backbone": character["backbone"]},
            "nodes": [n.model_dump() for n in nodes],
            "branches": [b.model_dump() for b in branches],
            "archive_path": archive_path,
            "updated_at": datetime.now().isoformat(timespec="seconds")}


def new_panorama_id() -> str:
    return f"pan-{uuid.uuid4().hex[:10]}"
