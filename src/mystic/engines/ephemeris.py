"""MIT 许可的天文星历与占星几何计算底座（Skyfield + NASA JPL DE421）。

替代原 AGPL 依赖 kerykeion / pyswisseph：

- 星历：NASA JPL DE421（公有领域），首次使用时自动下载到本地缓存目录；
  可用环境变量 ``MYSTIC_EPHEMERIS_DIR`` 覆写缓存位置（默认
  ``~/.cache/mystic-council/ephemeris``），本地已存在时零网络读取。
- 坐标：地心视回归黄经（真春分点 of-date，Skyfield ``ecliptic_frame``）。
- 岁差：Lahiri ayanamsa（Chitra Paksha 标准公式）。
- 宫位：Placidus（默认）与 Whole Sign；``|lat| >= 66°`` 时 Placidus 优雅降级。
- 交点：Meeus《Astronomical Algorithms》Ch.47 平均北交点（Rahu/Ketu）。
- 人类图：太阳回退指定度数时刻的二分求解。

本模块不依赖任何 AGPL/GPL 代码，输出对同一输入完全确定。
"""

from __future__ import annotations

import math
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import EngineError

PLANET_KEYS = (
    "sun", "moon", "mercury", "venus", "mars",
    "jupiter", "saturn", "uranus", "neptune", "pluto",
)

# JPL DE421 中太阳系质心（barycenter）命名；直接写 jupiter 会 KeyError
_BODY_NAMES = {
    "sun": "sun",
    "moon": "moon",
    "mercury": "mercury",
    "venus": "venus",
    "mars": "mars",
    "jupiter": "jupiter barycenter",
    "saturn": "saturn barycenter",
    "uranus": "uranus barycenter",
    "neptune": "neptune barycenter",
    "pluto": "pluto barycenter",
}

# de421.bsp 覆盖范围（1899-07-29 .. 2053-10-09）；对外承诺 1900–2053
_EPH_MIN = datetime(1900, 1, 1)
_EPH_MAX = datetime(2053, 10, 1)

_TS: Any = None
_KERNEL: Any = None
_LOCK = threading.Lock()


# --------------------------------------------------------------------------- #
# 时间与星历内核
# --------------------------------------------------------------------------- #

def _ephemeris_dir() -> Path:
    env = os.environ.get("MYSTIC_EPHEMERIS_DIR")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".cache" / "mystic-council" / "ephemeris"


def get_ephemeris() -> tuple[Any, Any]:
    """加载并缓存 ``(Timescale, SpiceKernel)``；线程安全单例，本地已有则零网络。"""
    global _TS, _KERNEL
    if _TS is not None and _KERNEL is not None:
        return _TS, _KERNEL

    with _LOCK:
        if _TS is not None and _KERNEL is not None:
            return _TS, _KERNEL

        from skyfield.api import Loader

        directory = _ephemeris_dir()
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise EngineError(
                f"无法创建星历缓存目录 {directory}：{exc}。"
                "请设置 MYSTIC_EPHEMERIS_DIR 指向可写目录。"
            ) from exc

        # builtin=True：使用随包内置的 IERS 数据，避免额外网络请求
        loader = Loader(str(directory), verbose=False, expire=False)
        try:
            ts = loader.timescale(builtin=True)
            kernel = loader("de421.bsp")
        except Exception as exc:  # 下载失败 / 文件损坏
            raise EngineError(
                "无法获取 JPL DE421 星历 de421.bsp（约 16 MB）。"
                f"请检查网络后重试，或手动下载到 {directory} 并设置环境变量 "
                "MYSTIC_EPHEMERIS_DIR 指向该目录。"
                f"原始错误：{exc}"
            ) from exc

        _TS, _KERNEL = ts, kernel
        return _TS, _KERNEL


