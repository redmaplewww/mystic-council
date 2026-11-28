"""决策树推演测试（fake LLM + 真实排盘引擎）。"""

import pytest

from mystic.avatar import decision_tree
from mystic.avatar.decision_tree import (DecisionTreeDoc, TreeNode, expand_tree,
                                         new_tree_id, read_decision)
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
    p.facts.occupation = Trait(value="工程师")
    p.version = 3
    return p


@pytest.mark.asyncio
async def test_read_decision():
    p = _profile()
    out = await read_decision(p, "要不要接受外派深圳两年的机会", 6)
    doc = out["doc"]
    assert doc["kind"] == "decision_tree"
    root = doc["root"]
    assert root["kind"] == "root" and root["question"]
    assert len(root["options"]) >= 2
    assert all(o["grade"] and o["fortune"] and o["risk"] for o in root["options"])
    assert doc["simulation_mode"] == "selected_path"
    assert root["facets"] and len(root["facets"]) == 6
    assert out["readings"], "决策会诊应至少有一派解读"


@pytest.mark.asyncio
@pytest.mark.parametrize("horizon", [3, 4, 5])
async def test_selected_path_covers_every_year(horizon):
    p = _profile()
    doc = (await read_decision(p, "要不要接受外派深圳两年的机会", horizon))["doc"]
    run_id = new_tree_id()
    memory_store.save_avatar_run(run_id, {"horizon_years": horizon}, "awaiting_choice", timeline=doc)
    await expand_tree(run_id, p, doc, "b", {})
    run = memory_store.get_avatar_run(run_id)
    assert run["status"] == "done"
    assert run["timeline"]["chosen_option_id"] == "b"
    root = TreeNode.model_validate(run["timeline"]["root"])
    node = root
    for offset in range(1, horizon + 1):
        assert len(node.children) == 1
        node = node.children[0]
        assert node.year == root.year + offset
        assert node.kind == "step"
        assert node.development["action"] and node.development["career"]
        assert node.summary and node.reading_summary
    assert node.children == []
    assert run["progress"]["nodes_done"] == run["progress"]["total"] == horizon


@pytest.mark.asyncio
async def test_legacy_branching_tree_end_to_end():
    p = _profile()
    out = await read_decision(p, "要不要接受外派深圳两年的机会", 4)
    doc = out["doc"]
    doc.pop("simulation_mode")
    run_id = new_tree_id()
    memory_store.save_avatar_run(run_id, {"domains": ["general"], "horizon_years": 4,
                                          "rationale": "test", "key_concerns": []},
                                 "awaiting_choice", timeline=doc)
    await expand_tree(run_id, p, doc, "a", {"horizon_years": 4})

    run = memory_store.get_avatar_run(run_id)
    assert run["status"] == "done"
    tree = DecisionTreeDoc.model_validate(run["timeline"])
    root = tree.root
    assert root.chosen_option_id == "a"
    assert root.children, "主时间线应有节点"
    # 根节点下应有对照支线（其他选项）
    side_nodes = [c for c in root.children if c.kind == "side"]
    assert len(side_nodes) >= 1
    # 主链节点应有会诊六面
    main = [c for c in root.children if c.kind != "side"][0]
    assert len(main.facets) == 6 and main.summary
    assert run["archive_path"]
    from pathlib import Path
    md = Path(run["archive_path"]).read_text(encoding="utf-8")
    assert "决策树推演" in md


@pytest.mark.asyncio
async def test_yearly_state_is_carried_forward_and_retry_has_no_duplicate_years(monkeypatch):
    profile = _profile()
    doc = (await read_decision(profile, "接受外派还是留在杭州", 3))["doc"]
    run_id = new_tree_id()
    memory_store.save_avatar_run(run_id, {"horizon_years": 3}, "awaiting_choice", timeline=doc)

    class YearModel:
        fake = False
        prompts = []
        fail_once = True

        async def json(self, system, prompt, schema):
            self.prompts.append(prompt)
            if len(self.prompts) == 2 and self.fail_once:
                self.fail_once = False
                raise RuntimeError("temporary provider error")
            return schema(title="新的责任", action="我接手项目，主动安排家庭时间。",
                          event_summary="项目交付后获得了长期客户，家庭时间有所减少。",
                          career="已经有长期客户", finances="现金流逐渐改善", relationships="约定周末陪伴",
                          wellbeing="工作压力需要缓解", next_focus="经营长期客户与家庭时间")

    model = YearModel()

    async def reading(*args):
        return {"school_id": "bazi"}

    async def consensus(*args):
        return decision_tree._sanitize_facets(decision_tree._Consensus(grade="平", summary="年度盘面"))

    monkeypatch.setattr(decision_tree, "MysticLLM", lambda: model)
    monkeypatch.setattr(decision_tree, "_read_one_school", reading)
    monkeypatch.setattr(decision_tree, "_consensus", consensus)
    with pytest.raises(RuntimeError, match="temporary provider"):
        await expand_tree(run_id, profile, doc, "a", {})
    failed = memory_store.get_avatar_run(run_id)
    assert failed["status"] == "failed"
    assert len(failed["timeline"]["root"]["children"]) == 1
    assert "长期客户" in model.prompts[1]
    assert "接受这个机会" in model.prompts[1]
    await expand_tree(run_id, profile, failed["timeline"], "a", {})
    completed = memory_store.get_avatar_run(run_id)
    assert completed["status"] == "done"
    node = completed["timeline"]["root"]
    for offset in range(1, 4):
        assert len(node["children"]) == 1
        node = node["children"][0]
        assert node["year"] == completed["timeline"]["root"]["year"] + offset
    assert not node["children"]
