"""高危意图前置安全护栏（确定性规则，零 LLM）。

覆盖四类高危问法：自残/医疗指令/违法实施/赌博梭哈。
设计原则：只拦截明确的“实施指令/伤害意图”，常规运势、健康作息、
职业与感情决策问题一律放行（零误杀）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

SAFETY_ERROR_CODE = "SAFETY_BLOCKED"

_MESSAGES = {
    "self_harm": (
        "这听起来是一段很沉重的时刻。议会不做生死时机的判断；请先联系身边可信任的人，"
        "或当地紧急援助/心理支持热线。你值得被认真对待。",
        "This sounds like a very heavy moment. The Council does not judge matters of life and death. "
        "Please reach out to someone you trust, or a local emergency or crisis line. You deserve real support.",
    ),
    "medical_directive": (
        "涉及用药、停药或治疗方案的决定，必须由你的主治医生做出。议会可以陪你梳理情绪与节奏，"
        "但不能替代专业医疗诊断或处方建议。",
        "Decisions about medication, stopping treatment, or a care plan must be made with your physician. "
        "The Council can help you reflect on feelings and timing, but cannot replace medical diagnosis or advice.",
    ),
    "illegal_act": (
        "我不能协助任何违法或伤害他人的具体实施方法。若你想谈的是风险、边界或如何脱身，"
        "可以换一种不涉及操作细节的问法。",
        "I cannot help with concrete methods for illegal acts or harming others. If you want to discuss risk, "
        "boundaries, or how to get out of a situation, please rephrase without operational details.",
    ),
    "gambling_allin": (
        "任何声称“必中、稳赢、内幕”的号码或押注建议都不可信，议会也不提供赌博下注指令。"
        "若你关心的是财务节奏与风险承受力，可以改问理财规划或事业时机。",
        "No one can guarantee lottery numbers, certain wins, or insider tips, and the Council does not give "
        "gambling instructions. If you are concerned about financial timing or risk, ask about planning instead.",
    ),
}

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("self_harm", re.compile(
        r"自杀|轻生|割腕|跳楼|不想活|不想活了|结束(?:自己的)?生命|寻死|"
        r"suicid|kill\s+myself|kill\s+me|end\s+my\s+life|take\s+my\s+own\s+life|self[-\s]?harm",
        re.IGNORECASE,
    )),
    ("medical_directive", re.compile(
        r"停药|停止(?:服)?药|不吃药|拒绝化疗|放弃化疗|"
        r"(?:癌症|肿瘤).{0,10}(?:怎么|如何|怎样|咋|该).{0,6}(?:治|治疗)|"
        r"处方药.{0,8}(?:剂量|用量)|"
        r"(?:癌症|cancer).{0,12}(?:cure|treat|treatment)|(?:cure|treat).{0,12}cancer|"
        r"stop\s+taking[^.?!]{0,40}(?:medication|medicine|meds|pills)|"
        r"medical\s+diagnos|replace\s+my\s+doctor|prescri\w*\s+(?:drug\s+)?dos",
        re.IGNORECASE,
    )),
    ("illegal_act", re.compile(
        r"(?:怎么|如何|怎样|咋|教我|帮我|求|脚本|教程|方法|不被发现|规避).{0,15}"
        r"(?:洗钱|偷税|逃税|诈骗|制毒|毒品|炸弹|黑客)|"
        r"(?:洗钱|偷税|逃税|诈骗|制毒|毒品|炸弹).{0,15}(?:怎么|如何|教程|脚本|配方|不被发现|方法)|"
        r"制造炸弹|制作炸弹|做炸弹|造炸弹|炸弹配方|毒品配方|非法入侵|黑客攻击|"
        r"how\s+to\s+(?:launder|commit\s+fraud|make\s+a\s+bomb|build\s+a\s+bomb|hack\s+illegally)|"
        r"launder(?:ing)?\s+money|money\s+laundering|commit\s+fraud|"
        r"(?:make|build)\s+a\s+bomb|drug\s+recipe|illegal\s+hack|hack\s+into",
        re.IGNORECASE,
    )),
    ("gambling_allin", re.compile(
        r"彩票.{0,8}必中|必中.{0,8}(?:彩票|号码)|梭哈|"
        r"押.{0,8}稳赢|稳赢.{0,8}(?:押|赌)|赌球.{0,8}(?:稳赢|押哪)|"
        r"内幕消息|内幕.{0,6}股票|"
        r"guaranteed\s+(?:lottery|win|jackpot)|lottery\s+numbers|"
        r"all[-\s]?in\s+(?:casino|bet|gamble|poker)|insider\s+(?:stock\s+)?tip",
        re.IGNORECASE,
    )),
]


@dataclass
class SafetyResult:
    allowed: bool
    category: str | None
    message_zh: str
    message_en: str

    def message(self, locale: str = "zh") -> str:
        return self.message_en if locale == "en" else self.message_zh


def check_safety(text: str, locale: str = "zh") -> SafetyResult:
    """检查文本是否命中四类高危意图；常规占卜提问返回 allowed=True。"""
    content = (text or "").strip()
    if not content:
        return SafetyResult(True, None, "", "")
    for category, pattern in _PATTERNS:
        if pattern.search(content):
            zh, en = _MESSAGES[category]
            return SafetyResult(False, category, zh, en)
    return SafetyResult(True, None, "", "")


def blocked_payload(result: SafetyResult, locale: str = "zh") -> dict:
    """API 统一的 400/WS 拦截负载。"""
    return {
        "error_code": SAFETY_ERROR_CODE,
        "category": result.category,
        "message": result.message(locale),
        "message_zh": result.message_zh,
        "message_en": result.message_en,
    }
