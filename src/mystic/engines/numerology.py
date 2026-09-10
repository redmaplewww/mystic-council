"""数字命理引擎（毕达哥拉斯体系）：生命灵数/表达数/灵魂数/个性数/个人年。

中文名取拼音字母映射（A-I=1..9, J-R=1..9, S-Z=1..9 循环）。
"""

from __future__ import annotations

from datetime import datetime

from . import register, EngineError
from .calendar import parse_birth_datetime

LETTER_NUM = {}
for i, ch in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    LETTER_NUM[ch] = (i % 9) + 1

VOWELS = set("AEIOU")

MEANINGS = {
    1: {"关键词": "开创、独立、领导", "课题": "学会独立自主而不孤傲"},
    2: {"关键词": "合作、敏感、平和", "课题": "在关系中保持自我边界"},
    3: {"关键词": "表达、创意、社交", "课题": "专注落地，避免精力分散"},
    4: {"关键词": "稳定、秩序、务实", "课题": "在条理中不失弹性"},
    5: {"关键词": "自由、变化、冒险", "课题": "在自由与承诺间取得平衡"},
    6: {"关键词": "责任、关怀、家庭", "课题": "付出而不控制，服务而不牺牲"},
    7: {"关键词": "分析、内省、求真", "课题": "入世联结，避免过度抽离"},
    8: {"关键词": "权力、财富、执行", "课题": "善用物质力量而不为其所役"},
    9: {"关键词": "博爱、理想、奉献", "课题": "放下执念，成就大我"},
    11: {"关键词": "灵感、直觉、灵性通道（大师数）", "课题": "以高敏感服务他人而不耗竭"},
    22: {"关键词": "建筑大师数、宏大建构", "课题": "把远见落成现实"},
    33: {"关键词": "导师大师数、无条件的爱", "课题": "引领而不救世情结"},
}

PERSONAL_YEAR = {
    1: "播种年：开新局、立目标、宜主动",
    2: "孕育年：养关系、蓄资源、宜耐心",
    3: "生发年：创意表达、社交拓展、易分心",
    4: "筑基年：打地基、理财务、宜踏实",
    5: "转折年：变化与机会并至、防冲动",
    6: "责任年：家庭事务、承诺兑现、宜担当",
    7: "内省年：学习研究、休整充电、宜独处",
    8: "收获年：事业财务发力、成果兑现",
    9: "收尾年：放手清理、总结过渡、备新循环",
}


def _reduce(n: int, keep_master: bool = True) -> int:
    while n > 9:
        if keep_master and n in (11, 22, 33):
            return n
        n = sum(int(d) for d in str(n))
    return n


def _pinyin_upper(name: str) -> str:
    try:
        from pypinyin import Style, lazy_pinyin
    except ImportError:
        # 无 pypinyin 时退化为按 Unicode 码值（近似），并提示
        return "".join(chr((ord(c) % 26) + 65) for c in name if "\u4e00" <= c <= "\u9fff") or name.upper()
    parts = lazy_pinyin(name, style=Style.NORMAL)
    return "".join(p.upper() for p in parts)


@register("numerology")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    dt, _ = parse_birth_datetime(inp)
    y, m, d = dt.year, dt.month, dt.day

    life_path = _reduce(_reduce(m, False) + _reduce(d, False) + _reduce(y, False))
    birthday_num = _reduce(d)
    personal_year = _reduce(_reduce(m, False) + _reduce(d, False) + _reduce(moment.year, False), keep_master=False)

    name_letters = ""
    name_note = ""
    if inp.name:
        letters = _pinyin_upper(inp.name)
        name_letters = "".join(c for c in letters if c.isalpha())
        name_note = f"姓名「{inp.name}」按拼音 {name_letters or '(无法转写)'} 计算字母数"

    result = {
        "出生日期": f"{y}-{m:02d}-{d:02d}",
        "生命灵数": {"数字": life_path, **MEANINGS.get(life_path, {})},
        "生日数": {"数字": birthday_num, **MEANINGS.get(birthday_num, {})},
        "个人年": {"年份": moment.year, "数字": personal_year, "提示": PERSONAL_YEAR.get(personal_year, "")},
        "姓名字母计算": name_note,
    }
    if name_letters:
        total = sum(LETTER_NUM[c] for c in name_letters if c in LETTER_NUM)
        expr = _reduce(total)
        soul = _reduce(sum(LETTER_NUM[c] for c in name_letters if c in VOWELS))
        pers = _reduce(sum(LETTER_NUM[c] for c in name_letters if c not in VOWELS))
        result.update({
            "表达数": {"数字": expr, "含义": "先天潜能与人生方向", **MEANINGS.get(expr, {})},
            "灵魂数": {"数字": soul, "含义": "内在渴望", **MEANINGS.get(soul, {})},
            "个性数": {"数字": pers, "含义": "外界所见的你", **MEANINGS.get(pers, {})},
        })
    else:
        result["提示"] = "未提供姓名，仅计算生日系数字（生命灵数/生日数/个人年）"
    return result
