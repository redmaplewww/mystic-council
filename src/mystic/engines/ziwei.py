"""紫微斗数引擎（iztro-py，iztro 移植）：安星排盘 + 自建中文映射。

iztro-py 的 language 参数不生效（已知问题），此处用其内置 zh_CN 词典拍平映射。
"""

from __future__ import annotations

from datetime import datetime

from . import register, EngineError
from .calendar import parse_birth_datetime, iztro_time_index


def _zh_map() -> dict[str, str]:
    """拍平 iztro_py 的嵌套中文词典 → {key: 中文}。"""
    try:
        from iztro_py.i18n.locales.zh_CN import translations as T
    except ImportError as e:
        raise EngineError(f"iztro-py 词典不可用: {e}")
    flat: dict[str, str] = {}

    def walk(node):
        if isinstance(node, dict):
            if all(isinstance(v, str) for v in node.values()):
                flat.update(node)
            else:
                for v in node.values():
                    walk(v)

    walk(T)
    return flat


_ZH: dict[str, str] | None = None


def _tr(value):
    if isinstance(value, str) and value in _ZH:
        return _ZH[value]
    return value


def _translate(node):
    if isinstance(node, dict):
        return {k: _translate(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_translate(x) for x in node]
    return _tr(node)


@register("ziwei")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    global _ZH
    if not inp.birth.has_date:
        raise EngineError("紫微斗数需要出生年月日+时辰+性别")
    if inp.birth.gender is None:
        raise EngineError("紫微斗数需要性别（决定大限顺逆）")
    try:
        from iztro_py import by_solar, by_lunar
    except ImportError as e:
        raise EngineError(f"iztro-py 不可用: {e}")

    if _ZH is None:
        _ZH = _zh_map()

    dt, t_unknown = parse_birth_datetime(inp)
    t_idx = iztro_time_index(dt.hour)
    gender = "男" if inp.birth.gender == "male" else "女"

    if inp.birth.calendar == "lunar":
        y, m, d = (int(x) for x in inp.birth.date.split("-"))
        r = by_lunar(f"{y}-{m}-{d}", t_idx, gender, True, "zh-CN")
    else:
        r = by_solar(f"{dt.year}-{dt.month}-{dt.day}", t_idx, gender, True, "zh-CN")
    raw = r.model_dump() if hasattr(r, "model_dump") else dict(r)

    board = _translate(raw)
    palaces = []
    for p in board.get("palaces", []):
        entry = {
            "宫": p.get("name"),
            "干支": f"{p.get('heavenly_stem','')}{p.get('earthly_branch','')}",
            "主星": [f"{s['name']}({s.get('brightness') or '—'}{'·' + s['mutagen'] if s.get('mutagen') else ''})"
                     for s in p.get("major_stars", [])],
            "辅星": [s["name"] for s in p.get("minor_stars", [])],
            "主星四化": [f"{s['name']}化{s['mutagen']}" for s in p.get("major_stars", []) if s.get("mutagen")],
            "宫位标志": [k for k in ("is_body_palace",) if p.get(k)],
        }
        if p.get("is_original_palace"):
            entry["注"] = "先天盘"
        palaces.append(entry)

    ming = board.get("soul") or ""
    return {
        "生辰": f"{board.get('solar_date','')}（农历{board.get('lunar_date','')} {board.get('time','')}）",
        "五行局": board.get("five_elements_class"),
        "命主": board.get("soul"),
        "身主": board.get("body"),
        "八字时辰索引": t_idx,
        "十二宫": palaces,
        "断法要领": "以命宫为纲，观主星组合（如杀破狼/机月同梁/紫府朝垣）与四化，参三方四正，大限流年叠断",
        "时辰未知提示": "时辰未知按午时起盘，命宫或偏移一宫" if t_unknown else "",
    }
