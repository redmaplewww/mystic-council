"""八宅风水引擎：命卦（出生年+性别）× 宅卦（坐向）→ 大游年八方吉凶。

命卦：1900年代男=(100-后两位)%9、女=(后两位-4)%9；2000年代男=(99-后两位)、女=(后两位-3)；
余0作9；得5男作坤、女作艮。年界立春（与九星一致）。
"""

from __future__ import annotations

from datetime import datetime

from . import register, EngineError
from .calendar import parse_birth_datetime, get_lunar

# 24山 → 八卦宫
MOUNTAIN_BAGUA = {}
for mountains, gua in [("壬子癸", "坎"), ("丑艮寅", "艮"), ("甲卯乙", "震"), ("辰巽巳", "巽"),
                       ("丙午丁", "离"), ("未坤申", "坤"), ("庚酉辛", "兑"), ("戌乾亥", "乾")]:
    for m in mountains:
        MOUNTAIN_BAGUA[m] = gua

BAGUA_DIR = {"坎": "北", "艮": "东北", "震": "东", "巽": "东南", "离": "南", "坤": "西南", "兑": "西", "乾": "西北"}
GUA_NUM = {"坎": 1, "坤": 2, "震": 3, "巽": 4, "乾": 6, "兑": 7, "艮": 8, "离": 9}

# 大游年歌：从本卦起，依 坎艮震巽离坤兑 顺布
DAYOUJIAN = {
    "乾": ["六煞", "天医", "五鬼", "祸害", "绝命", "延年", "生气"],
    "坎": ["五鬼", "天医", "生气", "延年", "绝命", "祸害", "六煞"],
    "艮": ["六煞", "绝命", "祸害", "生气", "延年", "天医", "五鬼"],
    "震": ["延年", "生气", "祸害", "绝命", "五鬼", "天医", "六煞"],
    "巽": ["天医", "五鬼", "六煞", "祸害", "生气", "绝命", "延年"],
    "离": ["六煞", "五鬼", "绝命", "延年", "祸害", "生气", "天医"],
    "坤": ["天医", "延年", "绝命", "生气", "祸害", "五鬼", "六煞"],
    "兑": ["生气", "祸害", "延年", "绝命", "六煞", "五鬼", "天医"],
}
TARGET_ORDER = ["坎", "艮", "震", "巽", "离", "坤", "兑", "乾"]  # 后天卦序轮转，映射时剔除本卦

STAR_NATURE = {
    "生气": {"星": "贪狼", "五行": "木", "吉凶": "大吉", "主": "活力、发展、生机"},
    "天医": {"星": "巨门", "五行": "土", "吉凶": "大吉", "主": "健康、贵人、疗愈"},
    "延年": {"星": "武曲", "五行": "金", "吉凶": "大吉", "主": "感情、长寿、稳固"},
    "伏位": {"星": "辅弼", "五行": "木", "吉凶": "小吉", "主": "安定、平稳、守成"},
    "绝命": {"星": "破军", "五行": "金", "吉凶": "大凶", "主": "健康冲击、破败"},
    "五鬼": {"星": "廉贞", "五行": "火", "吉凶": "大凶", "主": "口舌、是非、小人"},
    "六煞": {"星": "文曲", "五行": "水", "吉凶": "中凶", "主": "烂桃花、纠纷、消耗"},
    "祸害": {"星": "禄存", "五行": "土", "吉凶": "小凶", "主": "琐碎是非、财耗"},
}

DONGSI = {"坎": "东四命", "震": "东四命", "巽": "东四命", "离": "东四命",
          "乾": "西四命", "坤": "西四命", "艮": "西四命", "兑": "西四命"}


def ming_gua(year: int, gender: str | None) -> str:
    y2 = year % 100
    male = gender != "female"
    if year >= 2000:
        n = (99 - y2) if male else (y2 - 3)
    else:
        n = (100 - y2) if male else (y2 - 4)
    n %= 9
    if n == 0:
        n = 9
    if n == 5:
        return "坤" if male else "艮"
    for gua, num in GUA_NUM.items():
        if num == n:
            return gua
    raise EngineError(f"命卦计算异常: {year} {gender} -> {n}")


def _effective_year(dt: datetime) -> int:
    lunar = get_lunar(dt)
    try:
        lichun = lunar.getJieQiTable().get("立春")
        if lichun is not None and dt < datetime(lichun.getYear(), lichun.getMonth(), lichun.getDay(),
                                                lichun.getHour(), lichun.getMinute()):
            return dt.year - 1
    except Exception:
        pass
    return dt.year


def _parse_sitting(raw: str) -> tuple[str, str]:
    """从坐向文本提取 24山。支持 '子山午向'、'子'、'坐北朝南'。"""
    raw = raw.strip()
    direction_alias = {"坐北朝南": "子", "坐南朝北": "午", "坐东朝西": "卯", "坐西朝东": "酉",
                       "坐东北朝西南": "艮", "坐西南朝东北": "坤", "坐西北朝东南": "乾",
                       "坐东南朝西北": "巽"}
    if raw in direction_alias:
        return direction_alias[raw], "坎" if raw == "坐北朝南" else MOUNTAIN_BAGUA[direction_alias[raw]]
    for ch in raw:
        if ch in MOUNTAIN_BAGUA:
            return ch, MOUNTAIN_BAGUA[ch]
    raise EngineError(f"无法识别坐向: {raw}（示例：子山午向 / 坐北朝南）")


@register("bazhai")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    sitting_raw = (inp.extras.get("sitting") or "").strip()
    if not sitting_raw:
        raise EngineError("八宅风水需要住宅坐向（如：子山午向 / 坐北朝南），请在 extras.sitting 提供")

    mountain, zhai_gua = _parse_sitting(sitting_raw)

    if not inp.birth.has_date:
        raise EngineError("八宅风水需要出生年份与性别推命卦")
    dt, _ = parse_birth_datetime(inp)
    eff_year = _effective_year(dt)
    mg = ming_gua(eff_year, inp.birth.gender)

    # 大游年：以宅卦翻卦（七星对应除本卦外的七宫，后天卦序轮转）
    stars = {zhai_gua: "伏位"}
    targets = [g for g in TARGET_ORDER if g != zhai_gua]
    for gua, star in zip(targets, DAYOUJIAN[zhai_gua]):
        stars[gua] = star

    directions = []
    for gua, star in stars.items():
        nature = STAR_NATURE[star]
        directions.append({"方位": BAGUA_DIR[gua], "卦": gua, "游年星": star, **nature,
                          "布置": ("宜开门、主卧、灶位（吉方）" if "吉" in nature["吉凶"]
                                   else "宜作卫生间、储物等压制（凶方）")})

    match = "宅命相配" if DONGSI[mg] == DONGSI[zhai_gua] else "宅命不符（东西四命相混）"
    return {
        "坐向": f"{sitting_raw}（{mountain}山，属{zhai_gua}卦，坐{BAGUA_DIR[zhai_gua]}）",
        "命卦": {"卦": mg, "数": GUA_NUM[mg], "归属": DONGSI[mg],
                 "依据": f"{eff_year}年生（立春界），{'男' if inp.birth.gender != 'female' else '女'}命"},
        "宅卦": {"卦": zhai_gua, "归属": DONGSI[zhai_gua]},
        "宅命配合": match,
        "八方游年": directions,
        "断法要领": "门主灶压吉方为要；吉方宜动（门/床/灶），凶方宜静宜压（厕/储）",
    }
