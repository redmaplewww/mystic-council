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
    name_en: str = ""
    faction_en: str = ""
    notes_en: str = ""
    expertise_en: list[str] = field(default_factory=list)


ALL_Q = {"career", "wealth", "marriage", "health", "education", "event", "timing", "general"}

F_MINGLI = "命理派（生辰定命）"
F_BUSHI = "卜筮派（一事一断）"
F_SANSHI = "三式殿（时空气数）"
F_FENGSHUI = "风水派（环境堪舆）"
F_XIFANG = "西方玄学"
F_SHIJIE = "世界流派"
F_MODERN = "现代综合派"

FACTION_ORDER = [F_BUSHI, F_SANSHI, F_MINGLI, F_XIFANG, F_SHIJIE, F_MODERN, F_FENGSHUI]

FACTION_EN = {
    F_MINGLI: "Destiny Analysis (Birth Chart)",
    F_BUSHI: "Divination (One Question, One Reading)",
    F_SANSHI: "Three Styles (Space-Time Arts)",
    F_FENGSHUI: "Feng Shui (Environmental)",
    F_XIFANG: "Western Esotericism",
    F_SHIJIE: "World Traditions",
    F_MODERN: "Modern Synthesis",
}

# 地道英文元数据（非逐字直译）：name / notes / expertise
SCHOOL_EN: dict[str, tuple[str, str, list[str]]] = {
    "bazi": ("Chinese Bazi (Four Pillars)",
             "Four Pillars reading: chart structure, useful elements, and decade luck cycles.",
             ["Career pattern", "Wealth", "Marriage", "Health", "Luck cycles", "Five-element balance"]),
    "ziwei": ("Zi Wei Dou Shu (Purple Star Astrology)",
              "Twelve palaces with the Four Transformations; stars map each life domain.",
              ["Twelve palaces", "Career palace", "Wealth palace", "Spouse palace", "Four Transformations"]),
    "chenggu": ("Chenggu Bone Weight",
                "Yuan Tiangang's bone-weight method: a coarse, whole-life fortune grade.",
                ["Life-grade overview", "Fortune foundation"]),
    "heluo": ("Hetu Luoshu Numerology",
              "Numbers from stems and branches form hexagrams that map half-life trends.",
              ["Early and late hexagram luck", "Half-life trajectory"]),
    "jiuxing": ("Nine Star Ki",
                "Japanese Onmyodo nine-star system for annual luck and favorable directions.",
                ["Annual fortune", "Directional advice"]),
    "naming": ("Chinese Name Analysis",
               "Five-grid name analysis and renaming suggestions; the name as a symbol of destiny.",
               ["Name scoring", "Renaming advice"]),
    "astrology": ("Western Astrology",
                  "Natal chart plus transits: planets, signs, houses, and aspects.",
                  ["Personality baseline", "Career direction", "Relationship patterns", "Transit timing"]),
    "vedic": ("Vedic Astrology (Jyotish)",
              "Sidereal zodiac, lunar mansions, and the Vimshottari dasha timeline.",
              ["Dasha timeline", "Life stages", "Compatibility"]),
    "humandesign": ("Human Design",
                    "Type, strategy, and authority: an operating manual for your energy.",
                    ["Natural gifts", "Decision-making", "Energy mechanics"]),
    "mayan": ("Mayan Calendar",
              "Tzolkin day signs and tones read as archetypal gifts and life purpose.",
              ["Archetypal gifts", "Life purpose"]),
    "numerology": ("Numerology",
                   "Life-path numbers and personal-year cycles.",
                   ["Character lessons", "Annual rhythm", "Number combinations"]),
    "liuyao": ("I Ching Six Lines (Liu Yao)",
               "Coin-toss hexagrams with Na Jia; the useful god's strength decides the outcome.",
               ["One-question readings", "Success or failure", "Timing", "Lost items and money"]),
    "meihua": ("Plum Blossom Divination",
               "Trigger-based hexagrams from numbers; body and use elements reveal the trend.",
               ["One-question readings", "Body-use elements", "Timing"]),
    "qimen": ("Qi Men Dun Jia",
              "Nine palaces and eight gates for timing, direction, negotiation, and strategy.",
              ["Timing and direction", "Strategic layout", "Travel and negotiation"]),
    "liuren": ("Da Liu Ren",
               "Three transmissions read the full arc of a human affair.",
               ["Event arc", "Disputes", "Missing persons and lost items"]),
    "taiyi": ("Tai Yi Shen Shu",
              "The oldest of the Three Styles; reads macro cycles and collective timing.",
              ["Macro environment", "Industry cycles", "Heavenly timing"]),
    "tarot": ("Tarot (78-Card Arcana)",
              "Seventy-eight card narratives; spreads reveal the structure of a situation.",
              ["Situational insight", "Relationship advice", "Decision support"]),
    "cartomancy": ("Cartomancy (Playing Cards)",
                   "Fast 52-card readings; suits set the domain and numbers set the pace.",
                   ["Quick daily readings", "Light guidance"]),
    "runes": ("Nordic Runes",
              "Twenty-four runes offering direct warnings and direction.",
              ["Action warnings", "Directional guidance"]),
    "ogham": ("Ogham Tree Alphabet",
              "Celtic tree lore with teaching-style guidance for mindset and process.",
              ["Mindset adjustment", "Process wisdom"]),
    "qiuqian": ("Guanyin Oracle Lots",
                "One hundred lots drawn at random for general fortune and peace of mind.",
                ["General fortune", "Categorized readings", "Reassurance"]),
    "cezi": ("Character Divination (Ce Zi)",
             "One written character parsed on the spot for a single question.",
             ["One-question readings", "Sharp insight"]),
    "bazhai": ("Eight Mansions Feng Shui",
               "Life-trigram and house-trigram match; eight-direction annual fortunes.",
               ["House-person match", "Eight-direction luck", "Door, bed, and stove layout"]),
    "xuangkong": ("Xuan Kong Flying Stars",
                  "Three-epoch nine-period flying stars; mountain and facing determine wealth and offspring.",
                  ["House luck structure", "Wealth and study sectors", "Annual flying stars"]),
}

