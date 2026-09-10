"""玄空飞星引擎：元运 → 运盘/山盘/向盘三层飞星（下卦法）。

输入：住宅精确坐向（24山，如"子山午向"）+ 建造/入住年份。
v1 不含兼向替卦（下卦法），已在输出中标注。
"""

from __future__ import annotations

from datetime import datetime

from . import register, EngineError

# 24山 → 洛书宫（中宫5无山）
MOUNTAIN_PALACE = {}
for mountains, palace in [("壬子癸", 1), ("丑艮寅", 8), ("甲卯乙", 3), ("辰巽巳", 4),
                          ("丙午丁", 9), ("未坤申", 2), ("庚酉辛", 7), ("戌乾亥", 6)]:
    for m in mountains:
        MOUNTAIN_PALACE[m] = palace

PALACE_NAME = {1: "坎(北)", 2: "坤(西南)", 3: "震(东)", 4: "巽(东南)", 5: "中宫", 6: "乾(西北)",
               7: "兑(西)", 8: "艮(东北)", 9: "离(南)"}
# 洛书对宫
OPPOSITE = {1: 9, 9: 1, 2: 8, 8: 2, 3: 7, 7: 3, 4: 6, 6: 4}

# 24山阴阳：天元地元人元
YANG_MOUNTAINS = set("甲庚丙壬乾坤艮巽寅申巳亥")  # 12阳
# 其余为阴：乙辛丁癸子午卯酉辰戌丑未

# 顺飞路径：中5→乾6→兑7→艮8→离9→坎1→坤2→震3→巽4
FLY_ORDER = [5, 6, 7, 8, 9, 1, 2, 3, 4]


def fly(center: int, forward: bool) -> dict[int, int]:
    """入中顺飞/逆飞，返回各宫星数。"""
    out = {}
    for step, palace in enumerate(FLY_ORDER):
        star = center + step if forward else center - step
        out[palace] = (star - 1) % 9 + 1
    return out


def _parse_sitting(raw: str) -> tuple[str, str]:
    raw = raw.strip()
    hit = [ch for ch in raw if ch in MOUNTAIN_PALACE]
    if not hit:
        raise EngineError(f"无法识别24山坐向: {raw}")
    return hit[0], hit[1] if len(hit) > 1 else hit[0]


@register("xuangkong")
def cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    sitting_raw = (inp.extras.get("sitting") or "").strip()
    build_year_raw = (inp.extras.get("build_year") or "").strip()
    if not sitting_raw:
        raise EngineError("玄空飞星需要精确坐向（24山，如：子山午向），请在 extras.sitting 提供")
    if not build_year_raw:
        raise EngineError("玄空飞星需要建造/入住年份，请在 extras.build_year 提供")
    try:
        build_year = int(build_year_raw)
    except ValueError:
        raise EngineError(f"建造年份无效: {build_year_raw}")

    sitting, facing = _parse_sitting(sitting_raw)
    sit_palace, face_palace = MOUNTAIN_PALACE[sitting], MOUNTAIN_PALACE[facing]
    if face_palace != OPPOSITE[sit_palace]:
        # 允许"壬山丙向"这类标准对向；否则提示近似
        note = f"向首{facing}与坐山{sitting}非正对，按近似下卦处理"
    else:
        note = "正向下卦"

    yun = ((build_year - 1864) // 20) % 9 + 1
    yun_pan = fly(yun, forward=True)

    sit_star_center = yun_pan[sit_palace]
    face_star_center = yun_pan[face_palace]
    shan_pan = fly(sit_star_center, forward=sitting in YANG_MOUNTAINS)
    xiang_pan = fly(face_star_center, forward=facing in YANG_MOUNTAINS)

    # 排盘（3x3 文本格 + 明细）
    grid_palaces = [9, 1, 2, 6, 5, 7, 3, 8, 4]  # 视觉排列：上南下北左东右西（巽离坤/震中兑/艮坎乾）
    rows = []
    detail = []
    for p in grid_palaces:
        detail.append({
            "宫位": PALACE_NAME[p],
            "山星": shan_pan[p], "向星": xiang_pan[p], "运星": yun_pan[p],
            "备注": "坐宫" if p == sit_palace else ("向宫" if p == face_palace else ""),
        })
    for r in range(3):
        row = [f"{PALACE_NAME[p]} 山{shan_pan[p]}/向{xiang_pan[p]}/运{yun_pan[p]}" for p in grid_palaces[r * 3:r * 3 + 3]]
        rows.append(" | ".join(row))

    # 基本格局
    patterns = []
    if shan_pan[sit_palace] == yun and xiang_pan[face_palace] == yun:
        patterns.append("旺山旺向（当运丁财两旺之局）")
    if shan_pan[face_palace] == yun and xiang_pan[face_palace] == yun:
        patterns.append("双星到向（旺财为先，丁气稍弱）")
    if shan_pan[sit_palace] == yun and xiang_pan[sit_palace] == yun:
        patterns.append("双星到坐（旺丁为先，财气内敛）")
    if shan_pan[face_palace] == yun and xiang_pan[sit_palace] == yun:
        patterns.append("上山下水（丁财颠倒，宜静不宜动，需以布局化解）")
    if not patterns:
        patterns.append("常规格局，以向星与流年生克论旺衰")

    # 当年流年入中星（九星公式）
    d = moment.year
    while d > 9:
        d = sum(int(x) for x in str(d))
    annual_star = 11 - d if 11 - d < 10 else 1

    return {
        "坐向": f"{sitting}山{facing}向（{note}）",
        "元运": f"{build_year}年为{['一', '二', '三', '四', '五', '六', '七', '八', '九'][yun - 1]}运（{yun}入中）",
        "下卦说明": "v1 采用下卦法排盘，未含兼向替卦",
        "宅命盘": {"格局判定": patterns, "九宫明细": detail},
        "盘面（上南下北）": rows,
        "流年飞星": f"{moment.year}年入中星为{annual_star}（叠加宅盘论当年吉凶）",
        "断法要领": "山管人丁水管财：山星宜见实（坐山、高物），向星宜见水（朝向、动线、门窗）",
    }
