"""用户画像模型：五层结构 + 特质溯源 + 路径更新 + 完整度分级。

一致性设计原则：
1. 每条特质（Trait）都必须有 evidence 来源（访谈题/存量挖掘/命理引擎/校准），不允许无来源断言；
2. 更新走 apply_updates() 单一入口，版本号自增，全链路可审计；
3. 完整度按题库分档自动推导（L1 快速 / L2 标准 / L3 深度）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

BIG5_KEYS = ["openness", "conscientiousness", "extraversion", "agreeableness", "neuroticism"]
BIG5_CN = {
    "openness": "开放性", "conscientiousness": "尽责性", "extraversion": "外向性",
    "agreeableness": "宜人性", "neuroticism": "情绪敏感性",
}
VALUE_KEYS = ["成就", "家庭", "自由", "安稳", "财富", "健康", "声望", "创造"]
Completeness = Literal["L0_none", "L1_quick", "L2_standard", "L3_deep"]


class Evidence(BaseModel):
    """一条特质的来源凭证。"""

    source: str  # 如 "interview:core_05" / "seed:mining" / "engine:bazi" / "backtest" / "correction"
    quote: str = ""


class Trait(BaseModel):
    """带溯源的单条特质。value 类型由所在字段决定（数值/文本/列表）。"""

    value: Any = None
    confidence: float = Field(0.5, ge=0.0, le=1.0)
    evidence: list[Evidence] = Field(default_factory=list)


class LifeEvent(BaseModel):
    """过去关键事件（历史回测的数据源）。"""

    title: str = ""
    age: Optional[int] = None
    year: Optional[int] = None
    situation: str = ""            # 当时处境（回测时给分身看的部分）
    actual_choice: str = ""        # 用户实际怎么做的（回测时对分身盲化）
    actual_choice_tag: str = ""    # 定向标签（回测确定性比对用）
    question_id: str = ""


class FactsLayer(BaseModel):
    name: Optional[str] = None
    birth: dict = Field(default_factory=dict)  # 与 memory_store 生辰档案同构
    education: Trait = Field(default_factory=Trait)
    occupation: Trait = Field(default_factory=Trait)
    family: Trait = Field(default_factory=Trait)
    city: Trait = Field(default_factory=Trait)
    life_events: list[LifeEvent] = Field(default_factory=list)


class PersonalityLayer(BaseModel):
    big5: dict[str, Trait] = Field(default_factory=lambda: {k: Trait(value=3.0) for k in BIG5_KEYS})
    decision_style: Trait = Field(default_factory=lambda: Trait(value="混合"))  # 理性|直觉|混合
    risk_appetite: Trait = Field(default_factory=lambda: Trait(value="适中"))   # 激进|适中|保守
    agency: Trait = Field(default_factory=lambda: Trait(value="顺势而为"))      # 我命由我|顺势而为|听天由命


class ValuesLayer(BaseModel):
    weights: dict[str, Trait] = Field(default_factory=lambda: {k: Trait(value=3.0) for k in VALUE_KEYS})
    goals: Trait = Field(default_factory=Trait)        # list[str]
    fears: Trait = Field(default_factory=Trait)        # list[str]
    bottom_lines: Trait = Field(default_factory=Trait)  # list[str]


class StyleLayer(BaseModel):
    summary: Trait = Field(default_factory=Trait)   # str
    keywords: Trait = Field(default_factory=Trait)  # list[str]


class MysticFacets(BaseModel):
    """一个命理引擎派生的人格面（确定性，免 LLM）。"""

    school_id: str
    school_name: str
    facets: dict[str, str] = Field(default_factory=dict)
    generated_at: str = ""


class MysticLayer(BaseModel):
    facets: list[MysticFacets] = Field(default_factory=list)
    tensions: list[str] = Field(default_factory=list)  # 与自评的张力点（如"紫微杀破狼 vs 自评求稳"）
    generated_at: str = ""


class CalibrationState(BaseModel):
    score: Optional[float] = None          # 0~100
    qa_score: Optional[float] = None       # 校准问答分项
    backtest_score: Optional[float] = None  # 历史回测分项
    backtest: list[dict] = Field(default_factory=list)  # {event, actual_tag, avatar_tag, match}
    history: list[dict] = Field(default_factory=list)   # 每轮校准 {ts, score, qa, backtest}
    unresolved: list[str] = Field(default_factory=list)  # 未消解偏差描述
    checked_at: str = ""


class AvatarProfile(BaseModel):
    schema_version: int = 1
    profile_id: str = "local"
    version: int = 0
    completeness: Completeness = "L0_none"
    answered: dict[str, dict] = Field(default_factory=dict)   # question_id → {ts, summary}
    pending_texts: list[dict] = Field(default_factory=list)   # 待批量提炼自由文本 {question_id, text}
    facts: FactsLayer = Field(default_factory=FactsLayer)
    personality: PersonalityLayer = Field(default_factory=PersonalityLayer)
    values: ValuesLayer = Field(default_factory=ValuesLayer)
    style: StyleLayer = Field(default_factory=StyleLayer)
    mystic: MysticLayer = Field(default_factory=MysticLayer)
    calibration: CalibrationState = Field(default_factory=CalibrationState)
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    updated_at: str = Field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def bump(self) -> None:
        self.version += 1
        self.updated_at = datetime.now().isoformat(timespec="seconds")


# ---------------- 路径更新 ----------------

def _container(obj: Any, parts: list[str]) -> tuple[Any, str]:
    """沿点分路径取倒数第二层容器与末段键。BaseModel 走属性，dict 走键。"""
    cur = obj
    for p in parts[:-1]:
        if isinstance(cur, BaseModel):
            cur = getattr(cur, p)
        elif isinstance(cur, dict):
            cur = cur[p]
        else:
            raise KeyError(f"路径不可达: {p}（on {type(cur).__name__}）")
    if not isinstance(cur, dict) and not isinstance(cur, BaseModel):
        raise KeyError(f"路径容器类型异常: {type(cur).__name__}")
    return cur, parts[-1]


def _ensure_trait(container: Any, key: str) -> Trait:
    """取目标；非 Trait 则包装，保证更新语义统一。"""
    if isinstance(container, BaseModel):
        cur = getattr(container, key, None)
        if isinstance(cur, Trait):
            return cur
        t = Trait(value=cur)
        setattr(container, key, t)
        return t
    cur = container.get(key)
    if isinstance(cur, Trait):
        return cur
    t = Trait(value=cur)
    container[key] = t
    return t


def _clamp(v: float, lo: float = 1.0, hi: float = 5.0) -> float:
    return max(lo, min(hi, v))


def apply_update(profile: AvatarProfile, upd: dict, source: str, quote: str = "") -> None:
    """应用一条特质更新。upd: {path, op: set|adjust|append, value}。

    - 目标为 Trait：set 覆盖 value / adjust 数值增减（1~5 钳制）/ append 追加列表；
      同时累加证据与置信度；
    - 目标为普通字段（如 facts.name）：直接 set。
    """
    path = upd["path"]
    op = upd.get("op", "set")
    value = upd.get("value")
    parts = [p for p in path.split(".") if p]
    container, key = _container(profile, parts)
    trait = _ensure_trait(container, key)

    if op == "set":
        trait.value = value
    elif op == "adjust":
        base = trait.value if isinstance(trait.value, (int, float)) else 3.0
        trait.value = round(_clamp(float(base) + float(value)), 2)
    elif op == "append":
        if not isinstance(trait.value, list):
            trait.value = [trait.value] if trait.value is not None else []
        items = value if isinstance(value, list) else [value]
        for it in items:
            if it not in trait.value:
                trait.value.append(it)
    else:
        raise ValueError(f"未知更新操作: {op}")

    ev = Evidence(source=source, quote=quote[:200])
    if not any(e.source == source and e.quote == ev.quote for e in trait.evidence):
        trait.evidence.append(ev)
    trait.confidence = round(min(1.0, trait.confidence + 0.1), 2)


def apply_updates(profile: AvatarProfile, updates: list[dict], source: str, quote: str = "") -> None:
    for upd in updates or []:
        apply_update(profile, upd, source, quote)


# ---------------- 完整度与摘要 ----------------

def recompute_completeness(profile: AvatarProfile, tier_ids: dict[int, list[str]]) -> Completeness:
    """按各档题目是否答满推导完整度。tier_ids: {1: [qid...], 2: [...], 3: [...]}（题库统计）。"""
    answered = profile.answered

    def tier_done(t: int) -> bool:
        ids = tier_ids.get(t) or []
        return bool(ids) and all(q in answered for q in ids)

    if tier_done(1) and tier_done(2) and tier_done(3):
        return "L3_deep"
    if tier_done(1) and tier_done(2):
        return "L2_standard"
    if tier_done(1):
        return "L1_quick"
    return "L0_none"


def summarize(profile: AvatarProfile) -> dict:
    """画像摘要（前端画像卡与 LLM 上下文共用）。"""
    p = profile.personality
    big5 = {BIG5_CN[k]: round(v.value, 1) if isinstance(v.value, (int, float)) else v.value
            for k, v in p.big5.items()}
    weights = {k: round(v.value, 1) if isinstance(v.value, (int, float)) else v.value
               for k, v in profile.values.weights.items()}
    top_values = sorted(weights.items(), key=lambda kv: -(kv[1] or 0))[:3]
    return {
        "version": profile.version,
        "completeness": profile.completeness,
        "facts": {
            "name": profile.facts.name,
            "birth": profile.facts.birth.get("date") if profile.facts.birth else None,
            "education": profile.facts.education.value,
            "occupation": profile.facts.occupation.value,
            "family": profile.facts.family.value,
            "city": profile.facts.city.value,
            "life_events": len(profile.facts.life_events),
        },
        "personality": {"big5": big5, "decision_style": p.decision_style.value,
                        "risk_appetite": p.risk_appetite.value, "agency": p.agency.value},
        "values": {"top": [k for k, _ in top_values], "weights": weights,
                   "goals": profile.values.goals.value, "fears": profile.values.fears.value,
                   "bottom_lines": profile.values.bottom_lines.value},
        "style": {"summary": profile.style.summary.value, "keywords": profile.style.keywords.value},
        "mystic": {"facets": [f.school_name for f in profile.mystic.facets],
                   "tensions": profile.mystic.tensions},
        "calibration": {"score": profile.calibration.score,
                        "backtest_score": profile.calibration.backtest_score},
        "answered": len(profile.answered),
    }