def _as_utc_naive(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.replace(tzinfo=None)


def _check_range(dt_utc: datetime) -> None:
    if dt_utc < _EPH_MIN or dt_utc > _EPH_MAX:
        raise EngineError(
            f"星历 de421.bsp 仅覆盖 1900-01-01 至 2053-10-01，"
            f"请求时刻 {dt_utc:%Y-%m-%d %H:%M} UTC 超出支持范围"
        )


def to_utc(
    dt: datetime,
    tz_name: str | None = None,
    tz_offset: float | None = None,
) -> datetime:
    """本地时间 → 朴素 UTC datetime。

    - ``dt`` 已带 tzinfo 时直接精确转换；
    - 优先 IANA 时区 ``tz_name``（zoneinfo，支持夏令时）；
    - 否则按 ``tz_offset``（小时，东正西负）平移；
    - 都未提供时按 ``Asia/Shanghai``。
    """
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)

    if tz_name:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            zone = ZoneInfo(tz_name)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise EngineError(f"无法识别的 IANA 时区：{tz_name}") from exc
        return dt.replace(tzinfo=zone).astimezone(timezone.utc).replace(tzinfo=None)

    if tz_offset is not None:
        try:
            offset = float(tz_offset)
        except (TypeError, ValueError) as exc:
            raise EngineError(f"非法 UTC 偏移：{tz_offset}") from exc
        return dt - timedelta(hours=offset)

    return to_utc(dt, tz_name="Asia/Shanghai")


def _time(dt_utc: datetime) -> Any:
    """朴素 UTC datetime → Skyfield Time（越界抛 EngineError）。"""
    dt_utc = _as_utc_naive(dt_utc)
    _check_range(dt_utc)
    ts, _ = get_ephemeris()
    return ts.utc(
        dt_utc.year, dt_utc.month, dt_utc.day,
        dt_utc.hour, dt_utc.minute,
        dt_utc.second + dt_utc.microsecond / 1_000_000.0,
    )


# --------------------------------------------------------------------------- #
# 角与黄赤交角
# --------------------------------------------------------------------------- #

def _norm360(deg: float) -> float:
    return float(deg) % 360.0


def _signed_delta(a: float, b: float) -> float:
    """a-b 的圆周有符号差，落在 [-180, 180)。"""
    return (float(a) - float(b) + 180.0) % 360.0 - 180.0


def _clamp(value: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, value))


def _obliquity_deg(tt_jd: float) -> float:
    """真黄赤交角（度）：Meeus 22.2 平交角 + 章动 Δε。"""
    T = (tt_jd - 2451545.0) / 36525.0
    eps0 = (
        23.4392911111111
        - 0.0130041666667 * T
        - 1.6388888889e-7 * T * T
        + 5.0361111111e-7 * T ** 3
    )
    omega = math.radians(125.04452 - 1934.136261 * T)
    l_sun = math.radians(280.4665 + 36000.7698 * T)
    l_moon = math.radians(218.3165 + 481267.8813 * T)
    delta_eps_arcsec = (
        9.20 * math.cos(omega)
        + 0.57 * math.cos(2 * l_sun)
        + 0.10 * math.cos(2 * l_moon)
        - 0.09 * math.cos(2 * omega)
    )
    return eps0 + delta_eps_arcsec / 3600.0


# --------------------------------------------------------------------------- #
# 黄经与逆行
# --------------------------------------------------------------------------- #

def _apparent_longitude(t: Any, key: str) -> float:
    """地心视回归黄经（of-date 真春分点），[0, 360)。"""
    from skyfield.framelib import ecliptic_frame

    _, kernel = get_ephemeris()
    earth = kernel["earth"]
    body = kernel[_BODY_NAMES[key]]
    _, lon, _ = earth.at(t).observe(body).apparent().frame_latlon(ecliptic_frame)
    return _norm360(lon.degrees)


def mean_node_longitude(dt_utc: datetime) -> float:
    """平均北交点（Rahu）黄经，Meeus Ch.47 公式，[0, 360)。"""
    t = _time(dt_utc)
    T = (t.tt - 2451545.0) / 36525.0
    omega = (
        125.0445479
        - 1934.1362891 * T
        + 0.0020754 * T * T
        + T ** 3 / 467441.0
        - T ** 4 / 60616000.0
    )
    return _norm360(omega)


