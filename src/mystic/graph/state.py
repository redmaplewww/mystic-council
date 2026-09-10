"""议会全局状态（LangGraph StateGraph schema）。"""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict


class CouncilState(TypedDict, total=False):
    # —— 会话与输入 ——
    session_id: str
    user_input: dict          # CouncilInput.model_dump()
    moment: str               # 占问时刻 ISO（起卦时间基准）
    seed: str                 # 审计随机 seed
    school_ids: list[str]     # 参战门派
    ritual_inputs: dict       # school_id -> 仪式数据（interrupt 收集）

    # —— 排盘+解读（Send fan-out 汇合）——
    readings: Annotated[list[dict], operator.add]

    # —— 辩论 ——
    agenda: list[dict]                     # [{id,title,focus}]
    debate_log: Annotated[list[dict], operator.add]   # 每次发言
    positions: Annotated[list[dict], operator.add]    # 每轮各派立场（扁平）
    round_num: int
    max_rounds: int
    convergence: dict

    # —— 表决与报告 ——
    votes: Annotated[list[dict], operator.add]
    tally: list[dict]
    final_report: dict

    # —— 杂项 ——
    errors: Annotated[list[dict], operator.add]
    archive_path: str
