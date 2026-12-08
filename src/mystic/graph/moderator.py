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
from ..prompts.protocol import (
    MODERATOR_PERSONA,
    SYNTHESIS_INSTRUCTION,
    anti_anxiety_directive,
    language_directive,
)


def _locale_of(state: dict) -> str:
    try:
        return CouncilInput.model_validate(state["user_input"]).locale
    except Exception:
        return (state.get("user_input") or {}).get("locale") or "zh"


def _school_name(school_id: str, locale: str) -> str:
    spec = SCHOOL_MAP.get(school_id)
    if not spec:
        return school_id
    return spec.name_en if locale == "en" else spec.name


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
    locale = inp.locale

    class AgendaOutput(__import__("pydantic").BaseModel):
        topics: list[Topic]

    sys = (f"{MODERATOR_PERSONA}\n\n{language_directive(locale)}\n\n"
           f"{anti_anxiety_directive(locale)}")
    if locale == "en":
        user = f"""User question: {inp.question} (type: {inp.question_type})

Initial readings:
{digest}

Identify 2-4 genuinely debatable topics where the schools differ (overall direction, timing, advice).
For each: id (t1/t2/...), a short title, and focus (what the topic must answer). Write in English."""
    else:
        user = f"""用户问题：{inp.question}（类型：{inp.question_type}）

各派初论：
{digest}

请提炼 2~4 个各派结论存在差异、值得当庭对质的议题（例如总体走向、时机应期、行动建议方向）。
每题给 id（t1/t2/...）、title（简短）、focus（该议题要回答什么）。"""
    writer({"type": "agenda_start"})
    out: AgendaOutput = await _llm().json(sys, user, AgendaOutput)  # 失败即硬失败
    agenda = [t.model_dump() for t in out.topics[:4]]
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
    locale = _locale_of(state)
    round_num = state.get("round_num", 1)
    max_rounds = state.get("max_rounds", get_settings().max_rounds)
    positions = _latest_positions(state)
    spread = _topic_spread(positions)

    all_agree = bool(spread) and all(v["agreed"] for v in spread.values())
    if round_num >= max_rounds:
        overall = "consensus" if all_agree else "stalemate"
        if locale == "en":
            reason = ("All topics point the same way; consensus reached." if all_agree
                      else f"Maximum rounds ({max_rounds}) reached without full agreement; closing as stalemate.")
        else:
            reason = ("各议题方向一致，达成共识" if all_agree
                      else f"已达最大轮数（{max_rounds}），立场未完全一致，判为僵局收场")
        report = {"overall": overall, "reason": reason, "topic_status": [
            {"topic_id": tid, "status": ("aligned" if v["agreed"] else "divided") if locale == "en"
             else ("一致" if v["agreed"] else "分歧"),
             "note": f"direction spread {v['directions']}" if locale == "en"
             else f"方向分布{v['directions']}"} for tid, v in spread.items()]}
    elif all_agree and round_num >= 2:
        report = {"overall": "consensus",
                  "reason": "All topics aligned; adjourning early." if locale == "en"
                  else "各议题方向已一致，提前散会",
                  "topic_status": [{"topic_id": t,
                                    "status": "aligned" if locale == "en" else "一致",
                                    "note": ""} for t in spread]}
    else:
        # 交议长 LLM 判断是否还有交锋价值（失败即硬失败）
        digest = json.dumps(spread, ensure_ascii=False)
        if locale == "en":
            user = f"""Round {round_num}/{max_rounds} is complete. Position spread by topic (direction x count, confidence gap):
{digest}

Recent debate turns:
{json.dumps([{'school': t['school_name'], 'action': t['action'], 'speech': t['speech'][:80]} for t in state.get('debate_log', [])[-12:]], ensure_ascii=False)}

Decide continue/consensus/stalemate and give a reason in English. If only wording differs, or no one has conceded and arguments are repeating, call it a stalemate."""
        else:
            user = f"""第 {round_num}/{max_rounds} 轮已结束。各议题立场分布（方向×票数、置信差）：
{digest}

辩论文本（最近一轮摘要）：
{json.dumps([{'派': t['school_name'], '动作': t['action'], '发言': t['speech'][:80]} for t in state.get('debate_log', [])[-12:]], ensure_ascii=False)}

判断是否继续辩论（continue/consensus/stalemate）并给理由。若各派已仅剩措辞差异、或连续无人让步且论据开始重复，判僵局。"""
        rep: ConvergenceReport = await _llm().json(
            f"{MODERATOR_PERSONA}\n\n{language_directive(locale)}", user, ConvergenceReport)
        report = rep.model_dump()

    writer({"type": "convergence", "round": round_num, **report})
    return {"convergence": report}


