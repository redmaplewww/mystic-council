"""门派分类与自动点将测试：缺输入不启动、就绪∩擅长才自动入选。"""

import pytest


@pytest.fixture(autouse=True)
def fake_env(monkeypatch):
    monkeypatch.setenv("MYSTIC_FAKE_LLM", "1")
    from mystic.config import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _inp(**kw):
    from mystic.models import CouncilInput, BirthInfo
    base = dict(question="测试", question_type="general", birth=BirthInfo(), extras={})
    base.update(kw)
    return CouncilInput(**base)


def test_no_birth_info_excludes_birth_schools():
    """无生辰：命理/星象/人类图等全部不入选，只剩问事占卜类。"""
    from mystic.schools.registry import auto_select, classify_schools
    ids = set(auto_select(_inp()))
    for absent in ("bazi", "ziwei", "astrology", "vedic", "humandesign", "naming", "bazhai", "xuangkong"):
        assert absent not in ids
    assert {"liuyao", "meihua", "qimen", "liuren", "tarot", "qiuqian"} <= ids
    c = classify_schools(_inp())
    assert all("birth" in " ".join(s["missing"]) or not s["missing"]
               for s in c["unavailable"] if s["id"] in ("bazi", "ziwei"))


def test_full_input_unlocks_all():
    from mystic.models import BirthInfo
    from mystic.schools.registry import SCHOOLS, auto_select
    inp = _inp(question_type="general",
               birth=BirthInfo(date="1990-05-21", time="10:00", gender="male", birthplace="北京"),
               name="张伟", extras={"char": "成", "sitting": "子山午向", "build_year": "2015"})
    ids = set(auto_select(inp))
    # 全输入 + general 题：所有门派的 applies 都包含 general → 24 派全部推荐
    not_applied = {s.id for s in SCHOOLS if s.applies is not None and "general" not in s.applies}
    assert not_applied == set()
    assert ids == {s.id for s in SCHOOLS}


def test_question_type_filters_expertise():
    """health 题：欧甘（心态）入选，玛雅/河洛/太乙等非强项不自动入选。"""
    from mystic.schools.registry import auto_select
    ids = set(auto_select(_inp(question_type="health",
                               birth=__import__("mystic.models", fromlist=["BirthInfo"]).BirthInfo(date="1990-05-21"))))
    assert "ogham" in ids
    assert "mayan" not in ids and "taiyi" not in ids and "heluo" not in ids


def test_unavailable_never_auto_selected():
    from mystic.models import BirthInfo
    from mystic.schools.registry import auto_select
    # 只有日期无性别：八字(需gender)不可选，紫微(需time+gender)不可选，称骨(仅日期)可选但仅general
    ids = set(auto_select(_inp(question_type="career",
                               birth=BirthInfo(date="1990-05-21"))))
    assert "bazi" not in ids and "ziwei" not in ids
    assert "chenggu" not in ids  # career 非称骨强项


async def test_intake_drops_missing_input_schools():
    """显式点将含缺输入门派 → 剔除并记入 errors。"""
    from langgraph.checkpoint.memory import MemorySaver
    from mystic.graph.council import build_council_graph

    graph = build_council_graph(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "cls-1"}, "recursion_limit": 60}
    result = await graph.ainvoke({
        "session_id": "cls-1",
        "user_input": {"question": "测", "question_type": "general",
                       "birth": {}, "school_ids": ["bazi", "tarot"]},
    }, cfg)
    v = result
    assert "bazi" not in v["school_ids"]
    assert "tarot" in v["school_ids"]
    assert any("未启动" in str(e) for e in v.get("errors", []))


async def test_intake_auto_selection_without_birth():
    """无生辰时自动点将只含问事占卜类。"""
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.types import Command

    from mystic.graph.council import build_council_graph

    graph = build_council_graph(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "cls-2"}, "recursion_limit": 80}
    pending = {"session_id": "cls-2",
               "user_input": {"question": "最近顺利吗", "question_type": "general", "birth": {}}}
    while True:
        result = await graph.ainvoke(pending, cfg)
        if not result.get("__interrupt__"):
            break
        intr = result["__interrupt__"][0].value
        val = {"coin_toss": {"tosses": [1, 2, 3, 0, 1, 2]}, "draw_cards": {"picks": [1, 2, 3, 4, 5]},
               "numbers": {"numbers": "3,7"}, "char": {"char": "顺"}, "shake": {"confirm": True}}.get(
            intr.get("kind"), {"confirm": True})
        pending = Command(resume=val)
    ids = set(result["school_ids"])
    assert "bazi" not in ids and "astrology" not in ids
    assert {"liuyao", "meihua", "qimen", "liuren", "tarot", "qiuqian", "cezi"} <= ids
    assert len(result["readings"]) == len(result["school_ids"])
