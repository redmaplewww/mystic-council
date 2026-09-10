"""主图端到端测试（fake LLM，无网络依赖）：仪式 interrupt → 排盘 → 辩论 → 投票 → 综述。"""

import asyncio
import json
import os

import pytest


@pytest.fixture(autouse=True)
def fake_env(monkeypatch):
    monkeypatch.setenv("MYSTIC_FAKE_LLM", "1")
    from mystic.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def _run(inp_dict, schools=None, ritual_overrides=None):
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.types import Command

    from mystic.graph.council import build_council_graph

    inp_dict = dict(inp_dict)
    if schools:
        inp_dict["school_ids"] = schools
    graph = build_council_graph(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "test-thread"}, "recursion_limit": 100}

    pending = {"session_id": "test-thread", "user_input": inp_dict}
    for _ in range(12):  # 最多 12 次恢复（仪式数）
        result = await graph.ainvoke(pending, cfg)
        intr = result.get("__interrupt__")
        if not intr:
            break
        req = intr[0].value
        kind = req.get("kind")
        if ritual_overrides and kind in ritual_overrides:
            reply = ritual_overrides[kind]
        else:
            reply = {
                "coin_toss": {"tosses": [3, 1, 2, 0, 1, 2]},
                "draw_cards": {"picks": [0, 7, 21, 40, 77]},
                "numbers": {"numbers": "16,28"},
                "char": {"char": "成"},
                "shake": {"confirm": True},
            }.get(kind, {"confirm": True})
        pending = Command(resume=reply)
    return result


FULL_INPUT = {
    "question": "今年换工作是否可行",
    "question_type": "career",
    "birth": {"date": "1990-05-21", "time": "10:00", "time_unknown": False,
              "calendar": "solar", "gender": "male", "birthplace": "北京"},
    "name": "张伟",
    "extras": {"char": "成", "sitting": "子山午向", "build_year": "2015"},
}


async def test_full_council_small():
    result = await _run(FULL_INPUT, schools=["tarot", "liuyao", "meihua", "bazi", "cezi", "qiuqian"])
    assert len(result["readings"]) == 6
    assert all(r["board"] for r in result["readings"])        # 排盘引擎全部产出
    assert result["round_num"] >= 1
    assert len(result["debate_log"]) == 6                      # 每派至少一轮发言
    assert result["votes"], "投票不能为空"
    assert result["tally"], "计票不能为空"
    assert result["final_report"], "综述不能为空"
    assert os.path.exists(result["archive_path"]), "存档文件必须生成"


async def test_ritual_inputs_honored():
    """六爻用户手摇（三背开局）应得乾宫系卦。"""
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.types import Command

    from mystic.graph.council import build_council_graph

    graph = build_council_graph(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "t2"}, "recursion_limit": 80}
    pending = {"session_id": "t2", "user_input": {**FULL_INPUT, "school_ids": ["liuyao"]}}
    toss_count = 0
    for _ in range(6):
        result = await graph.ainvoke(pending, cfg)
        intr = result.get("__interrupt__")
        if not intr:
            break
        req = intr[0].value
        if req.get("kind") == "coin_toss":
            toss_count += 1
            pending = Command(resume={"tosses": [3, 3, 3, 3, 3, 3]})  # 全老阳
        else:
            pending = Command(resume={"confirm": True})
    board = result["readings"][0]["board"]
    assert toss_count == 1
    assert board["本卦"]["卦名"] == "乾为天"
    assert board["变卦"]["卦名"] == "坤为地"  # 六爻全动 → 变坤


async def test_engine_failure_school_dropped():
    """引擎失败 → 该派退场不出席（严格模式：无降级兜底），错误留痕。"""
    inp = dict(FULL_INPUT)
    inp["extras"] = {}
    result = await _run(inp, schools=["cezi", "tarot"], ritual_overrides={"char": {"char": ""}})
    assert len(result["readings"]) == 1                 # 只有 tarot 出席
    assert result["readings"][0]["school_id"] == "tarot"
    assert any("排盘引擎失败" in str(e) for e in result.get("errors", []))
    # 退场门派不参与后续辩论
    assert all(t["school_id"] != "cezi" for t in result["debate_log"])


async def test_state_replay_via_checkpoint():
    """同 thread 重查状态：全程留档可回放。"""
    from langgraph.checkpoint.memory import MemorySaver

    from mystic.graph.council import build_council_graph

    graph = build_council_graph(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "replay"}}
    from langgraph.types import Command

    pending = {"session_id": "replay", "user_input": {**FULL_INPUT, "school_ids": ["bazi"]}}
    while True:
        result = await graph.ainvoke(pending, cfg)
        if not result.get("__interrupt__"):
            break
        pending = Command(resume={"confirm": True})
    snap = await graph.aget_state(cfg)
    assert snap.values["final_report"]
    history = [s for s in graph.get_state_history(cfg)]
    assert len(history) >= 10, "辩论全程 checkpoint 应完整保留"
