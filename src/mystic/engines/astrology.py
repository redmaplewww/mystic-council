"""西方占星引擎（kerykeion 本命盘 + pyswisseph 行运）：

本命：十大行星星座宫位 + 上升/天顶 + 相位。
行运：当前时刻行运星与本命点的相位（容许度3°）。
"""

from __future__ import annotations

from datetime import datetime

from . import register, EngineError
from .calendar import parse_birth_datetime, resolve_coords

SIGN_CN = {"Ari": "白羊", "Tau": "金牛", "Gem": "双子", "Can": "巨蟹", "Leo": "狮子", "Vir": "处女",
           "Lib": "天秤", "Sco": "天蝎", "Sag": "射手", "Cap": "摩羯", "Aqu": "水瓶", "Pis": "双鱼"}
SIGN_FULL = {"Aries": "白羊", "Taurus": "金牛", "Gemini": "双子", "Cancer": "巨蟹", "Leo": "狮子",
             "Virgo": "处女", "Libra": "天秤", "Scorpio": "天蝎", "Sagittarius": "射手",
             "Capricorn": "摩羯", "Aquarius": "水瓶", "Pisces": "双鱼"}
BODIES = ["sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune", "pluto"]
BODY_CN = {"sun": "太阳", "moon": "月亮", "mercury": "水星", "venus": "金星", "mars": "火星",
           "jupiter": "木星", "saturn": "土星", "uranus": "天王星", "neptune": "海王星", "pluto": "冥王星",
           "ascendant": "上升", "medium_coeli": "天顶"}
ASPECT_CN = {"conjunction": "合相", "sextile": "六分", "square": "四分", "trine": "三分", "opposition": "对分"}
ASPECTS_DEFS = [("合相", 0, 8), ("六分", 60, 4), ("四分", 90, 6), ("三分", 120, 6), ("对分", 180, 8)]


def _sign_cn(sign: str | None) -> str:
    if not sign:
        return "?"
    return SIGN_FULL.get(sign) or SIGN_CN.get(sign) or sign


def _fmt_point(p) -> str:
    """格式化星盘点位（兼容对象与 dict）。"""
    if p is None:
        return "—"
    if isinstance(p, dict):
        sign = _sign_cn(p.get("sign"))
        pos = p.get("position", 0) or 0
        house = str(p.get("house") or "").replace("_House", "").replace("House", "") or None
        ret = "逆" if p.get("retrograde") else ""
        return f"{sign} {pos:.1f}°{ret}" + (f"（{house}宫）" if house else "")
    sign = _sign_cn(getattr(p, "sign", None))
    pos = getattr(p, "position", 0)
    house = getattr(p, "house", None)
    ret = "逆" if getattr(p, "retrograde", False) else ""
    return f"{sign} {pos:.1f}°{ret}" + (f"（{house}宫）" if house else "")


@register("astrology")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    dt, t_unknown = parse_birth_datetime(inp)
    coords = resolve_coords(inp.birth.birthplace, inp.birth.lon, inp.birth.lat)
    if not coords:
        raise EngineError("西方占星需要出生地（城市或经纬度）")
    lon, lat = coords

    from kerykeion import AstrologicalSubject, NatalAspects

    tz = inp.extras.get("tz") or "Asia/Shanghai"
    subject = AstrologicalSubject(
        "问事者", dt.year, dt.month, dt.day, dt.hour, dt.minute,
        lng=lon, lat=lat, city=inp.birth.birthplace or "出生地", nation="CN",
        tz_str=tz, online=False,
    )
    d = subject.model_dump()

    points = {}
    for b in BODIES:
        points[BODY_CN[b]] = _fmt_point(d.get(b))
    points["上升"] = _fmt_point(d.get("ascendant"))
    points["天顶"] = _fmt_point(d.get("medium_coeli"))

    houses = []
    for i in range(1, 13):
        h = d.get(f"{['first','second','third','fourth','fifth','sixth','seventh','eighth','ninth','tenth','eleventh','twelfth'][i-1]}_house")
        if h:
            houses.append(f"{i}宫 {SIGN_FULL.get(h['sign'], '?')}")

    # 本命相位
    aspects = []
    try:
        na = NatalAspects(subject)
        for a in na.relevant_aspects:
            aspects.append(f"{BODY_CN.get(a.p1_name.lower(), a.p1_name)}"
                           f"{ASPECT_CN.get(a.aspect, a.aspect)}"
                           f"{BODY_CN.get(a.p2_name.lower(), a.p2_name)}（容许度{a.orbit:.1f}°）")
    except Exception:
        pass

    # 行运（swisseph）：行运星 → 本命点
    transits = _transits(moment, d, lon, lat)

    return {
        "出生": f"{dt:%Y-%m-%d %H:%M} @{inp.birth.birthplace or f'({lat},{lon})'}（TZ {tz}）",
        "宫位制": d.get("houses_system_name", "Placidus"),
        "本命行星": points,
        "十二宫头": houses,
        "本命相位": aspects[:14],
        "当前行运": transits,
        "时辰提示": "出生时间未知则上升/宫位不可靠，仅行星级解读" if t_unknown else "",
        "断法要领": "行星（何事）×星座（何种表达）×宫位（何领域）×相位（相互关系）；行运触发本命配置定应期",
    }


def _transits(moment: datetime, natal: dict, lon: float, lat: float) -> list[str]:
    """当前行运星与本命星盘主要点位相位（容许度3°）。"""
    import swisseph as swe

    jd_now = swe.julday(moment.year, moment.month, moment.day, moment.hour + moment.minute / 60 - 8)
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED

    transit_bodies = [("土星", swe.SATURN), ("木星", swe.JUPITER), ("天王", swe.URANUS),
                      ("海王", swe.NEPTUNE), ("冥王", swe.PLUTO), ("火星", swe.MARS)]
    natal_pts = []
    for b in BODIES:
        p = natal.get(b)
        if p:
            natal_pts.append((BODY_CN[b], p["abs_pos"]))
    asc = natal.get("ascendant")
    if asc:
        natal_pts.append(("上升", asc["abs_pos"]))

    out = []
    for name, pid in transit_bodies:
        try:
            tlon = swe.calc_ut(jd_now, pid, flags)[0][0]
        except Exception:
            continue
        for nn, nlon in natal_pts:
            diff = abs(tlon - nlon) % 360
            diff = min(diff, 360 - diff)
            for aname, adeg, orb in ASPECTS_DEFS:
                if abs(diff - adeg) <= 3:
                    out.append(f"行运{name}（黄经{tlon:.0f}°）{aname}本命{nn}")
    return out[:10]