async def tally_node(state: dict) -> dict:
    """计票：按议题对 claim 做相似度聚类，多数派与少数派成组。"""
    writer = safe_writer()
    locale = _locale_of(state)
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
                "reasons": [f"{_school_name(x['school_id'], locale)}：{x['reason']}" for x in c],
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
            "majority_reasons": [f"{_school_name(x['school_id'], locale)}：{x['reason']}" for x in majority],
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
    locale = inp.locale
    tally = state.get("tally", [])
    readings = state.get("readings", [])
    debate_log = state.get("debate_log", [])

    if locale == "en":
        dossier = f"""User question: {inp.question} (type: {inp.question_type})
Birth: {inp.birth.model_dump_json()}  Name: {inp.name or 'not provided'}  Moment: {state.get('moment')}

Vote tally:
{json.dumps(tally, ensure_ascii=False, indent=1)}

Full debate ({len(debate_log)} turns):
""" + "\n".join(
            f"[R{t['round']}] {t['school_name']} ({t['action']}{'->' + str(t.get('target_school_id')) if t.get('target_school_id') else ''}): {t['speech'][:120]}"
            for t in debate_log
        )
    else:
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
    # deepseek-reasoner 不支持 tool_choice：综述走纯文本，结构化字段由代码解析
    system = (f"{MODERATOR_PERSONA}\n\n{SYNTHESIS_INSTRUCTION}\n\n"
              f"{language_directive(locale)}\n\n{anti_anxiety_directive(locale)}")
    body = await llm.text(system, dossier)
    lines = [l.strip() for l in body.strip().splitlines() if l.strip()]
    headline = lines[0].lstrip("#*> ：") if lines else "（无标题）"
    highlights, advice_chunks, mode = [], [], None
    for l in lines[1:]:
        low = l.lower()
        if l.startswith("##"):
            mode = ("hl" if ("精彩" in l or "highlight" in low)
                    else ("adv" if ("建议" in l or "recommend" in low) else None))
        elif mode == "hl" and l.startswith("-"):
            highlights.append(l.lstrip("- ").strip())
        elif mode == "adv":
            advice_chunks.append(l)
    report = FinalReport(
        headline=headline,
        highlights=highlights[:6],
        overall_advice="\n".join(advice_chunks).strip(),
    ).model_dump()

    md = _render_markdown(state, inp, report, tally, debate_log, readings, locale=locale)
    report["markdown"] = md

    archive_dir = Path("archives")
    archive_dir.mkdir(exist_ok=True)
    path = archive_dir / f"{state['session_id']}.md"
    path.write_text(md, encoding="utf-8")
    writer({"type": "synthesis_done", "archive": str(path), "headline": report.get("headline", "")})
    return {"final_report": report, "archive_path": str(path)}


