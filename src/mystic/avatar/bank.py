"""访谈题库加载：data/avatar_questions.json（缓存 + 校验）。"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

BANK_FILE = Path(__file__).parent.parent / "data" / "avatar_questions.json"


@lru_cache
def load_bank() -> dict:
    data = json.loads(BANK_FILE.read_text(encoding="utf-8"))
    ids = [q["id"] for q in data["questions"]]
    assert len(ids) == len(set(ids)), "题库存在重复 id"
    for q in data["questions"]:
        assert q.get("kind") in ("choice", "text", "short_text", "event"), f"非法题型: {q['id']}"
        if q["kind"] == "choice":
            assert q.get("options"), f"选择题缺 options: {q['id']}"
    return data


def questions() -> list[dict]:
    return load_bank()["questions"]


def calibration_questions() -> list[dict]:
    return load_bank()["calibration"]


def get_question(question_id: str) -> dict | None:
    return next((q for q in questions() if q["id"] == question_id), None)


def get_calibration_question(question_id: str) -> dict | None:
    return next((q for q in calibration_questions() if q["id"] == question_id), None)


def tier_ids() -> dict[int, list[str]]:
    """各档题目 id 清单（完整度推导用）。"""
    out: dict[int, list[str]] = {}
    for q in questions():
        out.setdefault(q["tier"], []).append(q["id"])
    return out


def question_view(q: dict) -> dict:
    """给前端的题目视图（剥离 updates 等内部字段）。"""
    if q["kind"] == "choice":
        view = {"id": q["id"], "tier": q["tier"], "kind": "choice", "text": q["text"],
                "domain": q["domain"], "order": q.get("order", 0),
                "options": [{"id": o["id"], "label": o["label"]} for o in q["options"]]}
    elif q["kind"] == "event":
        view = {"id": q["id"], "tier": q["tier"], "kind": "event", "text": q["text"],
                "domain": q["domain"], "order": q.get("order", 0), "hint": q.get("hint", ""),
                "tag_options": [t["tag"] for t in q["tag_options"]]}
    else:
        view = {"id": q["id"], "tier": q["tier"], "kind": q["kind"], "text": q["text"],
                "domain": q["domain"], "order": q.get("order", 0), "hint": q.get("hint", "")}
    return view


def calibration_view(q: dict) -> dict:
    return {"id": q["id"], "text": q["text"],
            "options": [{"id": o["id"], "label": o["label"]} for o in q["options"]]}
