"""画像模型与访谈题库单元测试（确定性路径，无需 LLM）。"""

import pytest

from mystic.avatar import bank, interview
from mystic.avatar.interview import apply_answer
from mystic.avatar.profile import (BIG5_CN, AvatarProfile, apply_updates,
                                   recompute_completeness, summarize)


@pytest.fixture
def profile() -> AvatarProfile:
    return AvatarProfile()


# ---------------- 题库 ----------------

def test_bank_structure():
    qs = bank.questions()
    assert len(qs) == 48
    tiers = {1: 0, 2: 0, 3: 0}
    for q in qs:
        tiers[q["tier"]] += 1
        if q["kind"] == "choice":
            assert q["options"], q["id"]
            for o in q["options"]:
                for u in o.get("updates", []):
                    assert u["op"] in ("set", "adjust", "append")
                    assert u["path"]
    assert tiers == {1: 10, 2: 15, 3: 23}
    assert len(bank.calibration_questions()) == 10


def test_bank_all_update_paths_resolve(profile):
    """题库中每条 update 的路径都必须能落到画像上（防拼写错误）。"""
    for q in bank.questions():
        for o in q.get("options", []):
            for u in o.get("updates", []):
                apply_updates(profile, [u], f"test:{q['id']}")  # 不抛 KeyError 即通过
        for t in q.get("tag_options", []):
            for u in t.get("updates", []):
                apply_updates(profile, [u], f"test:{q['id']}")


def test_bank_event_tags_consistent():
    tags = {tuple(sorted(t["tag"] for t in q["tag_options"]))
            for q in bank.questions() if q["kind"] == "event"}
    assert len(tags) == 1  # 三道事件题共用同一标签体系（回测可比）


# ---------------- 确定性更新 ----------------

def test_choice_updates_deterministic(profile):
    q = bank.get_question("t1_edu")
    apply_answer(profile, q["id"], option_id="d")
    assert profile.facts.education.value == "硕士及以上"
    assert profile.facts.education.evidence[-1].source == "interview:t1_edu"
    assert profile.facts.education.confidence > 0.5
    assert "t1_edu" in profile.answered


def test_adjust_clamped_1_to_5(profile):
    apply_updates(profile, [{"path": "personality.big5.openness", "op": "adjust", "value": 4.0}],
                  "test")
    apply_updates(profile, [{"path": "personality.big5.openness", "op": "adjust", "value": 4.0}],
                  "test")
    assert profile.personality.big5["openness"].value == 5.0  # 上限钳制
    apply_updates(profile, [{"path": "personality.big5.openness", "op": "adjust", "value": -9}],
                  "test")
    assert profile.personality.big5["openness"].value == 1.0  # 下限钳制


def test_append_dedup(profile):
    apply_updates(profile, [{"path": "values.goals", "op": "append", "value": "目标A"}], "t")
    apply_updates(profile, [{"path": "values.goals", "op": "append", "value": "目标A"}], "t")
    assert profile.values.goals.value == ["目标A"]


def test_evidence_dedup_by_source_and_quote(profile):
    upd = [{"path": "values.weights.自由", "op": "adjust", "value": 1}]
    apply_updates(profile, upd, "interview:x", quote="同一个选项")
    apply_updates(profile, upd, "interview:x", quote="同一个选项")
    assert len(profile.values.weights["自由"].evidence) == 1


def test_short_text_direct_store(profile):
    apply_answer(profile, "t1_city", text="杭州")
    assert profile.facts.city.value == "杭州"


def test_event_answer_creates_life_event(profile):
    apply_answer(profile, "t3_evt1", text="28岁那年离开老家去深圳，放弃编制下海",
                 tag="主动求变", age=28)
    ev = profile.facts.life_events[-1]
    assert ev.actual_choice_tag == "主动求变" and ev.age == 28
    assert ev.situation in ev.actual_choice  # 回测时盲化的正是 actual_choice


def test_repeated_answer_rejected(profile):
    apply_answer(profile, "t1_edu", option_id="a")
    with pytest.raises(ValueError):
        apply_answer(profile, "t1_edu", option_id="b")


def test_bad_inputs(profile):
    with pytest.raises(KeyError):
        apply_answer(profile, "not_exist", option_id="a")
    with pytest.raises(ValueError):
        apply_answer(profile, "t1_edu", option_id="zzz")
    with pytest.raises(ValueError):
        apply_answer(profile, "t3_evt1", text="x")  # 事件缺 tag


# ---------------- 自适应出题与完整度 ----------------

def test_next_question_order_and_completion(profile):
    seen = []
    while True:
        q = interview.next_question(profile, "L1_quick")
        if not q:
            break
        seen.append(q["id"])
        ans = {"option_id": "a"} if q["kind"] == "choice" else \
              {"text": "回答" + q["id"]}
        if q["kind"] == "event":
            ans = {"text": "当年选了离开", "tag": "主动求变"}
        apply_answer(profile, q["id"], **ans)
    assert len(seen) == 10
    assert profile.completeness == "L1_quick"
    # 事实层题（order 靠前）应先出
    assert seen.index("t1_edu") < seen.index("t1_risk")


def test_recompute_completeness_levels(profile):
    tiers = bank.tier_ids()
    assert recompute_completeness(profile, tiers) == "L0_none"
    for qid in tiers[1][:5]:
        profile.answered[qid] = {"ts": "t", "summary": ""}
    assert recompute_completeness(profile, tiers) == "L0_none"
    for qid in tiers[1]:
        profile.answered[qid] = {"ts": "t", "summary": ""}
    assert recompute_completeness(profile, tiers) == "L1_quick"


def test_interview_progress(profile):
    p = interview.interview_progress(profile)
    assert p["tiers"]["tier1"]["total"] == 10 and p["tiers"]["tier1"]["done"] == 0
    assert p["target_reached"] == 0


def test_summarize_shape(profile):
    s = summarize(profile)
    for key in ("facts", "personality", "values", "style", "mystic", "calibration"):
        assert key in s
    assert set(s["personality"]["big5"]) == set(BIG5_CN.values())
