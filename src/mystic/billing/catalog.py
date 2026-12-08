"""套餐价目表与动作扣费标准：全站商业化的单一真相源（M2）。

价格刻意保持一次性点数包（无订阅），所有金额单位为美分。
"""

from __future__ import annotations

# 三档一次性点数包
PACKS: dict[str, dict] = {
    "starter": {
        "id": "starter",
        "name_zh": "Starter",
        "name_en": "Starter",
        "amount_cents": 999,
        "credits": 100,
        "popular": False,
        "desc_zh": "三席极速试评，适合第一次提问。",
        "desc_en": "A quick three-oracle reading for your first question.",
    },
    "oracle": {
        "id": "oracle",
        "name_zh": "Oracle",
        "name_en": "Oracle",
        "amount_cents": 1999,
        "credits": 260,
        "popular": True,
        "desc_zh": "六席精华议会，含完整辩论与综述。",
        "desc_en": "A six-oracle council with full debate and synthesis.",
    },
    "blueprint": {
        "id": "blueprint",
        "name_zh": "Blueprint",
        "name_en": "Blueprint",
        "amount_cents": 3999,
        "credits": 600,
        "popular": False,
        "desc_zh": "全量门派 + 五年星轨深度推演。",
        "desc_en": "Every ready school plus a deep five-year star track.",
    },
}

# 动作扣费表（Credits）
ACTION_COSTS: dict[str, int] = {
    "daily_oracle": 0,
    "avatar_build_calibrate": 0,
    "council_quick3": 10,
    "solo_cast": 10,
    "council_6": 40,
    "council_24": 80,
    "avatar_decision_read": 30,
    "avatar_decision_choose": 80,
    "avatar_panorama": 180,
    "avatar_chat": 1,
}

# 动作的中英文标签（前端价目表与账单展示）
ACTION_LABELS: dict[str, tuple[str, str]] = {
    "daily_oracle": ("每日一签", "Daily Oracle"),
    "avatar_build_calibrate": ("分身建档与校准", "Twin build & calibration"),
    "council_quick3": ("三席极速议会", "3-oracle council"),
    "solo_cast": ("单派详卦", "Single-school reading"),
    "council_6": ("六席议会", "6-oracle council"),
    "council_24": ("全量 24 派议会", "Full 24-school council"),
    "avatar_decision_read": ("分身决策会诊", "Twin decision reading"),
    "avatar_decision_choose": ("分身决策展开（3–5 年）", "Twin decision run (3–5 years)"),
    "avatar_panorama": ("全景人生推演（18 年）", "Panorama life run (18 years)"),
    "avatar_chat": ("分身对话（每条）", "Twin chat (per message)"),
}


def council_action_for_count(school_count: int) -> tuple[str, int]:
    """按参战门派数量返回 (动作名, 扣费)。"""
    count = max(0, int(school_count))
    if count <= 3:
        return "council_quick3", ACTION_COSTS["council_quick3"]
    if count <= 6:
        return "council_6", ACTION_COSTS["council_6"]
    return "council_24", ACTION_COSTS["council_24"]


def recommend_pack(missing_credits: int) -> str:
    """按缺口推荐最合适的一档点数包（缺口大于最大包时仍推荐最大包）。"""
    missing = max(0, int(missing_credits))
    if missing <= PACKS["starter"]["credits"]:
        return "starter"
    if missing <= PACKS["oracle"]["credits"]:
        return "oracle"
    return "blueprint"


def pack_public(pack: dict) -> dict:
    """可安全暴露给前端的套餐字段。"""
    return {k: pack[k] for k in
            ("id", "name_zh", "name_en", "amount_cents", "credits", "popular",
             "desc_zh", "desc_en")}
