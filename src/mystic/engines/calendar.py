"""历法底座：公/农历互转、干支、节气、时辰、城市经纬度。

统一封装 lunar_python，供八字/称骨/六爻/梅花/河洛/九星等引擎复用。
"""

from __future__ import annotations

from datetime import datetime, date, time as dtime

from . import EngineError

# ---------------- 城市经纬度（占星/吠陀/人类图用，缺城市则相关门派降级） ----------------

CITY_COORDS: dict[str, tuple[float, float]] = {
    "北京": (116.41, 39.90), "上海": (121.47, 31.23), "广州": (113.26, 23.13),
    "深圳": (114.06, 22.55), "杭州": (120.16, 30.29), "成都": (104.07, 30.57),
    "重庆": (106.55, 29.56), "武汉": (114.31, 30.59), "西安": (108.94, 34.34),
    "南京": (118.80, 32.06), "天津": (117.20, 39.13), "苏州": (120.58, 31.30),
    "长沙": (112.94, 28.23), "郑州": (113.63, 34.75), "沈阳": (123.43, 41.80),
    "哈尔滨": (126.53, 45.80), "长春": (125.32, 43.82), "石家庄": (114.51, 38.04),
    "太原": (112.55, 37.87), "济南": (117.12, 36.65), "合肥": (117.28, 31.86),
    "福州": (119.30, 26.08), "厦门": (118.09, 24.48), "南昌": (115.89, 28.68),
    "南宁": (108.37, 22.82), "昆明": (102.83, 24.88), "贵阳": (106.63, 26.65),
    "兰州": (103.83, 36.06), "西宁": (101.78, 36.62), "银川": (106.23, 38.49),
    "呼和浩特": (111.75, 40.84), "拉萨": (91.11, 29.65), "乌鲁木齐": (87.62, 43.83),
    "海口": (110.32, 20.03), "青岛": (120.38, 36.07), "大连": (121.61, 38.91),
    "宁波": (121.55, 29.87), "无锡": (120.31, 31.49), "佛山": (113.12, 23.02),
    "东莞": (113.75, 23.02), "香港": (114.17, 22.32), "澳门": (113.55, 22.19),
    "台北": (121.56, 25.03), "高雄": (120.31, 22.62),
}

GAN = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]
ZHI = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]
ZHI_WUXING = {"子": "水", "丑": "土", "寅": "木", "卯": "木", "辰": "土", "巳": "火",
              "午": "火", "未": "土", "申": "金", "酉": "金", "戌": "土", "亥": "水"}
SHICHEN = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]
ZODIAC = ["鼠", "牛", "虎", "兔", "龙", "蛇", "马", "羊", "猴", "鸡", "狗", "猪"]


def resolve_coords(birthplace: str | None, lon: float | None, lat: float | None) -> tuple[float, float] | None:
    """优先显式经纬度，其次城市表。"""
    if lon is not None and lat is not None:
        return lon, lat
    if birthplace:
        for city, coord in CITY_COORDS.items():
            if city in birthplace or birthplace in city:
                return coord
    return None


def parse_birth_datetime(inp) -> tuple[datetime, bool]:
    """解析出生日期+时间 → datetime；时辰未知按午时(12:00)并返回 warning 标记。

    支持 solar / lunar 两种历。返回 (datetime, time_unknown)
    """
    if not inp.birth.has_date:
        raise EngineError("缺少出生日期")
    try:
        y, m, d = (int(x) for x in inp.birth.date.split("-"))
    except Exception as e:
        raise EngineError(f"出生日期格式错误: {inp.birth.date} ({e})")

    t_unknown = inp.birth.time_unknown or not inp.birth.time
    hh, mm = 12, 0
    if not t_unknown:
        try:
            parts = inp.birth.time.split(":")
            hh, mm = int(parts[0]), int(parts[1] if len(parts) > 1 else 0)
        except Exception as e:
            raise EngineError(f"出生时间格式错误: {inp.birth.time} ({e})")
    if inp.birth.calendar == "lunar":
        from lunar_python import Lunar

        lunar = Lunar.fromYmdHms(y, m, d, hh, mm, 0)
        solar = lunar.getSolar()
        return datetime(solar.getYear(), solar.getMonth(), solar.getDay(), hh, mm), t_unknown
    return datetime(y, m, d, hh, mm), t_unknown


