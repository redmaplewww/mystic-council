"""西方占星引擎（Skyfield 本命盘 + 行运）：

本命：十大行星星座宫位 + 上升/天顶 + 相位。
行运：当前时刻行运星与本命点的相位（容许度3°）。

星历与宫位计算全部由 MIT 许可的 :mod:`mystic.engines.ephemeris` 提供，
不再依赖 AGPL 的 kerykeion / pyswisseph。
"""

from __future__ import annotations

from datetime import datetime, timezone

from . import EngineError, register
from .calendar import parse_birth_datetime, resolve_coords
from .ephemeris import (
    PLANET_KEYS,
    _signed_delta,
    compute_houses,
    house_of_longitude,
    to_utc,
    tropical_positions,
)

SIGN_CN = {"Ari": "白羊", "Tau": "金牛", "Gem": "双子", "Can": "巨蟹", "Leo": "狮子", "Vir": "处女",
           "Lib": "天秤", "Sco": "天蝎", "Sag": "射手", "Cap": "摩羯", "Aqu": "水瓶", "Pis": "双鱼"}
SIGN_FULL = {"Aries": "白羊", "Taurus": "金牛", "Gemini": "双子", "Cancer": "巨蟹", "Leo": "狮子",
             "Virgo": "处女", "Libra": "天秤", "Scorpio": "天蝎", "Sagittarius": "射手",
             "Capricorn": "摩羯", "Aquarius": "水瓶", "Pisces": "双鱼"}
SIGN_NAMES = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
              "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"]
BODIES = list(PLANET_KEYS)
BODY_CN = {"sun": "太阳", "moon": "月亮", "mercury": "水星", "venus": "金星", "mars": "火星",
           "jupiter": "木星", "saturn": "土星", "uranus": "天王星", "neptune": "海王星", "pluto": "冥王星",
           "ascendant": "上升", "medium_coeli": "天顶"}
ASPECT_CN = {"conjunction": "合相", "sextile": "六分", "square": "四分", "trine": "三分", "opposition": "对分"}
ASPECTS_DEFS = [("合相", 0, 8), ("六分", 60, 4), ("四分", 90, 6), ("三分", 120, 6), ("对分", 180, 8)]


def _sign_cn(sign: str | None) -> str:
    if not sign:
        return "?"
    return SIGN_FULL.get(sign) or SIGN_CN.get(sign) or sign


def _fmt_point(lon: float, house: int, retrograde: bool) -> str:
    """按既有契约格式化星盘点位："狮子 12.3°（9宫）"，逆行带 "逆"。"""
    sign = SIGN_FULL[SIGN_NAMES[int(lon // 30) % 12]]
    position = lon % 30.0
    ret = "逆" if retrograde else ""
    return f"{sign} {position:.1f}°{ret}（{house}宫）"


def _natal_aspects(points: list[tuple[str, float]]) -> list[str]:
    """按 ASPECTS_DEFS 容许度计算全部点位间相位，按容许度升序。"""
    found: list[tuple[float, str]] = []
    for i in range(len(points)):
        name_i, lon_i = points[i]
        for j in range(i + 1, len(points)):
            name_j, lon_j = points[j]
            separation = abs(_signed_delta(lon_i, lon_j))
            for aspect_name, aspect_angle, max_orb in ASPECTS_DEFS:
                orb = abs(separation - aspect_angle)
                if orb <= max_orb:
                    found.append((orb, f"{name_i}{aspect_name}{name_j}（容许度{orb:.1f}°）"))
                    break
    found.sort(key=lambda item: item[0])
    return [label for _, label in found[:14]]


def _transits(
    moment: datetime,
    natal_points: list[tuple[str, float]],
    tz_name: str,
) -> list[str]:
    """当前行运星与本命星盘主要点位相位（容许度3°）。"""
    if moment.tzinfo is not None:
        moment_utc = moment.astimezone(timezone.utc).replace(tzinfo=None)
    else:
        moment_utc = to_utc(moment, tz_name=tz_name)

    transit_positions = tropical_positions(moment_utc)
    transit_bodies = [("土星", "saturn"), ("木星", "jupiter"), ("天王", "uranus"),
                      ("海王", "neptune"), ("冥王", "pluto"), ("火星", "mars")]

    out: list[str] = []
    for name, key in transit_bodies:
        tlon = float(transit_positions[key]["lon"])
        for natal_name, natal_lon in natal_points:
            separation = abs(_signed_delta(tlon, natal_lon))
            for aspect_name, aspect_angle, _ in ASPECTS_DEFS:
                if abs(separation - aspect_angle) <= 3:
                    out.append(f"行运{name}（黄经{tlon:.0f}°）{aspect_name}本命{natal_name}")
                    break
    return out[:10]


@register("astrology")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    dt, t_unknown = parse_birth_datetime(inp)
    coords = resolve_coords(inp.birth.birthplace, inp.birth.lon, inp.birth.lat)
    if not coords:
        raise EngineError("西方占星需要出生地（城市或经纬度）")
    lon, lat = coords

    tz = inp.extras.get("tz") or "Asia/Shanghai"
    dt_utc = to_utc(dt, tz_name=tz)

    positions = tropical_positions(dt_utc)
    houses = compute_houses(dt_utc, lat, lon, system="placidus")
    cusps = houses["cusps"]

    points: dict[str, str] = {}
    natal_points: list[tuple[str, float]] = []
    for key in BODIES:
        body_lon = float(positions[key]["lon"])
        house = house_of_longitude(body_lon, cusps)
        points[BODY_CN[key]] = _fmt_point(body_lon, house, bool(positions[key]["retrograde"]))
        natal_points.append((BODY_CN[key], body_lon))

    asc = float(houses["asc"])
    mc = float(houses["mc"])
    points["上升"] = _fmt_point(asc, 1, False)
    points["天顶"] = _fmt_point(mc, 10, False)
    natal_points.append(("上升", asc))
    natal_points.append(("天顶", mc))

    houses_out = [
        f"{i}宫 {SIGN_FULL[SIGN_NAMES[int(cusps[i - 1] // 30) % 12]]}"
        for i in range(1, 13)
    ]

    return {
        "出生": f"{dt:%Y-%m-%d %H:%M} @{inp.birth.birthplace or f'({lat},{lon})'}（TZ {tz}）",
        "宫位制": houses["system"],
        "本命行星": points,
        "十二宫头": houses_out,
        "本命相位": _natal_aspects(natal_points),
        "当前行运": _transits(moment, natal_points, tz),
        "时辰提示": "出生时间未知则上升/宫位不可靠，仅行星级解读" if t_unknown else "",
        "断法要领": "行星（何事）×星座（何种表达）×宫位（何领域）×相位（相互关系）；行运触发本命配置定应期",
    }
