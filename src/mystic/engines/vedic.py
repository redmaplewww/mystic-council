"""吠陀占星引擎（Jyotish，pyswisseph 恒星黄道 + Lahiri ayanamsa）：

行星星座（恒星黄道）/上升 Lagna /月亮27宿 Nakshatra / Vimshottari Dasha 大运时间线。
"""

from __future__ import annotations

from datetime import datetime

from . import register, EngineError
from .calendar import parse_birth_datetime, resolve_coords

SIGNS = ["白羊", "金牛", "双子", "巨蟹", "狮子", "处女", "天秤", "天蝎", "射手", "摩羯", "水瓶", "双鱼"]

# 27宿（名称 / 大运主星 / 大运年数），Vimshottari 顺序
NAKSHATRAS = [
    ("Ashwini", "Ketu", 7), ("Bharani", "Venus", 20), ("Krittika", "Sun", 6),
    ("Rohini", "Moon", 10), ("Mrigashira", "Mars", 7), ("Ardra", "Rahu", 18),
    ("Punarvasu", "Jupiter", 16), ("Pushya", "Saturn", 19), ("Ashlesha", "Mercury", 17),
    ("Magha", "Ketu", 7), ("Purva Phalguni", "Venus", 20), ("Uttara Phalguni", "Sun", 6),
    ("Hasta", "Moon", 10), ("Chitra", "Mars", 7), ("Swati", "Rahu", 18),
    ("Vishakha", "Jupiter", 16), ("Anuradha", "Saturn", 19), ("Jyeshtha", "Mercury", 17),
    ("Mula", "Ketu", 7), ("Purva Ashadha", "Venus", 20), ("Uttara Ashadha", "Sun", 6),
    ("Shravana", "Moon", 10), ("Dhanishta", "Mars", 7), ("Shatabhisha", "Rahu", 18),
    ("Purva Bhadrapada", "Jupiter", 16), ("Uttara Bhadrapada", "Saturn", 19), ("Revati", "Mercury", 17),
]
DASHA_ORDER = ["Ketu", "Venus", "Sun", "Moon", "Mars", "Rahu", "Jupiter", "Saturn", "Mercury"]
DASHA_YEARS = {"Ketu": 7, "Venus": 20, "Sun": 6, "Moon": 10, "Mars": 7,
               "Rahu": 18, "Jupiter": 16, "Saturn": 19, "Mercury": 17}

PLANETS = [("太阳", "Sun"), ("月亮", "Moon"), ("火星", "Mars"), ("水星", "Mercury"),
           ("木星", "Jupiter"), ("金星", "Venus"), ("土星", "Saturn")]
PLANET_CN = {"Ketu": "计都(Ketu)", "Rahu": "罗睺(Rahu)"}


@register("vedic")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    dt, t_unknown = parse_birth_datetime(inp)
    coords = resolve_coords(inp.birth.birthplace, inp.birth.lon, inp.birth.lat)
    if not coords:
        raise EngineError("吠陀占星需要出生地（城市或经纬度）以计算星盘")
    lon, lat = coords

    import swisseph as swe

    swe.set_sid_mode(swe.SIDM_LAHIRI, 0, 0)
    flags = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED

    tz = float(inp.extras.get("tz_offset") or "8")
    jd = swe.julday(dt.year, dt.month, dt.day, dt.hour + dt.minute / 60.0 - tz)

    bodies: dict[str, float] = {}
    for cn, name in PLANETS:
        pid = getattr(swe, name.upper())
        bodies[cn] = swe.calc_ut(jd, pid, flags)[0][0]
    rahu = swe.calc_ut(jd, swe.MEAN_NODE, flags)[0][0]
    bodies["罗睺Rahu"] = rahu
    bodies["计都Ketu"] = (rahu + 180) % 360

    # 上升 Lagna
    cusps, ascmc = swe.houses_ex(jd, lat, lon, b'W', flags=swe.FLG_SIDEREAL)
    asc = ascmc[0]

    def sign_deg(lon_: float) -> str:
        return f"{SIGNS[int(lon_ // 30)]} {lon_ % 30:.1f}°"

    planets_out = {name: sign_deg(lon_) for name, lon_ in bodies.items()}

    # 月亮宿 + Vimshottari Dasha
    moon = bodies["月亮"]
    nak_idx = int(moon // (360 / 27))
    nak_name, nak_lord, _ = NAKSHATRAS[nak_idx]
    frac = (moon % (360 / 27)) / (360 / 27)
    balance_years = (1 - frac) * DASHA_YEARS[nak_lord]

    # 大运时间线（首运残年 + 顺推两轮内）
    order = DASHA_ORDER * 3
    start_lord_i = DASHA_ORDER.index(nak_lord)
    dashas = []
    cursor = datetime(dt.year, dt.month, dt.day)  # 近似以日为单位推演
    from datetime import timedelta

    first = True
    years_acc = 0.0
    for lord in order[start_lord_i:start_lord_i + 9]:
        yrs = balance_years if first else DASHA_YEARS[lord]
        end = cursor + timedelta(days=round(yrs * 365.25))
        dashas.append({
            "大运主星": PLANET_CN.get(lord, lord), "起": f"{cursor:%Y-%m}", "止": f"{end:%Y-%m}",
            "年数": round(yrs, 1),
        })
        cursor = end
        first = False
        years_acc += yrs

    # 当前大运
    now_dasha = next((d for d in dashas if d["起"] <= moment.strftime("%Y-%m") <= d["止"]), dashas[0] if dashas else None)

    return {
        "出生": f"{dt:%Y-%m-%d %H:%M} UTC+{int(tz)} @ {inp.birth.birthplace or f'({lat:.1f},{lon:.1f})'}",
        "体系": "恒星黄道（Lahiri ayanamsa），与回归黄道（西占）约差24°",
        "上升Lagna": sign_deg(asc),
        "行星星座": planets_out,
        "月亮宿": {"宿": nak_name, "主星": nak_lord, "宿内位置": f"{frac * 100:.0f}%"},
        "Vimshottari大运": {"出生起运余额": f"{balance_years:.1f}年（{nak_lord}运）",
                            "大运序列": dashas[:6],
                            "当前大运": now_dasha},
        "时辰提示": "时辰未知则上升与月宿精度受限" if t_unknown else "",
        "断法要领": "重月亮星座与上升；大运定人生阶段主宰；D9分盘与行运Gochara从略",
    }
