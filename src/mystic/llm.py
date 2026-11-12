"""LLM 统一入口：DeepSeek（OpenAI 兼容），支持离线 Fake 模式用于冒烟测试。

所有门派 Agent / 议长 / 综述均通过 MysticLLM 调用：
- text(): 普通文本生成（可流式，用于辩论直播）
- json(): 结构化输出（pydantic schema 校验）
"""

from __future__ import annotations

import asyncio
import random
import typing
from typing import AsyncIterator, Type

from pydantic import BaseModel

from .config import get_settings

_SEMAPHORE: asyncio.Semaphore | None = None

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

    def __init__(self, reasoner: bool = False, temperature: float = 0.8):
        s = get_settings()
        self.fake = s.fake_llm or not s.has_api_key
        self.reasoner = reasoner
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

    # ---------- 普通文本 ----------
    async def text(self, system: str, user: str) -> str:
        if self.fake:
            return self._fake_text(system, user)
        from langchain_core.messages import HumanMessage, SystemMessage

        msgs = [SystemMessage(content=system), HumanMessage(content=user)]
        async with _sem():
            resp = await _with_backoff(lambda: self._llm.ainvoke(msgs))
        return _content_to_str(resp.content)

    async def astream(self, system: str, user: str) -> AsyncIterator[str]:
        """流式文本（前端直播用；管线主路径走 json/text，此处不做退避重试）。"""
        if self.fake:
            for piece in _chunk_text(self._fake_text(system, user)):
                yield piece
            return
        from langchain_core.messages import HumanMessage, SystemMessage

        msgs = [SystemMessage(content=system), HumanMessage(content=user)]
        async with _sem():
            async for chunk in self._llm.astream(msgs):
                piece = _content_to_str(chunk.content)
                if piece:
                    yield piece

    # ---------- 结构化输出 ----------
    async def json(self, system: str, user: str, schema: Type[BaseModel]) -> BaseModel:
        if self.fake:
            return _fake_instance(schema, self._rng)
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
        head = "【离线模拟】"
        if "议长" in system:
            return head + "经合议，各派分歧集中在议题走向与应期判断上，请各派围绕盘面依据继续陈述，聚焦最大分歧点。"
        if "投票" in system:
            return head + "我方依据本派盘面推演，支持与自身结论最接近的候选结论，理由是其与盘面证据吻合度最高。"
        if "驳斥" in system or "辩论" in system or "对抗" in system:
            return head + (
                "对方结论在取样依据上存疑：本派盘面所示格局与应期更为明确，"
                "且对方理论对时空调度缺乏约束，难以支撑其断语，故坚持本派立场，并补充盘面新证。"
            )
        if "综述" in system:
            return head + "多数派认为问事走向以稳为主，宜蓄势待时、顺势而为；少数派保留异议并已完整记录，详见附录各派原始盘面。"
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


def _fake_instance(schema: Type[BaseModel], rng: random.Random) -> BaseModel:
    data = {name: _fake_value(name, field.annotation, rng) for name, field in schema.model_fields.items()}
    return schema.model_validate(data)


def _fake_value(name: str, ann, rng: random.Random):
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
        return _STR_POOL.get(name, f"（模拟）{name}")
    if ann is dict or origin is dict:
        return {}
    if origin is list:
        args = typing.get_args(ann)
        inner = args[0] if args else str
        return [_fake_value(f"{name}_0", inner, rng)]
    if origin is dict:
        return {}
    if origin is typing.Union:
        args = [a for a in typing.get_args(ann) if a is not type(None)]
        return _fake_value(name, args[0], rng) if args else None
    if isinstance(ann, type) and issubclass(ann, BaseModel):
        return _fake_instance(ann, rng)
    return None


def _chunk_text(text: str, size: int = 14):
    for i in range(0, len(text), size):
        yield text[i : i + size]
