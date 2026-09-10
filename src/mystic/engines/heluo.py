"""河洛理数引擎：八字干支换数 → 天数地数 → 先天卦/元堂/后天卦。

元堂定法（从初爻起，阳爻配阳时、阴爻配阴时，数至生时）。
爻运分段从简（标注简化），卦爻断语交由 LLM 依《河洛理数》体例解读。
"""

from __future__ import annotations

from datetime import datetime

from . import register, EngineError
from .calendar import parse_birth_datetime, ganzhi_datetime_parts, GAN, ZHI
from .common import XIANTIAN_NAME, hexagram_name, TRIGRAM_LINES, trigram_from_lines

GAN_NUM = {"甲": 9, "乙": 8, "丙": 7, "丁": 6, "戊": 5, "己": 9, "庚": 8, "辛": 7, "壬": 6, "癸": 5}
ZHI_NUM = {"子": 9, "丑": 8, "寅": 7, "卯": 6, "辰": 5, "巳": 4,
           "午": 9, "未": 8, "申": 7, "酉": 6, "戌": 5, "亥": 4}

YANG_SHI = ["子", "寅", "辰", "午", "申", "戌"]
YIN_SHI = ["丑", "卯", "巳", "未", "酉", "亥"]


def _adjust_tian(n: int) -> int:
    if n < 25:
        return 25
    if n <= 25:
        return 25
    if n < 30:
        return n - 25
    if n == 30:
        return 30
    return n - 30


def _adjust_di(n: int) -> int:
    return 30 if n <= 30 else n - 30


def _mod8(n: int) -> int:
    r = n % 8
    return 8 if r == 0 else r


@register("heluo")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    dt, t_unknown = parse_birth_datetime(inp)
    parts = ganzhi_datetime_parts(dt)
    bazi = [c for c in parts["年干支"] + parts["月干支"] + parts["日干支"] + parts["时干支"]]

    nums = []
    for c in bazi:
        nums.append(GAN_NUM[c] if c in GAN_NUM else ZHI_NUM[c])
    tian_raw = sum(n for n in nums if n % 2 == 1)
    di_raw = sum(n for n in nums if n % 2 == 0)
    tian, di = _adjust_tian(tian_raw), _adjust_di(di_raw)

    up_num, low_num = _mod8(tian), _mod8(di)
    upper, lower = XIANTIAN_NAME[up_num], XIANTIAN_NAME[low_num]
    xiantian = hexagram_name(upper, lower)
    lines = list(TRIGRAM_LINES[lower]) + list(TRIGRAM_LINES[upper])

    # 元堂：阳爻数阳时、阴爻数阴时，数至生时
    shi_chen = parts["时辰"]
    yang_i = yin_i = 0
    yuantang = None
    for i, line in enumerate(lines):
        if line == 1:
            if YANG_SHI[yang_i % 6] == shi_chen:
                yuantang = i + 1
                break
            yang_i += 1
        else:
            if YIN_SHI[yin_i % 6] == shi_chen:
                yuantang = i + 1
                break
            yin_i += 1
    if yuantang is None:  # 生时未落在爻上（时辰未知等），取上爻
        yuantang = 6

    houtian_lines = list(lines)
    houtian_lines[yuantang - 1] = 1 - houtian_lines[yuantang - 1]
    h_lo = trigram_from_lines(tuple(houtian_lines[0:3]))
    h_up = trigram_from_lines(tuple(houtian_lines[3:6]))
    houtian = hexagram_name(h_up, h_lo)

    return {
        "八字": " ".join([parts["年干支"], parts["月干支"], parts["日干支"], parts["时干支"]]),
        "干支配数": " ".join(f"{c}{n}" for c, n in zip(bazi, nums)),
        "天数": f"阳数和 {tian_raw} → 取 {tian}",
        "地数": f"阴数和 {di_raw} → 取 {di}",
        "先天卦": {"卦名": xiantian, "构成": f"上{upper}下{lower}", "管限": "先天卦主前半生"},
        "元堂": f"第{yuantang}爻（依生时{'午时近似' if t_unknown else shi_chen}所落之爻）",
        "后天卦": {"卦名": houtian, "构成": f"上{h_up}下{h_lo}", "管限": "元堂变后主后半生"},
        "说明": "爻运分段（元堂前后诸爻行年）从简；卦爻断语依《河洛理数》三百八十四爻体例解读",
    }
