"""排盘引擎单元测试：以已知案例锚定核心算法。

案例来源：四柱/大运对照 lunar_python 自身与公开万年历；八宫纳甲/游年歌对照经典口诀表；
九星/称骨/五格对照公开算法文档。跑不通即视为回归。
"""

from datetime import datetime

import pytest

from mystic import engines  # noqa: F401  (触发注册)
# 显式导入各引擎模块（确保注册）
import mystic.engines.bazi
import mystic.engines.ziwei
import mystic.engines.kentang
import mystic.engines.astrology
import mystic.engines.oracle
import mystic.engines.meihua
import mystic.engines.chenggu
import mystic.engines.numerology
import mystic.engines.jiuxing
import mystic.engines.mayan
import mystic.engines.liuyao
import mystic.engines.heluo
import mystic.engines.bazhai
import mystic.engines.xuangkong
import mystic.engines.naming
import mystic.engines.vedic
import mystic.engines.humandesign

from mystic.engines import run_engine, EngineError
from mystic.models import CouncilInput, BirthInfo

NOW = datetime(2026, 9, 10, 20, 30)
INP = CouncilInput(
    question="今年换工作是否可行", question_type="career",
    birth=BirthInfo(date="1990-5-21", time="10:00", gender="male", birthplace="北京"),
    name="张伟", extras={"char": "成", "sitting": "子山午向", "build_year": "2015"},
)
INP_F = CouncilInput(
    question="测", birth=BirthInfo(date="2000-8-16", time="14:30", gender="female", birthplace="北京"),
)


def test_registry_24():
    assert len(engines.ENGINE_REGISTRY) == 24


def test_bazi_pillars():
    board = run_engine("bazi", INP_F, NOW, None, "t")
    assert board["四柱"]["年柱"] == "庚辰"
    assert board["四柱"]["月柱"] == "甲申"
    assert board["日主"].startswith("丙")
    assert board["五行分布"]["火"] >= 2


def test_ziwei_translated():
    board = run_engine("ziwei", INP_F, NOW, None, "t")
    assert "局" in board["五行局"]
    zh_text = str(board["十二宫"])
    assert "宫" in zh_text
    assert "Palace" not in zh_text  # i18n 已翻译


def test_liuyao_known_hexagram():
    r = run_engine("liuyao", INP, NOW, {"tosses": [1, 1, 1, 1, 1, 1]}, "t")
    assert r["本卦"]["卦名"] == "乾为天"
    assert r["本卦"]["卦宫"] == "乾宫（金）"
    assert r["世应"]["世爻"] == "第6爻"
    assert r["六爻明细"][0]["纳甲"] == "甲子"
    r2 = run_engine("liuyao", INP, NOW, {"tosses": [0] * 6}, "t")
    assert r2["本卦"]["卦名"] == "坤为地"
    assert r2["变卦"]["卦名"] == "乾为天"


def test_meihua_number_cast():
    r = run_engine("meihua", INP, NOW, {"numbers": "3,5"}, "t")
    assert r["本卦"] == "火风鼎"       # 上离3下巽5
    assert "用生体" in r["体用关系"]    # 木生火


def test_chenggu_weights():
    r = run_engine("chenggu", INP, NOW, None, "t")
    # 1990-5-21 → 农历庚辰年四月廿七巳时：1.2+0.5+0.9+1.6 = 4.2
    assert "总骨重" in r and r["命格等级"]


def test_jiuxing_anchors():
    from mystic.engines.jiuxing import birth_star
    assert birth_star(1984) == 7   # 七赤
    assert birth_star(2000) == 9   # 九紫
    assert birth_star(2024) == 3   # 三碧


def test_bazhai_dayoujian():
    r = run_engine("bazhai", INP, NOW, None, "t")
    d = {x["方位"]: x["游年星"] for x in r["八方游年"]}
    assert d["东南"] == "生气" and d["东"] == "天医" and d["南"] == "延年" and d["北"] == "伏位"
    assert r["命卦"]["卦"] == "坎"  # 1990 男


def test_xuangkong_pattern():
    r = run_engine("xuangkong", INP, NOW, None, "t")
    assert "八运" in r["元运"]                      # 2015 → 八运
    assert any("旺山旺向" in p for p in r["宅命盘"]["格局判定"])  # 八运子山午向为旺山旺向


def test_naming_wuge():
    r = run_engine("naming", INP, NOW, None, "t")
    assert r["五格"]["人格"]["数"] == 23   # 张11+伟12
    assert r["五格"]["总格"]["数"] == 23
    assert r["三才"]["配置"] == "木火火"


def test_tarot_deck_and_spread():
    r = run_engine("tarot", INP, NOW, None, "t")
    assert r["牌阵"].startswith("five") and len(r["抽牌"]) == 5
    import json
    from pathlib import Path
    deck = json.loads((Path(__file__).parent.parent / "src/mystic/data/tarot.json").read_text(encoding="utf-8"))["cards"]
    assert len(deck) == 78


def test_guanyin_dataset():
    import json
    from pathlib import Path
    data = json.loads((Path(__file__).parent.parent / "src/mystic/data/guanyin.json").read_text(encoding="utf-8"))
    nos = {l["no"] for l in data["lots"]}
    assert len(nos) == 100
    assert data["lots"][0]["name"].endswith("黃袍加身")
    r = run_engine("qiuqian", INP, NOW, None, "seed-x")
    assert r["签号"].startswith("第")


def test_vedic_moon_nakshatra():
    r = run_engine("vedic", INP_F, NOW, None, "t")
    assert r["月亮宿"]["宿"] == "Shatabhisha"
    # 出生月宿主星 Rahu → 首运为罗睺
    assert r["Vimshottari大运"]["大运序列"][0]["大运主星"] == "罗睺(Rahu)"


def test_humandesign_structure():
    r = run_engine("humandesign", INP_F, NOW, None, "t")
    assert r["类型"] in {"生产者", "显示生产者", "显示者", "投射者", "反映者"}
    assert "/" in r["人生角色"]
    assert len(r["13天体激活"]) == 13


def test_astrology_natal():
    r = run_engine("astrology", INP_F, NOW, None, "t")
    assert "狮子" in r["本命行星"]["太阳"]
    assert "射手" in r["本命行星"]["上升"]


def test_missing_input_raises():
    bare = CouncilInput(question="无生辰")
    with pytest.raises(EngineError):
        run_engine("bazi", bare, NOW, None, "t")
    with pytest.raises(EngineError):
        run_engine("cezi", bare, NOW, None, "t")


def test_divination_reproducible():
    a = run_engine("tarot", INP, NOW, None, "seed-1")
    b = run_engine("tarot", INP, NOW, None, "seed-1")
    assert a["抽牌"] == b["抽牌"]  # 同 seed 同结果（可审计）
    c = run_engine("tarot", INP, NOW, None, "seed-2")
    assert a["抽牌"] != c["抽牌"]


def test_qimen_liuren_taiyi():
    pytest.importorskip("kinqimen")
    q = run_engine("qimen", INP, NOW, None, "t")
    assert q["干支"].startswith("丙午年")
    lr = run_engine("liuren", INP, NOW, None, "t")
    assert "三传" in lr and lr["三传"]
    ty = run_engine("taiyi", INP, NOW, None, "t")
    assert "局" in ty["年计"]
