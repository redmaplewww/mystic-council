"""梅花易数引擎：数字/时间起卦 → 本卦/互卦/变卦 + 体用五行。"""

from __future__ import annotations

from datetime import datetime

from . import register, EngineError, rng_for
from .calendar import ganzhi_datetime_parts, ZHI
from .common import (
    XIANTIAN_NAME, BAGUA_WUXING, hexagram_name, hexagram_lines, change_line,
    lines_to_upper_lower, shengke, BAGUA_XIANG,
)


def _gua_from_num(n: int) -> str:
    n = n % 8
    if n == 0:
        n = 8
    return XIANTIAN_NAME[n]


@register("meihua")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    """起卦优先级：用户报的两个数字（ritual）> 当前时间起卦。

    数字起卦：第一数除8余为上卦，第二数除8余为下卦，两数之和(可加时辰)除6余为动爻。
    时间起卦：年支数+农历月+农历日 之和：除8余上卦；(和+时辰数)除8余下卦；总和除6余动爻。
    """
    method = ""
    if ritual and ritual.get("numbers"):
        try:
            n1, n2 = (int(x) for x in str(ritual["numbers"]).replace("，", ",").split(",")[:2])
            method = f"数字起卦（{n1}、{n2}）"
        except Exception as e:
            raise EngineError(f"梅花易数数字输入无效: {e}")
        upper = _gua_from_num(n1)
        lower = _gua_from_num(n2)
        parts = ganzhi_datetime_parts(moment)
        shi_idx = ZHI.index(parts["时辰"]) + 1
        dong = (n1 + n2 + shi_idx) % 6 or 6
    else:
        parts = ganzhi_datetime_parts(moment)
        nian = ZHI.index(parts["年干支"][1]) + 1
        yue = parts["农历月"]
        ri = parts["农历日"]
        shi = ZHI.index(parts["时辰"]) + 1
        upper = _gua_from_num(nian + yue + ri)
        lower = _gua_from_num(nian + yue + ri + shi)
        dong = (nian + yue + ri + shi) % 6 or 6
        method = f"时间起卦（{parts['年干支']}年 {parts['农历月']}月{parts['农历日']}日{parts['时辰']}时）"

    ben_name = hexagram_name(upper, lower)
    lines = hexagram_lines(upper, lower)
    # 互卦：2,3,4爻为下互卦，3,4,5爻为上互卦
    hu_lower = (lines[1], lines[2], lines[3])
    hu_upper = (lines[2], lines[3], lines[4])
    from .common import trigram_from_lines
    hu_up, hu_lo = trigram_from_lines(hu_upper), trigram_from_lines(hu_lower)
    hu_name = hexagram_name(hu_up, hu_lo)
    # 变卦
    bian_lines = change_line(lines, dong)
    bian_up, bian_lo = lines_to_upper_lower(bian_lines)
    bian_name = hexagram_name(bian_up, bian_lo)

    # 体用：动爻所在之卦为"用"，无动之卦为"体"
    dong_in_upper = dong > 3
    yong_gua, ti_gua = (upper, lower) if dong_in_upper else (lower, upper)
    ti_wx, yong_wx = BAGUA_WUXING[ti_gua], BAGUA_WUXING[yong_gua]
    rel = shengke(yong_wx, ti_wx)
    if rel == "生":
        judge = "用生体——外境滋助本体，吉象，事易成"
    elif rel == "克":
        judge = "用克体——外境压迫本体，凶象，事多阻"
    elif rel == "比和":
        judge = "体用比和——内外相应，吉而稳"
    else:
        judge = "体克用——本体制服外境，吉中有劳，事可成而费力"

    return {
        "起卦方式": method,
        "本卦": ben_name, "本卦构成": f"上{upper}下{lower}",
        "互卦": hu_name, "变卦": bian_name,
        "动爻": f"第{dong}爻",
        "体卦": f"{ti_gua}（五行{ti_wx}）", "用卦": f"{yong_gua}（五行{yong_wx}）",
        "体用关系": judge,
        "卦象提示": {
            "本卦象": BAGUA_XIANG.get(upper, "") + " / " + BAGUA_XIANG.get(lower, ""),
            "断卦要领": "体用生克定吉凶，互卦观过程，变卦看结局，卦数定应期",
        },
    }
