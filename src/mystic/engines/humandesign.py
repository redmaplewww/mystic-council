"""人类图引擎（pyswisseph）：出生盘（个性）+ 太阳回退88°盘（设计）→ 64门/36通道/9中心/类型/权威。

门轮数据结构与判定规则参考 MIT 开源 life-chart-engine（gate wheel: Gate25 起于黄经358.625°）。
"""

from __future__ import annotations

from datetime import datetime

from . import register, EngineError
from .calendar import parse_birth_datetime, resolve_coords

# 64门黄道轮次序（自黄经358.625°起，每门5.625°，每线0.9375°）
GATE_SEQ = [25, 17, 21, 51, 42, 3, 27, 24, 2, 23, 8, 20, 16, 35, 45, 12, 15, 52, 39, 53,
            62, 56, 31, 33, 7, 4, 29, 59, 40, 64, 47, 6, 46, 18, 48, 57, 32, 50, 28, 44,
            1, 43, 14, 34, 9, 5, 26, 11, 10, 58, 38, 54, 61, 60, 41, 19, 13, 49, 30, 55,
            37, 63, 22, 36]
GATE_OFFSET = -1.375  # 门轮起点（黄经，度）

GATE_CENTER = {
    64: "头脑", 61: "头脑", 63: "头脑",
    47: "逻辑", 24: "逻辑", 4: "逻辑", 17: "逻辑", 43: "逻辑", 11: "逻辑",
    62: "喉咙", 23: "喉咙", 56: "喉咙", 35: "喉咙", 12: "喉咙", 45: "喉咙", 33: "喉咙",
    8: "喉咙", 31: "喉咙", 20: "喉咙", 16: "喉咙",
    7: "G中心", 1: "G中心", 13: "G中心", 25: "G中心", 46: "G中心", 2: "G中心", 15: "G中心", 10: "G中心",
    21: "意志力", 40: "意志力", 26: "意志力", 51: "意志力",
    6: "情绪", 37: "情绪", 22: "情绪", 36: "情绪", 30: "情绪", 55: "情绪", 49: "情绪", 19: "情绪",
    34: "荐骨", 5: "荐骨", 14: "荐骨", 29: "荐骨", 59: "荐骨", 9: "荐骨", 3: "荐骨",
    42: "荐骨", 27: "荐骨",
    48: "脾", 57: "脾", 44: "脾", 50: "脾", 32: "脾", 28: "脾", 18: "脾",
    53: "根部", 60: "根部", 52: "根部", 39: "根部", 41: "根部", 58: "根部", 38: "根部", 54: "根部",
}
CHANNELS = {(1, 8), (2, 14), (3, 60), (4, 63), (5, 15), (6, 59), (7, 31), (9, 52),
            (10, 20), (10, 34), (10, 57), (11, 56), (12, 22), (13, 33), (16, 48), (17, 62),
            (18, 58), (19, 49), (20, 34), (20, 57), (21, 45), (23, 43), (24, 61), (25, 51),
            (26, 44), (27, 50), (28, 38), (29, 46), (30, 41), (32, 54), (34, 57), (35, 36),
            (37, 40), (39, 55), (42, 53), (47, 64)}
MOTORS = {"荐骨", "情绪", "意志力", "根部"}
ALL_CENTERS = set(GATE_CENTER.values())

BODY_NAMES = ["太阳", "地球", "北交", "南交", "月亮", "水星", "金星", "火星",
              "木星", "土星", "天王星", "海王星", "冥王星"]