def tropical_positions(dt_utc: datetime) -> dict[str, dict[str, float | bool]]:
    """十行星 + 平均南北交点的地心视回归黄经与逆行状态。

    返回 ``{body: {"lon": float [0,360), "retrograde": bool}}``。
    太阳/月亮逆行恒为 False；其余按 ``t`` 与 ``t + 1h`` 视黄经差 < 0 判定。
    """
    dt_utc = _as_utc_naive(dt_utc)
    t0 = _time(dt_utc)
    t1 = _time(dt_utc + timedelta(hours=1))

    out: dict[str, dict[str, float | bool]] = {}
    for key in PLANET_KEYS:
        lon0 = _apparent_longitude(t0, key)
        if key in ("sun", "moon"):
            retrograde = False
        else:
            lon1 = _apparent_longitude(t1, key)
            retrograde = _signed_delta(lon1, lon0) < 0.0
        out[key] = {"lon": lon0, "retrograde": retrograde}

    node = mean_node_longitude(dt_utc)
    out["mean_node"] = {"lon": node, "retrograde": True}
    out["south_node"] = {"lon": _norm360(node + 180.0), "retrograde": True}
    return out


def lahiri_ayanamsa(dt_utc: datetime) -> float:
    """Lahiri ayanamsa（Chitra Paksha，度）。"""
    t = _time(dt_utc)
    T = (t.tt - 2451545.0) / 36525.0
    return 23.857092 + 1.3969713 * T + 0.000308 * T * T


def sidereal_positions(dt_utc: datetime) -> dict[str, dict[str, float | bool]]:
    """恒星黄道（Lahiri）位置：``sidereal = (tropical - ayanamsa) % 360``。"""
    ayanamsa = lahiri_ayanamsa(dt_utc)
    tropical = tropical_positions(dt_utc)
    return {
        name: {"lon": _norm360(float(pos["lon"]) - ayanamsa),
               "retrograde": bool(pos["retrograde"])}
        for name, pos in tropical.items()
    }


# --------------------------------------------------------------------------- #
# 宫位（Placidus / Whole Sign）
# --------------------------------------------------------------------------- #

def _ascendant(ramc_deg: float, eps_deg: float, lat_deg: float) -> float:
    """上升点黄经（度）。天球象限严格按 IAU/Meeus 约定，无 180° 反转。"""
    theta = math.radians(ramc_deg)
    eps = math.radians(eps_deg)
    phi = math.radians(lat_deg)
    asc = math.atan2(
        math.cos(theta),
        -(math.sin(theta) * math.cos(eps) + math.tan(phi) * math.sin(eps)),
    )
    return _norm360(math.degrees(asc))


def _midheaven(ramc_deg: float, eps_deg: float) -> float:
    theta = math.radians(ramc_deg)
    eps = math.radians(eps_deg)
    mc = math.atan2(math.sin(theta), math.cos(theta) * math.cos(eps))
    return _norm360(math.degrees(mc))


def _lambda_from_ra(ra_deg: float, eps_deg: float) -> float:
    """黄道点（β=0）的赤经 → 黄经。"""
    ra = math.radians(ra_deg)
    eps = math.radians(eps_deg)
    return _norm360(math.degrees(math.atan2(math.sin(ra), math.cos(ra) * math.cos(eps))))


def _placidus_cusps(
    ramc_deg: float, eps_deg: float, lat_deg: float, asc: float, mc: float
) -> list[float]:
    """Placidus 十二宫头（黄经，升序）。中纬度半日弧三分迭代求解。"""
    eps = math.radians(eps_deg)
    phi = math.radians(lat_deg)
    tan_phi = math.tan(phi)

    def solve(initial: float, base: float, fraction: float) -> float:
        lam = initial
        for _ in range(100):
            dec = math.asin(_clamp(math.sin(eps) * math.sin(math.radians(lam))))
            half_arc = math.degrees(
                math.acos(_clamp(-tan_phi * math.tan(dec)))
            )
            ra = ramc_deg + base + fraction * half_arc
            new_lam = _lambda_from_ra(ra, eps_deg)
            if abs(_signed_delta(new_lam, lam)) < 1e-9:
                return new_lam
            lam = new_lam
        raise EngineError("Placidus 宫位迭代未收敛")

    # 11/12 宫：MC → ASC 的上半弧三分；2/3 宫：ASC → IC 的下半弧三分
    cusp11 = solve(_norm360(mc + 30.0), 0.0, 1.0 / 3.0)
    cusp12 = solve(_norm360(mc + 60.0), 0.0, 2.0 / 3.0)
    cusp2 = solve(_norm360(mc + 120.0), 60.0, 2.0 / 3.0)
    cusp3 = solve(_norm360(mc + 150.0), 120.0, 1.0 / 3.0)

    return [
        asc,
        cusp2,
        cusp3,
        _norm360(mc + 180.0),
        _norm360(cusp11 + 180.0),
        _norm360(cusp12 + 180.0),
        _norm360(asc + 180.0),
        _norm360(cusp2 + 180.0),
        _norm360(cusp3 + 180.0),
        mc,
        cusp11,
        cusp12,
    ]


