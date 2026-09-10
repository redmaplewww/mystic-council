"""议长节点：议程提炼 / 收敛判定 / 计票 / 综述 / 存档导出。"""

from __future__ import annotations

import difflib
import json
from pathlib import Path

from langgraph.config import get_stream_writer


def safe_writer():
    """图上下文外（测试）返回静默 writer。"""
    try:
        return get_stream_writer()
    except Exception:
        return lambda *_args, **_kw: None


from ..config import get_settings
from ..llm import MysticLLM
from ..models import CouncilInput, Topic, ConvergenceReport, FinalReport
from ..schools.registry import SCHOOL_MAP
from ..prompts.protocol import MODERATOR_PERSONA, SYNTHESIS_INSTRUCTION


def _llm(reasoner: bool = False) -> MysticLLM:
    return MysticLLM(reasoner=reasoner)


async def set_agenda_node(state: dict) -> dict:
    """议长从各派解读中提炼 2~4 个可辩议题。"""
    writer = safe_writer()
    readings = state.get("readings", [])
    if not readings:
        return {"agenda": [], "convergence": {"overall": "stalemate", "reason": "无门派产出解读"}}

    digest = "\n".join(
        f"- {r['school_name']}（{r.get('verdict_grade','')}，置信{r.get('confidence',0.5):.2f}）：{r.get('stance_summary','')}"
        for r in readings
    )
    inp = CouncilInput.model_validate(state["user_input"])

    class AgendaOutput(__import__("pydantic").BaseModel):
        topics: list[Topic]

    sys = MODERATOR_PERSONA
    user = f"""用户问题：{inp.question}（类型：{inp.question_type}）

各派初论：
{digest}

请提炼 2~4 个各派结论存在差异、值得当庭对质的议题（例如总体走向、时机应期、行动建议方向）。
每题给 id（t1/t2/...）、title（简短）、focus（该议题要回答什么）。"""
    writer({"type": "agenda_start"})
    try:
        out: AgendaOutput = await _llm().json(sys, user, AgendaOutput)
        topics = out.topics[:4]
    except Exception:
        topics = [Topic(id="t1", title="总体走向", focus="此事总体吉凶走向如何"),
                  Topic(id="t2", title="时机", focus="何时行动为宜")]
    agenda = [t.model_dump() for t in topics]
    writer({"type": "agenda_done", "agenda": agenda})
    return {"agenda": agenda}


def _latest_positions(state: dict) -> list[dict]:
    """每派每议题的最新立场。"""
    latest: dict[tuple[str, str], dict] = {}
    for p in state.get("positions", []):
        latest[(p["school_id"], p["topic_id"])] = p
    return list(latest.values())


def _topic_spread(positions: list[dict]) -> dict[str, dict]:
    """按议题统计立场方向分布与置信差（收敛启发式）。"""
    out: dict[str, dict] = {}
    by_topic: dict[str, list[dict]] = {}
    for p in positions:
        by_topic.setdefault(p["topic_id"], []).append(p)
    for tid, ps in by_topic.items():
        dirs = [p["direction"] for p in ps]
        confs = [p["confidence"] for p in ps]
        uniq = set(dirs)
        out[tid] = {
            "directions": {d: dirs.count(d) for d in uniq},
            "conf_gap": round(max(confs) - min(confs), 2) if confs else 0,
            "agreed": len(uniq) == 1,
        }
    return out


