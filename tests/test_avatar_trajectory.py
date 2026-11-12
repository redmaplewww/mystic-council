"""轨迹推演引擎测试（fake LLM + 真实排盘引擎端到端）。"""

import pytest

from mystic.models import CouncilInput
from mystic.avatar.trajectory import (FACETS, TrajectoryConfig, execute_run,
                                      new_run_id, pick_schools, _pick_fork_node,
                                      TrajectoryNode)
from mystic.avatar.profile import AvatarProfile
from mystic.api import memory_store

BIRTH = {"date": "1990-05-21", "time": "10:00", "gender": "male",
         "calendar": "solar", "time_unknown": False, "birthplace": "北京"}


@pytest.fixture(autouse=True)
def fake_env(monkeypatch, tmp_path):
    monkeypatch.setenv("MYSTIC_FAKE_LLM", "1")
    import os
    old = os.getcwd()
    os.chdir(tmp_path)  # archives/memory.db 落临时目录
    from mystic.config import get_settings
    get_settings.cache_clear()
    yield
    os.chdir(old)
    get_settings.cache_clear()


def _profile() -> AvatarProfile:
    p = AvatarProfile()
    p.facts.birth = dict(BIRTH)
    p.facts.name = "测试"
    p.facts.family.value = "已婚未育"
    p.version = 3
    return p


def test_pick_schools_career_with_full_birth():
    inp = CouncilInput(question="t", question_type="career", birth=BIRTH)
    sids = pick_schools("career", inp, 4)
    assert "bazi" in sids and len(sids) == 4
    from mystic.schools.registry import SCHOOL_MAP
    factions = {SCHOOL_MAP[s].faction for s in sids}
    assert len(factions) >= 3, f"会诊须跨范式（至少3个阵营），实际：{factions}"


def test_pick_schools_no_birth_falls_back():
    inp = CouncilInput(question="t", question_type="career", birth={})
    sids = pick_schools("career", inp, 4)
    assert len(sids) == 4
    from mystic.schools.registry import SCHOOL_MAP
    assert all(not (SCHOOL_MAP[s].requires & {"birth_date", "birth_time", "gender", "birthplace"})
               for s in sids), "无生辰时只能选零生辰要求的门派"


@pytest.mark.asyncio
async def test_execute_run_end_to_end():
    import asyncio
    p = _profile()
    direction = {"domains": ["career"], "horizon_years": 10, "rationale": "测试", "key_concerns": []}
    cfg = TrajectoryConfig(domains=["career"], horizon_years=10, node_budget=4,
                           schools_per_node=2, fork=True)
    run_id = new_run_id()
    await execute_run(run_id, p, direction, cfg)

    run = memory_store.get_avatar_run(run_id)
    assert run["status"] == "done"
    tl = run["timeline"]
    assert 3 <= len(tl["nodes"]) <= 4
    assert run["archive_path"] and memory_store  # 存档路径已回写

    from pathlib import Path
    md = Path(run["archive_path"]).read_text(encoding="utf-8")
    assert "人生轨迹推演" in md and "全域六面" in md and "分歧记录" in md

    for n in tl["nodes"]:
        assert n["question"] and n["question_type"] == "career"
        assert n["readings"], "每节点应有至少一派解读"
        for r in n["readings"]:
            assert r["board"], "解读必须携带确定性盘面"
        cons = n["consensus"]
        assert cons["grade"]
        facets = cons.get("facet_verdicts") or []
        assert [fv["facet"] for fv in facets] == FACETS, "全域六面必须齐全且有序"
        assert all(fv.get("summary") for fv in facets)
        assert "dissent" in cons
        from mystic.schools.registry import SCHOOL_MAP
        assert len({SCHOOL_MAP[s].faction for s in n["school_ids"]}) >= 2, "节点参断须跨范式"
        assert n["decision"]["choice"] in ("抓住", "规避", "对冲", "观望")
        assert n["decision"]["personality_grounding"]

    # 岔路：≥3 节点 + fork 开启 → 2 条支线
    assert len(tl["branches"]) == 2
    parent_ids = {n["node_id"] for n in tl["nodes"]}
    assert all(b["parent_node_id"] in parent_ids for b in tl["branches"])

    # 进度事件全链路
    phases = [e["phase"] for e in run["progress"]["events"]]
    assert "skeleton" in phases and "done" in phases


@pytest.mark.asyncio
async def test_execute_run_no_birth_fails_gracefully():
    p = AvatarProfile()
    p.version = 1  # 已建档但无生辰
    cfg = TrajectoryConfig(domains=["general"], horizon_years=5, node_budget=3, fork=False)
    with pytest.raises(RuntimeError):
        await execute_run(new_run_id(), p, {"domains": ["general"]}, cfg)
    # 失败状态已落库
    runs = memory_store.list_avatar_runs()
    assert any(r["status"] == "failed" for r in runs)


def test_pick_fork_node_prefers_dayun():
    def node(i, year, kind, grade):
        return TrajectoryNode(node_id=f"n{i}", year=year, kind=kind, kind_cn="x",
                              label="l", question="q", question_type="career",
                              consensus={"grade": grade})
    nodes = [node(0, 2027, "transit", "平"), node(1, 2030, "dayun", "吉"), node(2, 2033, "transit", "凶")]
    assert _pick_fork_node(nodes).node_id == "n1"


def test_pick_fork_node_needs_three():
    nodes = [TrajectoryNode(node_id="n0", year=2027, kind="transit", kind_cn="x",
                            label="l", question="q", question_type="career")]
    assert _pick_fork_node(nodes) is None