def _whole_sign(asc: float, mc: float) -> dict:
    start = math.floor(asc / 30.0) * 30.0
    return {
        "system": "Whole Sign",
        "asc": asc,
        "mc": mc,
        "cusps": [_norm360(start + 30.0 * i) for i in range(12)],
    }


def compute_houses(
    dt_utc: datetime, lat: float, lon: float, system: str = "placidus"
) -> dict:
    """ASC / MC / 十二宫头。

    返回 ``{"system": "Placidus"|"Whole Sign", "asc": float, "mc": float,
    "cusps": list[float] (len=12)}``。
    ``|lat| >= 66°`` 时 Placidus 无法稳定定义，优雅降级为 Whole Sign 并如实标注。
    """
    dt_utc = _as_utc_naive(dt_utc)
    try:
        lat_f, lon_f = float(lat), float(lon)
    except (TypeError, ValueError) as exc:
        raise EngineError(f"非法经纬度：lat={lat}, lon={lon}") from exc
    if not -90.0 <= lat_f <= 90.0 or not -180.0 <= lon_f <= 360.0:
        raise EngineError(f"经纬度超出范围：lat={lat_f}, lon={lon_f}")

    t = _time(dt_utc)
    ramc = _norm360(t.gast * 15.0 + lon_f)
    eps = _obliquity_deg(t.tt)
    asc = _ascendant(ramc, eps, lat_f)
    mc = _midheaven(ramc, eps)

    normalized = (system or "placidus").strip().lower().replace("_", " ").replace("-", " ")
    if normalized in ("whole sign", "whole", "wholesign", "w"):
        return _whole_sign(asc, mc)

    if abs(lat_f) >= 66.0:
        return _whole_sign(asc, mc)

    try:
        cusps = _placidus_cusps(ramc, eps, lat_f, asc, mc)
    except (ValueError, ZeroDivisionError):
        return _whole_sign(asc, mc)
    return {"system": "Placidus", "asc": asc, "mc": mc, "cusps": cusps}


def house_of_longitude(lon_deg: float, cusps: list[float]) -> int:
    """黄经落在第几宫（1..12），按宫头沿黄道逆时针区间判定。"""
    if len(cusps) != 12:
        raise EngineError("宫头必须为 12 项")
    lon = _norm360(lon_deg)
    for i in range(12):
        start = _norm360(cusps[i])
        end = _norm360(cusps[(i + 1) % 12])
        span = _norm360(end - start)
        rel = _norm360(lon - start)
        if rel < span:
            return i + 1
    return 1


# --------------------------------------------------------------------------- #
# 太阳回退求解（人类图设计盘）
# --------------------------------------------------------------------------- #

def find_sun_longitude_before(dt_utc: datetime, delta_deg: float = 88.0) -> datetime:
    """求解 ``dt_utc`` 之前太阳视黄经恰好回退 ``delta_deg`` 的 UTC 时刻。

    在 ``[dt - 105d, dt - 75d]`` 区间二分；太阳在此期间约走 30°，区间必然
    覆盖目标交点。精度优于 1 秒。
    """
    dt_utc = _as_utc_naive(dt_utc)
    birth_lon = _apparent_longitude(_time(dt_utc), "sun")
    target = _norm360(birth_lon - float(delta_deg))

    lo = dt_utc - timedelta(days=105)
    hi = dt_utc - timedelta(days=75)

    def diff(at: datetime) -> float:
        return _signed_delta(_apparent_longitude(_time(at), "sun"), target)

    d_lo, d_hi = diff(lo), diff(hi)
    if not (d_lo < 0.0 <= d_hi):
        raise EngineError(
            f"太阳回退 {delta_deg}° 求解区间未包围目标（diff {d_lo:.3f} → {d_hi:.3f}）"
        )

    for _ in range(60):
        if (hi - lo).total_seconds() <= 1.0:
            break
        mid = lo + (hi - lo) / 2
        if diff(mid) < 0.0:
            lo = mid
        else:
            hi = mid
    return lo + (hi - lo) / 2
