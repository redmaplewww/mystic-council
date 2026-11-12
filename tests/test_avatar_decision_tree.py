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
    assert root["facets"] and len(root["facets"]) == 6
    assert out["readings"], "决策会诊应至少有一派解读"


@pytest.mark.asyncio
async def test_expand_tree_end_to_end():
    p = _profile()
    out = await read_decision(p, "要不要接受外派深圳两年的机会", 4)
    doc = out["doc"]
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