async def converge_node(state: dict) -> dict:
    """议长判定：继续 / 共识 / 僵局。启发式优先，分歧大时交 LLM。"""
    writer = safe_writer()
    round_num = state.get("round_num", 1)
    max_rounds = state.get("max_rounds", get_settings().max_rounds)
    positions = _latest_positions(state)
    spread = _topic_spread(positions)

    all_agree = bool(spread) and all(v["agreed"] for v in spread.values())
    if round_num >= max_rounds:
        overall = "consensus" if all_agree else "stalemate"
        reason = ("各议题方向一致，达成共识" if all_agree
                  else f"已达最大轮数（{max_rounds}），立场未完全一致，判为僵局收场")
        report = {"overall": overall, "reason": reason, "topic_status": [
            {"topic_id": tid, "status": "一致" if v["agreed"] else "分歧",
             "note": f"方向分布{v['directions']}"} for tid, v in spread.items()]}
    elif all_agree and round_num >= 2:
        report = {"overall": "consensus", "reason": "各议题方向已一致，提前散会",
                  "topic_status": [{"topic_id": t, "status": "一致", "note": ""} for t in spread]}
    else:
        # 交议长 LLM 判断是否还有交锋价值
        try:
            digest = json.dumps(spread, ensure_ascii=False)
            user = f"""第 {round_num}/{max_rounds} 轮已结束。各议题立场分布（方向×票数、置信差）：
{digest}

辩论文本（最近一轮摘要）：
{json.dumps([{'派': t['school_name'], '动作': t['action'], '发言': t['speech'][:80]} for t in state.get('debate_log', [])[-12:]], ensure_ascii=False)}

判断是否继续辩论（continue/consensus/stalemate）并给理由。若各派已仅剩措辞差异、或连续无人让步且论据开始重复，判僵局。"""
            rep: ConvergenceReport = await _llm().json(MODERATOR_PERSONA, user, ConvergenceReport)
            report = rep.model_dump()
        except Exception:
            report = {"overall": "continue" if round_num < max_rounds else "stalemate",
                      "reason": "（判定降级为轮数规则）", "topic_status": []}
    writer({"type": "convergence", "round": round_num, **report})
    return {"convergence": report}


async def tally_node(state: dict) -> dict:
    """计票：按议题对 claim 做相似度聚类，多数派与少数派成组。"""
    writer = safe_writer()
    votes = state.get("votes", [])
    agenda = state.get("agenda", [])
    tally: list[dict] = []
    for topic in agenda:
        tid = topic["id"]
        tvotes = [v for v in votes if v["topic_id"] == tid]
        # 聚类：相似度 > 0.45 归一簇（贪心）
        clusters: list[list[dict]] = []
        for v in tvotes:
            placed = False
            for c in clusters:
                if difflib.SequenceMatcher(None, v["claim"], c[0]["claim"]).ratio() > 0.45:
                    c.append(v)
                    placed = True
                    break
            if not placed:
                clusters.append([v])
        clusters.sort(key=len, reverse=True)
        majority = clusters[0] if clusters else []
        dissent = [
            {
                "claim": c[0]["claim"],
                "count": len(c),
                "school_ids": [x["school_id"] for x in c],
                "reasons": [f"{SCHOOL_MAP.get(x['school_id']).name if SCHOOL_MAP.get(x['school_id']) else x['school_id']}：{x['reason']}" for x in c],
            }
            for c in clusters[1:]
        ]
        tie_broken = False
        if len(clusters) > 1 and len(clusters[1]) == len(clusters[0]):
            tie_broken = True  # 平票：以首个簇为多数（保守），标记由议长打破
        tally.append({
            "topic_id": tid,
            "topic_title": topic["title"],
            "majority_claim": majority[0]["claim"] if majority else "（无票）",
            "majority_count": len(majority),
            "majority_schools": [x["school_id"] for x in majority],
            "majority_reasons": [f"{SCHOOL_MAP.get(x['school_id']).name if SCHOOL_MAP.get(x['school_id']) else x['school_id']}：{x['reason']}" for x in majority],
            "dissent": dissent,
            "tie_broken_by_moderator": tie_broken,
            "total_votes": len(tvotes),
        })
    writer({"type": "tally_done", "tally": tally})
    return {"tally": tally}


