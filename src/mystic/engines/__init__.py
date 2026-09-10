"""确定性排盘引擎层。

每个引擎模块实现 `cast(inp: CouncilInput, moment: datetime, ritual: dict|None, seed: str) -> dict`
并经 @register("school_id") 注册。返回值是给 LLM 的结构化盘面（纯 dict，JSON 可序列化）。

约定：
- 引擎必须是确定性的：同样输入+同 seed 输出相同（起卦随机源用 random.Random(seed+school)）。
- 引擎不得调用 LLM；解读交给上层 Agent。
- 失败抛 EngineError，由 Agent 层捕获并降级为纯 LLM 模式。
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional

from ..models import CouncilInput

ENGINE_REGISTRY: dict[str, Callable[..., dict]] = {}


class EngineError(Exception):
    """排盘引擎失败（缺输入/库异常/数据缺失）。"""


def register(school_id: str):
    def deco(fn: Callable[..., dict]):
        ENGINE_REGISTRY[school_id] = fn
        return fn

    return deco


def get_engine(school_id: str) -> Callable[..., dict]:
    if school_id not in ENGINE_REGISTRY:
        raise EngineError(f"未注册的引擎: {school_id}")
    return ENGINE_REGISTRY[school_id]


def run_engine(school_id: str, inp: CouncilInput, moment: datetime, ritual: Optional[dict], seed: str) -> dict:
    """安全执行引擎；失败抛 EngineError。"""
    eng = get_engine(school_id)
    return eng(inp, moment, ritual, seed)


def rng_for(seed: str, school_id: str):
    """为某门派派生可复现的随机源（审计随机：seed 记录在案）。"""
    import random

    return random.Random(f"{seed}::{school_id}")


def _need(cond: bool, msg: str):
    if not cond:
        raise EngineError(msg)


def _autoregister() -> None:
    """导入所有引擎模块以触发注册。"""
    import importlib
    import pkgutil

    for m in pkgutil.iter_modules(__path__):
        if m.name in ("__init__", "common", "calendar"):
            continue
        try:
            importlib.import_module(f"{__name__}.{m.name}")
        except Exception:  # 引擎模块导入失败不阻塞其他引擎
            pass


_autoregister()
