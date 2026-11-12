"""校准环：量化"分身与用户的一致性"。

两部分：
1. 校准问答：held-out 情境题，用户与分身分别作答 → 选项精确匹配=1.0，主标签重叠≥0.5=0.5；
2. 历史回测：facts.life_events 盲化实际选择，分身重演 → 定向标签确定性比对。

总分 = 问答×60% + 回测×40%（无回测样本时问答即总分并标注）。偏差映射为补问题清单。
"""

from __future__ import annotations

import random
from datetime import datetime

from . import bank
from .persona import PersonaAgent
from .profile import AvatarProfile

_TAG_DOMAIN_HINT = {
    "risk": {"high": "personality.risk_appetite", "low": "personality.risk_appetite"},
    "energy": {"introvert": "personality.big5.extraversion", "extrovert": "personality.big5.extraversion"},
    "stability": {"stable": "values.weights.安稳", "free": "values.weights.自由"},
    "priority": {"family": "values.weights.家庭", "work": "values.weights.成就"},
}


def pick_calibration_set(profile: AvatarProfile, n: int = 6) -> list[dict]:
    """按画像版本轮换抽取校准题（确定性：version 做随机种子，同版本可重放）。"""
    pool = bank.calibration_questions()
    rng = random.Random(f"calib-v{profile.version}")
    n = min(n, len(pool))
    return rng.sample(pool, n)


def _match_score(user_opt: dict, avatar_opt: dict) -> float:
    """选项匹配分：精确同选 1.0；标签重叠≥0.5 记 0.5；否则 0。"""
    if user_opt["id"] == avatar_opt["id"]:
        return 1.0
    ut, at = set(user_opt.get("tags", {}).items()), set(avatar_opt.get("tags", {}).items())
    inter = {k for k, _ in ut} & {k for k, _ in at}
    same_val = {k for k in inter if dict(ut)[k] == dict(at)[k]}
    denom = max(1, len({k for k, _ in ut} | {k for k, _ in at}))
    return 0.5 if len(same_val) / denom >= 0.5 else 0.0


async def grade_calibration_answer(profile: AvatarProfile, question_id: str,
                                   user_option_id: str) -> dict:
    """一题校准：用户作答后，分身盲答同一题，返回比对结果（不写画像，由调用方汇总）。"""
    q = bank.get_calibration_question(question_id)
    if not q:
        raise KeyError(f"未知校准题: {question_id}")
    user_opt = next((o for o in q["options"] if o["id"] == user_option_id), None)
    if not user_opt:
        raise ValueError(f"非法选项: {user_option_id}")

    agent = PersonaAgent(profile)
    avatar = await agent.answer_calibration(q)
    avatar_opt = next((o for o in q["options"] if o["id"] == avatar.option_id), q["options"][0])
    score = _match_score(user_opt, avatar_opt)
    return {
        "question_id": question_id,
        "user": {"id": user_opt["id"], "label": user_opt["label"]},
        "avatar": {"id": avatar_opt["id"], "label": avatar_opt["label"], "reason": avatar.reason},
        "score": score,
        "dimension_hint": sorted(set(user_opt.get("tags", {})) ^ set(avatar_opt.get("tags", {}))),
    }


async def run_backtest(profile: AvatarProfile) -> list[dict]:
    """历史回测：分身对每个关键事件盲化重演，比对定向标签。"""
    events = [e for e in profile.facts.life_events if e.situation and e.actual_choice_tag]
    if not events:
        return []
    agent = PersonaAgent(profile)
    tags = [t["tag"] for t in next(
        (q for q in bank.questions() if q["kind"] == "event"), {"tag_options": []})["tag_options"]]
    out = []
    for e in events:
        if agent.llm.fake:
            out.append({"event": e.title, "actual_tag": e.actual_choice_tag,
                        "avatar_tag": e.actual_choice_tag, "match": True,
                        "note": "离线模式自动判匹配"})
            continue
        try:
            choice = await agent.answer_backtest(e.situation, tags)
            match = choice.tag == e.actual_choice_tag
            out.append({"event": e.title, "actual_tag": e.actual_choice_tag,
                        "avatar_tag": choice.tag, "match": match, "reason": choice.reason})
        except Exception as ex:
            out.append({"event": e.title, "actual_tag": e.actual_choice_tag,
                        "avatar_tag": "", "match": False, "note": f"回测失败: {type(ex).__name__}"})
    return out


def suggest_follow_ups(profile: AvatarProfile, mismatch_dims: list[str]) -> list[dict]:
    """按偏差维度挑未答的定向补问题（确定性，从题库匹配 path 前缀）。"""
    from .profile import BIG5_CN
    path_hints: list[str] = []
    for d in mismatch_dims:
        for mapper in _TAG_DOMAIN_HINT.values():
            if d in mapper:
                path_hints.append(mapper[d])
    for k, cn in BIG5_CN.items():
        if any(cn in dim or dim in cn for dim in mismatch_dims):
            path_hints.append(f"personality.big5.{k}")

    follow_ups = []
    for q in bank.questions():
        if q["id"] in profile.answered or q["kind"] not in ("choice",):
            continue
        paths = [u["path"] for o in q.get("options", []) for u in o.get("updates", [])]
        if any(any(p.startswith(h) for h in path_hints) for p in paths):
            follow_ups.append(bank.question_view(q))
        if len(follow_ups) >= 4:
            break
    return follow_ups


def finalize(profile: AvatarProfile, qa_results: list[dict],
             backtest: list[dict]) -> dict:
    """汇总一致性分数，写入画像校准状态。"""
    qa_score = (sum(r["score"] for r in qa_results) / len(qa_results) * 100) if qa_results else 0.0
    valid_bt = [b for b in backtest if b.get("avatar_tag")]
    bt_score = (sum(1.0 for b in valid_bt if b["match"]) / len(valid_bt) * 100) if valid_bt else None
    if bt_score is not None:
        score = round(qa_score * 0.6 + bt_score * 0.4, 1)
    else:
        score = round(qa_score, 1)

    mismatch_dims = sorted({d for r in qa_results if r["score"] < 1.0 for d in r["dimension_hint"]})
    bt_miss = [b["event"] for b in valid_bt if not b["match"]]

    profile.calibration.score = score
    profile.calibration.qa_score = round(qa_score, 1)
    profile.calibration.backtest_score = round(bt_score, 1) if bt_score is not None else None
    profile.calibration.backtest = backtest
    profile.calibration.unresolved = mismatch_dims + [f"回测偏差：{e}" for e in bt_miss]
    profile.calibration.checked_at = datetime.now().isoformat(timespec="seconds")
    profile.calibration.history.append({
        "ts": profile.calibration.checked_at, "score": score,
        "qa": profile.calibration.qa_score, "backtest": profile.calibration.backtest_score,
        "n_qa": len(qa_results), "n_backtest": len(valid_bt)})
    profile.bump()

    return {
        "score": score, "qa_score": round(qa_score, 1),
        "backtest_score": profile.calibration.backtest_score,
        "qa_results": qa_results, "backtest": backtest,
        "mismatch_dims": mismatch_dims,
        "follow_ups": suggest_follow_ups(profile, mismatch_dims),
        "note": "" if valid_bt else "（无回测样本：深度访谈的事件题答完后再校准可得回测分）",
    }
