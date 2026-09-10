"""CLI 冒烟入口：离线（fake LLM）或真实 LLM 跑通整场议会。

用法：
  python -m mystic.cli --question "今年换工作是否可行" --birth 1990-05-21 --time 10:00 --male
  MYSTIC_FAKE_LLM=1 python -m mystic.cli --question "test"   # 离线冒烟
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import uuid
from datetime import datetime

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from .config import get_settings
from .graph.council import RITUAL_PROMPTS, RITUAL_TITLES, build_council_graph
from .models import BirthInfo, CouncilInput


def auto_ritual_reply(kind: str, seed: str) -> dict:
    """CLI 模式自动完成仪式（生产环境由用户经 Web 交互）。"""
    import random

    rng = random.Random(f"{seed}::cli")
    if kind == "coin_toss":
        return {"tosses": [rng.randint(0, 3) for _ in range(6)]}
    if kind == "draw_cards":
        return {"picks": rng.sample(range(78), 5)}
    if kind == "numbers":
        return {"numbers": f"{rng.randint(1, 300)},{rng.randint(1, 300)}"}
    if kind == "char":
        return {"char": rng.choice(list("成事在人谋定而后动"))}
    if kind == "shake":
        return {"confirm": True}
    return {}


async def run(inp: CouncilInput, verbose: bool = True, schools: list[str] | None = None) -> dict:
    settings = get_settings()
    inp.school_ids = schools
    graph = build_council_graph(checkpointer=MemorySaver())
    session_id = uuid.uuid4().hex[:10]
    config = {"configurable": {"thread_id": session_id}, "recursion_limit": 120}

    state_input = {
        "session_id": session_id,
        "user_input": inp.model_dump(),
    }

    final = None
    pending = state_input
    while True:
        # 流式执行，捕获 interrupt
        agen = graph.astream(pending, config, stream_mode=["updates", "custom"])
        interrupt_req = None
        async for chunk in agen:
            kind, data = chunk
            if kind == "custom":
                if verbose:
                    print(f"  · {data.get('type')}: {json.dumps({k: v for k, v in data.items() if k != 'type'}, ensure_ascii=False)[:120]}")
            elif kind == "updates":
                for node, upd in data.items():
                    if node == "__interrupt__":
                        intr = upd
                        interrupt_req = intr[0].value if isinstance(intr, (list, tuple)) and intr else intr
        snap = await graph.aget_state(config)
        final = snap.values
        if interrupt_req is None:
            break
        if verbose:
            print(f"  ⏸ 仪式请求: {interrupt_req.get('title')} —— CLI 自动代答")
        reply = auto_ritual_reply(interrupt_req.get("kind", ""), session_id)
        pending = Command(resume=reply)
    return final


def main():
    ap = argparse.ArgumentParser(description="玄学议会 CLI")
    ap.add_argument("--question", required=True)
    ap.add_argument("--type", default="general", help="career/wealth/marriage/health/education/event/timing/general")
    ap.add_argument("--birth", help="出生日期 YYYY-MM-DD（公历）")
    ap.add_argument("--time", help="出生时刻 HH:MM")
    ap.add_argument("--male", action="store_true")
    ap.add_argument("--female", action="store_true")
    ap.add_argument("--place", default=None)
    ap.add_argument("--name", default=None)
    ap.add_argument("--char", default=None, help="测字用汉字")
    ap.add_argument("--sitting", default=None, help="风水坐向，如 子山午向")
    ap.add_argument("--build-year", dest="build_year", default=None)
    ap.add_argument("--schools", default=None, help="逗号分隔的门派 id（默认自动点将）")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    extras = {}
    if args.char:
        extras["char"] = args.char
    if args.sitting:
        extras["sitting"] = args.sitting
    if args.build_year:
        extras["build_year"] = args.build_year

    inp = CouncilInput(
        question=args.question, question_type=args.type,
        birth=BirthInfo(
            date=args.birth, time=args.time,
            time_unknown=not args.time,
            gender="male" if args.male else ("female" if args.female else None),
            birthplace=args.place,
        ),
        name=args.name, extras=extras,
    )

    s = get_settings()
    mode = "离线模拟(fake)" if (s.fake_llm or not s.has_api_key) else f"真实LLM({s.llm_model})"
    print(f"【玄学议会】模式: {mode}　问题: {args.question}")
    schools = args.schools.split(",") if args.schools else None
    final = asyncio.run(run(inp, verbose=not args.quiet, schools=schools))

    report = final.get("final_report") or {}
    print("\n" + "=" * 60)
    print("议会终局报告" + (f"（存档: {final.get('archive_path')}）" if final.get("archive_path") else ""))
    print("=" * 60)
    if report.get("markdown"):
        print(report["markdown"][:4000])
    else:
        print(json.dumps({k: v for k, v in report.items() if k != "markdown"}, ensure_ascii=False, indent=1)[:3000])


if __name__ == "__main__":
    main()
