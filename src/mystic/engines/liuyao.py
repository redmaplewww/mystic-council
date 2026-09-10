"""六爻纳甲引擎（京房易/火珠林法）：铜钱摇卦 → 装卦（八宫/纳甲/世应/六亲/六神）。

起卦：三枚铜钱掷六次。每掷：3背=老阳(9,动)、0背=老阴(6,动)、1背=少阳(7)、2背=少阴(8)。
随机源：用户仪式数据（每掷背面数）优先，否则由审计 seed 派生。
"""

from __future__ import annotations

from datetime import datetime

from . import register, EngineError, rng_for
from .calendar import ganzhi_datetime_parts, ZHI_WUXING, WUXING_SHENG, WUXING_KE
from .common import hexagram_name

# 八宫首卦（本宫卦）
PALACE_TRIGRAMS = ["乾", "兑", "离", "震", "巽", "坎", "艮", "坤"]
PALACE_WUXING = {"乾": "金", "兑": "金", "离": "火", "震": "木", "巽": "木", "坎": "水", "艮": "土", "坤": "土"}

# 纳甲：每宫 (内卦干, 内卦三支, 外卦干, 外卦三支)
NAJIA = {
    "乾": ("甲", ["子", "寅", "辰"], "壬", ["午", "申", "戌"]),
    "坎": ("戊", ["寅", "辰", "午"], "戊", ["申", "戌", "子"]),
    "艮": ("丙", ["辰", "午", "申"], "丙", ["戌", "子", "寅"]),
    "震": ("庚", ["子", "寅", "辰"], "庚", ["午", "申", "戌"]),
    "巽": ("辛", ["丑", "亥", "酉"], "辛", ["未", "巳", "卯"]),
    "离": ("己", ["卯", "丑", "亥"], "己", ["酉", "未", "巳"]),
    "坤": ("乙", ["未", "巳", "卯"], "癸", ["丑", "亥", "酉"]),
    "兑": ("丁", ["巳", "卯", "丑"], "丁", ["亥", "酉", "未"]),
}

# 世爻位置：宫内第1~8卦（本宫/一世~五世/游魂/归魂）
SHI_POS = [6, 1, 2, 3, 4, 5, 4, 3]
GUA_NAMES_IN_PALACE = ["本宫卦", "一世卦", "二世卦", "三世卦", "四世卦", "五世卦", "游魂卦", "归魂卦"]

SIX_GODS = ["青龙", "朱雀", "勾陈", "螣蛇", "白虎", "玄武"]
GOD_START = {"甲": 0, "乙": 0, "丙": 1, "丁": 1, "戊": 2, "己": 3, "庚": 4, "辛": 4, "壬": 5, "癸": 5}

YAO_NAMES = ["初爻", "二爻", "三爻", "四爻", "五爻", "上爻"]

# 用神速查（按问题类型）
YONGSHEN = {
    "career": ("官鬼", "功名职位以官鬼为用神，兼看世爻旺衰"),
    "wealth": ("妻财", "求财以妻财为用神，看财爻旺衰与动象"),
    "marriage": ("妻财/官鬼", "男占姻缘以妻财为用神，女占以官鬼为用神，兼看应爻"),
    "health": ("官鬼", "疾病以官鬼为病、世爻为己，看官鬼旺衰与医药（子孙）动静"),
    "education": ("父母", "考试文书以父母为用神，官鬼为名次，兼看世爻"),
    "event": ("世爻", "一事一断以世爻为用神，应爻为对方，看动变生克"),
    "timing": ("世爻", "问应期以用神旺衰与动爻应期为准"),
    "general": ("世爻", "综合以世爻为用神，观六亲格局"),
}


def _lines_of(trigram: str) -> tuple[int, int, int]:
    from .common import TRIGRAM_LINES
    return TRIGRAM_LINES[trigram]


def palace_of(upper: str, lower: str) -> tuple[str, int]:
    """识别六爻卦属何宫第几卦。返回 (宫卦, 宫内序号1-8)。"""
    lines = list(_lines_of(lower)) + list(_lines_of(upper))
    for palace in PALACE_TRIGRAMS:
        base = list(_lines_of(palace)) * 2
        for idx in range(8):
            if idx <= 5:
                flips = set(range(1, idx + 1))
            elif idx == 6:  # 游魂
                flips = {1, 2, 3, 5}
            else:  # 归魂
                flips = {5}
            candidate = base[:]
            for f in flips:
                candidate[f - 1] = 1 - candidate[f - 1]
            if candidate == lines:
                return palace, idx + 1
    raise EngineError(f"卦宫识别失败: 上{upper}下{lower}")


def six_relatives(palace_wx: str, branch: str) -> str:
    """六亲：以卦宫五行为'我'，按爻支五行定亲。"""
    b_wx = ZHI_WUXING[branch]
    if b_wx == palace_wx:
        return "兄弟"
    if WUXING_SHENG.get(palace_wx) == b_wx:
        return "子孙"
    if WUXING_SHENG.get(b_wx) == palace_wx:
        return "父母"
    if WUXING_KE.get(palace_wx) == b_wx:
        return "妻财"
    if WUXING_KE.get(b_wx) == palace_wx:
        return "官鬼"
    return "兄弟"


