"""LLM 统一入口：DeepSeek（OpenAI 兼容），支持离线 Fake 模式用于冒烟测试。

所有门派 Agent / 议长 / 综述均通过 MysticLLM 调用：
- text(): 普通文本生成（可流式，用于辩论直播）
- json(): 结构化输出（pydantic schema 校验）
"""

from __future__ import annotations

import asyncio
import os
import random
import typing
from contextvars import ContextVar
from typing import AsyncIterator, Type

from pydantic import BaseModel

from .config import get_settings

_SEMAPHORE: asyncio.Semaphore | None = None

# M2：单任务 LLM 调用熔断（默认 180 次），防止单次请求失控烧钱
_TASK_CALLS: ContextVar[int] = ContextVar("mystic_llm_task_calls", default=0)
DEFAULT_MAX_CALLS_PER_TASK = 180


class CostLimitExceededError(RuntimeError):
    """单任务 LLM 调用次数超限（成本熔断）。"""

    def __init__(self, limit: int, used: int):
        self.limit = limit
        self.used = used
        super().__init__(f"单任务 LLM 调用次数超限：已用 {used}，上限 {limit}")


def _max_calls_per_task() -> int:
    raw = os.getenv("MYSTIC_MAX_CALLS_PER_TASK", "").strip()
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    return DEFAULT_MAX_CALLS_PER_TASK


def _bump_task_calls() -> None:
    """在每次真实/模拟调用前计数；超限立即抛错。"""
    used = _TASK_CALLS.get()
    limit = _max_calls_per_task()
    if used + 1 > limit:
        raise CostLimitExceededError(limit, used)
    _TASK_CALLS.set(used + 1)


def reset_task_calls() -> None:
    _TASK_CALLS.set(0)


def task_calls_used() -> int:
    return _TASK_CALLS.get()

# 应用层退避重试：中转/官方端点 5xx、超时、限流时比内建重试更有耐心
_RETRY_BACKOFFS = (5, 15, 30, 60, 90)


def _sem() -> asyncio.Semaphore:
    global _SEMAPHORE
    if _SEMAPHORE is None:
        _SEMAPHORE = asyncio.Semaphore(max(1, get_settings().max_concurrency))
    return _SEMAPHORE


def _retryable(exc: Exception) -> bool:
    """5xx / 超时 / 限流类错误可退避重试。"""
    msg = str(exc).lower()
    if any(k in msg for k in ("502", "503", "504", "500", "overloaded", "temporarily unavailable",
                              "rate limit", "timed out", "timeout", "connection",
                              "empty structured output")):
        return True
    status = getattr(exc, "status_code", None)
    return bool(status and int(status) >= 500)


async def _with_backoff(coro_factory):
    """带指数退避的调用包装。coro_factory 为零参协程工厂。"""
    last: Exception | None = None
    for attempt in range(len(_RETRY_BACKOFFS) + 1):
        try:
            return await coro_factory()
        except Exception as e:
            last = e
            if attempt >= len(_RETRY_BACKOFFS) or not _retryable(e):
                raise
            await asyncio.sleep(_RETRY_BACKOFFS[attempt])
    raise last  # pragma: no cover


