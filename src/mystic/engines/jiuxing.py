"""九星气学引擎（日本阴阳道直系）：本命星 + 年盘九星。

核心规则：出生年数字逐位相加至一位数 d，本命星 = 11 - d（若为 10 作 1）；
年界为立春（约 2月4日），立春前出生用上一年。
"""

from __future__ import annotations

from datetime import datetime

from . import register, EngineError
from .calendar import parse_birth_datetime, get_lunar

NINE_STARS = {
    1: {"名": "一白水星", "五行": "水", "性格": "柔韧智慧、人缘佳、易受环境影响"},
    2: {"名": "二黒土星", "五行": "土", "性格": "稳重踏实、顾家、偶显固执"},
    3: {"名": "三碧木星", "五行": "木", "性格": "进取冲动、行动力强、易生口舌"},
    4: {"名": "四緑木星", "五行": "木", "性格": "温和文雅、人脉广、决断稍弱"},
    5: {"名": "五黄土星", "五行": "土", "性格": "强势中心、领导力、大起大落"},
    6: {"名": "六白金星", "五行": "金", "性格": "刚毅自尊、责任感、重名誉"},
    7: {"名": "七赤金星", "五行": "金", "性格": "敏锐交际、娱乐心、口才佳"},
    8: {"名": "八白土星", "五行": "土", "性格": "务实储蓄、耐力强、渐进发达"},
    9: {"名": "九紫火星", "五行": "火", "性格": "聪慧明朗、表现欲、运程明快"},
}

WUXING_SHENG = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
WUXING_KE = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}


def birth_star(year: int) -> int:
    d = year
    while d > 9:
        d = sum(int(x) for x in str(d))
    star = 11 - d
    if star == 10:
        star = 1
    return star


def effective_year(dt: datetime) -> int:
    """立春界：立春前属上一年。用 lunar_python 判定当年立春时刻。"""
    lunar = get_lunar(dt)
    try:
        lichun = lunar.getJieQiTable().get("立春")
        if lichun is not None:
            lichun_dt = datetime(
                lichun.getYear(), lichun.getMonth(), lichun.getDay(),
                lichun.getHour(), lichun.getMinute(),
            )
            if dt < lichun_dt:
                return dt.year - 1
    except Exception:
        pass
    return dt.year


@register("jiuxing")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    dt, _ = parse_birth_datetime(inp)
    eff_year = effective_year(dt)
    star = birth_star(eff_year)
    cur_year_star = birth_star(moment.year)

    me = NINE_STARS[star]
    cur = NINE_STARS[cur_year_star]
    # 年盘与本命星的生克关系（简化方位断法）
    me_wx, cur_wx = me["五行"], cur["五行"]
    if WUXING_SHENG.get(cur_wx) == me_wx:
        year_rel = f"{moment.year}年（{cur['名']}当值）生扶本命星——流年得助，顺中取进"
    elif WUXING_KE.get(cur_wx) == me_wx:
        year_rel = f"{moment.year}年（{cur['名']}当值）克犯本命星——流年受制，宜守不宜攻"
    elif WUXING_SHENG.get(me_wx) == cur_wx:
        year_rel = f"{moment.year}年（{cur['名']}当值）泄本命星——付出耗力之年，防劳而少功"
    elif WUXING_KE.get(me_wx) == cur_wx:
        year_rel = f"{moment.year}年（{cur['名']}当值）被本命星所克——可胜但费力，主动出击可取"
    else:
        year_rel = f"{moment.year}年（{cur['名']}当值）与本命星比和——平稳之年，宜积蓄"

    return {
        "出生年": f"{dt.year}（有效气学年 {eff_year}，立春界）",
        "本命星": {"星": me["名"], "五行": me_wx, "性格": me["性格"]},
        "当年年盘": {"入中星": cur["名"], "五行": cur_wx},
        "流年关系": year_rel,
        "说明": "年界依立春（与八字一致）；月命星/日命星从略，以年命星为主断",
    }
