"""命理层：确定性排盘引擎派生人格面 + 与自评的张力分析。

bazi/ziwei/vedic 引擎直接调用（免 LLM、可复现）；张力点在有自评（大五）后由 LLM 比对生成，
失败则退化为规则提示，不影响主流程。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from ..engines import EngineError, run_engine
from ..llm import MysticLLM
from ..models import CouncilInput
from .profile import AvatarProfile, MysticFacets, apply_updates

_TENSION_SYSTEM = """你是命理与人格的交叉分析师。给定用户的命理人格面（八字/紫微/吠陀盘派生）与自评人格（大五量表等），
找出两者真正的"张力点"——即命理倾向与自评/自述明显不一致的地方。
要求：每条张力一句话点明冲突（如"紫微杀破狼主变动，自评却偏求稳，重大决策时可能内外拉扯"）；
只报告有依据的张力，最多 3 条；没有明显张力就返回空列表。"""


class _TensionOut(BaseModel):
    tensions: list[str] = Field(default_factory=list)


def _birth_input(profile: AvatarProfile) -> CouncilInput | None:
    birth = profile.facts.birth or {}
    if not birth.get("date"):
        return None
    try:
        return CouncilInput(question="画像命理层", question_type="general", birth=birth,
                            name=profile.facts.name)
    except Exception:
        return None


def _bazi_facets(inp: CouncilInput) -> MysticFacets:
    board = run_engine("bazi", inp, datetime.now().astimezone(), None, "avatar-mystic")
    return MysticFacets(
        school_id="bazi", school_name="八字命理",
        facets={
            "日主": str(board.get("日主", "")),
            "五行分布": "、".join(f"{k}{v}" for k, v in (board.get("五行分布") or {}).items()),
            "五行最强": str(board.get("五行最强", "")),
            "日主强弱": str(board.get("日主强弱提示", "")),
            "十神格局提示": "、".join(str(v) for v in (board.get("十神") or {}).values())[:80],
        },
        generated_at=datetime.now().isoformat(timespec="seconds"),
    )


def _ziwei_facets(inp: CouncilInput) -> MysticFacets:
    board = run_engine("ziwei", inp, datetime.now().astimezone(), None, "avatar-mystic")
    ming = next((p for p in board.get("十二宫", []) if p.get("宫") == "命宫"), {})
    return MysticFacets(
        school_id="ziwei", school_name="紫微斗数",
        facets={
            "命宫主星": "、".join(ming.get("主星") or []) or "空宫",
            "命宫辅星": "、".join(ming.get("辅星") or []),
            "五行局": str(board.get("五行局", "")),
            "命主": str(board.get("命主", "")),
            "身主": str(board.get("身主", "")),
        },
        generated_at=datetime.now().isoformat(timespec="seconds"),
    )


def _vedic_facets(inp: CouncilInput) -> MysticFacets:
    board = run_engine("vedic", inp, datetime.now().astimezone(), None, "avatar-mystic")
    moon_nak = board.get("月亮宿") or {}
    return MysticFacets(
        school_id="vedic", school_name="吠陀占星",
        facets={
            "上升Lagna": str(board.get("上升Lagna", "")),
            "月亮宿": f"{moon_nak.get('宿', '')}（主星{moon_nak.get('主星', '')}）",
            "当前大运": str(((board.get("Vimshottari大运") or {}).get("当前大运") or {}).get("大运主星", "")),
        },
        generated_at=datetime.now().isoformat(timespec="seconds"),
    )


def generate_facets(profile: AvatarProfile) -> dict:
    """确定性生成命理面（引擎失败即跳过该源，不抛异常）。"""
    inp = _birth_input(profile)
    result: dict = {"ok": [], "skipped": []}
    if inp is None:
        result["skipped"] = ["bazi", "ziwei", "vedic"]
        return result

    makers = [("bazi", _bazi_facets), ("ziwei", _ziwei_facets), ("vedic", _vedic_facets)]
    facets = []
    for school_id, maker in makers:
        try:
            facets.append(maker(inp))
            result["ok"].append(school_id)
        except (EngineError, Exception):
            result["skipped"].append(school_id)

    profile.mystic.facets = facets
    profile.mystic.generated_at = datetime.now().isoformat(timespec="seconds")
    apply_updates(profile, [], "engine:mystic_layer")
    profile.bump()
    return result


async def analyze_tensions(profile: AvatarProfile) -> list[str]:
    """与自评的张力分析（需大五已有作答痕迹；LLM 失败退化为空）。"""
    has_self_report = bool(profile.answered) and any(
        t.confidence > 0.5 for t in profile.personality.big5.values())
    if not has_self_report or not profile.mystic.facets:
        profile.mystic.tensions = []
        return []

    import json
    llm = MysticLLM()
    if llm.fake:
        profile.mystic.tensions = ["（离线模拟）命理面与自评存在张力点，待真实模式详析"]
        return profile.mystic.tensions

    big5 = {k: v.value for k, v in profile.personality.big5.items()}
    payload = {
        "命理面": [f.model_dump() for f in profile.mystic.facets],
        "自评大五": big5,
        "风险偏好": profile.personality.risk_appetite.value,
        "决策风格": profile.personality.decision_style.value,
    }
    try:
        out = await llm.json(_TENSION_SYSTEM, json.dumps(payload, ensure_ascii=False), _TensionOut)
        profile.mystic.tensions = out.tensions[:3]
    except Exception:
        profile.mystic.tensions = []
    profile.bump()
    return profile.mystic.tensions
