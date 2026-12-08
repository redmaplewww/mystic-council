"""吠陀占星引擎（Jyotish，Lahiri 恒星黄道）：

行星星座（恒星黄道）/上升 Lagna /月亮27宿 Nakshatra / Vimshottari Dasha 大运时间线。

恒星黄经与 Lagna 由 MIT 许可的 :mod:`mystic.engines.ephemeris` 计算，
不再依赖 AGPL 的 pyswisseph。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from . import EngineError, register
from .calendar import parse_birth_datetime, resolve_coords
from .ephemeris import compute_houses, lahiri_ayanamsa, sidereal_positions, to_utc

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

# 中文名 → ephemeris 行星键
PLANETS = [("太阳", "sun"), ("月亮", "moon"), ("火星", "mars"), ("水星", "mercury"),
           ("木星", "jupiter"), ("金星", "venus"), ("土星", "saturn")]
PLANET_CN = {"Ketu": "计都(Ketu)", "Rahu": "罗睺(Rahu)"}


@register("vedic")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    dt, t_unknown = parse_birth_datetime(inp)
    coords = resolve_coords(inp.birth.birthplace, inp.birth.lon, inp.birth.lat)
    if not coords:
        raise EngineError("吠陀占星需要出生地（城市或经纬度）以计算星盘")
    lon, lat = coords

    tz = float(inp.extras.get("tz_offset") or "8")
    dt_utc = to_utc(dt, tz_offset=tz)

    positions = sidereal_positions(dt_utc)
    bodies: dict[str, float] = {
        cn: float(positions[key]["lon"]) for cn, key in PLANETS
    }
    rahu = float(positions["mean_node"]["lon"])
    bodies["罗睺Rahu"] = rahu
    bodies["计都Ketu"] = (rahu + 180) % 360

    # 上升 Lagna：Whole Sign 宫位的恒星黄道上升点
    houses = compute_houses(dt_utc, lat, lon, system="whole_sign")
    asc = (float(houses["asc"]) - lahiri_ayanamsa(dt_utc)) % 360

    def sign_deg(lon_: float) -> str:
        return f"{SIGNS[int(lon_ // 30) % 12]} {lon_ % 30:.1f}°"

    planets_out = {name: sign_deg(lon_) for name, lon_ in bodies.items()}

    # 月亮宿 + Vimshottari Dasha
    moon = bodies["月亮"]
    nak_idx = int(moon // (360 / 27))
    nak_name, nak_lord, _ = NAKSHATRAS[nak_idx]
    frac = (moon % (360 / 27)) / (360 / 27)
    balance_years = (1 - frac) * DASHA_YEARS[nak_lord]

    # 大运时间线（首运残年 + 顺推一轮）
    order = DASHA_ORDER * 3
    start_lord_i = DASHA_ORDER.index(nak_lord)
    dashas = []
    cursor = datetime(dt.year, dt.month, dt.day)  # 近似以日为单位推演

    first = True
    for lord in order[start_lord_i:start_lord_i + 9]:
        yrs = balance_years if first else DASHA_YEARS[lord]
        end = cursor + timedelta(days=round(yrs * 365.25))
        dashas.append({
            "大运主星": PLANET_CN.get(lord, lord), "起": f"{cursor:%Y-%m}", "止": f"{end:%Y-%m}",
            "年数": round(yrs, 1),
        })
        cursor = end
        first = False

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
