"""全景人生推演 真实 API 端到端测试：林远，22 岁（2026 届）→ 40 岁。

用法：MYSTIC_LLM_PROFILE=relay-gpt .venv/Scripts/python.exe scripts/panorama_realtest.py
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import time

from mystic.config import get_settings

s = get_settings()
assert not (s.fake_llm or not s.has_api_key), "需要真实 API"
print(f"[env] LLM={s.llm_model} @ {s.llm_base_url}")

os.chdir(tempfile.mkdtemp(prefix="panorama-real-"))
print(f"[env] workdir={os.getcwd()}")

from mystic.api import memory_store                    # noqa: E402
from mystic.avatar import panorama                     # noqa: E402
from mystic.avatar.profile import AvatarProfile        # noqa: E402


async def main() -> None:
    t0 = time.time()
    profile = AvatarProfile()
    print("== 1) 人物卡构建（真实 LLM 小传 + 画像层 + 命理层）")
    character = await panorama.build_character(profile, "")
    print(character["bio"])
    print(f"初始状态：{character['initial_state']}")

    print("\n== 2) 22→40 节点规划（里程碑 × 命理时间轴）")
    plan = panorama.plan_life_course(profile.facts.birth, panorama.PanoramaConfig())
    for n in plan:
        print(f"  {n['age']}岁 {n['theme']}：{n['label'][:44]}…  [{('、'.join(n['sources']))}]")

    print("\n== 3) 全景推演执行（10 节点 × 三派会诊 × 六面 × 人物决策）")
    cfg = panorama.PanoramaConfig(node_budget=10, schools_per_node=3, fork=True)
    run_id = panorama.new_panorama_id()
    await panorama.execute_panorama(run_id, profile, character, cfg)

    run = memory_store.get_avatar_run(run_id)
    tl = run["timeline"]
    print(f"status={run['status']} nodes={len(tl['nodes'])} branches={len(tl['branches'])}")
    for n in tl["nodes"]:
        print(f"\n── {n['year']}年 {n['age']}岁 [{n['kind_cn']}] {n['label'][:36]}")
        print(f"   问：{n['question'][:56]}")
        print(f"   会诊 {n['consensus'].get('grade')}：{str(n['consensus'].get('summary'))[:76]}")
        fvs = " ".join(f"{fv['facet']}({fv['grade']})" for fv in n["consensus"].get("facet_verdicts", []))
        print(f"   六面：{fvs}")
        print(f"   决策：{n['decision'].get('choice')}——{str(n['decision'].get('rationale'))[:66]}")
        state = {k: v for k, v in list(n["carry_state"].items())[-3:]}
        print(f"   状态：{json.dumps(state, ensure_ascii=False)[:100]}")
    for b in tl["branches"]:
        print(f"\n┈ 岔路@{b['parent_year']} {b['option']['label']} → {b['outcome'][:60]}")
    print(f"\n存档：{run['archive_path']}")
    out = os.path.join(os.getcwd(), "panorama_timeline.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(tl, fh, ensure_ascii=False, indent=1)
    print(f"时间线 JSON：{out}")
    print(f"\n✅ 全景真实推演完成，总耗时 {time.time() - t0:.0f}s")


if __name__ == "__main__":
    asyncio.run(main())
