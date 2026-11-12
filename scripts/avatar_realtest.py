"""人格分身 真实 API 端到端测试。

用法（Git Bash）：
  MYSTIC_LLM_PROFILE=relay-gpt .venv/Scripts/python.exe scripts/avatar_realtest.py

在临时目录运行（不污染真实 archives/）；以固定"人设答案"驱动访谈（访谈本身零 LLM），
LLM 真实调用发生在：存量挖掘 / 自由文本提炼 / 张力分析 / 校准盲答 / 历史回测 /
分身对话 / 方向选择 / 轨迹推演（出题·解读·综合·决策·岔路·综述）。
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import time

from mystic.config import get_settings

s = get_settings()
assert not (s.fake_llm or not s.has_api_key), "需要真实 API：先设置 MYSTIC_LLM_PROFILE 或 LLM_API_KEY"
print(f"[env] LLM={s.llm_model} @ {s.llm_base_url} profile={s.llm_profile}")

os.chdir(tempfile.mkdtemp(prefix="avatar-real-"))
print(f"[env] workdir={os.getcwd()}")

from mystic.api import memory_store                     # noqa: E402
from mystic.avatar import (bank, builder, calibrate,    # noqa: E402
                           interview, mystic_layer, trajectory)
from mystic.avatar.persona import PersonaAgent          # noqa: E402
from mystic.avatar.profile import AvatarProfile         # noqa: E402

BIRTH = {"date": "1990-05-21", "time": "10:00", "gender": "male",
         "calendar": "solar", "time_unknown": False, "birthplace": "北京"}

# 固定人设：33岁互联网后端工程师，已婚未育，家庭导向、求稳但想突破、理性分析型
L1_ANSWERS = {
    "t1_edu": {"option_id": "c"},
    "t1_job": {"text": "互联网公司后端工程师，8年经验，带3人小团队"},
    "t1_family": {"option_id": "c"},
    "t1_city": {"text": "杭州"},
    "t1_open": {"option_id": "b"},
    "t1_plan": {"option_id": "b"},
    "t1_party": {"option_id": "b"},
    "t1_risk": {"option_id": "b"},
    "t1_keep": {"option_id": "a"},
    "t1_drop": {"option_id": "e"},
}
DEEP_ANSWERS = {
    "t3_evt1": {"kind": "event", "text": "30岁那年公司给了转管理岗的机会，但要常驻上海；"
                "当时妻子怀孕需要照顾，我拒绝了，留在杭州继续做技术，选择了稳定。",
                "tag": "稳妥维持", "age": 30},
    "t2_goal": {"kind": "text", "text": "未来5年想在技术深度上再进一步成为架构师；"
                "同时准备要孩子，把家庭基础打牢；如果可能，在杭州买套小房子。"},
    "t3_style": {"kind": "text", "text": "嗐，这周又白忙。线上一个偶发问题查了三天，最后发现是隔壁组改配置没打招呼，"
                "你说气不气。跟老板汇报还得笑着说是团队协作问题，真是服了。"},
}
CALIB_PERSONA = {"c1": "c", "c2": "b", "c3": "c", "c4": "b", "c5": "c",
                 "c6": "b", "c7": "b", "c8": "a", "c9": "a", "c10": "c"}


def stage(name: str):
    print(f"\n{'=' * 62}\n▶ {name}\n{'=' * 62}", flush=True)
    return time.time()


async def main() -> None:
    t_all = time.time()

    # 0) 存量材料：生辰档案 + 历史卦例 + 追问样本
    stage("0 存量材料（memory.db 种子数据）")
    memory_store.save_profile({"birth": BIRTH, "name": "张伟"})
    for sid, q, qt, hl in [("s1", "今年换工作是否可行", "career", "换工作可行但需备好退路"),
                           ("s2", "老婆明年生娃，求健康顺利", "health", "整体平顺宜静养"),
                           ("s3", "要不要在杭州买房", "wealth", "条件性：利率下行可入手")]:
        memory_store.save_session(sid, "council", q, qt, ["bazi", "ziwei"], hl)
    memory_store.append_chat("s1", "user", "主要担心跳槽后试用期风险，家里马上要添丁")

    profile = AvatarProfile()

    # 1) 存量挖掘
    t = stage("1 存量挖掘（LLM：历史卦例→画像初稿）")
    seed = await builder.run_seed(profile)
    print(f"  material={seed['material_stats']}")
    print(f"  draft={ {k: v for k, v in seed['draft'].items() if v} }")
    print(f"  [{time.time() - t:.1f}s]")

    # 2) 访谈（确定性，零 LLM）
    t = stage("2 自适应访谈 L1 + 深度样本（确定性）")
    for qid, ans in L1_ANSWERS.items():
        interview.apply_answer(profile, qid, **ans)
    for qid, ans in DEEP_ANSWERS.items():
        if ans["kind"] == "event":
            interview.apply_answer(profile, qid, text=ans["text"], tag=ans["tag"], age=ans["age"])
        else:
            interview.apply_answer(profile, qid, text=ans["text"])
    print(f"  completeness={profile.completeness} answered={len(profile.answered)} "
          f"events={len(profile.facts.life_events)} pending_texts={len(profile.pending_texts)}")

    # 3) 自由文本批量提炼（LLM）
    ext = await interview.flush_extracts(profile)
    print(f"  extract={ext}")
    print(f"  goals={profile.values.goals.value}\n  style={str(profile.style.summary.value)[:80]}")
    print(f"  [{time.time() - t:.1f}s]")

    # 4) 命理层 + 张力（引擎确定性 + LLM 张力）
    t = stage("4 命理层 + 张力分析")
    mr = mystic_layer.generate_facets(profile)
    print(f"  facets ok={mr['ok']} skipped={mr['skipped']}")
    tensions = await mystic_layer.analyze_tensions(profile)
    for x in tensions:
        print(f"  ⚡ {x}")
    print(f"  [{time.time() - t:.1f}s]")

    # 5) 校准（LLM 盲答×3 + 历史回测×1）
    t = stage("5 一致性校准（问答 + 历史回测）")
    results = []
    for cq in calibrate.pick_calibration_set(profile, 3):
        my = CALIB_PERSONA[cq["id"]]
        r = await calibrate.grade_calibration_answer(profile, cq["id"], my)
        results.append(r)
        mark = "✓一致" if r["score"] >= 1 else ("~接近" if r["score"] >= 0.5 else "✗偏差")
        print(f"  {cq['id']}: 你={r['user']['label'][:14]} | 分身={r['avatar']['label'][:14]} "
              f"({str(r['avatar']['reason'])[:36]}) → {mark}")
    backtest = await calibrate.run_backtest(profile)
    for b in backtest:
        print(f"  回测[{b['event'][:18]}]: 实际={b['actual_tag']} 分身={b['avatar_tag']} "
              f"({'命中' if b['match'] else '偏差'}) {str(b.get('reason', ''))[:60]}")
    report = calibrate.finalize(profile, results, backtest)
    print(f"  总分={report['score']}（问答 {report['qa_score']}"
          f"{' / 回测 ' + str(report['backtest_score']) if report['backtest_score'] is not None else ''}）")
    print(f"  [{time.time() - t:.1f}s]")

    # 6) 分身对话
    t = stage("6 分身对话验证")
    agent = PersonaAgent(profile)
    reply = await agent.chat([], "公司要派我去深圳两年，回来升一级，你说去不去？")
    print(f"  分身：{reply}")
    print(f"  [{time.time() - t:.1f}s]")

    # 7) 方向选择
    t = stage("7 分身自选推演方向")
    from mystic.avatar.nodes import extract_skeleton
    skel = extract_skeleton(profile.facts.birth, 8, family=str(profile.facts.family.value or ""))
    hints = {"upcoming": [f"{c['year']}年 {c['label']}" for c in skel[:4]]}
    print(f"  命理节点提示：{hints['upcoming']}")
    d = await agent.choose_direction(hints)
    print(f"  分身选择：{d.domains} × {d.horizon_years}年")
    print(f"  理由：{d.rationale}")
    print(f"  关切：{d.key_concerns}")
    print(f"  [{time.time() - t:.1f}s]")

    # 8) 轨迹推演（真实 LLM 全流程）
    t = stage("8 人生轨迹推演（出题/解读/综合/决策/岔路/综述）")
    direction = {"domains": d.domains[:2], "horizon_years": min(d.horizon_years, 8),
                 "rationale": d.rationale, "key_concerns": d.key_concerns}
    cfg = trajectory.TrajectoryConfig(domains=direction["domains"], horizon_years=8,
                                      node_budget=3, schools_per_node=4, fork=True)
    run_id = trajectory.new_run_id()
    await trajectory.execute_run(run_id, profile, direction, cfg)
    run = memory_store.get_avatar_run(run_id)
    print(f"  status={run['status']}")
    tl = run["timeline"]
    for n in tl["nodes"]:
        print(f"\n  ── {n['year']}年（约{n['age']}岁）[{n['kind_cn']}] {n['label']}")
        print(f"     问：{n['question']}")
        print(f"     会诊综合：{n['consensus'].get('grade')} —— {str(n['consensus'].get('summary'))[:100]}")
        print(f"     分歧：{str(n['consensus'].get('dissent'))[:90]}")
        for fv in n["consensus"].get("facet_verdicts") or []:
            sup = "、".join(fv.get("supporting_schools") or []) or "—"
            print(f"     ◈ {fv['facet']}（{fv['grade']}）：{str(fv['summary'])[:76]} [{sup}]")
        for r in n["readings"]:
            print(f"     · {r['school_name']}：{str(r['stance_summary'])[:70]}")
        dec = n["decision"]
        print(f"     分身决策：{dec.get('choice')} —— {str(dec.get('rationale'))[:80]}")
    for b in tl["branches"]:
        print(f"\n  ┈ 岔路@{b['parent_year']} 若「{b['option']['label']}」→ {b['outcome']}")
        print(f"     {str(b['narrative'])[:110]}")
    print(f"\n  存档：{run['archive_path']}")
    print(f"  [{time.time() - t:.1f}s]")

    print(f"\n{'=' * 62}\n✅ 真实 API 端到端完成，总耗时 {time.time() - t_all:.0f}s")
    from mystic.avatar.profile import summarize
    print(json.dumps(summarize(profile), ensure_ascii=False, indent=2)[:1200])


import json  # noqa: E402

if __name__ == "__main__":
    asyncio.run(main())