def gate_line(lon: float) -> tuple[int, int]:
    w = (lon - GATE_OFFSET) % 360
    idx = int(w // 5.625)
    gate = GATE_SEQ[idx]
    line = int((w - idx * 5.625) // 0.9375) + 1
    return gate, min(line, 6)


def _body_lons(jd) -> dict[str, float]:
    import swisseph as swe

    ids = [swe.SUN, None, swe.MEAN_NODE, None, swe.MOON, swe.MERCURY, swe.VENUS,
           swe.MARS, swe.JUPITER, swe.SATURN, swe.URANUS, swe.NEPTUNE, swe.PLUTO]
    out: dict[str, float] = {}
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED
    for name, pid in zip(BODY_NAMES, ids):
        if pid is None:
            continue
        lon = swe.calc_ut(jd, pid, flags)[0][0]
        out[name] = lon
    out["地球"] = (out["太阳"] + 180) % 360
    out["南交"] = (out["北交"] + 180) % 360
    return out


def _sun_lon(jd) -> float:
    import swisseph as swe

    return swe.calc_ut(jd, swe.SUN, swe.FLG_SWIEPH | swe.FLG_SPEED)[0][0]


@register("humandesign")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    dt, t_unknown = parse_birth_datetime(inp)
    coords = resolve_coords(inp.birth.birthplace, inp.birth.lon, inp.birth.lat)
    if t_unknown:
        raise EngineError("人类图对出生时间极度敏感（月亮约2小时移一门），需精确到分钟的出生时间")

    import swisseph as swe

    tz_off = inp.extras.get("tz_offset") or "8"
    tz = float(tz_off)
    jd_birth = swe.julday(dt.year, dt.month, dt.day, dt.hour + dt.minute / 60.0 - tz)

    # 设计盘：太阳在出生时刻黄经-88°的时刻（出生前约88天）
    sun_b = _sun_lon(jd_birth)
    target = (sun_b - 88) % 360
    lo, hi = jd_birth - 100, jd_birth - 80
    for _ in range(60):
        mid = (lo + hi) / 2
        s = _sun_lon(mid)
        diff = (s - target + 180) % 360 - 180
        if diff < 0:
            lo = mid
        else:
            hi = mid
    jd_design = (lo + hi) / 2
    yy, mm, dd, hh = swe.revjul(jd_design + tz / 24.0)

    P = _body_lons(jd_birth)   # 个性（黑）
    D = _body_lons(jd_design)  # 设计（红）

    rows, gates = [], set()
    for name in BODY_NAMES:
        gp, lp = gate_line(P[name])
        gd, ld = gate_line(D[name])
        rows.append({"天体": name, "个性(黑)": f"门{gp}.{lp}", "设计(红)": f"门{gd}.{ld}"})
        gates.update({gp, gd})

    chans = sorted(c for c in CHANNELS if c[0] in gates and c[1] in gates)
    defined = set()
    for a, b in chans:
        defined.add(GATE_CENTER[a])
        defined.add(GATE_CENTER[b])

    adj: dict[str, set[str]] = {c: set() for c in defined}
    for a, b in chans:
        c1, c2 = GATE_CENTER[a], GATE_CENTER[b]
        if c1 != c2:
            adj[c1].add(c2)
            adj[c2].add(c1)

    seen, comps = set(), 0
    for c in defined:
        if c not in seen:
            comps += 1
            stack = [c]
            while stack:
                x = stack.pop()
                seen.add(x)
                stack += [y for y in adj[x] if y not in seen]

    def reach(start, goal):
        if start not in defined or goal not in defined:
            return False
        st, vis = [start], set()
        while st:
            x = st.pop()
            if x == goal:
                return True
            vis.add(x)
            st += [y for y in adj[x] if y not in vis]
        return False

    m2t = any(reach(m, "喉咙") for m in MOTORS if m in defined)
    sacral = "荐骨" in defined
    if not defined:
        htype = "反映者"
    elif sacral and m2t:
        htype = "显示生产者"
    elif sacral:
        htype = "生产者"
    elif m2t:
        htype = "显示者"
    else:
        htype = "投射者"

    if "情绪" in defined:
        auth = "情绪型权威（等待情绪清明再做决定）"
    elif sacral:
        auth = "荐骨型权威（听从当下荐骨回应）"
    elif "脾" in defined:
        auth = "直觉型权威（第一瞬间的直觉）"
    elif "意志力" in defined:
        auth = "意志力权威（心之所向即承诺）"
    elif "G中心" in defined:
        auth = "自我投射权威（谈论中听见方向）"
    else:
        auth = "无内在权威（环境/月亮周期）"

    sun_row = rows[0]
    profile = f"{sun_row['个性(黑)'].split('.')[1]}/{sun_row['设计(红)'].split('.')[1]}"
    definition = {0: "无定义", 1: "一分人", 2: "二分人", 3: "三分人", 4: "四分人"}.get(comps, f"{comps}分人")

    strategy = {"生产者": "等待回应（回应荐骨）", "显示生产者": "等待回应后快速行动",
                "显示者": "告知后再行动", "投射者": "等待邀请", "反映者": "等待月亮周期（28天）"}
    return {
        "出生": f"{dt:%Y-%m-%d %H:%M}（UTC+{int(tz)}）" + (f" @ {inp.birth.birthplace}" if coords else ""),
        "设计日期": f"{int(yy)}-{int(mm):02d}-{int(dd):02d}（太阳回退88°时刻）",
        "类型": htype,
        "策略": strategy[htype],
        "权威": auth,
        "人生角色": profile,
        "定义": definition,
        "通道": [f"{a}-{b}（{GATE_CENTER[a]}↔{GATE_CENTER[b]}）" for a, b in chans],
        "定义中心": sorted(defined),
        "开放中心": sorted(ALL_CENTERS - defined),
        "13天体激活": rows,
        "轮回交叉": ("太阳/地球 " + sun_row['个性(黑)'] + "｜" + rows[1]['个性(黑)'] +
                    " × " + sun_row['设计(红)'] + "｜" + rows[1]['设计(红)']),
        "数据来源": "门轮与判定规则参考 life-chart-engine（MIT）",
    }