async def synthesize_node(state: dict) -> dict:
    """议长生成专家团意见综述 + 导出 markdown 存档。"""
    writer = safe_writer()
    inp = CouncilInput.model_validate(state["user_input"])
    tally = state.get("tally", [])
    readings = state.get("readings", [])
    debate_log = state.get("debate_log", [])

    dossier = f"""用户问题：{inp.question}（类型：{inp.question_type}）
出生：{inp.birth.model_dump_json()}  姓名：{inp.name or '未提供'}  占问时刻：{state.get('moment')}

计票结果：
{json.dumps(tally, ensure_ascii=False, indent=1)}

辩论全程（{len(debate_log)} 回合）：
""" + "\n".join(
        f"[R{t['round']}] {t['school_name']}（{t['action']}{'→' + str(t.get('target_school_id')) if t.get('target_school_id') else ''}）：{t['speech'][:120]}"
        for t in debate_log
    )

    llm = _llm(reasoner=True)
    writer({"type": "synthesis_start"})
    try:
        out: FinalReport = await llm.json(
            f"{MODERATOR_PERSONA}\n\n{SYNTHESIS_INSTRUCTION}", dossier, FinalReport)
        report = out.model_dump()
    except Exception as e:
        report = FinalReport(
            headline="（综述生成失败）",
            overall_advice=f"综述生成异常：{e}；请查看下方各派原始意见与计票结果。",
        ).model_dump()
        report["markdown"] = ""

    # 附：各派原始意见摘要（代码拼接，保证不丢失任何门派）
    appendix = ["## 附录：各派原始意见"]
    for r in readings:
        appendix.append(
            f"### {r['school_name']}（{r.get('verdict_grade','')}，置信{r.get('confidence',0):.2f}"
            f"{'，引擎降级' if r.get('degraded') else ''}）\n{r.get('stance_summary','')}\n"
            + ("- " + "\n- ".join(r.get("key_findings", [])[:5]) if r.get("key_findings") else "")
        )
    md = _render_markdown(state, inp, report, tally, debate_log, readings)
    report["markdown"] = md

    archive_dir = Path("archives")
    archive_dir.mkdir(exist_ok=True)
    path = archive_dir / f"{state['session_id']}.md"
    path.write_text(md, encoding="utf-8")
    writer({"type": "synthesis_done", "archive": str(path), "headline": report.get("headline", "")})
    return {"final_report": report, "archive_path": str(path)}


def _render_markdown(state: dict, inp: CouncilInput, report: dict, tally: list, debate_log: list, readings: list) -> str:
    lines = [
        f"# 玄学议会·意见综述（{state['session_id']}）",
        "",
        f"**所问**：{inp.question}（{inp.question_type}）",
        f"**生辰**：{inp.birth.model_dump_json()}",
        f"**占问时刻**：{state.get('moment')}　**参战门派**：{len(readings)}　**辩论轮数**：{state.get('round_num', 0)}",
        "",
        f"> {report.get('headline', '')}",
        "",
        "## 一、多数派共识",
    ]
    for t in tally:
        tie_mark = "，平票由议长裁定" if t.get("tie_broken_by_moderator") else ""
        lines.append(f"### {t['topic_title']}（{t['majority_count']}/{t['total_votes']} 票{tie_mark}）")
        lines.append(f"**结论**：{t['majority_claim']}")
        lines.append("**支持理由**：")
        lines.extend(f"- {r}" for r in t.get("majority_reasons", [])[:6])
        if t.get("dissent"):
            lines.append("**少数派异见**：")
            for d in t["dissent"]:
                names = "、".join(SCHOOL_MAP.get(s).name if SCHOOL_MAP.get(s) else s for s in d["school_ids"])
                lines.append(f"- {names}：{d['claim']}")
        lines.append("")
    lines.append("## 二、辩论纪要")
    for t in debate_log:
        target = SCHOOL_MAP[t["target_school_id"]].name if t.get("target_school_id") and t["target_school_id"] in SCHOOL_MAP else ""
        arrow = f" → 驳 {target}" if target else ""
        lines.append(f"**[第{t['round']}轮] {t['school_name']}（{t['action']}{arrow}）**")
        lines.append(t["speech"])
        lines.append("")
    lines.append("## 三、综合建议")
    lines.append(report.get("overall_advice", ""))
    lines.append("")
    if report.get("highlights"):
        lines.append("## 四、精彩回合")
        lines.extend(f"- {h}" for h in report["highlights"])
        lines.append("")
    lines.append("## 附录：各派原始意见")
    for r in readings:
        lines.append(f"### {r['school_name']}（{r.get('verdict_grade','')}，置信{r.get('confidence',0):.2f}"
                     f"{'，引擎降级' if r.get('degraded') else ''}）")
        lines.append(r.get("stance_summary", ""))
        if r.get("key_findings"):
            lines.extend(f"- {k}" for k in r["key_findings"][:5])
        lines.append("")
    lines.append("---")
    lines.append(f"*免责声明：{report.get('disclaimer', '本系统为传统文化研究与娱乐用途，结论不构成现实决策依据。')}*")
    return "\n".join(lines)
