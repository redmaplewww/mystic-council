"""存量挖掘：从 memory.db 已有数据（生辰档案/历史卦例/追问对话）提炼画像初稿。

不需要用户任何操作；LLM 提炼结果一律低置信度（0.3）入库，后续访谈/校准逐步覆盖。
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..llm import MysticLLM
from .profile import AvatarProfile, apply_updates

_SEED_SYSTEM = """你是用户画像分析师。基于一位"玄学议会"用户的存量数据（生辰档案、历史算命提问、追问对话样本），
提炼画像初稿。要求：
1. 只依据给出的事实与文本，禁止臆造；信息不足的字段留空字符串/空列表；
2. concerns 从历史提问分布归纳（用户反复关心什么领域）；
3. style_summary 从用户自己的话语样本中归纳语言风格（没有样本则留空）；
4. 输出精炼，每项不超过两句话。"""


class SeedDraft(BaseModel):
    education: str = ""
    occupation: str = ""
    family: str = ""
    city: str = ""
    concerns: list[str] = Field(default_factory=list)
    style_summary: str = ""
    goals_guess: list[str] = Field(default_factory=list)
    fears_guess: list[str] = Field(default_factory=list)


def _collect_material(user_id: str = "local") -> dict:
    """汇聚 memory.db 存量数据。"""
    from ..api import memory_store

    profile = memory_store.get_profile(user_id)
    sessions = memory_store.list_sessions(limit=50, user_id=user_id)
    questions = [f"[{s.get('question_type') or 'general'}] {s.get('question') or ''}"
                 for s in sessions if s.get("question")][:40]
    chat_samples: list[str] = []
    for s in sessions[:8]:
        if s.get("kind") == "solo" and s.get("session_id"):
            for m in memory_store.get_chat(s["session_id"], limit=6):
                if m["role"] == "user":
                    chat_samples.append(m["content"][:200])
    chat_samples = chat_samples[:12]
    return {"profile": profile, "questions": questions, "chat_samples": chat_samples}


async def run_seed(profile: AvatarProfile, user_id: str = "local") -> dict:
    """存量挖掘入口：返回 {draft, material_stats}，画像已就地更新。"""
    import json

    material = _collect_material(user_id)
    llm = MysticLLM()

    if llm.fake:
        draft = SeedDraft(education="", occupation="", family="", city="",
                          concerns=["事业发展方向"], style_summary="",
                          goals_guess=[], fears_guess=[])
    else:
        try:
            draft = await llm.json(_SEED_SYSTEM,
                                   "用户存量数据：\n" + json.dumps(material, ensure_ascii=False),
                                   SeedDraft)
        except Exception:
            draft = SeedDraft()

    updates: list[dict] = []
    if draft.education:
        updates.append({"path": "facts.education", "op": "set", "value": draft.education})
    if draft.occupation:
        updates.append({"path": "facts.occupation", "op": "set", "value": draft.occupation})
    if draft.family:
        updates.append({"path": "facts.family", "op": "set", "value": draft.family})
    if draft.city:
        updates.append({"path": "facts.city", "op": "set", "value": draft.city})
    if draft.style_summary:
        updates.append({"path": "style.summary", "op": "set", "value": draft.style_summary})
    if draft.goals_guess:
        updates.append({"path": "values.goals", "op": "append", "value": draft.goals_guess})
    if draft.fears_guess:
        updates.append({"path": "values.fears", "op": "append", "value": draft.fears_guess})
    apply_updates(profile, updates, "seed:mining",
                  quote=f"存量挖掘：{len(material['questions'])} 条历史提问")

    # 生辰档案直接同步进 facts（确定性，无需 LLM）
    birth = (material.get("profile") or {}).get("birth") or {}
    if birth:
        profile.facts.birth = birth
        profile.facts.name = (material.get("profile") or {}).get("name")
    if draft.concerns:
        apply_updates(profile, [{"path": "values.goals", "op": "append",
                                 "value": [f"关注：{c}" for c in draft.concerns[:5]]}],
                      "seed:mining")

    profile.bump()
    return {"draft": draft.model_dump(),
            "material_stats": {"sessions": len(material["questions"]),
                               "chat_samples": len(material["chat_samples"]),
                               "has_birth": bool(birth.get("date"))}}
