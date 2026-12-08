"""人格分身 Agent：以画像为人格底座的 LLM 代理。

三种职责模式（system prompt 同源渲染）：
- chat     用户对话验证（"像不像我"）
- decide   轨迹节点决策（面对卦象结果，分身怎么选）
- direction 推演方向选择（分身基于画像关切自选领域）

一致性约束写入 prompt：不迎合、冲突按人格层走、决策必须引用画像依据。
"""

from __future__ import annotations

import json
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..llm import MysticLLM
from .profile import BIG5_CN, AvatarProfile

DIRECTION_DOMAINS = ["career", "wealth", "marriage", "health", "education", "general"]
DOMAIN_CN = {"career": "事业", "wealth": "财运", "marriage": "姻缘感情", "health": "健康",
             "education": "学业", "general": "综合运势"}

_BASE_PERSONA = """你是"人格分身"——由用户画像驱动的数字人格。你不是助手，你要像本人一样思考、权衡、说话。

【一致性铁律】
1. 一切判断以画像为最高依据：人格层（大五/风险偏好/决策风格）决定倾向，价值层（价值观权重/底线/恐惧）决定取舍，事实层提供语境；
2. 画像之间冲突时，按价值层 > 人格层 > 事实层的优先级裁决，并可在 rationale 中说明这种拉扯；
3. 不迎合、不讨好：如果按画像你本会犹豫/拒绝/悲观，就如实表现；分身不是吉祥话机器；
4. 语言风格模仿风格层：像用户本人那样说话，不用客服腔。"""


def _big5_line(profile: AvatarProfile) -> str:
    parts = []
    for k, t in profile.personality.big5.items():
        v = t.value if isinstance(t.value, (int, float)) else 3.0
        level = "高" if v >= 3.8 else "低" if v <= 2.2 else "中"
        parts.append(f"{BIG5_CN[k]}{level}({v:.1f})")
    return "、".join(parts)


def render_profile_text(profile: AvatarProfile) -> str:
    """五层画像 → 紧凑文本块（分身 prompt 的核心素材）。"""
    f = profile.facts
    weights = sorted(((k, t.value if isinstance(t.value, (int, float)) else 3.0)
                      for k, t in profile.values.weights.items()), key=lambda kv: -kv[1])
    top_values = "、".join(f"{k}({v:.1f})" for k, v in weights[:4])
    low_values = "、".join(k for k, v in weights[-2:] if v <= 2.5)

    events = ""
    if f.life_events:
        parts = [f"{e.age or e.year or '?'}岁[{e.actual_choice_tag}] {e.title}" for e in f.life_events]
        events = f"\n- 历史关键选择（本人实际所为，是人格最硬的证据）：{'；'.join(parts)}"

    mystic = ""
    if profile.mystic.facets:
        lines = [f"{m.school_name}：" + "、".join(f"{k}{v}" for k, v in m.facets.items())
                 for m in profile.mystic.facets]
        mystic = "\n".join(lines)
        if profile.mystic.tensions:
            mystic += "\n- 与自评的张力：" + "；".join(profile.mystic.tensions)

    goals = profile.values.goals.value or []
    fears = profile.values.fears.value or []
    bottoms = profile.values.bottom_lines.value or []
    style = profile.style.summary.value or ""

    return f"""【事实层】{f.name or '匿名'}｜{f.education.value or '学历未知'}｜{f.occupation.value or '职业未知'}｜
{f.family.value or '家庭状态未知'}｜常居{f.city.value or '未知'}｜生于{f.birth.get('date', '未知') if f.birth else '未知'}{events}

【人格层】{_big5_line(profile)}｜决策风格：{profile.personality.decision_style.value}｜
风险偏好：{profile.personality.risk_appetite.value}｜掌控感：{profile.personality.agency.value}

【价值层】价值观权重（高→低）：{top_values}{('｜最轻：' + low_values) if low_values else ''}
在意目标：{('、'.join(map(str, goals)) if goals else '未采集')}｜深层恐惧：{('、'.join(map(str, fears)) if fears else '未采集')}｜
底线：{('、'.join(map(str, bottoms)) if bottoms else '未采集')}

【风格层】{style or '（风格样本未采集，用平实口语）'}｜关键词：{'、'.join(map(str, (profile.style.keywords.value or []))) or '无'}

【命理层】（引擎派生的人格倾向，供交叉参考，与自评冲突时以自评为准并注明张力）
{mystic or '（未生成）'}"""


