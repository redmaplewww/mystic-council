"""数据集驱动的抽取式占卜引擎：塔罗 / 卢恩 / 欧甘 / 扑克 / 求签 / 测字。

共同协议：用户仪式抽取（ritual 提供 picks/choices）优先，否则审计随机源抽取；
抽取结果与随机 seed 全部落盘可复现。
"""

from __future__ import annotations

import json
from datetime import datetime
from importlib import resources
from pathlib import Path

from . import register, EngineError, rng_for

DATA_DIR = Path(__file__).parent.parent / "data"


def _load(fname: str) -> dict:
    p = DATA_DIR / fname
    if not p.exists():
        raise EngineError(f"数据文件缺失: {fname}")
    return json.loads(p.read_text(encoding="utf-8"))


# ---------------- 塔罗 ----------------

SPREADS = {
    "three": [("过去/根源", 3), ("现在/核心", 3), ("未来/走向", 3)],
    "five": [("现状", 5), ("障碍", 5), ("外部助力", 5), ("建议", 5), ("结果", 5)],
    "celtic": ["1现状", "2障碍", "3根基", "4近因", "5可能结果", "6近未来",
               "7自我", "8环境", "9希望与恐惧", "10最终结局"],
}


@register("tarot")
def tarot_cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    deck = _load("tarot.json")["cards"]
    spread_key = "three"
    if inp.question_type in ("career", "wealth", "marriage", "event"):
        spread_key = "five"
    if ritual and ritual.get("spread"):
        spread_key = str(ritual["spread"]) if str(ritual["spread"]) in SPREADS else spread_key
    positions = SPREADS[spread_key]
    n = len(positions)

    rng = rng_for(seed, "tarot")
    picks = None
    if ritual and ritual.get("picks"):
        try:
            picks = [int(x) for x in ritual["picks"]]
            if len(picks) != n or any(not (0 <= i < 78) for i in picks) or len(set(picks)) != n:
                picks = None
        except Exception:
            picks = None
    if picks is None:
        picks = rng.sample(range(len(deck)), n)

    drawn = []
    for idx, pos in zip(picks, positions):
        card = deck[idx]
        reversed_ = rng.random() < 0.35
        drawn.append({
            "牌位": pos if isinstance(pos, str) else pos[0],
            "牌名": card["name"] + (f"（{card['en']}）" if card.get("en") else ""),
            "正逆": "逆位" if reversed_ else "正位",
            "牌义": card["reversed"] if reversed_ else card["upright"],
        })
    return {
        "牌阵": f"{spread_key}（{n}张）",
        "抽取方式": "用户亲选" if (ritual and ritual.get("picks")) else "审计随机抽取（seed留档）",
        "抽牌": drawn,
        "断法要领": "以问事定牌阵焦点，逐位解读后连缀成叙事；逆位示能量受阻或内转",
    }


# ---------------- 卢恩符文 ----------------

