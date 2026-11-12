"""关键节点骨架提取：确定性命理时间轴 → 未来关键节点候选池。

三个时间轴来源（全部本地确定性引擎，零 LLM）：
- 八字：大运切换年（dayun_list 边界，10 年一步的十年运）
- 吠陀：Vimshottari 大运切换年
- 占星：未来时刻半年采样扫描行运，取土星/天王等慢星行运密集窗口
加人生域里程碑（按事实层年龄推导），合并去重（±1 年）后交给分身按方向排序取用。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from ..engines import EngineError, run_engine
from ..models import CouncilInput

PRIORITY = {"dayun": 40, "dasha": 35, "transit": 25, "milestone": 10}
KIND_CN = {"dayun": "八字大运切换", "dasha": "吠陀大运切换", "transit": "行运密集窗", "milestone": "人生里程碑"}


def _birth_input(birth: dict, name: str | None = None) -> CouncilInput | None:
    if not (birth or {}).get("date"):
        return None
    try:
        return CouncilInput(question="轨迹节点骨架", question_type="timing", birth=birth, name=name)
    except Exception:
        return None


def _age_at(birth: dict, year: int) -> Optional[int]:
    try:
        by = int(str(birth.get("date"))[:4])
        return year - by
    except Exception:
        return None


def _bazi_nodes(inp: CouncilInput, year_from: int, year_to: int) -> list[dict]:
    board = run_engine("bazi", inp, datetime.now().astimezone(), None, "skeleton")
    out = []
    for d in board.get("大运") or []:
        try:
            start_year = int(d.get("起始年份"))
        except (TypeError, ValueError):
            continue
        if year_from <= start_year <= year_to and d.get("序", 0) > 0:
            out.append({"year": start_year, "kind": "dayun", "sources": ["bazi"],
                        "label": f"八字换入{d.get('干支', '')}大运（{d.get('起始年龄', '?')}岁起）"})
    return out


def _vedic_nodes(inp: CouncilInput, year_from: int, year_to: int) -> list[dict]:
    board = run_engine("vedic", inp, datetime.now().astimezone(), None, "skeleton")
    dashas = (board.get("Vimshottari大运") or {}).get("大运序列") or []
    out = []
    for d in dashas:
        try:
            start_year = int(str(d.get("起", ""))[:4])
        except (TypeError, ValueError):
            continue
        if year_from <= start_year <= year_to:
            out.append({"year": start_year, "kind": "dasha", "sources": ["vedic"],
                        "label": f"吠陀进入{d.get('大运主星', '')}大运（约{d.get('年数', '?')}年）"})
    return out


def _astro_nodes(inp: CouncilInput, year_from: int, year_to: int) -> list[dict]:
    """半年采样扫描行运：慢星（土/天王）行运或 ≥2 条行运的窗口成节点。"""
    out = []
    slow = ("土星", "天王")
    seen_years: set[int] = set()
    moment = datetime(year_from, 1, 15, 12, 0, tzinfo=timezone(timedelta(hours=8)))
    end = datetime(year_to, 12, 15, 12, 0, tzinfo=timezone(timedelta(hours=8)))
    while moment <= end:
        board = run_engine("astrology", inp, moment.astimezone(), None, "skeleton")
        lines = board.get("当前行运") or []
        slow_hits = [ln for ln in lines if any(s in ln for s in slow)]
        if (len(slow_hits) >= 1 or len(lines) >= 2) and moment.year not in seen_years:
            seen_years.add(moment.year)
            sample = (slow_hits or lines)[:2]
            out.append({"year": moment.year, "kind": "transit", "sources": ["astrology"],
                        "label": "行运密集：" + "；".join(sample)[:90]})
        moment += timedelta(days=182)
    return out


def _milestone_nodes(birth: dict, family: str, year_from: int, year_to: int,
                     today: datetime) -> list[dict]:
    """人生域里程碑（按年龄与家庭状态推导，兜底性来源）。"""
    age0 = _age_at(birth, today.year)
    if age0 is None:
        return []
    out = []

    def add(year: int, label: str) -> None:
        if year_from <= year <= year_to:
            out.append({"year": year, "kind": "milestone", "sources": ["milestone"], "label": label})

    if family in ("单身无对象", "恋爱中") and 22 <= age0 <= 38:
        add(today.year + 2, f"婚恋关键窗口（约{age0 + 2}岁）")
    if 26 <= age0 <= 46:
        add(today.year + (3 if age0 >= 34 else 5), f"事业平台期抉择点（约{age0 + 3}岁+）")
    if age0 >= 44:
        add(today.year + 4, f"健康关注段（约{age0 + 4}岁）")
    return out[:3]


def _merge(cands: list[dict]) -> list[dict]:
    """±1 年去重合并：保留优先级最高的 kind，label 汇总来源。"""
    cands = sorted(cands, key=lambda c: (c["year"], -PRIORITY.get(c["kind"], 0)))
    merged: list[dict] = []
    for c in cands:
        if merged and c["year"] - merged[-1]["year"] <= 1:
            prev = merged[-1]
            if PRIORITY.get(c["kind"], 0) > PRIORITY.get(prev["kind"], 0):
                prev["year"], prev["kind"] = c["year"], c["kind"]
            if c["sources"][0] not in prev["sources"]:
                prev["sources"].append(c["sources"][0])
        else:
            merged.append(dict(c))
    return merged


def extract_skeleton(birth: dict, horizon_years: int = 10, today: Optional[datetime] = None,
                     family: str = "", name: str | None = None) -> list[dict]:
    """主入口：提取未来 horizon 年内的关键节点候选（按年份升序）。"""
    today = today or datetime.now().astimezone()
    year_from, year_to = today.year + 1, today.year + max(1, horizon_years)
    inp = _birth_input(birth, name)

    cands: list[dict] = []
    if inp is None:
        cands.extend(_milestone_nodes(birth, family, year_from, year_to, today))
        return _merge(cands)

    for maker in (_bazi_nodes, _vedic_nodes, _astro_nodes):
        try:
            cands.extend(maker(inp, year_from, year_to))
        except (EngineError, Exception):
            continue  # 缺出生时辰/出生地等 → 该时间轴静默跳过
    cands.extend(_milestone_nodes(birth, family or "", year_from, year_to, today))
    return _merge(cands)