def get_lunar(dt: datetime):
    from lunar_python import Solar

    solar = Solar.fromYmdHms(dt.year, dt.month, dt.day, dt.hour, dt.minute, 0)
    return solar.getLunar()


def shichen_index(hour: int) -> int:
    """0=子...11=亥（小时→时辰序）。"""
    return (hour + 1) // 2 % 12


def iztro_time_index(hour: int) -> int:
    """iztro 系 timeIndex：0=早子时,1=丑...11=戌,12=晚子时。"""
    if hour == 23:
        return 12
    if hour < 1:
        return 0
    return 1 + (hour - 1) // 2


def ganzhi_bazi(dt: datetime) -> dict:
    """八字四柱（立春换年、节气换月、晚子时归当日）+ 大运。"""
    lunar = get_lunar(dt)
    ec = lunar.getEightChar()
    year_gz, month_gz = ec.getYear(), ec.getMonth()
    day_gz, time_gz = ec.getDay(), ec.getTime()

    board = {
        "四柱": {"年柱": year_gz, "月柱": month_gz, "日柱": day_gz, "时柱": time_gz},
        "日主": day_gz[0],
        "日主五行": GAN_WUXING[day_gz[0]],
        "农历": f"{lunar.getMonthInChinese()}月{lunar.getDayInChinese()}",
        "生肖": lunar.getYearShengXiaoByLiChun(),
        "纳音": {"年": ec.getYearNaYin(), "月": ec.getMonthNaYin(), "日": ec.getDayNaYin(), "时": ec.getTimeNaYin()},
        "十神": {
            "年干": ec.getYearShiShenGan(), "月干": ec.getMonthShiShenGan(),
            "时干": ec.getTimeShiShenGan(),
        },
        "地支十神": {
            "年支": ec.getYearShiShenZhi(), "月支": ec.getMonthShiShenZhi(),
            "时支": ec.getTimeShiShenZhi(),
        },
    }
    # 大运（性别决定顺逆）
    return board, lunar, ec


GAN_WUXING = {"甲": "木", "乙": "木", "丙": "火", "丁": "火", "戊": "土",
              "己": "土", "庚": "金", "辛": "金", "壬": "水", "癸": "水"}

WUXING_SHENG = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
WUXING_KE = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}


def dayun_list(ec, gender: str | None, limit: int = 9) -> list[dict]:
    """大运列表。lunar_python: EightChar.getYun(genderCode 1=男/0=女).getDaYun()。"""
    g = 1 if gender != "female" else 0
    try:
        yun = ec.getYun(g)
        dys = yun.getDaYun()
    except Exception:
        return []
    out = []
    for i, dy in enumerate(dys[:limit]):
        item = {
            "序": i,
            "干支": dy.getGanZhi(),
            "起始年龄": dy.getStartAge(),
            "结束年龄": dy.getEndAge(),
            "起始年份": dy.getStartYear(),
        }
        try:
            lns = dy.getLiuNian() or []
            item["流年示例"] = [ln.getGanZhi() + f"({ln.getYear()})" for ln in lns[:3]]
        except Exception:
            pass
        out.append(item)
    return out


def ganzhi_datetime_parts(dt: datetime) -> dict:
    """任意时刻的干支历要素（六爻/梅花/奇门起卦用）。"""
    lunar = get_lunar(dt)
    ec = lunar.getEightChar()
    return {
        "年干支": ec.getYear(),  # 立春界
        "月干支": ec.getMonth(),
        "日干支": ec.getDay(),
        "时干支": ec.getTime(),
        "时辰": SHICHEN[shichen_index(dt.hour)],
        "农历月": abs(lunar.getMonth()),
        "农历日": lunar.getDay(),
        "节气": _nearest_jieqi(lunar),
    }


def _nearest_jieqi(lunar) -> str:
    try:
        table = lunar.getJieQiTable()
        if table:
            name = list(table.keys())[-1]
            return name
    except Exception:
        pass
    return ""


def lunar_parts_for_chenggu(dt: datetime) -> dict:
    """称骨用：农历年干支/月/日/时辰。"""
    lunar = get_lunar(dt)
    ec = lunar.getEightChar()
    return {
        "年干支": ec.getYear(),
        "农历月": abs(lunar.getMonth()),
        "农历日": lunar.getDay(),
        "时辰序": shichen_index(dt.hour) + 1,  # 子=1...亥=12
        "农历年月日": f"{lunar.getMonthInChinese()}月{lunar.getDayInChinese()}",
    }