RUNES = [
    ("Fehu", "菲胡/家畜", "财富、丰收、流动的能量", True), ("Uruz", "乌鲁兹/野牛", "力量、健康、野性活力", True),
    ("Thurisaz", "索里萨兹/荆棘", "防御、危机、迟疑与考验", True), ("Ansuz", "安苏兹/神谕", "智慧、沟通、神圣启示", False),
    ("Raidho", "莱多/旅程", "旅行、节奏、过程", True), ("Kenaz", "肯纳兹/火炬", "光明、技艺、真知", True),
    ("Gebo", "吉宝/礼物", "馈赠、交换、伙伴", False), ("Wunjo", "温佑/喜悦", "喜悦、和谐、圆满", True),
    ("Hagalaz", "哈格拉兹/冰雹", "突变、破除、不可控之力", False), ("Nauthiz", "瑙迪兹/需要", "匮乏、忍耐、必要之苦", True),
    ("Isa", "伊萨/冰", "静止、凝滞、冷静", False), ("Jera", "耶拉/收成", "循环、因果、按时收获", False),
    ("Eihwaz", "艾瓦兹/紫杉", "坚韧、转折、生死之门", False), ("Perthro", "佩斯罗/骰盅", "命运、机运、未知", True),
    ("Algiz", "阿尔吉兹/麋鹿角", "保护、屏障、灵性护卫", True), ("Sowilo", "索维罗/太阳", "胜利、光、意志", False),
    ("Tiwaz", "提瓦兹/提尔之箭", "正义、牺牲、胜利", True), ("Berkana", "贝卡纳/桦树", "新生、成长、治愈", True),
    ("Ehwaz", "艾瓦兹/马", "信任、协作、行进", True), ("Mannaz", "曼纳兹/人类", "自我、社群、智性", True),
    ("Laguz", "拉古兹/水", "直觉、情感、流动", True), ("Ingwaz", "英格瓦兹/种子神", "孕育、潜能、蓄势", False),
    ("Dagaz", "达嘎兹/黎明", "突破、转化、临界点", False), ("Othala", "欧萨拉/家园", "传承、家族、疆界", True),
    ("Wyrd", "命运空白符", "不可知之命、留白", False),
]
RUNE_POS = [("过去之因", 3), ("当下之境", 3), ("指引之路", 3)]


@register("runes")
def runes_cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    rng = rng_for(seed, "runes")
    idxs = rng.sample(range(len(RUNES)), 3)
    drawn = []
    for idx, (pos, _) in zip(idxs, RUNE_POS):
        name, zh, meaning, reversible = RUNES[idx]
        reversed_ = reversible and rng.random() < 0.4
        drawn.append({
            "位置": pos, "符文": f"{name}（{zh}）", "正逆": "倒置" if reversed_ else "正立",
            "含义": (meaning + "（能量受阻/内转）") if reversed_ else meaning,
        })
    return {
        "体系": "老弗萨克 Elder Futhark 24符 + Wyrd 空白符",
        "抽取": "审计随机抽取（seed留档）",
        "三符": drawn,
        "断法要领": "北欧传统直言风格：给出警示与建议，不做粉饰",
    }


# ---------------- 欧甘树文 ----------------

OGHAM = [
    ("Beth", "桦树", "开端、净化、新的起点"), ("Luis", "花楸", "守护、洞察、灵视"),
    ("Fearn", "赤杨", "护佑、预言、水畔智慧"), ("Saille", "柳", "月亮、直觉、顺应"),
    ("Nion", "梣树", "连接、海洋、内在秩序"), ("Uath", "山楂", "考验、禁闭、周期"),
    ("Duir", "橡树", "力量、门户、坚固"), ("Tinne", "冬青", "平衡、抗争、坚守"),
    ("Coll", "榛树", "灵感、智慧之井"), ("Quert", "野苹果", "选择、美、丰饶"),
    ("Muin", "葡萄藤", "收获、放纵、联结"), ("Gort", "常春藤", "缠缚、追寻、渐进"),
    ("nGétal", "蕨", "治愈、回溯、清理"), ("Straif", "黑刺李", "转变之难、防护"),
    ("Ruis", "接骨木", "终结、循环之末"), ("Ailm", "冷杉", "远见、清晰、挺立"),
    ("Onn", "金雀花", "聚集、蓄力"), ("Úr", "石楠", "疗愈、内在之火"),
    ("Eadha", "白杨", "语言、预言之风"), ("Idho", "紫杉", "转化、死亡与重生"),
    # Forfeda 补充五符
    ("Éabhadh", "白杨之友", "平衡、灵性联结"), ("Ór", "纺锤木", "礼物、技艺完成"),
    ("Uilleann", "蜜酒草", "甜蜜、社交"), ("Ifin", "松", "清晰、远观"),
    ("Eamhancholl", "双榛", "智慧合一、庇护"),
]