def _content_to_str(content) -> str:
    """兼容不同 provider 的消息内容形态：str / content blocks 列表（Responses API）。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, str):
                parts.append(b)
            elif isinstance(b, dict) and isinstance(b.get("text"), str):
                parts.append(b["text"])
        return "".join(parts)
    return str(content)


class MysticLLM:
    """门派/议长共用的 LLM 包装。reasoner=True 使用深度思考模型（综述等）。"""

    def __init__(self, reasoner: bool = False, temperature: float = 0.8, locale: str = "zh"):
        s = get_settings()
        self.fake = s.fake_llm or not s.has_api_key
        self.reasoner = reasoner
        self.locale = locale if locale in ("zh", "en") else "zh"
        self.temperature = 0.3 if reasoner else temperature
        self.model_name = s.llm_model_reasoner if reasoner else s.llm_model
        self.profile = s.llm_profile or "（无档案/env直配）"
        self._rng = random.Random(42)
        if not self.fake:
            from langchain_openai import ChatOpenAI

            kwargs = dict(
                model=self.model_name,
                base_url=s.llm_base_url,
                api_key=s.deepseek_api_key,
                max_retries=3,
                timeout=180,
            )
            if not s.no_temperature:  # 新一代推理系模型不接受 temperature
                kwargs["temperature"] = self.temperature
            self._llm = ChatOpenAI(**kwargs)

    def _augment(self, system: str) -> str:
        """英文模式下为任意调用方自动追加语言锁与正向赋能护栏。"""
        if self.locale != "en":
            return system
        from .prompts.protocol import anti_anxiety_directive, language_directive

        return f"{system}\n\n{language_directive('en')}\n\n{anti_anxiety_directive('en')}"

    # ---------- 普通文本 ----------
    async def text(self, system: str, user: str) -> str:
        _bump_task_calls()
        if self.fake:
            return self._fake_text(self._augment(system), user)
        system = self._augment(system)
        from langchain_core.messages import HumanMessage, SystemMessage

        msgs = [SystemMessage(content=system), HumanMessage(content=user)]
        async with _sem():
            resp = await _with_backoff(lambda: self._llm.ainvoke(msgs))
        return _content_to_str(resp.content)

    async def astream(self, system: str, user: str) -> AsyncIterator[str]:
        """流式文本（前端直播用；管线主路径走 json/text，此处不做退避重试）。"""
        _bump_task_calls()
        if self.fake:
            for piece in _chunk_text(self._fake_text(self._augment(system), user)):
                yield piece
            return
        system = self._augment(system)
        from langchain_core.messages import HumanMessage, SystemMessage

        msgs = [SystemMessage(content=system), HumanMessage(content=user)]
        async with _sem():
            async for chunk in self._llm.astream(msgs):
                piece = _content_to_str(chunk.content)
                if piece:
                    yield piece

    # ---------- 结构化输出 ----------
    async def json(self, system: str, user: str, schema: Type[BaseModel]) -> BaseModel:
        _bump_task_calls()
        if self.fake:
            return _fake_instance(schema, self._rng, english=_wants_english(self._augment(system)))
        system = self._augment(system)
        # method="function_calling"：兼容性最好（中转站/DeepSeek 等不支持严格 json_schema 的端点）
        bound = self._llm.with_structured_output(schema, method="function_calling")
        from langchain_core.messages import HumanMessage, SystemMessage

        msgs = [SystemMessage(content=system), HumanMessage(content=user)]

        async def _invoke():
            result = await bound.ainvoke(msgs)
            if result is None:  # 模型未调用工具（DeepSeek 偶发）→ 视为可重试错误
                raise RuntimeError("empty structured output (no tool call)")
            return result

        async with _sem():
            out = await _with_backoff(_invoke)
        if isinstance(out, BaseModel):
            return out
        if isinstance(out, dict):  # 某些 provider 返回 dict
            return schema.model_validate(out)
        raise ValueError(f"结构化输出类型异常: {type(out)}")

    # ---------- Fake 文本 ----------
    def _fake_text(self, system: str, user: str) -> str:
        if _wants_english(system):
            return _fake_text_en(system)
        head = "【离线模拟】"
        if "综述" in system:
            return ("多数派认为问事走向以稳为主，宜蓄势待时、顺势而为；少数派保留异议。\n\n"
                    "## 精彩回合\n"
                    "- 东方命理派以流年结构质疑仓促换轨，西方占星派以行运窗口回应。\n"
                    "- 卜筮派以用神旺衰补足应期判断，双方在时机上收敛。\n\n"
                    "## 综合建议\n"
                    "- 先稳住基本盘，再以小步试错推进。\n"
                    "- 把少数派的时机警告写入决策检查清单。")
        if "议长" in system:
            return head + "经合议，各派分歧集中在议题走向与应期判断上，请各派围绕盘面依据继续陈述，聚焦最大分歧点。"
        if "投票" in system:
            return head + "我方依据本派盘面推演，支持与自身结论最接近的候选结论，理由是其与盘面证据吻合度最高。"
        if "驳斥" in system or "辩论" in system or "对抗" in system:
            return head + (
                "对方结论在取样依据上存疑：本派盘面所示格局与应期更为明确，"
                "且对方理论对时空调度缺乏约束，难以支撑其断语，故坚持本派立场，并补充盘面新证。"
            )
        return head + "本派盘面已成，结论如述：形势平稳，需人为调整以趋吉避凶，应期以近段为要。"


# ---------------- Fake 实例生成 ----------------

_STR_POOL = {
    "title": "议题·模拟",
    "content": "（模拟发言）依据本派盘面，此事走向平稳，宜守不宜急。",
    "reason": "（模拟理由）盘面证据与该结论吻合度最高。",
    "key_reason": "盘面格局清晰，用神有力。",
    "summary": "（模拟摘要）各派结论接近，分歧有限。",
    "name": "模拟门派",
    "verdict": "中吉，可进而不可躁。",
}


_STR_POOL_EN = {
    "title": "Topic · Simulation",
    "content": "Under this reading, the situation is stable; act steadily rather than in haste.",
    "reason": "The board evidence aligns most closely with this conclusion.",
    "key_reason": "The chart structure is clear and the key factor is well supported.",
    "summary": "The schools broadly agree, with limited disagreement.",
    "name": "Simulated School",
    "verdict": "Moderately favorable: advance, but without haste.",
    "stance_summary": ("In this simulated reading, the situation is workable but calls for steady timing, "
                       "clear boundaries, and a staged plan rather than an all-or-nothing move."),
    "key_findings_0": "The core pattern on the board is stable and well supported.",
    "key_findings_1": "A secondary pressure window suggests caution in the near term.",
    "advice": "Prepare the ground first, then move in clearly bounded steps.",
    "timing_note": "The more favorable window opens in the coming quarter.",
    "speech": "On the evidence of my board, I hold my position and challenge the reading that ignores timing.",
}


def _wants_english(system: str) -> bool:
    return "[LOCALE:en]" in (system or "")


def _fake_text_en(system: str) -> str:
    head = "[Offline simulation] "
    if "summary" in system.lower() or "综述" in system or "synthesis" in system.lower():
        return ("The council favors a steady, staged approach, with a minority warning on timing.\n\n"
                "## Highlights\n"
                "- The council converged on a steady, staged approach after a sharp exchange on timing.\n"
                "- A minority warned that the apparent stability hides a short volatility window.\n\n"
                "## Recommendations\n"
                "- Move in bounded steps and keep a fallback plan.\n"
                "- Watch the coming quarter for a clearer signal before committing further.\n\n"
                "The majority favors patience with preparation; the minority view is preserved above.")
    return head + ("My board is cast. The situation is workable rather than fated: steady action, "
                   "clear boundaries, and attention to the near-term window will serve you best.")


def _fake_instance(schema: Type[BaseModel], rng: random.Random, english: bool = False) -> BaseModel:
    data = {name: _fake_value(name, field.annotation, rng, english)
            for name, field in schema.model_fields.items()}
    return schema.model_validate(data)


def _fake_value(name: str, ann, rng: random.Random, english: bool = False):
    origin = typing.get_origin(ann)
    # Literal / 枚举类注解
    if origin is typing.Literal:
        args = [a for a in typing.get_args(ann) if isinstance(a, str)]
        if args:
            return args[rng.randrange(len(args))]
    if ann is float:
        return round(rng.uniform(0.35, 0.9), 2)
    if ann is int:
        return rng.randint(0, 2)
    if ann is bool:
        return rng.random() < 0.5
    if ann is str or ann is type(None) and False:
        pool = _STR_POOL_EN if english else _STR_POOL
        fallback = f"(simulated) {name.replace('_', ' ')}" if english else f"（模拟）{name}"
        return pool.get(name, fallback)
    if ann is dict or origin is dict:
        return {}
    if origin is list:
        args = typing.get_args(ann)
        inner = args[0] if args else str
        return [_fake_value(f"{name}_0", inner, rng, english)]
    if origin is dict:
        return {}
    if origin is typing.Union:
        args = [a for a in typing.get_args(ann) if a is not type(None)]
        return _fake_value(name, args[0], rng, english) if args else None
    if isinstance(ann, type) and issubclass(ann, BaseModel):
        return _fake_instance(ann, rng, english)
    return None


def _chunk_text(text: str, size: int = 14):
    for i in range(0, len(text), size):
        yield text[i : i + size]
