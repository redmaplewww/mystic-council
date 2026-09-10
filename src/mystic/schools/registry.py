"""门派注册表：24 位议席的元数据（阵营/引擎/输入要求/仪式/人设）。"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models import CouncilInput


@dataclass
class SchoolSpec:
    id: str
    name: str
    faction: str          # 阵营（辩论时的天然立场群）
    avatar: str           # 前端头像 emoji
    engine_id: str | None
    requires: set[str]    # 必需输入: birth_date/birth_time/gender/birthplace/name/char/sitting/build_year
    ritual: str | None    # 仪式: coin_toss/draw_cards/numbers/char/shake
    applies: set[str] | None  # 强适用问题类型；None=全类型
    persona: str = ""
    notes: str = ""       # 给前端的门派介绍


ALL_Q = {"career", "wealth", "marriage", "health", "education", "event", "timing", "general"}

F_MINGLI = "命理派"
F_BUSHI = "卜筮派"
F_SANSHI = "三式殿"
F_FENGSHUI = "风水派"
F_XIFANG = "西方玄学"
F_SHIJIE = "世界流派"
F_MODERN = "现代综合派"

BD, BT, G, BP = "birth_date", "birth_time", "gender", "birthplace"

SCHOOLS: list[SchoolSpec] = [
    SchoolSpec("bazi", "八字命理", F_MINGLI, "🏮", "bazi", {BD, G}, None, ALL_Q,
               notes="四柱推命，格局喜用断终身"),
    SchoolSpec("ziwei", "紫微斗数", F_MINGLI, "⭐", "ziwei", {BD, BT, G}, None,
               {"career", "wealth", "marriage", "health", "general", "timing"}, notes="十二宫虚星体系，四化定吉凶"),
    SchoolSpec("chenggu", "称骨算命", F_MINGLI, "⚖️", "chenggu", {BD}, None, ALL_Q,
               notes="袁天罡称骨，一称定轻重"),
    SchoolSpec("heluo", "河洛理数", F_MINGLI, "🌀", "heluo", {BD, BT}, None,
               {"career", "general", "timing"}, notes="干支配数成卦，先后天卦定半生"),
    SchoolSpec("jiuxing", "九星气学", F_SHIJIE, "🧭", "jiuxing", {BD}, None, ALL_Q,
               notes="日本阴阳道九星，年盘定流年方位"),
    SchoolSpec("naming", "姓名学", F_MINGLI, "📛", "naming", {"name"}, None, ALL_Q,
               notes="五格剖象，名者命之符"),
    SchoolSpec("astrology", "西方占星", F_XIFANG, "🪐", "astrology", {BD, BT, BP}, None, ALL_Q,
               notes="本命盘+行运，行星星座宫位相位"),
    SchoolSpec("vedic", "吠陀占星", F_XIFANG, "🕉️", "vedic", {BD, BT, BP}, None, ALL_Q,
               notes="印度Jyotish，月宿与大运时间线"),
    SchoolSpec("humandesign", "人类图", F_MODERN, "🧬", "humandesign", {BD, BT, BP}, None,
               {"career", "general", "education"}, notes="类型/策略/权威，人生使用说明书"),
    SchoolSpec("mayan", "玛雅历", F_SHIJIE, "🌽", "mayan", {BD}, None,
               {"general", "career", "education"}, notes="卓尔金历日符×音调，天赋原型"),
    SchoolSpec("numerology", "数字命理", F_XIFANG, "🔢", "numerology", {BD}, None, ALL_Q,
               notes="生命灵数+个人年循环"),
    SchoolSpec("liuyao", "六爻纳甲", F_BUSHI, "💰", "liuyao", set(), "coin_toss", ALL_Q,
               notes="一事一卦，铜钱摇卦装纳甲"),
    SchoolSpec("meihua", "梅花易数", F_BUSHI, "🌸", "meihua", set(), "numbers", ALL_Q,
               notes="触机起卦，体用生克"),
    SchoolSpec("qimen", "奇门遁甲", F_SANSHI, "🏯", "qimen", set(), None, ALL_Q,
               notes="三式之首，九宫八门择方略"),
    SchoolSpec("liuren", "大六壬", F_SANSHI, "🐍", "liuren", set(), None, ALL_Q,
               notes="三式之古，三传断人事"),
    SchoolSpec("taiyi", "太乙神数", F_SANSHI, "🌌", "taiyi", set(), None,
               {"general", "career", "wealth"}, notes="三式之尊，专推天时大势"),
    SchoolSpec("tarot", "塔罗牌", F_XIFANG, "🃏", "tarot", set(), "draw_cards", ALL_Q,
               notes="78牌象征叙事，牌阵定结构"),
    SchoolSpec("cartomancy", "扑克占卜", F_XIFANG, "♠️", "cartomancy", set(), None, ALL_Q,
               notes="52牌快断，花色定域数字定程"),
    SchoolSpec("runes", "卢恩符文", F_XIFANG, "ᚠ", "runes", set(), None, ALL_Q,
               notes="北欧24符，直接给警示"),
    SchoolSpec("ogham", "欧甘树文", F_SHIJIE, "🌳", "ogham", set(), None, ALL_Q,
               notes="凯尔特树文，教导式解读"),
    SchoolSpec("qiuqian", "观音灵签", F_BUSHI, "🎋", "qiuqian", set(), "shake", ALL_Q,
               notes="百签随机，天意拣选"),
    SchoolSpec("cezi", "测字术", F_BUSHI, "✍️", "cezi", set(), "char", ALL_Q,
               notes="一字拆解，机锋成断"),
    SchoolSpec("bazhai", "八宅风水", F_FENGSHUI, "🏠", "bazhai", {BD, G, "sitting"}, None, ALL_Q,
               notes="命卦配宅卦，八方游年定吉凶"),
    SchoolSpec("xuangkong", "玄空飞星", F_FENGSHUI, "🧭", "xuangkong", {"sitting", "build_year"}, None, ALL_Q,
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


def applicable_schools(inp: CouncilInput, question_type: str | None = None) -> list[SchoolSpec]:
    """按问题类型与输入就绪度排序：适用且就绪 > 适用缺输入 > 弱适用。"""
    qt = question_type or inp.question_type
    ready, partial, weak = [], [], []
    for s in SCHOOLS:
        missing = check_requirements(s, inp)
        entry = (s, missing)
        if s.applies is None or qt in s.applies:
            (ready if not missing else partial).append(entry)
        else:
            (weak if not missing else partial).append(entry)
    ordered = [e for e, _ in ready] + [e for e, _ in partial] + [e for e, _ in weak]
    return ordered


def ritual_schools(school_ids: list[str]) -> list[SchoolSpec]:
    return [SCHOOL_MAP[i] for i in school_ids if SCHOOL_MAP[i].ritual]
