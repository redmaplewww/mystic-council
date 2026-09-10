"""门派注册表：24 位议席的元数据（阵营/输入要求/擅长方向/仪式/人设）。

三档分类（classify_schools）：
- recommended：输入就绪 且 擅长此类问题 —— 自动点将默认名单
- optional：输入就绪 但 非本题强项 —— 用户可手动勾选
- unavailable：缺少必需输入 —— 不启动（避免降级出场）
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models import CouncilInput


@dataclass
class SchoolSpec:
    id: str
    name: str
    faction: str          # 阵营（辩论时的天然立场群 + 前端分组）
    avatar: str           # 前端头像 emoji
    engine_id: str | None
    requires: set[str]    # 必需输入: birth_date/birth_time/gender/birthplace/name/char/sitting/build_year
    ritual: str | None    # 仪式: coin_toss/draw_cards/numbers/char/shake
    applies: set[str] | None  # 强适用问题类型；None=全类型
    expertise: list[str] = field(default_factory=list)  # 擅长方向标签
    persona: str = ""
    notes: str = ""       # 给前端的门派介绍


ALL_Q = {"career", "wealth", "marriage", "health", "education", "event", "timing", "general"}

F_MINGLI = "命理派（生辰定命）"
F_BUSHI = "卜筮派（一事一断）"
F_SANSHI = "三式殿（时空气数）"
F_FENGSHUI = "风水派（环境堪舆）"
F_XIFANG = "西方玄学"
F_SHIJIE = "世界流派"
F_MODERN = "现代综合派"

FACTION_ORDER = [F_BUSHI, F_SANSHI, F_MINGLI, F_XIFANG, F_SHIJIE, F_MODERN, F_FENGSHUI]

BD, BT, G, BP = "birth_date", "birth_time", "gender", "birthplace"

SCHOOLS: list[SchoolSpec] = [
    SchoolSpec("bazi", "八字命理", F_MINGLI, "🏮", "bazi", {BD, G}, None, ALL_Q,
               expertise=["事业格局", "财运", "婚缘", "健康", "大运流年", "喜用五行"],
               notes="四柱推命，格局喜用断终身"),
    SchoolSpec("ziwei", "紫微斗数", F_MINGLI, "⭐", "ziwei", {BD, BT, G}, None,
               {"career", "wealth", "marriage", "health", "education", "general", "timing"},
               expertise=["十二宫分域", "事业宫", "财帛宫", "夫妻宫", "四化飞星"],
               notes="十二宫虚星体系，四化定吉凶"),
    SchoolSpec("chenggu", "称骨算命", F_MINGLI, "⚖️", "chenggu", {BD}, None,
               {"general"},
               expertise=["命格总评", "福禄根基"],
               notes="袁天罡称骨，一称定轻重（粒度粗，适合总评）"),
    SchoolSpec("heluo", "河洛理数", F_MINGLI, "🌀", "heluo", {BD, BT}, None,
               {"career", "general", "timing"},
               expertise=["先后天卦运", "半生走势"],
               notes="干支配数成卦，先后天卦定半生"),
    SchoolSpec("jiuxing", "九星气学", F_SHIJIE, "🧭", "jiuxing", {BD}, None,
               {"general", "timing", "career", "wealth"},
               expertise=["流年运势", "方位宜忌"],
               notes="日本阴阳道九星，年盘定流年方位"),
    SchoolSpec("naming", "姓名学", F_MINGLI, "📛", "naming", {"name"}, None,
               {"general", "career"},
               expertise=["姓名评分", "改名建议"],
               notes="五格剖象，名者命之符"),
    SchoolSpec("astrology", "西方占星", F_XIFANG, "🪐", "astrology", {BD, BT, BP}, None, ALL_Q,
               expertise=["性格底盘", "事业方向", "感情模式", "行运应期"],
               notes="本命盘+行运，行星星座宫位相位"),
    SchoolSpec("vedic", "吠陀占星", F_XIFANG, "🕉️", "vedic", {BD, BT, BP}, None, ALL_Q,
               expertise=["大运时间线", "人生分段", "婚配合盘"],
               notes="印度Jyotish，月宿与大运时间线"),
    SchoolSpec("humandesign", "人类图", F_MODERN, "🧬", "humandesign", {BD, BT, BP}, None,
               {"career", "general", "education"},
               expertise=["天赋类型", "决策方式", "能量运作"],
               notes="类型/策略/权威，人生使用说明书"),
    SchoolSpec("mayan", "玛雅历", F_SHIJIE, "🌽", "mayan", {BD}, None,
               {"general", "career", "education"},
               expertise=["天赋原型", "人生使命"],
               notes="卓尔金历日符×音调，天赋原型"),
    SchoolSpec("numerology", "数字命理", F_XIFANG, "🔢", "numerology", {BD}, None,
               {"general", "career", "education"},
               expertise=["性格课题", "流年节奏", "数字组合"],
               notes="生命灵数+个人年循环"),
    SchoolSpec("liuyao", "六爻纳甲", F_BUSHI, "💰", "liuyao", set(), "coin_toss", ALL_Q,
               expertise=["一事一断", "成败吉凶", "应期", "求财失物"],
               notes="铜钱摇卦装纳甲，用神旺衰定成败"),
    SchoolSpec("meihua", "梅花易数", F_BUSHI, "🌸", "meihua", set(), "numbers", ALL_Q,
               expertise=["一事一断", "体用生克", "应期"],
               notes="触机起卦，报数即占"),
    SchoolSpec("qimen", "奇门遁甲", F_SANSHI, "🏯", "qimen", set(), None, ALL_Q,
               expertise=["择时择方", "谋略布局", "出行谈判"],
               notes="三式之首，九宫八门定方略"),
    SchoolSpec("liuren", "大六壬", F_SANSHI, "🐍", "liuren", set(), None, ALL_Q,
               expertise=["事件全程", "人事纠纷", "寻人失物"],
               notes="三式之古，三传断人事"),
    SchoolSpec("taiyi", "太乙神数", F_SANSHI, "🌌", "taiyi", set(), None,
               {"general", "career", "wealth"},
               expertise=["大势环境", "行业周期", "天时国运"],
               notes="三式之尊，专推天时大势"),
    SchoolSpec("tarot", "塔罗牌", F_XIFANG, "🃏", "tarot", set(), "draw_cards", ALL_Q,
               expertise=["处境剖析", "感情建议", "决策参考"],
               notes="78牌象征叙事，牌阵定结构"),
    SchoolSpec("cartomancy", "扑克占卜", F_XIFANG, "♠️", "cartomancy", set(), None,
               {"event", "general", "wealth"},
               expertise=["日常快断", "轻量解惑"],
               notes="52牌快断，花色定域数字定程"),
    SchoolSpec("runes", "卢恩符文", F_XIFANG, "ᚠ", "runes", set(), None,
               {"event", "general", "career"},
               expertise=["行动警示", "方向指引"],
               notes="北欧24符，直接给警示"),
    SchoolSpec("ogham", "欧甘树文", F_SHIJIE, "🌳", "ogham", set(), None,
               {"general", "health"},
               expertise=["心态调适", "过程智慧"],
               notes="凯尔特树文，教导式解读"),
    SchoolSpec("qiuqian", "观音灵签", F_BUSHI, "🎋", "qiuqian", set(), "shake", ALL_Q,
               expertise=["吉凶总断", "分类占断", "心安指引"],
               notes="百签随机，天意拣选"),
    SchoolSpec("cezi", "测字术", F_BUSHI, "✍️", "cezi", set(), "char", ALL_Q,
               expertise=["一事一断", "机锋点拨"],
               notes="一字拆解，当庭演绎"),
    SchoolSpec("bazhai", "八宅风水", F_FENGSHUI, "🏠", "bazhai", {BD, G, "sitting"}, None,
               {"general", "health", "wealth", "event"},
               expertise=["宅命相配", "八方吉凶", "门床灶布局"],
               notes="命卦配宅卦，八方游年定吉凶"),
    SchoolSpec("xuangkong", "玄空飞星", F_FENGSHUI, "🧭", "xuangkong", {"sitting", "build_year"}, None,
               {"general", "wealth", "health", "event"},
               expertise=["宅运格局", "财位文昌", "流年宅运"],
               notes="三元九运飞星，山向定丁财"),
]

# 填充人设
from ..prompts.personas import PERSONAS  # noqa: E402

for s in SCHOOLS:
    s.persona = PERSONAS.get(s.id, s.persona)

SCHOOL_MAP: dict[str, SchoolSpec] = {s.id: s for s in SCHOOLS}


def check_requirements(spec: SchoolSpec, inp: CouncilInput) -> list[str]:
    """返回缺失的必需输入列表。"""
    have: set[str] = set()
    b = inp.birth
    if b.has_date:
        have.add(BD)
    if b.has_time:
        have.add(BT)
    if b.gender:
        have.add(G)
    if b.birthplace or (b.lon is not None and b.lat is not None):
        have.add(BP)
    if inp.name:
        have.add("name")
    if inp.extras.get("char"):
        have.add("char")
    if inp.extras.get("sitting"):
        have.add("sitting")
    if inp.extras.get("build_year"):
        have.add("build_year")
    return sorted(spec.requires - have)


def is_applicable(spec: SchoolSpec, question_type: str) -> bool:
    return spec.applies is None or question_type in spec.applies


def classify_schools(inp: CouncilInput, question_type: str | None = None) -> dict[str, list[dict]]:
    """三档分类（点将依据）。

    recommended：就绪且擅长 → 自动点将默认名单
    optional：就绪但非本题强项 → 用户手动勾选
    unavailable：缺必需输入 → 不启动
    """
    qt = question_type or inp.question_type
    buckets: dict[str, list[dict]] = {"recommended": [], "optional": [], "unavailable": []}
    for s in SCHOOLS:
        missing = check_requirements(s, inp)
        entry = {
            "id": s.id, "name": s.name, "faction": s.faction, "avatar": s.avatar,
            "expertise": s.expertise, "ritual": s.ritual, "notes": s.notes,
            "missing": missing,
        }
        if missing:
            buckets["unavailable"].append(entry)
        elif is_applicable(s, qt):
            buckets["recommended"].append(entry)
        else:
            buckets["optional"].append(entry)
    return buckets


def auto_select(inp: CouncilInput, question_type: str | None = None, limit: int = 0) -> list[str]:
    """自动点将：就绪∩擅长（可选上限）。缺输入的门派绝不自动入选。"""
    qt = question_type or inp.question_type
    ids = [s.id for s in SCHOOLS if not check_requirements(s, inp) and is_applicable(s, qt)]
    if limit and limit > 0:
        ids = ids[:limit]
    return ids


def ritual_schools(school_ids: list[str]) -> list[SchoolSpec]:
    return [SCHOOL_MAP[i] for i in school_ids if SCHOOL_MAP[i].ritual]