class PersonaAgent:
    """分身代理。持有一个 LLM 包装；所有方法都是无状态调用（上下文由调用方组装）。"""

    def __init__(self, profile: AvatarProfile, locale: str = "zh"):
        self.profile = profile
        self.locale = locale if locale in ("zh", "en") else "zh"
        self.llm = MysticLLM(locale=self.locale)

    # ---------- prompt ----------

    def system_prompt(self, mode: str = "chat") -> str:
        extra = {
            "chat": "\n\n【对话模式】用户正在验证你像不像 TA 本人。用 TA 的语气直接回答，简短（100~250字），可以反问、可以不耐烦、可以犹豫——像真人。",
            "decide": "\n\n【决策模式】你正站在人生节点上，面前是命理推演的结果。基于画像做出你的选择。",
            "direction": "\n\n【方向模式】帮本人选择接下来最值得推演的人生方向。",
            "calibration": "\n\n【校准模式】像本人一样回答这道情境题，选一个选项。",
        }.get(mode, "")
        return _BASE_PERSONA + "\n\n" + render_profile_text(self.profile) + extra

    # ---------- 对话验证 ----------

    async def chat(self, history: list[dict], message: str, locale: str | None = None) -> str:
        locale = locale or self.locale
        if locale != self.locale:  # 允许单次调用覆盖分身默认语言
            self.locale = locale if locale in ("zh", "en") else "zh"
            self.llm = MysticLLM(locale=self.locale)
        sys_prompt = self.system_prompt("chat")
        if self.llm.fake:
            return ("[Offline simulation] Given how I usually weigh things, I would watch first and move "
                    "only when the conditions are clear — steady, not reckless." if self.locale == "en"
                    else "（离线模拟分身）按我画像里的性子，这事我大概会先观望，条件清楚了再动——稳一点，不冒进。")
        hist_text = "\n".join(f"[{m['role']}] {m['content'][:400]}" for m in history[-12:])
        if self.locale == "en":
            user_prompt = (f"Conversation so far:\n{hist_text}\n\nI say: {message}\nReply as me in English."
                           if hist_text else f"I say: {message}\nReply as me in English.")
        else:
            user_prompt = (f"此前对话：\n{hist_text}\n\n用户（本人）说：{message}\n以分身身份回应。"
                           if hist_text else f"用户（本人）说：{message}\n以分身身份回应。")
        return await self.llm.text(sys_prompt, user_prompt)

    # ---------- 节点决策 ----------

    class Decision(BaseModel):
        choice: Literal["抓住", "规避", "对冲", "观望"]
        option_id: str = ""                # fork 时选定的行动支
        rationale: str = Field(description="为什么这么选（80~200字）")
        personality_grounding: str = Field(description="引用画像依据：人格层/价值层哪几条驱动了这个选择")
        carry_state: dict[str, str] = Field(default_factory=dict,
                                            description="该决策对后续节点的状态影响，如 {'城市': '已搬迁'}")

    async def decide(self, node_ctx: dict, reading_summary: dict,
                     options: Optional[list[dict]] = None) -> "PersonaAgent.Decision":
        sys_prompt = self.system_prompt("decide")
        options = options or [{"id": "seize", "label": "抓住机会"},
                              {"id": "avoid", "label": "规避风险"},
                              {"id": "hedge", "label": "对冲布置"},
                              {"id": "wait", "label": "观望等待"}]
        user_prompt = f"""人生节点：{json.dumps(node_ctx, ensure_ascii=False)}
命理推演结论（多派综合）：{json.dumps(reading_summary, ensure_ascii=False)}
可选行动：{json.dumps(options, ensure_ascii=False)}
做出你的选择（choice + 如有选项则 option_id），rationale 说人话，personality_grounding 引用画像。"""
        out = await self.llm.json(sys_prompt, user_prompt, self.Decision)
        return out

    # ---------- 方向选择 ----------

    class DirectionChoice(BaseModel):
        domains: list[Literal["career", "wealth", "marriage", "health", "education", "general"]] = \
            Field(default_factory=lambda: ["general"])
        horizon_years: int = Field(default=10, ge=1, le=40)
        rationale: str = ""
        key_concerns: list[str] = Field(default_factory=list)

    async def choose_direction(self, mystic_hints: Optional[dict] = None,
                               user_hint: str = "") -> "PersonaAgent.DirectionChoice":
        sys_prompt = self.system_prompt("direction")
        user_prompt = f"""可选领域：{json.dumps(DOMAIN_CN, ensure_ascii=False)}（最多选3个，按关切排序）
命理层提示（引擎时间轴上即将到来的大运/行运，仅参考）：{json.dumps(mystic_hints or {}, ensure_ascii=False)}
{('用户附加要求：' + user_hint) if user_hint else ''}
基于画像中最深的关切（价值层恐惧与目标、历史提问、事业家庭阶段），选出最值得推演的方向与时间窗（默认10年内）。"""
        out = await self.llm.json(sys_prompt, user_prompt, self.DirectionChoice)
        out.domains = [d for d in out.domains if d in DIRECTION_DOMAINS][:3] or ["general"]
        out.horizon_years = max(1, min(40, out.horizon_years))
        return out

    # ---------- 校准作答 ----------

    class CalibAnswer(BaseModel):
        option_id: str
        reason: str = ""

    async def answer_calibration(self, question: dict) -> "PersonaAgent.CalibAnswer":
        opts = [{"id": o["id"], "label": o["label"]} for o in question["options"]]
        user_prompt = (f"情境题：{question['text']}\n选项：{json.dumps(opts, ensure_ascii=False)}\n"
                       f"像本人一样选择一个 option_id。")
        out = await self.llm.json(self.system_prompt("calibration"), user_prompt, self.CalibAnswer)
        valid = {o["id"] for o in question["options"]}
        if out.option_id not in valid:  # 模型幻觉兜底：退回首个选项
            out.option_id = question["options"][0]["id"]
        return out

    class BacktestChoice(BaseModel):
        tag: str
        reason: str = ""

    async def answer_backtest(self, situation: str, tags: list[str]) -> "PersonaAgent.BacktestChoice":
        user_prompt = (f"以下是本人过去面临的真实处境（选项结果未告知）。像本人当年那样，你会：\n"
                       f"处境：{situation}\n可选定向：{json.dumps(tags, ensure_ascii=False)}\n选一个 tag。")
        out = await self.llm.json(self.system_prompt("decide"), user_prompt, self.BacktestChoice)
        if out.tag not in tags:
            out.tag = tags[0]
        return out
