"""M0 专项：AGPL 依赖清零 + Skyfield 天文底座精度/边界 + 三引擎契约回归。

对应用户文档 docs/zcode-tasks/20261208-m0-agpl-replacement/test-spec.md 的
TC-01..TC-06；TC-07 为全量 pytest 回归，TC-08 为依赖许可证审计报告。
"""

from __future__ import annotations

import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from mystic import engines  # noqa: F401  (触发注册)
from mystic.engines import EngineError, run_engine
from mystic.engines.ephemeris import (
    compute_houses,
    find_sun_longitude_before,
    lahiri_ayanamsa,
    sidereal_positions,
    to_utc,
    tropical_positions,
)
from mystic.models import BirthInfo, CouncilInput

ROOT = Path(__file__).resolve().parents[1]

NOW = datetime(2026, 9, 10, 20, 30)
INP_F = CouncilInput(
    question="测", birth=BirthInfo(date="2000-8-16", time="14:30", gender="female", birthplace="北京"),
)
INP_US = CouncilInput(
    question="测",
    birth=BirthInfo(
        date="1990-5-21", time="10:00", gender="male", birthplace="New York",
        lon=-74.006, lat=40.7128,
    ),
    extras={"tz": "America/New_York"},
)


def _circular_diff(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


# --------------------------------------------------------------------------- #
# TC-01：AGPL 依赖清零检查（REQ-01）
# --------------------------------------------------------------------------- #

def test_no_agpl_imports_or_deps():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "kerykeion" not in pyproject
    assert "pyswisseph" not in pyproject
    assert "skyfield" in pyproject
    assert "tzdata" in pyproject

    forbidden = ("import kerykeion", "from kerykeion", "import swisseph", "from swisseph")
    for path in (ROOT / "src" / "mystic").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for needle in forbidden:
            assert needle not in text, f"{path} 仍残留 AGPL 导入：{needle}"

    assert importlib.util.find_spec("kerykeion") is None
    assert importlib.util.find_spec("swisseph") is None


# --------------------------------------------------------------------------- #
# TC-02：天文底座核心精度与象限校验（REQ-02）
# --------------------------------------------------------------------------- #

def test_ephemeris_astronomical_accuracy():
    # 1) 春分点太阳回归黄经 ≈ 0°
    equinox_sun = tropical_positions(datetime(2000, 3, 20, 7, 35))["sun"]["lon"]
    assert equinox_sun < 0.1 or equinox_sun > 359.9

    # 2) Lahiri 岁差基准
    ayan_2000 = lahiri_ayanamsa(datetime(2000, 1, 1, 12, 0))
    assert 23.80 <= ayan_2000 <= 23.92
    ayan_2026 = lahiri_ayanamsa(datetime(2026, 1, 1, 12, 0))
    assert 24.15 <= ayan_2026 <= 24.30

    # 3) 上升点象限：北京春分日出，ASC 应贴近太阳黄经（绝无 180° 反转）
    sunrise = datetime(2000, 3, 20, 22, 18)
    houses = compute_houses(sunrise, 39.9, 116.4, system="placidus")
    sun_lon = tropical_positions(sunrise)["sun"]["lon"]
    assert _circular_diff(houses["asc"], sun_lon) < 5.0
    assert _circular_diff(houses["asc"], 0.0) < 5.0  # 白羊初度附近（圆周误差）

    # 4) 太阳回退 88° 求解精度 < 0.01°
    birth = datetime(1990, 5, 21, 2, 0)
    design = find_sun_longitude_before(birth, 88.0)
    assert design < birth
    birth_sun = tropical_positions(birth)["sun"]["lon"]
    design_sun = tropical_positions(design)["sun"]["lon"]
    assert _circular_diff(design_sun, (birth_sun - 88.0) % 360.0) < 0.01

    # 5) 逆行判定
    pos = tropical_positions(datetime(2024, 4, 10, 12, 0))
    assert pos["sun"]["retrograde"] is False
    assert pos["moon"]["retrograde"] is False
    assert pos["mercury"]["retrograde"] is True
    pos_direct = tropical_positions(datetime(2024, 5, 15, 12, 0))
    assert pos_direct["mercury"]["retrograde"] is False


# --------------------------------------------------------------------------- #
# TC-03：高纬度降级、全球时区与超界年份容错（REQ-02）
# --------------------------------------------------------------------------- #

def test_ephemeris_edge_cases():
    # 1) 北极圈内 Placidus 优雅降级为 Whole Sign
    polar = compute_houses(datetime(2024, 6, 1, 12, 0), 70.0, 25.0, system="placidus")
    assert polar["system"] == "Whole Sign"
    assert len(polar["cusps"]) == 12

    # 2) 全球时区 → UTC（含夏令时）
    assert to_utc(datetime(2024, 7, 1, 12, 0), tz_name="America/New_York") == datetime(2024, 7, 1, 16, 0)
    assert to_utc(datetime(2024, 7, 1, 12, 0), tz_name="Europe/London") == datetime(2024, 7, 1, 11, 0)
    assert to_utc(datetime(2024, 7, 1, 12, 0), tz_name="Asia/Tokyo") == datetime(2024, 7, 1, 3, 0)

    # 3) 超出 de421 覆盖范围
    with pytest.raises(EngineError):
        tropical_positions(datetime(1800, 1, 1, 0, 0, tzinfo=timezone.utc))


# --------------------------------------------------------------------------- #
# TC-04：西方占星引擎完整契约（REQ-03）
# --------------------------------------------------------------------------- #

def test_astrology_contract_and_transits():
    r = run_engine("astrology", INP_F, NOW, None, "t")
    for key in ("出生", "宫位制", "本命行星", "十二宫头", "本命相位", "当前行运", "时辰提示", "断法要领"):
        assert key in r, f"缺少顶层键：{key}"

    assert len(r["本命行星"]) == 12
    for name in ("太阳", "月亮", "水星", "金星", "火星", "木星", "土星",
                 "天王星", "海王星", "冥王星", "上升", "天顶"):
        assert name in r["本命行星"]
        assert "宫" in r["本命行星"][name]

    assert len(r["十二宫头"]) == 12
    for i, house in enumerate(r["十二宫头"], start=1):
        assert house.startswith(f"{i}宫 ")

    assert isinstance(r["本命相位"], list)
    assert all("容许度" in line for line in r["本命相位"])
    assert isinstance(r["当前行运"], list)
    assert all(line.startswith("行运") for line in r["当前行运"])

    # 既有 INP_F 锚点：太阳狮子 / 上升射手
    assert "狮子" in r["本命行星"]["太阳"]
    assert "射手" in r["本命行星"]["上升"]

    # 欧美出生地 + IANA 时区
    us = run_engine("astrology", INP_US, NOW, None, "t")
    assert us["宫位制"] == "Placidus"
    assert len(us["十二宫头"]) == 12


# --------------------------------------------------------------------------- #
# TC-05：吠陀占星引擎完整契约与下游兼容（REQ-04）
# --------------------------------------------------------------------------- #

def test_vedic_contract_and_avatar_compat():
    r = run_engine("vedic", INP_F, NOW, None, "t")
    for key in ("出生", "体系", "上升Lagna", "行星星座", "月亮宿", "Vimshottari大运", "时辰提示", "断法要领"):
        assert key in r, f"缺少顶层键：{key}"

    assert len(r["行星星座"]) == 9  # 七曜 + 罗睺 + 计都
    assert "罗睺Rahu" in r["行星星座"] and "计都Ketu" in r["行星星座"]
    assert r["月亮宿"]["宿"] == "Shatabhisha"
    assert r["Vimshottari大运"]["大运序列"][0]["大运主星"] == "罗睺(Rahu)"

    # 恒星黄道与回归黄道相差 ≈ 24°
    utc = to_utc(datetime(2000, 8, 16, 14, 30), tz_name="Asia/Shanghai")
    tropical_sun = tropical_positions(utc)["sun"]["lon"]
    sidereal_sun = sidereal_positions(utc)["sun"]["lon"]
    assert 23.5 <= (tropical_sun - sidereal_sun) % 360.0 <= 24.7

    # 下游 mystic_layer / nodes 直接消费路径
    from mystic.avatar import mystic_layer, nodes

    facets = mystic_layer._vedic_facets(INP_F)
    assert "Shatabhisha" in facets.facets["月亮宿"]
    assert facets.facets["上升Lagna"]

    dasha_nodes = nodes._vedic_nodes(INP_F, 2001, 2040)
    assert isinstance(dasha_nodes, list)
    assert dasha_nodes and all(n["kind"] == "dasha" for n in dasha_nodes)


# --------------------------------------------------------------------------- #
# TC-06：人类图引擎完整契约与边界（REQ-05）
# --------------------------------------------------------------------------- #

def test_humandesign_contract():
    r = run_engine("humandesign", INP_F, NOW, None, "t")
    assert len(r["13天体激活"]) == 13

    design_date = datetime.strptime(r["设计日期"].split("（")[0], "%Y-%m-%d")
    birth_date = datetime(2000, 8, 16)
    delta_days = (birth_date - design_date).days
    assert 85 <= delta_days <= 95
    assert design_date < birth_date

    # 出生时间未知 → EngineError
    no_time = CouncilInput(question="测", birth=BirthInfo(date="2000-8-16", birthplace="北京"))
    with pytest.raises(EngineError):
        run_engine("humandesign", no_time, NOW, None, "t")
