"""核心数据模型：用户输入、盘面解读、辩论记录、投票、报告。"""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

# ---------------- 用户输入 ----------------

QuestionType = Literal[
    "career", "wealth", "marriage", "health", "education", "event", "timing", "general"
]

QUESTION_TYPE_CN = {
    "career": "事业",
    "wealth": "财运",
    "marriage": "姻缘感情",
    "health": "健康",
    "education": "学业考运",
    "event": "具体事件成败",
    "timing": "时机应期",
    "general": "综合运势",
}

QUESTION_TYPE_EN = {
    "career": "Career",
    "wealth": "Wealth",
    "marriage": "Love & Marriage",
    "health": "Health",
    "education": "Education",
    "event": "Event Outcome",
    "timing": "Timing",
    "general": "General",
}


class BirthInfo(BaseModel):
    """生辰信息（公历或农历）。"""

    date: Optional[str] = None  # "1990-05-21"
    time: Optional[str] = None  # "14:30"；None 且 time_unknown=True 表示时辰未知
    time_unknown: bool = False
    calendar: Literal["solar", "lunar"] = "solar"
    gender: Optional[Literal["male", "female"]] = None
    birthplace: Optional[str] = None  # 城市名
    lon: Optional[float] = None
    lat: Optional[float] = None

    @property
    def has_date(self) -> bool:
        return bool(self.date)

    @property
    def has_time(self) -> bool:
        return bool(self.time) or self.time_unknown


class CouncilInput(BaseModel):
    """一场议会的完整用户输入。extras 承载门派专属输入（测字字、梅花数字、风水坐向等）。"""

    question: str
    question_type: QuestionType = "general"
    birth: BirthInfo = Field(default_factory=BirthInfo)
    name: Optional[str] = None
    extras: dict[str, str] = Field(default_factory=dict)
    school_ids: Optional[list[str]] = None  # None = 自动选择适用门派
    locale: Literal["zh", "en"] = "zh"  # 输出语言（默认中文，100% 向后兼容）


# ---------------- 门派解读 ----------------

class SchoolReading(BaseModel):
    """一个门派完成排盘+解读后的产出。失败的门派不会产出 Reading（直接退场并记录错误）。"""

    school_id: str
    school_name: str
    ok: bool = True
    engine_name: str = ""
    stance_summary: str = Field(description="本派对问事的总体结论（80~200字）")
    key_findings: list[str] = Field(default_factory=list, description="3~6条盘面关键依据")
    verdict_grade: Literal["大吉", "吉", "小吉", "平", "小凶", "凶", "条件性"] = "平"
    confidence: float = Field(0.6, ge=0, le=1)
    timing_note: str = Field(default="", description="应期/时机判断（如适用）")
    advice: str = Field(default="", description="本派给出的行动建议")
    board: dict = Field(default_factory=dict, description="确定性排盘引擎输出的原始盘面")
    caveats: list[str] = Field(default_factory=list)


# ---------------- 辩论 ----------------

Direction = Literal["positive", "negative", "neutral", "conditional"]


class Topic(BaseModel):
    """议长从各派解读中提炼的可辩议题。"""

    id: str
    title: str
    focus: str = Field(description="该议题要回答什么（一句话）")


class Position(BaseModel):
    """某门派对某议题在某一轮的立场。"""

    school_id: str
    topic_id: str
    round: int
    direction: Direction
    confidence: float = Field(0.6, ge=0, le=1)
    key_reason: str
    scope: str = Field(default="", description="该立场的适用范围/前提条件")


class DebateAction(BaseModel):
    """辩论轮中一个门派的发言动作。"""

    school_id: str
    round: int
    action: Literal["attack", "hold", "concede"] = "hold"
    target_school_id: Optional[str] = None
    speech: str  # 面向用户的完整发言（驳斥/坚持/让步的论证）
    positions: list[Position] = Field(default_factory=list)


class ConvergenceReport(BaseModel):
    """议长的收敛判定。"""

    overall: Literal["continue", "consensus", "stalemate"]
    reason: str
    topic_status: list[dict] = Field(default_factory=list)  # {topic_id, status, note}


class Vote(BaseModel):
    school_id: str
    topic_id: str
    claim: str  # 该派支持的具体结论（聚类前的原文）
    reason: str
    confidence: float = Field(0.6, ge=0, le=1)


class VoteOutput(BaseModel):
    """投票节点的结构化输出。"""

    votes: list[Vote] = Field(default_factory=list)


class VoteTally(BaseModel):
    """某议题的计票结果。"""

    topic_id: str
    topic_title: str
    majority_claim: str
    majority_count: int
    dissent: list[dict] = Field(default_factory=list)  # {claim, count, school_ids, reasons}
    tie_broken_by_moderator: bool = False


# ---------------- 最终报告 ----------------

class FinalReport(BaseModel):
    """专家团意见综述。"""

    headline: str
    consensus: list[dict] = Field(default_factory=list)  # {topic, claim, votes, rationale}
    dissent: list[dict] = Field(default_factory=list)  # {topic, claim, school_ids, reasons}
    highlights: list[str] = Field(default_factory=list)  # 辩论精彩回合摘录
    overall_advice: str = ""
    disclaimer: str = "本系统为传统文化研究与娱乐用途，所有结论不构成现实决策依据。"
    markdown: str = ""
