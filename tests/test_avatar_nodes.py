"""关键节点骨架提取测试（真实确定性引擎，锚定已知生辰的大运边界）。"""

from datetime import datetime

from mystic.avatar.nodes import extract_skeleton, _merge

BIRTH_FULL = {"date": "1990-05-21", "time": "10:00", "gender": "male",
              "calendar": "solar", "time_unknown": False, "birthplace": "北京"}


def test_skeleton_full_birth():
    """1990-05-21 男：八字大运边界必含 2035（每十年一步）。"""
    today = datetime(2026, 10, 20, 12, 0)
    skel = extract_skeleton(BIRTH_FULL, horizon_years=10, today=today)
    assert skel, "完整生辰应提取到节点"
    years = [c["year"] for c in skel]
    assert all(2027 <= y <= 2036 for y in years)
    assert years == sorted(years)
    kinds = {c["kind"] for c in skel}
    assert "dayun" in kinds  # 大运边界必在窗内
    for c in skel:
        assert c["label"] and c["sources"]


def test_skeleton_merge_dedupe():
    cands = [
        {"year": 2030, "kind": "transit", "sources": ["astrology"], "label": "A"},
        {"year": 2030, "kind": "dayun", "sources": ["bazi"], "label": "B"},
        {"year": 2033, "kind": "milestone", "sources": ["milestone"], "label": "C"},
    ]
    merged = _merge(cands)
    assert len(merged) == 2
    # ±1 年内：高优先级 kind 胜出，来源合并
    assert merged[0]["kind"] == "dayun"
    assert set(merged[0]["sources"]) == {"bazi", "astrology"}


def test_skeleton_no_birth_milestones_only():
    skel = extract_skeleton({}, horizon_years=8, family="单身无对象",
                            today=datetime(2026, 10, 20))
    # 无生辰：只有里程碑兜底（未婚+年龄未知 → 可能为空，但不能抛错）
    assert isinstance(skel, list)
    for c in skel:
        assert c["kind"] == "milestone"


def test_skeleton_date_only_skips_time_axes():
    """只有日期无时辰/出生地：吠陀/占星静默跳过，八字大运仍在。"""
    birth = {"date": "1990-05-21", "gender": "male", "calendar": "solar"}
    skel = extract_skeleton(birth, horizon_years=10, today=datetime(2026, 10, 20))
    assert any(c["kind"] == "dayun" for c in skel)
    assert not any("vedic" in c["sources"] for c in skel)
    assert not any("astrology" in c["sources"] for c in skel)


def test_skeleton_horizon_respected():
    skel = extract_skeleton(BIRTH_FULL, horizon_years=5, today=datetime(2026, 10, 20))
    assert all(c["year"] <= 2031 for c in skel)
