"""玛雅历（Tzolkin 卓尔金历）引擎：出生日 → 日符+音调。

采用传统制（危地马拉高地 K'iche' 传统），非 Dreamspell/银河签名体系。
"""

from __future__ import annotations

from datetime import datetime

from . import register, EngineError
from .calendar import parse_birth_datetime

DAY_SIGNS = [
    ("Imix", "鳄鱼/红龙", "开创孕育、原始力量"),
    ("Ik'", "风/白风", "沟通灵性、传播"),
    ("Ak'bal", "夜/蓝夜", "梦境直觉、丰盛内蕴"),
    ("K'an", "种子/黄种子", "生长播种、目标感"),
    ("Chikwan", "蛇/红蛇", "蜕变生存力、身体智慧"),
    ("Kimi", "死者/白世界桥", "放下过渡、结界"),
    ("Manik'", "鹿/蓝手", "疗愈实现、手工"),
    ("Lamat", "星/黄星星", "优雅艺术、和谐"),
    ("Muluk", "水/红月", "流动净化、情感"),
    ("Ok", "狗/白狗", "忠诚爱、心灵伴侣"),
    ("Chuwen", "猴/蓝猴", "游戏创造、轻盈"),
    ("Eb'", "路/黄人", "自由意志、人道"),
    ("B'en", "芦苇/红天行者", "探索空间、无畏"),
    ("Ix", "美洲豹/白巫师", "魔法时序、心识力量"),
    ("Men", "鹰/蓝鹰", "全局视野、洞察"),
    ("K'ib'", "秃鹫/黄战士", "质疑权威、胆识"),
    ("Kab'an", "地震/红地球", "导航同步、进化"),
    ("Etz'nab'", "燧石/白镜子", "反思真理、刀刃分辨"),
    ("Kawak", "风暴/蓝风暴", "催化变革、能量转换"),
    ("Ajaw", "太阳/黄太阳", "启蒙圆满、普照"),
]

TONES = {
    1: "统一与发起（磁力）",
    2: "两极与挑战（月亮）",
    3: "流动与服务（电力的）",
    4: "定义与形式（自我存在的）",
    5: "赋能与光芒（超频的）",
    6: "平衡与组织（韵律的）",
    7: "共鸣与调和（共振的）",
    8: "和谐与整合（银河的）",
    9: "意图与完成（太阳的）",
    10: "显现与完美（行星的）",
    11: "解散与释放（光谱的）",
    12: "理解与奉献（水晶的）",
    13: "超越与永恒（宇宙的）",
}


@register("mayan")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    dt, _ = parse_birth_datetime(inp)
    try:
        from convertdate import gregorian, mayan
    except ImportError as e:
        raise EngineError(f"convertdate 不可用: {e}")

    jd = int(gregorian.to_jd(dt.year, dt.month, dt.day))
    num, sign = mayan.to_tzolkin(jd)
    zh = next((c for c in DAY_SIGNS if c[0] == sign), (sign, sign, ""))
    try:
        haab_num, haab_month = mayan.to_haab(jd)
    except Exception:
        haab_num, haab_month = None, None

    return {
        "公历生日": f"{dt.year}-{dt.month:02d}-{dt.day:02d}",
        "体系": "传统 Tzolkin（260日圣历=20日符×13音调）；非 Dreamspell 银河历",
        "生日Kin": f"音调{num} · {zh[1]}（{sign}）",
        "音调含义": TONES.get(num, ""),
        "日符含义": zh[2],
        "Haab历": f"{haab_num} {haab_month}" if haab_num is not None else "未计算",
        "断语方向": "以日符（天赋原型）×音调（作用方式）合成性格与使命叙事",
    }