@register("ogham")
def ogham_cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    rng = rng_for(seed, "ogham")
    idxs = rng.sample(range(len(OGHAM)), 3)
    pos = ["我之立场", "处境所示", "出路指引"]
    drawn = [{"位置": p, "树文": f"{OGHAM[i][0]}（{OGHAM[i][1]}）", "含义": OGHAM[i][2]} for i, p in zip(idxs, pos)]
    return {"体系": "凯尔特欧甘树文（20本源+5补充）", "三支": drawn,
            "断法要领": "以树之物性与神话作'教导式'解读，重过程智慧而非断言结果"}


# ---------------- 扑克占卜 ----------------

PLAY_SUITS = {"红心": "情感与家庭", "方片": "金钱与事务", "梅花": "行动与社交", "黑桃": "挑战与思绪"}
RANK_MEAN = {1: "新开始、种子", 2: "选择、伙伴", 3: "增长、消息", 4: "稳定、基础", 5: "变动、不安",
             6: "调和、顺遂", 7: "考验、反思", 8: "推进、力量", 9: "接近完成", 10: "周期圆满",
             11: "年轻人/消息（J）", 12: "成熟女性/内在力量（Q）", 13: "成熟男性/权威（K）"}


@register("cartomancy")
def cartomancy_cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    rng = rng_for(seed, "cartomancy")
    deck = [(s, r) for s in PLAY_SUITS for r in range(1, 14)]
    drawn = rng.sample(deck, 3)
    cards = []
    for (suit, rank), pos in zip(drawn, ["过去/因", "现在/势", "未来/果"]):
        label = "A" if rank == 1 else {11: "J", 12: "Q", 13: "K"}.get(rank, str(rank))
        cards.append({"牌位": pos, "牌": f"{suit}{label}",
                      "含义": f"{PLAY_SUITS[suit]}之{RANK_MEAN[rank]}"})
    return {"体系": "Cartomancy 标准扑克占卜（52张，三牌阵）", "抽牌": cards,
            "断法要领": "花色定领域、数字定进程，三张联读成叙事"}


# ---------------- 求签（观音灵签） ----------------

@register("qiuqian")
def qiuqian_cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    data = _load("guanyin.json")
    lots: list[dict] = data["lots"]
    if not lots:
        raise EngineError("签文库为空")
    rng = rng_for(seed, "qiuqian")
    lot = rng.choice(lots)
    return {
        "抽取方式": "审计随机摇签（seed留档）",
        "签号": f"第{lot['no']}签",
        "典故": lot.get("name", ""),
        "吉凶": lot.get("grade", "") or "未标注",
        "签诗": lot.get("poem", ""),
        "四句浅释": lot.get("jieyue", ""),
        "签语": lot.get("qianyu", ""),
        "仙机": lot.get("xianji", ""),
        "数据版本": data.get("version", "") + "·" + data.get("source", ""),
        "断法要领": "以签诗定吉凶基调，仙机分类断（问何事取何断），结合典故情节解事",
    }


# ---------------- 测字 ----------------

@register("cezi")
def cezi_cast(inp, moment: datetime, ritual: dict | None, seed: str) -> dict:
    ch = (inp.extras.get("char") or (ritual or {}).get("char") or "").strip()
    if len(ch) < 1:
        raise EngineError("测字需要提供一个汉字（extras.char）")
    ch = ch[0]
    from .calendar import ganzhi_datetime_parts
    parts = ganzhi_datetime_parts(moment)
    return {
        "所测之字": ch,
        "测字时刻": f"{parts['日干支']}日{parts['时辰']}时（时辰五行参与拆解）",
        "拆解提示": [
            f"字形结构：可拆为部件、增损笔画、观其象形",
            f"字义引申：本义→引申义→与会问之事的取象",
            f"五行笔画：以笔画数与部件五行论生克",
        ],
        "说明": "测字无固定排盘，由本派宗师依拆字法当场推演（LLM 主导型门派）",
    }
