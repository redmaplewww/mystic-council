"""自适应访谈：按档位出题 → 确定性映射更新画像 → 自由文本批量 LLM 提炼。

可靠性设计：选择题/短文本零 LLM（映射表确定性更新）；自由文本攒批提炼（每 ≤6 条一次调用），
提炼结果带引文回填 evidence。事件题入 facts.life_events（历史回测数据源）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from ..llm import MysticLLM
from . import bank
from .profile import AvatarProfile, LifeEvent, apply_updates, recompute_completeness

TARGET_TIER = {"L1_quick": 1, "L2_standard": 2, "L3_deep": 3}
BATCH_SIZE = 6

_EXTRACT_SYSTEM = """你是用户画像提炼器。用户回答了几道访谈题，请把答案中的信息提炼到指定画像字段。
规则：
1. 只用答案里的事实与措辞，禁止臆造；答案里没有的可不填；
2. value 类型：路径以列表语义标注的返回字符串数组（每项精炼成短语），否则返回字符串；
3. quote 返回支撑该结论的答案原文片段（不超过30字）；
4. 与字段已有语义重复的不要输出。"""


class _FieldExtract(BaseModel):
    path: str
    value: str | list[str] = ""
    quote: str = ""


class _ExtractOut(BaseModel):
    results: list[_FieldExtract] = Field(default_factory=list)


def next_question(profile: AvatarProfile, target: str = "L2_standard") -> Optional[dict]:
    """下一道未答题（档位内按 order 排序；facts 域缺失优先，保证自适应性）。"""
    tier_limit = TARGET_TIER.get(target, 2)
    domain_priority = {"facts": 0, "personality": 1, "values": 2, "style": 3, "backtest": 4}
    pending = [q for q in bank.questions()
               if q["tier"] <= tier_limit and q["id"] not in profile.answered]
    if not pending:
        return None
    pending.sort(key=lambda q: (q["tier"], domain_priority.get(q["domain"], 9), q.get("order", 0)))
    return bank.question_view(pending[0])


def interview_progress(profile: AvatarProfile) -> dict:
    tiers = bank.tier_ids()
    stat = {}
    for t, ids in sorted(tiers.items()):
        done = sum(1 for q in ids if q in profile.answered)
        stat[f"tier{t}"] = {"done": done, "total": len(ids)}
    target_reached = 0
    for t, ids in sorted(tiers.items()):
        if all(q in profile.answered for q in ids):
            target_reached = t
    return {"tiers": stat, "target_reached": target_reached,
            "pending_texts": len(profile.pending_texts)}


def apply_answer(profile: AvatarProfile, question_id: str,
                 option_id: Optional[str] = None, text: str = "",
                 tag: Optional[str] = None, age: Optional[int] = None,
                 flush_texts: bool = False, replace_existing: bool = False) -> dict:
    """应用一道题的答案（确定性路径）。返回 {applied, queued_extract, note}。"""
    q = bank.get_question(question_id)
    if not q:
        raise KeyError(f"未知题目: {question_id}")
    can_replace = replace_existing and q["domain"] == "facts"
    if question_id in profile.answered and q["kind"] != "short_text" and not can_replace:
        raise ValueError(f"该题已作答: {question_id}")

    source = f"interview:{question_id}"
    applied: list[str] = []

    if q["kind"] == "choice":
        opt = next((o for o in q["options"] if o["id"] == option_id), None)
        if not opt:
            raise ValueError(f"非法选项: {option_id}")
        apply_updates(profile, opt.get("updates"), source, quote=opt["label"])
        applied.append(opt["label"])

    elif q["kind"] == "short_text":
        text = (text or "").strip()
        if not text:
            raise ValueError("文本不能为空")
        apply_updates(profile, [{"path": q["direct_path"], "op": "set", "value": text}],
                      source, quote=text[:60])
        applied.append(text[:40])

    elif q["kind"] == "text":
        text = (text or "").strip()
        if not text:
            raise ValueError("文本不能为空")
        profile.pending_texts.append({"question_id": question_id, "text": text,
                                      "extract": q.get("extract", [])})
        applied.append("已入提炼队列")

    elif q["kind"] == "event":
        text = (text or "").strip()
        if not tag:
            raise ValueError("事件题必须选择一个定向标签")
        tag_def = next((t for t in q["tag_options"] if t["tag"] == tag), None)
        if not tag_def:
            raise ValueError(f"非法定向标签: {tag}")
        if text:
            profile.facts.life_events.append(LifeEvent(
                title=text[:40], age=age, situation=text, actual_choice=text,
                actual_choice_tag=tag, question_id=question_id))
        apply_updates(profile, tag_def.get("updates"), source, quote=f"[{tag}] {text[:40]}")
        applied.append(tag)

    summary = applied[0] if applied else ""
    profile.answered[question_id] = {"ts": datetime.now().isoformat(timespec="seconds"),
                                     "summary": summary[:80]}
    profile.completeness = recompute_completeness(profile, bank.tier_ids())
    profile.bump()

    should_flush = flush_texts or len(profile.pending_texts) >= BATCH_SIZE
    return {"applied": applied, "queued_extract": len(profile.pending_texts),
            "flush_suggested": should_flush, "note": ""}


async def flush_extracts(profile: AvatarProfile) -> dict:
    """批量提炼自由文本（一次 LLM 调用），结果按路径回填。"""
    if not profile.pending_texts:
        return {"extracted": 0}

    items, profile.pending_texts = profile.pending_texts, []
    llm = MysticLLM()

    if llm.fake:
        # 离线：原文直接存入首个提取目标，保证链路可用
        for it in items:
            targets = it.get("extract") or []
            if targets:
                apply_updates(profile, [{"path": targets[0], "op": "append", "value": it["text"][:60]}],
                              f"interview:{it['question_id']}", quote=it["text"][:60])
        profile.bump()
        return {"extracted": len(items), "mode": "fake"}

    import json
    payload = {
        "待提炼答案": [{"question_id": it["question_id"], "text": it["text"],
                      "目标字段": it["extract"]} for it in items],
        "画像现状参考": {
            "goals": profile.values.goals.value, "fears": profile.values.fears.value,
            "bottom_lines": profile.values.bottom_lines.value,
            "style_summary": profile.style.summary.value,
            "keywords": profile.style.keywords.value,
        },
    }
    try:
        out = await llm.json(_EXTRACT_SYSTEM, json.dumps(payload, ensure_ascii=False), _ExtractOut)
    except Exception:
        profile.pending_texts = items + profile.pending_texts  # 失败回队，下次再试
        return {"extracted": 0, "error": "extract_failed"}

    for r in out.results:
        qids = {it["question_id"] for it in items if r.path in it.get("extract", [])}
        source = f"interview:{sorted(qids)[0]}" if qids else "interview:batch"
        value = r.value
        if isinstance(value, list):
            upd = {"path": r.path, "op": "append", "value": [str(v)[:60] for v in value]}
        else:
            upd = {"path": r.path, "op": "set", "value": str(value)[:200]}
        try:
            apply_updates(profile, [upd], source, quote=r.quote)
        except KeyError:
            continue  # 模型给了非法路径，跳过
    profile.bump()
    return {"extracted": len(items)}