def _render_markdown(state: dict, inp: CouncilInput, report: dict, tally: list,
                     debate_log: list, readings: list, locale: str = "zh") -> str:
    en = locale == "en"
    lines = [
        f"# Mystic Council · Synthesis ({state['session_id']})" if en
        else f"# 玄学议会·意见综述（{state['session_id']}）",
        "",
        f"**Question**: {inp.question} ({inp.question_type})" if en
        else f"**所问**：{inp.question}（{inp.question_type}）",
        f"**Birth**: {inp.birth.model_dump_json()}" if en else f"**生辰**：{inp.birth.model_dump_json()}",
        (f"**Moment**: {state.get('moment')} **Schools**: {len(readings)} "
         f"**Rounds**: {state.get('round_num', 0)}" if en
         else f"**占问时刻**：{state.get('moment')}　**参战门派**：{len(readings)}　**辩论轮数**：{state.get('round_num', 0)}"),
        "",
        f"> {report.get('headline', '')}",
        "",
        "## 1. Majority Consensus" if en else "## 一、多数派共识",
    ]
    for t in tally:
        tie_mark = (", tie broken by the moderator" if t.get("tie_broken_by_moderator") else "") if en \
            else ("，平票由议长裁定" if t.get("tie_broken_by_moderator") else "")
        lines.append(f"### {t['topic_title']} ({t['majority_count']}/{t['total_votes']} votes{tie_mark})" if en
                     else f"### {t['topic_title']}（{t['majority_count']}/{t['total_votes']} 票{tie_mark}）")
        lines.append(f"**Conclusion**: {t['majority_claim']}" if en
                     else f"**结论**：{t['majority_claim']}")
        lines.append("**Supporting reasons**:" if en else "**支持理由**：")
        lines.extend(f"- {r}" for r in t.get("majority_reasons", [])[:6])
        if t.get("dissent"):
            lines.append("**Minority dissent**:" if en else "**少数派异见**：")
            for d in t["dissent"]:
                names = (", ".join(_school_name(s, locale) for s in d["school_ids"]) if en
                         else "、".join(_school_name(s, locale) for s in d["school_ids"]))
                lines.append(f"- {names}: {d['claim']}" if en else f"- {names}：{d['claim']}")
        lines.append("")
    lines.append("## 2. Debate Record" if en else "## 二、辩论纪要")
    for t in debate_log:
        target = _school_name(t["target_school_id"], locale) \
            if t.get("target_school_id") and t["target_school_id"] in SCHOOL_MAP else ""
        arrow = f" -> challenged {target}" if (target and en) else (f" → 驳 {target}" if target else "")
        lines.append(f"**[Round {t['round']}] {t['school_name']} ({t['action']}{arrow})**" if en
                     else f"**[第{t['round']}轮] {t['school_name']}（{t['action']}{arrow}）**")
        lines.append(t["speech"])
        lines.append("")
    lines.append("## 3. Integrated Advice" if en else "## 三、综合建议")
    lines.append(report.get("overall_advice", ""))
    lines.append("")
    if report.get("highlights"):
        lines.append("## 4. Highlights" if en else "## 四、精彩回合")
        lines.extend(f"- {h}" for h in report["highlights"])
        lines.append("")
    errors = state.get("errors") or []
    if errors:
        lines.append("## Absent / Failed Schools" if en else "## 未出席 / 失败记录")
        for e in errors:
            lines.append(f"- [{e.get('where','?')}] {e.get('school', '')}: {e.get('msg','')}" if en
                         else f"- [{e.get('where','?')}] {e.get('school', '')}：{e.get('msg','')}")
        lines.append("")
    lines.append("## Appendix: Raw Readings" if en else "## 附录：各派原始意见")
    for r in readings:
        lines.append(f"### {r['school_name']} ({r.get('verdict_grade','')}, confidence {r.get('confidence',0):.2f})" if en
                     else f"### {r['school_name']}（{r.get('verdict_grade','')}，置信{r.get('confidence',0):.2f}）")
        lines.append(r.get("stance_summary", ""))
        if r.get("key_findings"):
            lines.extend(f"- {k}" for k in r["key_findings"][:5])
        lines.append("")
    lines.append("---")
    if en:
        lines.append("*Disclaimer: This system is for traditional-culture research and entertainment. "
                     "Readings are not a basis for real-world decisions.*")
    else:
        lines.append(f"*免责声明：{report.get('disclaimer', '本系统为传统文化研究与娱乐用途，结论不构成现实决策依据。')}*")
    return "\n".join(lines)
