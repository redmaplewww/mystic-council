"""全景人生推演测试（fake LLM + 真实排盘引擎；人物来自用户画像）。"""

import pytest

from mystic.avatar import panorama
from mystic.avatar.panorama import (PanoramaConfig, build_character,
                                    current_age, execute_panorama,
                                    new_panorama_id, plan_life_course)
from mystic.avatar.profile import AvatarProfile, Trait
from mystic.api import memory_store

BIRTH = {"date": "1990-05-21", "time": "10:00", "gender": "male",
         "calendar": "solar", "time_unknown": False, "birthplace": "北京"}


@pytest.fixture(autouse=True)
def fake_env(monkeypatch, tmp_path):
    monkeypatch.setenv("MYSTIC_FAKE_LLM", "1")
    import os
    old = os.getcwd()
    os.chdir(tmp_path)
    from mystic.config import get_settings
    get_settings.cache_clear()
    yield
    os.chdir(old)
    get_settings.cache_clear()


def _profile() -> AvatarProfile:
    p = AvatarProfile()
    p.facts.birth = dict(BIRTH)
    p.facts.name = "测试用户"
    p.facts.family = Trait(value="已婚未育")
    p.facts.occupation = Trait(value="数据分析工程师")
    p.facts.education = Trait(value="本科")
    p.facts.city = Trait(value="杭州")
    p.version = 5
    return p


def test_current_age():
    age = current_age(BIRTH)
    assert age is not None and 30 <= age <= 45


def test_plan_life_course_dynamic_ages():
    p = _profile()
    start = current_age(BIRTH)
    plan = plan_life_course(p.facts.birth, PanoramaConfig(start_age=start, end_age=start + 18),
                            facts={"family": "已婚未育"})
    ages = [n["age"] for n in plan]
    assert ages == sorted(ages)
    assert ages[0] == start and ages[-1] == start + 18
    assert plan[0]["theme"] == "现状" and plan[-1]["theme"] == "中场"
    # 已婚未育：不应出现 遇合/成家，可出现 添丁
    themes = {n["theme"] for n in plan}
    assert "遇合" not in themes and "成家" not in themes


def test_plan_budget_sampling():
    p = _profile()
    start = current_age(BIRTH)
    plan = plan_life_course(p.facts.birth, PanoramaConfig(start_age=start, end_age=start + 18,
                                                          node_budget=6),
                            facts={"family": "已婚未育"})
    assert len(plan) == 6
    assert plan[0]["theme"] == "现状" and plan[-1]["theme"] == "中场"


@pytest.mark.asyncio
async def test_panorama_uses_user_profile():
    p = _profile()
    character = await build_character(p, "")
    assert character["backbone"]["name"] == "测试用户"
    assert character["backbone"]["first_job"] == "数据分析工程师"
    assert character["backbone"]["family"] == "已婚未育"
    assert character["bio"]
    # 不修改用户画像本身
    assert p.facts.name == "测试用户"


@pytest.mark.asyncio
async def test_panorama_end_to_end():
    p = _profile()
    character = await build_character(p, "")
    start = current_age(BIRTH)
    cfg = PanoramaConfig(start_age=start, end_age=start + 10, node_budget=6,
                         schools_per_node=2, fork=True)
    run_id = new_panorama_id()
    await execute_panorama(run_id, p, character, cfg)

    run = memory_store.get_avatar_run(run_id)
    assert run["status"] == "done"
    tl = run["timeline"]
    assert tl["kind"] == "panorama"
    assert tl["character"]["name"] == "测试用户"
    assert len(tl["nodes"]) == 6
    assert tl["nodes"][0]["kind_cn"] == "现状"
    for n in tl["nodes"]:
        assert n["age"] and n["readings"] and n["consensus"]["facet_verdicts"]
        assert n["decision"]["choice"] in ("抓住", "规避", "对冲", "观望")
    assert len(tl["branches"]) == 2
    from pathlib import Path
    md = Path(run["archive_path"]).read_text(encoding="utf-8")
    assert "测试用户" in md and "人物卡" in md
