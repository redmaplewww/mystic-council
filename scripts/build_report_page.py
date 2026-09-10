"""存档 → 报告页面构建器。

用法：
  python scripts/build_report_page.py archives/8b7af97c75.md -o web/static/report.html

把议会存档（markdown，由 synthesize_node 生成）解析为结构化 JSON，
注入单文件 HTML 模板（内联 CSS/JS，双击即可离线打开）。
换任何一场议会存档重跑本脚本即可生成对应报告页。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent

AVATARS = {
    "八字命理": ("bazi", "🏮", "命理派"), "紫微斗数": ("ziwei", "⭐", "命理派"),
    "称骨算命": ("chenggu", "⚖️", "命理派"), "河洛理数": ("heluo", "🌀", "命理派"),
    "九星气学": ("jiuxing", "🧭", "世界流派"), "姓名学": ("naming", "📛", "命理派"),
    "西方占星": ("astrology", "🪐", "西方玄学"), "吠陀占星": ("vedic", "🕉️", "西方玄学"),
    "人类图": ("humandesign", "🧬", "现代综合派"), "玛雅历": ("mayan", "🌽", "世界流派"),
    "数字命理": ("numerology", "🔢", "西方玄学"), "六爻纳甲": ("liuyao", "💰", "卜筮派"),
    "梅花易数": ("meihua", "🌸", "卜筮派"), "奇门遁甲": ("qimen", "🏯", "三式殿"),
    "大六壬": ("liuren", "🐍", "三式殿"), "太乙神数": ("taiyi", "🌌", "三式殿"),
    "塔罗牌": ("tarot", "🃏", "西方玄学"), "扑克占卜": ("cartomancy", "♠️", "西方玄学"),
    "卢恩符文": ("runes", "ᚠ", "西方玄学"), "欧甘树文": ("ogham", "🌳", "世界流派"),
    "观音灵签": ("qiuqian", "🎋", "卜筮派"), "测字术": ("cezi", "✍️", "卜筮派"),
    "八宅风水": ("bazhai", "🏠", "风水派"), "玄空飞星": ("xuangkong", "🧭", "风水派"),
}
AVATAR_BY_NAME = {k: {"id": v[0], "avatar": v[1], "faction": v[2]} for k, v in AVATARS.items()}


def meta_of(name: str) -> dict:
    return AVATAR_BY_NAME.get(name, {"id": name, "avatar": "🔮", "faction": ""})


def parse_archive(md: str) -> dict:
    data: dict = {"schools": [], "tally": [], "debate": [], "highlights": []}

    m = re.search(r"^# 玄学议会·意见综述（(.+?)）", md, re.M)
    data["session_id"] = m.group(1) if m else ""
    m = re.search(r"\*\*所问\*\*：(.+?)（(\w+)）", md)
    data["question"], data["question_type"] = (m.group(1), m.group(2)) if m else ("", "general")
    m = re.search(r"\*\*生辰\*\*：(\{.+?\})", md)
    try:
        data["birth"] = json.loads(m.group(1)) if m else {}
    except Exception:
        data["birth"] = {}
    m = re.search(r"\*\*占问时刻\*\*：(\S+?)　\*\*参战门派\*\*：(\d+)　\*\*辩论轮数\*\*：(\d+)", md)
    if m:
        data["moment"], data["school_count"], data["round_num"] = m.group(1), int(m.group(2)), int(m.group(3))
    m = re.search(r"^> (.+)$", md, re.M)
    data["headline"] = m.group(1).strip() if m else ""

    # ── 一、多数派共识 ──
    sec1 = _section(md, "## 一、多数派共识", "## 二、辩论纪要")
    for block in re.split(r"\n### ", sec1)[1:]:
        lines = block.strip().split("\n")
        tm = re.match(r"(.+?)（(\d+)/(\d+) 票(，平票由议长裁定)?）", lines[0].strip())
        if not tm:
            continue
        topic = {
            "title": tm.group(1), "yes": int(tm.group(2)), "total": int(tm.group(3)),
            "tie_broken": bool(tm.group(4)),
        }
        body = "\n".join(lines[1:])
        cm = re.search(r"\*\*结论\*\*：(.*?)(?=\n\*\*支持理由\*\*|\n\*\*少数派异见\*\*|\Z)", body, re.S)
        topic["majority_claim"] = (cm.group(1).strip() if cm else "")
        topic["reasons"] = [
            {"school": r.group(1), "text": r.group(2).strip(), **meta_of(r.group(1))}
            for r in re.finditer(r"^- (.+?)：(.+)$", body, re.M)
        ]
        topic["dissent"] = [
            {"schools": _split_schools(d.group(1)), "claim": d.group(2).strip(),
             "school_meta": [meta_of(s) for s in _split_schools(d.group(1))]}
            for d in re.finditer(r"^- (.+?)：(.+)$", _after(body, "**少数派异见**"), re.M)
        ]
        data["tally"].append(topic)

    # ── 二、辩论纪要 ──
    sec2 = _section(md, "## 二、辩论纪要", "## 三、综合建议")
    headers = list(re.finditer(r"\*\*\[第\d+轮\].*?\*\*", sec2))
    for k, h in enumerate(headers):
        end = headers[k + 1].start() if k + 1 < len(headers) else len(sec2)
        speech = sec2[h.end():end].strip()
        m = re.match(r"\*\*\[第(\d+)轮\] (.+?)（(\w+)(?: → 驳 (.+?))?）\*\*", h.group(0))
        if not m:
            continue
        rnd, name, action, target = m.groups()
        data["debate"].append({
            "round": int(rnd), "school": name, "action": action,
            "target": (target or "").strip(), "speech": speech.strip(),
            **meta_of(name),
        })

    # ── 三、综合建议 ──
    m = re.search(r"## 三、综合建议\n\n(.*?)(?=\n## |\n---)", md, re.S)
    data["advice"] = m.group(1).strip() if m else ""

    # ── 四、精彩回合（可选）──
    for h in re.finditer(r"^- (.+)$", _section(md, "## 四、精彩回合", "## 附录"), re.M):
        data["highlights"].append(h.group(1))

    # ── 未出席/失败记录 ──
    data["failures"] = [
        {"text": f.group(1).strip()}
        for f in re.finditer(r"^- \[(.+?)\] (.+?)：(.+)$", _section(md, "## 未出席 / 失败记录", "## 附录"), re.M)
    ]

    # ── 附录：各派原始意见 ──
    sec5 = _section(md, "## 附录：各派原始意见", "---")
    for block in re.split(r"\n### ", sec5)[1:]:
        lines = block.strip().split("\n")
        hm = re.match(r"(.+?)（(.+?)，置信([\d.]+)）", lines[0].strip())
        if not hm:
            continue
        name = hm.group(1)
        body = "\n".join(lines[1:])
        sm = re.match(r"(.*?)(?=\n- |\Z)", body.strip(), re.S)
        data["schools"].append({
            "name": name, "grade": hm.group(2), "confidence": float(hm.group(3)),
            "stance": sm.group(1).strip() if sm else "",
            "findings": [f.group(1).strip() for f in re.finditer(r"^- (.+)$", body, re.M)],
            **meta_of(name),
        })

    m = re.search(r"\*免责声明：(.*?)\*\s*$", md, re.S)
    data["disclaimer"] = m.group(1).strip() if m else "本系统为传统文化研究与娱乐用途，所有结论不构成现实决策依据。"
    return data


def _split_schools(s: str) -> list[str]:
    return [x for x in re.split(r"[、,，]", s.strip()) if x]


def _section(md: str, start: str, end: str) -> str:
    i = md.find(start)
    if i < 0:
        return ""
    j = md.find(end, i)
    return md[i + len(start):j if j > 0 else len(md)]


def _after(text: str, marker: str) -> str:
    i = text.find(marker)
    return text[i:] if i >= 0 else ""


TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>玄学议会 · 意见综述</title>
<style>
:root{--bg:#0a0d1a;--card:#131731;--card2:#1a1f3f;--line:#2a3060;--gold:#d4af37;--gold2:#f0d878;
--ink:#e8e6d8;--dim:#8b90aa;--green:#4caf7d;--red:#e06c5a;--blue:#5a8fe0}
*{box-sizing:border-box;margin:0;padding:0}
::-webkit-scrollbar{width:10px;height:10px}
::-webkit-scrollbar-track{background:#0a0d1a}
::-webkit-scrollbar-thumb{background:#232a55;border-radius:5px}
::-webkit-scrollbar-thumb:hover{background:#32407a}
body{background:var(--bg);color:var(--ink);font-family:"Microsoft YaHei","PingFang SC",sans-serif;line-height:1.65}
body::before{content:"";position:fixed;inset:0;z-index:-1;pointer-events:none;background:
radial-gradient(1.5px 1.5px at 15% 25%,#fff6,transparent),radial-gradient(1px 1px at 65% 75%,#fff4,transparent),
radial-gradient(2px 2px at 85% 15%,#ffd97733,transparent),radial-gradient(1px 1px at 35% 85%,#fff5,transparent),
radial-gradient(ellipse at 50% -10%,#181f4d 0%,transparent 55%)}
a{color:var(--gold);text-decoration:none}
.wrap{max-width:1060px;margin:0 auto;padding:0 18px 80px}

/* ── 顶部 ── */
header.hero{text-align:center;padding:26px 10px 22px}
.hero .logo{font-size:2.6rem;letter-spacing:10px;color:var(--gold2);text-shadow:0 0 30px #d4af3766}
.hero .sub{color:var(--dim);letter-spacing:3px;margin-top:6px;font-size:.85rem}
.hero .headline{margin:22px auto 0;max-width:820px;font-size:1.18rem;color:var(--ink);
border:1px solid #d4af3744;border-radius:14px;padding:16px 22px;background:#d4af370a;
box-shadow:0 4px 30px #0004;font-weight:bold}
.hero .q{margin-top:14px;color:var(--gold);font-size:1.02rem}
.meta-chips{display:flex;flex-wrap:wrap;gap:8px;justify-content:center;margin-top:14px}
.chip{font-size:.74rem;padding:3px 12px;border:1px solid var(--line);border-radius:12px;color:var(--dim);background:var(--card)}

/* ── 导航 ── */
nav{position:sticky;top:0;z-index:40;background:#0a0d1acc;backdrop-filter:blur(8px);
border-bottom:1px solid var(--line);margin:10px -18px 26px;padding:8px 18px;display:flex;gap:6px;flex-wrap:wrap}
nav a{font-size:.85rem;color:var(--dim);padding:5px 14px;border-radius:8px}
nav a:hover,nav a.on{color:var(--gold2);background:#d4af371a;border-bottom:2px solid var(--gold)}

/* ── 区块 ── */
section{margin-bottom:34px}
h2.sec{display:flex;align-items:center;gap:10px;color:var(--gold2);font-size:1.1rem;letter-spacing:3px;
margin-bottom:16px}
h2.sec::after{content:"";flex:1;height:1px;background:linear-gradient(90deg,#d4af3755,transparent)}

/* 议题卡 */
.topic{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:20px;margin-bottom:18px;
box-shadow:0 4px 24px #0004}
.topic-head{display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px}
.topic-head h3{color:var(--ink);font-size:1.02rem}
.votebar{display:flex;align-items:center;gap:10px;margin:12px 0 4px}
.votetrack{flex:1;height:9px;background:#0d1124;border-radius:5px;overflow:hidden;border:1px solid var(--line)}
.votefill{height:100%;background:linear-gradient(90deg,#8a6d1f,var(--gold));border-radius:5px;width:0;
transition:width 1.2s cubic-bezier(.2,.8,.2,1)}
.votenum{color:var(--gold2);font-weight:bold;font-size:.95rem;white-space:nowrap}
.tie{font-size:.7rem;color:var(--red);border:1px solid #e06c5a55;padding:1px 8px;border-radius:8px}
.claim{background:var(--card2);border-left:3px solid var(--green);padding:13px 16px;border-radius:10px;margin:12px 0}
.claim .lb,.dissent .lb{color:var(--dim);font-size:.75rem;letter-spacing:2px;margin-bottom:4px}
.reasons{margin-top:10px}
.reason{display:flex;gap:10px;padding:9px 12px;border-radius:10px;background:#10142b;margin-bottom:8px;
font-size:.88rem;align-items:flex-start}
.reason .ava{font-size:1.25rem;line-height:1.2}
.reason .who{color:var(--gold2);font-weight:bold;margin-right:6px}
.dissent{background:var(--card2);border-left:3px solid var(--red);padding:13px 16px;border-radius:10px;margin:12px 0}
.dissent .sch{color:var(--red);font-weight:bold}

/* 辩论时间线 */
.filters{display:flex;flex-wrap:wrap;gap:7px;margin-bottom:16px}
.fbtn{font-size:.78rem;padding:4px 13px;border-radius:14px;border:1px solid var(--line);
color:var(--dim);background:var(--card);cursor:pointer;transition:.15s}
.fbtn.on{color:#14100a;background:var(--gold);border-color:var(--gold);font-weight:bold}
.round-tag{color:var(--blue);font-size:.8rem;letter-spacing:2px;margin:22px 0 10px;display:flex;align-items:center;gap:10px}
.round-tag::after{content:"";flex:1;height:1px;background:#2a306088}
.turn{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin-bottom:14px;
position:relative;box-shadow:0 3px 18px #0003}
.turn.attack{border-left:3px solid var(--red)}
.turn.hold{border-left:3px solid var(--blue)}
.turn.concede{border-left:3px solid var(--green)}
.turn-head{display:flex;align-items:center;gap:9px;flex-wrap:wrap;margin-bottom:8px}
.turn-head .ava{font-size:1.5rem}
.turn-head .who{color:var(--gold2);font-weight:bold}
.act{font-size:.72rem;padding:2px 10px;border-radius:9px;letter-spacing:1px;vertical-align:middle}
.act.attack{background:#3a1d1d;color:var(--red)}
.act.hold{background:#1d2a3a;color:var(--blue)}
.act.concede{background:#1d3a2a;color:var(--green)}
.turn .tgt{font-size:.78rem;color:var(--dim)}
.speech{font-size:.92rem;color:#d5d3c5;white-space:pre-wrap}

/* 附录门派卡 */
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:14px}
.sch{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}
.sch-head{display:flex;align-items:center;gap:10px;margin-bottom:8px}
.sch-head .ava{font-size:1.6rem}
.sch-head .nm{font-weight:bold;color:var(--gold2)}
.sch-head .fac{font-size:.7rem;color:var(--dim)}
.grade{margin-left:auto;font-size:.72rem;padding:2px 10px;border-radius:9px;background:#262c50;color:var(--gold2)}
.grade.deg{color:var(--red)}
.conf{height:5px;background:#0d1124;border-radius:3px;margin:8px 0 10px;overflow:hidden}
.conf i{display:block;height:100%;background:linear-gradient(90deg,#8a6d1f,var(--gold))}
.stance{font-size:.86rem;color:#cfcdbe}
.findings{margin-top:9px;font-size:.8rem;color:var(--dim)}
.findings li{margin:4px 0 4px 16px}

/* 建议/亮点 */
.advice{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:20px;font-size:.93rem;white-space:pre-wrap}
.hl{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:13px 16px;margin-bottom:10px;
font-size:.9rem;color:#d5d3c5}
.hl::before{content:"◆ ";color:var(--gold)}
footer{text-align:center;color:#555b78;font-size:.75rem;padding:26px 16px;border-top:1px solid #1c2145}
.fade{opacity:0;transform:translateY(14px);transition:.6s}
.fade.in{opacity:1;transform:none}
@media print{nav{display:none}body::before{display:none}.topic,.turn,.sch{break-inside:avoid}}
</style>
</head>
<body>
<div class="wrap">
<header class="hero">
  <div class="logo">☯ 玄学议会</div>
  <div class="sub">MYSTIC COUNCIL · 专家团意见综述</div>
  <div class="q" id="q"></div>
  <div class="headline" id="headline"></div>
  <div class="meta-chips" id="chips"></div>
</header>
<nav id="nav">
  <a href="#sec-consensus">共识表决</a><a href="#sec-debate">辩论纪要</a>
  <a href="#sec-advice">综合建议</a><a href="#sec-appendix">各派原论</a>
</nav>

<section id="sec-consensus">
  <h2 class="sec">⚖️ 共识表决</h2>
  <div id="topics"></div>
</section>

<section id="sec-debate">
  <h2 class="sec">🗡️ 辩论纪要</h2>
  <div class="filters" id="filters"></div>
  <div id="debate"></div>
</section>

<section id="sec-advice">
  <h2 class="sec">📜 综合建议</h2>
  <div class="advice" id="advice"></div>
  <div id="highlights" style="margin-top:16px"></div>
</section>

<section id="sec-failures" style="display:none">
  <h2 class="sec">⚠️ 未出席 / 失败记录</h2><div id="failures"></div>
</section>

<section id="sec-appendix">
  <h2 class="sec">📚 附录 · 各派原始意见（完整保留）</h2>
  <div class="grid" id="schools"></div>
</section>

<footer id="foot"></footer>
</div>

<script>
const DATA = /*__DATA__*/;

const $ = id => document.getElementById(id);
const ACT = {attack:{t:"⚔️ 驳斥",c:"attack"},hold:{t:"🛡️ 坚持",c:"hold"},concede:{t:"🏳️ 让步",c:"concede"}};

function esc(s){return (s||"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]))}

function fmtMoment(t){
  if(!t) return "";
  const m = String(t).match(/(\d{4})-(\d{2})-(\d{2})T?(\d{2}:\d{2})?/);
  return m ? (m[1]+"-"+m[2]+"-"+m[3]+(m[4]?(" "+m[4]):"")) : t;
}
function renderHero(){
  $("q").innerHTML = `所问：<b>${esc(DATA.question)}</b>（${esc(DATA.question_type)}）`;
  $("headline").textContent = DATA.headline;
  const b = DATA.birth||{};
  const birth = b.date ? `${b.date}${b.time?(" "+b.time):""}${b.gender?(" · "+(b.gender==="male"?"男":"女")):""}${b.birthplace?(" · "+b.birthplace):""}` : "未提供生辰";
  $("chips").innerHTML = [
    `存档 ${DATA.session_id}`, `参战 ${DATA.school_count||DATA.schools.length} 派`,
    `辩论 ${DATA.round_num||0} 轮`, `占问 ${esc(fmtMoment(DATA.moment))}`, `生辰 ${esc(birth)}`,
  ].map(c=>`<span class="chip">${c}</span>`).join("");
}

function renderTopics(){
  $("topics").innerHTML = DATA.tally.map((t,i)=>{
    const pct = t.total? Math.round(t.yes/t.total*100):0;
    const reasons = (t.reasons||[]).map(r=>
      `<div class="reason"><span class="ava">${r.avatar||"🔮"}</span><div><span class="who">${esc(r.school)}</span>${esc(r.text)}</div></div>`).join("");
    const dissent = (t.dissent||[]).map(d=>
      `<div class="dissent"><div class="lb">少数派异见（${d.schools.length} 派）</div>
       <b class="sch">${d.schools.map(esc).join("、")}</b>：${esc(d.claim)}</div>`).join("");
    return `<div class="topic fade">
      <div class="topic-head"><h3>${esc(t.title)}</h3>${t.tie_broken?'<span class="tie">平票 · 议长裁定</span>':""}</div>
      <div class="votebar"><div class="votetrack"><i class="votefill" data-w="${pct}"></i></div>
        <span class="votenum">${t.yes}/${t.total} 票 · ${pct}%</span></div>
      <div class="claim"><div class="lb">多数派结论</div>${esc(t.majority_claim)}</div>
      ${reasons?`<div class="lb" style="color:var(--dim);font-size:.75rem;letter-spacing:2px;margin:10px 0 6px">支持理由</div><div class="reasons">${reasons}</div>`:""}
      ${dissent}
    </div>`;
  }).join("");
}

let filterSchool = "全部";
function renderFilters(){
  const names = ["全部", ...new Set(DATA.debate.map(d=>d.school))];
  $("filters").innerHTML = names.map(n=>
    `<button class="fbtn ${n===filterSchool?"on":""}" data-n="${esc(n)}">${esc(n)}</button>`).join("");
  $("filters").querySelectorAll(".fbtn").forEach(b=>b.onclick=()=>{
    filterSchool=b.dataset.n; renderFilters(); renderDebate();
  });
}
function renderDebate(){
  const turns = DATA.debate.filter(d=>filterSchool==="全部"||d.school===filterSchool);
  let html="", lastRound=-1;
  turns.forEach(d=>{
    if(d.round!==lastRound){ html+=`<div class="round-tag">第 ${d.round} 轮</div>`; lastRound=d.round; }
    const a=ACT[d.action]||{t:d.action,c:"hold"};
    html+=`<div class="turn ${a.c} fade">
      <div class="turn-head"><span class="ava">${d.avatar||"🔮"}</span><span class="who">${esc(d.school)}</span>
        <span class="act ${a.c}">${a.t}</span>
        ${d.target?`<span class="tgt">→ 驳 ${esc(d.target)}</span>`:""}</div>
      <div class="speech">${esc(d.speech)}</div></div>`;
  });
  $("debate").innerHTML = html || '<div class="hl">（无发言）</div>';
  requestAnimationFrame(reveal);
}

function renderRest(){
  $("advice").textContent = DATA.advice || "（无）";
  $("highlights").innerHTML = (DATA.highlights||[]).map(h=>`<div class="hl">${esc(h)}</div>`).join("");
  $("schools").innerHTML = DATA.schools.map(s=>`
    <div class="sch fade">
      <div class="sch-head"><span class="ava">${s.avatar||"🔮"}</span>
        <div><div class="nm">${esc(s.name)}</div><div class="fac">${esc(s.faction||"")}</div></div>
        <span class="grade">${esc(s.grade)}</span></div>
      <div class="conf"><i style="width:${Math.round((s.confidence||0)*100)}%"></i></div>
      <div class="stance">${esc(s.stance)}</div>
      ${s.findings&&s.findings.length?`<ul class="findings">${s.findings.map(f=>`<li>${esc(f)}</li>`).join("")}</ul>`:""}
    </div>`).join("");
  $("foot").textContent = "玄学议会 · " + DATA.disclaimer;
  if (DATA.failures && DATA.failures.length) {
    $("sec-failures").style.display = "";
    $("failures").innerHTML = DATA.failures.map(f => `<div class="hl">${esc(f.text)}</div>`).join("");
  }
}

function reveal(){
  document.querySelectorAll(".fade").forEach(el=>{
    const r=el.getBoundingClientRect();
    if(r.top<innerHeight-40) el.classList.add("in");
  });
  document.querySelectorAll(".votefill").forEach(i=>{ i.style.width=i.dataset.w+"%"; });
}

/* 导航高亮 */
addEventListener("scroll",()=>{
  reveal();
  document.querySelectorAll("section").forEach(s=>{
    const link=document.querySelector(`nav a[href="#${s.id}"]`);
    if(!link) return;
    const r=s.getBoundingClientRect();
    link.classList.toggle("on", r.top<=120 && r.bottom>=120);
  });
});

renderHero(); renderTopics(); renderFilters(); renderDebate(); renderRest(); reveal();
</script>
</body>
</html>
"""


def build(md_path: Path, out_path: Path) -> Path:
    data = parse_archive(md_path.read_text(encoding="utf-8"))
    html = TEMPLATE.replace("/*__DATA__*/", json.dumps(data, ensure_ascii=False, indent=1))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    return out_path


def main():
    ap = argparse.ArgumentParser(description="议会存档 md → 单文件报告 HTML")
    ap.add_argument("archive", nargs="?", default="archives/8b7af97c75.md")
    ap.add_argument("-o", "--out", default="web/static/report.html")
    args = ap.parse_args()
    md_path = ROOT / args.archive if not Path(args.archive).is_absolute() else Path(args.archive)
    if not md_path.exists():
        print(f"存档不存在: {md_path}", file=sys.stderr)
        raise SystemExit(1)
    out = build(md_path, ROOT / args.out if not Path(args.out).is_absolute() else Path(args.out))
    d = parse_archive(md_path.read_text(encoding="utf-8"))
    print(f"✓ 已生成 {out}")
    print(f"  议题 {len(d['tally'])} | 辩论 {len(d['debate'])} 回合 | 门派附录 {len(d['schools'])} | 精彩回合 {len(d['highlights'])}")


if __name__ == "__main__":
    main()