PRESET_SPECS: dict[str, dict] = {
    "quick3": {
        "schools": ["bazi", "tarot", "astrology"],
        "fallback": ["tarot", "liuyao", "runes", "meihua", "cartomancy", "qiuqian", "cezi", "ogham"],
        "label_zh": "三席极速试评", "label_en": "Quick 3-Oracle Reading",
        "desc_zh": "东方命理 + 西方占星 + 卜筮，一分钟看见三种视角。",
        "desc_en": "One Eastern chart, one Western chart, one divination draw — three angles in a minute.",
    },
    "global6": {
        "schools": ["astrology", "tarot", "bazi", "humandesign", "numerology", "runes"],
        "fallback": ["liuyao", "meihua", "cartomancy", "qiuqian", "cezi", "ogham"],
        "label_zh": "欧美 6 席精华", "label_en": "Global 6-Oracle Council",
        "desc_zh": "面向海外视角的六席精华组合，缺生辰自动由就绪卜筮补位。",
        "desc_en": "Six seats tuned for a global audience; ready divination schools fill any gaps.",
    },
    "zh6": {
        "schools": ["bazi", "ziwei", "liuyao", "meihua", "astrology", "tarot"],
        "fallback": ["liuyao", "meihua", "qiuqian", "cezi", "tarot", "runes", "numerology", "jiuxing"],
        "label_zh": "中文 6 席精华", "label_en": "Chinese 6-Oracle Council",
        "desc_zh": "中文命理与卜筮的核心六席，兼顾命盘与一事一断。",
        "desc_en": "The core six Chinese destiny and divination seats, balancing charts and one-question casts.",
    },
}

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
    name_en, notes_en, expertise_en = SCHOOL_EN.get(
        s.id, (s.id.replace("_", " ").title(), "", []))
    s.name_en = name_en
    s.notes_en = notes_en
    s.expertise_en = expertise_en
    s.faction_en = FACTION_EN.get(s.faction, s.faction)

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


def classify_schools(inp: CouncilInput, question_type: str | None = None,
                     locale: str | None = None) -> dict[str, list[dict]]:
    """三档分类（点将依据）。

    recommended：就绪且擅长 → 自动点将默认名单
    optional：就绪但非本题强项 → 用户手动勾选
    unavailable：缺必需输入 → 不启动

    locale="en" 时同时返回 display_* 英文字段；中文旧字段保持不变。
    """
    qt = question_type or inp.question_type
    loc = locale or getattr(inp, "locale", "zh") or "zh"
    en = loc == "en"
    buckets: dict[str, list[dict]] = {"recommended": [], "optional": [], "unavailable": []}
    for s in SCHOOLS:
        missing = check_requirements(s, inp)
        entry = {
            "id": s.id, "name": s.name, "faction": s.faction, "avatar": s.avatar,
            "expertise": s.expertise, "ritual": s.ritual, "notes": s.notes,
            "missing": missing,
            "name_en": s.name_en, "faction_en": s.faction_en,
            "notes_en": s.notes_en, "expertise_en": s.expertise_en,
            "display_name": s.name_en if en else s.name,
            "display_faction": s.faction_en if en else s.faction,
            "display_notes": s.notes_en if en else s.notes,
            "display_expertise": s.expertise_en if en else s.expertise,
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


def select_preset(inp: CouncilInput, preset: str, locale: str = "zh") -> list[str]:
    """产品预设点将：quick3 / global6 / zh6 / all。

    先按优先级取目标门派，过滤掉缺必需输入者，再由就绪门派补位至目标席数。
    返回的每个 id 都保证 ``check_requirements`` 为空。
    """
    key = (preset or "all").strip().lower()
    if key in ("", "all"):
        return auto_select(inp)

    spec = PRESET_SPECS.get(key)
    if spec is None:
        raise ValueError(f"未知预设: {preset}")

    available = [s.id for s in SCHOOLS if not check_requirements(s, inp)]
    available_set = set(available)
    target = len(spec["schools"])
    picked: list[str] = []
    for sid in spec["schools"]:
        if sid in available_set and sid not in picked:
            picked.append(sid)
    for pool in (spec["fallback"], available):
        if len(picked) >= target:
            break
        for sid in pool:
            if len(picked) >= target:
                break
            if sid in available_set and sid not in picked:
                picked.append(sid)
    return picked[:target]


def preset_catalog() -> list[dict]:
    """前端 / 测试可直接读取的预设目录（静态定义，不含运行时补位）。"""
    items = [
        {
            "id": key,
            "label": spec["label_zh"],
            "label_zh": spec["label_zh"],
            "label_en": spec["label_en"],
            "description_zh": spec["desc_zh"],
            "description_en": spec["desc_en"],
            "school_ids": list(spec["schools"]),
            "size": len(spec["schools"]),
        }
        for key, spec in PRESET_SPECS.items()
    ]
    items.append({
        "id": "all", "label": "全量就绪门派", "label_zh": "全量就绪门派",
        "label_en": "All Ready Schools",
        "description_zh": "沿用自动点将：输入就绪且擅长此题的全部门派。",
        "description_en": "Every school whose inputs are ready and whose expertise fits the question.",
        "school_ids": [], "size": 0,
    })
    return items


def ritual_schools(school_ids: list[str]) -> list[SchoolSpec]:
    return [SCHOOL_MAP[i] for i in school_ids if SCHOOL_MAP[i].ritual]
