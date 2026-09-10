"""奇门遁甲 / 大六壬 / 太乙神数引擎（kentang2017 系库适配层）。

kentang 库用绝对 `import config`（kinqimen 与 kintaiyi 都有 config/jieqi 顶层模块，会互相污染），
导入时临时把各自包目录插到 sys.path 首位并清除共享模块缓存；from-import 完成后各自持有绑定，
两个库可在同一进程共存。输出为繁体中文（保留原貌）。
"""

from __future__ import annotations

import os
import sys
from datetime import datetime

from . import register, EngineError
from .calendar import get_lunar

_KENTANG_CACHE: dict[str, object] = {}
_SHARED_MODULES = ("config", "jieqi", "taiyidict")


def _import_kentang(pkg_name: str, module_name: str):
    key = f"{pkg_name}.{module_name}"
    if key in _KENTANG_CACHE:
        return _KENTANG_CACHE[key]
    pkg = __import__(pkg_name)
    pkg_dir = os.path.dirname(pkg.__file__)
    sys.path.insert(0, pkg_dir)
    for m in _SHARED_MODULES:
        sys.modules.pop(m, None)
    try:
        mod = __import__(f"{pkg_name}.{module_name}", fromlist=[module_name])
    finally:
        try:
            sys.path.remove(pkg_dir)
        except ValueError:
            pass
        for m in _SHARED_MODULES:
            sys.modules.pop(m, None)
    _KENTANG_CACHE[key] = mod
    return mod


def _trim(pan: dict, max_list: int = 12) -> dict:
    """裁剪过长的盘面字段，保留核心。"""
    out = {}
    for k, v in pan.items():
        if isinstance(v, dict):
            out[k] = dict(list(v.items())[:max_list])
        else:
            out[k] = v
    return out


@register("qimen")
def qimen_cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    Qimen = _import_kentang("kinqimen", "kinqimen").Qimen

    q = Qimen(moment.year, moment.month, moment.day, moment.hour, moment.minute)
    pan = q.pan(1)  # 1 = 拆补法
    return {
        "占时": f"{moment:%Y-%m-%d %H:%M}",
        "排盘法": "时家奇门·转盘·拆补法（kinqimen 库原样输出，繁体保留）",
        **_trim(pan),
        "断法要领": "以用神所落宫位为主，看天地盘干组合格局（如青龙返首/飞鸟跌穴/刑格悖格），八门吉凶与八神助制合参；方位择吉看吉门吉格之方",
    }


@register("liuren")
def liuren_cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    Liuren = _import_kentang("kinliuren", "kinliuren").Liuren

    lunar = get_lunar(moment)
    try:
        jie = lunar.getPrevJie()
        jieqi = jie.getName()
    except Exception:
        jieqi = list(lunar.getJieQiTable().keys())[-1]
    cmonth = f"{lunar.getMonthInChinese()}月"
    daygz = lunar.getDayInGanZhiExact()
    hourgz = lunar.getTimeInGanZhi()
    day_zone = moment.hour in range(5, 17)  # 昼贵/夜贵

    lr = Liuren(jieqi, cmonth, daygz, hourgz)
    r = lr.result(1 if day_zone else 0)
    tiandi = r.get("天地盤") or {}
    return {
        "占时": f"{moment:%Y-%m-%d %H:%M}（{daygz}日{hourgz}时，{jieqi}将）",
        "昼夜": "昼贵" if day_zone else "夜贵",
        "四课": r.get("四課") or r.get("四课"),
        "三传": r.get("三傳") or r.get("三传"),
        "格局": r.get("格局"),
        "天地盘": {"天盘": tiandi.get("天盤"), "地盘": tiandi.get("地盤"), "天将": tiandi.get("天將")},
        "断法要领": "四课审象、三传观事之始终（初传发端、中传进程、末传结局）；十二天将定人事；神煞与年命参断",
        "输出说明": "kinliuren 库原样输出（繁体）",
    }


@register("taiyi")
def taiyi_cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    Taiyi = _import_kentang("kintaiyi", "kintaiyi").Taiyi

    t = Taiyi(moment.year, moment.month, moment.day, moment.hour, moment.minute)
    year_kook = t.kook(0, 0)   # 年计·太乙统宗
    hour_kook = t.kook(3, 0)   # 时计
    return {
        "占时": f"{moment:%Y-%m-%d %H:%M}",
        "年计": {"局": year_kook.get("文"), "数": year_kook.get("數"), "纪年": year_kook.get("年"),
                 "积年": year_kook.get("積年數")},
        "时计": {"局": hour_kook.get("文"), "数": hour_kook.get("數")},
        "断法定位": "太乙专推天时国运大势（主客胜负、水旱灾祥、行业大周期），对个人具体事务只作宏观背景参断",
        "输出说明": "kintaiyi 库输出（繁体），太乙积年按《太乙统宗》",
    }