def toss_from_ritual(ritual: dict | None, seed: str) -> list[int]:
    """六次掷钱 → 六个值(6/7/8/9)。仪式数据为每掷背面数(0-3)。"""
    if ritual and ritual.get("tosses"):
        try:
            backs = [int(x) for x in ritual["tosses"]]
            if len(backs) != 6 or any(b not in (0, 1, 2, 3) for b in backs):
                raise ValueError
            return [{3: 9, 2: 8, 1: 7, 0: 6}[b] for b in backs]
        except Exception as e:
            raise EngineError(f"摇卦数据无效: {e}")
    rng = rng_for(seed, "liuyao")
    return [{3: 9, 2: 8, 1: 7, 0: 6}[rng.randint(0, 3)] for _ in range(6)]


@register("liuyao")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    values = toss_from_ritual(ritual, seed)  # 自下而上 6 值
    lines = [1 if v in (7, 9) else 0 for v in values]
    moving = [i + 1 for i, v in enumerate(values) if v in (6, 9)]

    from .common import trigram_from_lines, change_line, lines_to_upper_lower
    lower = trigram_from_lines(tuple(lines[0:3]))
    upper = trigram_from_lines(tuple(lines[3:6]))
    ben_name = hexagram_name(upper, lower)

    palace, gua_idx = palace_of(upper, lower)
    pal_wx = PALACE_WUXING[palace]
    shi, ying = SHI_POS[gua_idx - 1], (SHI_POS[gua_idx - 1] + 3 - 1) % 6 + 1

    # 装卦
    stem_in, branches_in, stem_out, branches_out = NAJIA[palace]
    yaos = []
    god_start = GOD_START[moment_day_gan(moment)]
    for i in range(6):
        if i < 3:
            ganzhi = stem_in + branches_in[i]
        else:
            ganzhi = stem_out + branches_out[i - 3]
        yaos.append({
            "爻位": YAO_NAMES[i],
            "阴阳": "阳" if lines[i] else "阴",
            "动静": "动" if (i + 1) in moving else "静",
            "纳甲": ganzhi,
            "六亲": six_relatives(pal_wx, ganzhi[1]),
            "六神": SIX_GODS[(god_start + i) % 6],
            "世应": "世" if (i + 1) == shi else ("应" if (i + 1) == ying else ""),
        })

    # 变卦
    bian_name, bian_palace = "", ""
    if moving:
        bian_lines = list(lines)
        for m in moving:
            bian_lines[m - 1] = 1 - bian_lines[m - 1]
        b_up, b_lo = lines_to_upper_lower(bian_lines)
        bian_name = hexagram_name(b_up, b_lo)
        try:
            bian_palace, _ = palace_of(b_up, b_lo)
        except EngineError:
            bian_palace = ""

    parts = ganzhi_datetime_parts(moment)
    yongshen, yong_note = YONGSHEN.get(inp.question_type, YONGSHEN["general"])

    # 用神爻找出来
    if yongshen.startswith("世爻"):
        yong_yaos = [y for y in yaos if y["世应"] == "世"]
    else:
        key = yongshen.split("/")[0]
        yong_yaos = [y for y in yaos if y["六亲"] == key]

    return {
        "起卦": {
            "方式": "用户摇卦" if (ritual and ritual.get("tosses")) else "审计随机源摇卦（seed 已留档）",
            "六掷": ["老阴" if v == 6 else "少阳" if v == 7 else "少阴" if v == 8 else "老阳" for v in values],
        },
        "本卦": {"卦名": ben_name, "构成": f"上{upper}下{lower}", "卦宫": f"{palace}宫（{pal_wx}）", "宫内": GUA_NAMES_IN_PALACE[gua_idx - 1]},
        "变卦": {"卦名": bian_name, "卦宫": f"{bian_palace}宫" if bian_palace else "—"} if bian_name else "无动爻，不用变卦",
        "动爻": [f"第{m}爻" for m in moving] or "无",
        "六爻明细": yaos,
        "世应": {"世爻": f"第{shi}爻", "应爻": f"第{ying}爻"},
        "占时干支": f"{parts['年干支']}年 {parts['月干支']}月 {parts['日干支']}日 {parts['时干支']}时",
        "月建": parts["月干支"][1], "日辰": parts["日干支"],
        "用神": {"取用": yongshen, "说明": yong_note,
                 "用神爻": [f"{y['爻位']}（{y['纳甲']}，{y['六亲']}，{y['动静']}）" for y in yong_yaos] or "卦中不见，需查伏神"},
        "断卦要领": "用神旺衰看日辰月建生克；动爻生克冲合看事态变化；世应关系看人我；应期多取用神旺衰之期",
    }


def moment_day_gan(moment: datetime) -> str:
    return ganzhi_datetime_parts(moment)["日干支"][0]
