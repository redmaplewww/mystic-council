"""八字命理引擎（lunar_python）：四柱/十神/纳音/大运/五行力量。"""

from __future__ import annotations

from datetime import datetime

from . import register
from .calendar import parse_birth_datetime, ganzhi_bazi, dayun_list, GAN_WUXING, ZHI_WUXING, ZHI, GAN


def _wuxing_count(board: dict) -> dict[str, int]:
    count = {w: 0 for w in "木火土金水"}
    for gz in board["四柱"].values():
        count[GAN_WUXING[gz[0]]] += 1
        count[ZHI_WUXING[gz[1]]] += 1
    return count


@register("bazi")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    dt, t_unknown = parse_birth_datetime(inp)
    board, lunar, ec = ganzhi_bazi(dt)
    dayun = dayun_list(ec, inp.birth.gender, limit=9)

    wx_count = _wuxing_count(board)
    day_master = board["日主五行"]
    strongest = max(wx_count, key=wx_count.get)

    # 当前大运（按周岁近似）
    age = moment.year - dt.year - ((moment.month, moment.day) < (dt.month, dt.day))
    cur_dayun = next((d for d in dayun if d["序"] > 0 and d["起始年龄"] <= age <= d.get("结束年龄", 999)), None)

    return {
        "四柱": board["四柱"],
        "日主": f"{board['日主']}（{day_master}）",
        "出生": f"{dt:%Y-%m-%d %H:%M}" + ("（时辰未知按午时，时柱仅供参考）" if t_unknown else ""),
        "生肖": board["生肖"],
        "农历": board["农历"],
        "十神": board["十神"],
        "地支十神": board["地支十神"],
        "纳音": board["纳音"],
        "五行分布": wx_count,
        "五行最强": f"{strongest}（{wx_count[strongest]}/8）",
        "日主强弱提示": f"日主{day_master}，全局{'偏强' if wx_count[day_master] >= 3 else '偏弱' if wx_count[day_master] <= 1 else '中和'}（以得令得地得势细断）",
        "大运": dayun,
        "当前大运": cur_dayun or "未起运",
        "断法要领": "以日主为中心，看格局（正官/七杀/正财/食神…）、喜用神、刑冲合害与大运流年生克",
    }
