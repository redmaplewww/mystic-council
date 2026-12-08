/* 玄学议会 前端 SPA：对话起卦 / 议会大厅 / 单派详卦 / 记忆 */
const $ = (id) => document.getElementById(id);
const SCHOOLS = {};
const locale = () => (window.MysticI18n ? window.MysticI18n.locale : "zh");
const L = (key, fallback) => (window.MysticI18n ? window.MysticI18n.t(key, fallback || key) : (fallback || key));
let picked = new Set();
let ws = null;
let wsMode = "live";            // live | chat
let sessionId = null;
let mdContent = "";
let lastFinal = null;
let soloRitualData = null;      // 详卦仪式收集结果
let soloCurrent = null;         // 当前详卦门派
let soloSessionId = null;
let currentAct = 0;             // 三幕剧场当前幕：1 起盘 / 2 交锋 / 3 定音
let stanceBySchool = {};        // school -> yes|no|abstain（由立论与辩论立场聚合）
const stanceTotals = { yes: 0, abstain: 0, no: 0 };
let lastCouncilContext = null;  // 供裁决海报复用的终局上下文
let appConfig = null;           // /api/config 结果（语言切换时重绘模式徽章）

function renderModeBadge() {
  if (!appConfig) return;
  const en = locale() === "en";
  $("mode-badge").textContent = appConfig.fake_llm
    ? L("app.mode_offline", en ? "Offline simulation (no API key)" : "离线模拟模式（未配置 API Key）")
    : (en ? `Reasoning: ${appConfig.model} · rounds: ${appConfig.max_rounds}`
          : `推理引擎：${appConfig.model} · 辩论轮数：${appConfig.max_rounds}`);
}

const CITIES = ["北京","上海","广州","深圳","杭州","成都","重庆","武汉","西安","南京","天津","苏州",
  "长沙","郑州","沈阳","哈尔滨","长春","石家庄","太原","济南","合肥","福州","厦门","南昌","南宁",
  "昆明","贵阳","兰州","西宁","银川","呼和浩特","拉萨","乌鲁木齐","海口","青岛","大连","宁波",
  "无锡","佛山","东莞","香港","澳门","台北","高雄"];

const MISS_CN = {
  birth_date: "出生日期", birth_time: "出生时刻", gender: "性别", birthplace: "出生地",
  name: "姓名", char: "测字", sitting: "坐向", build_year: "建造年份",
};
const MISS_EN = {
  birth_date: "birth date", birth_time: "birth time", gender: "gender", birthplace: "birthplace",
  name: "name", char: "character", sitting: "facing", build_year: "build year",
};

/* ───────── 工具 ───────── */
const esc = (s) => (s || "").toString().replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));

function tinyMd(md) {
  if (!md) return "";
  const lines = esc(md).split("\n");
  let html = "", inList = false;
  for (let l of lines) {
    l = l.trim();
    if (!l) { if (inList) { html += "</ul>"; inList = false; } continue; }
    if (l.startsWith("### ")) { if (inList){html+="</ul>";inList=false;} html += `<h4>${l.slice(4)}</h4>`; }
    else if (l.startsWith("## ")) { if (inList){html+="</ul>";inList=false;} html += `<h3>${l.slice(3)}</h3>`; }
    else if (l.startsWith("# ")) { if (inList){html+="</ul>";inList=false;} html += `<h3>${l.slice(2)}</h3>`; }
    else if (l.startsWith("- ")) { if (!inList) { html += "<ul>"; inList = true; } html += `<li>${l.slice(2)}</li>`; }
    else { if (inList){html+="</ul>";inList=false;} html += `<p>${l}</p>`; }
  }
  if (inList) html += "</ul>";
  return html.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
}

function switchView(v) {
  document.querySelectorAll(".view").forEach(s => s.classList.remove("active"));
  $("view-" + v).classList.add("active");
  document.querySelectorAll(".nav-btn").forEach(b => b.classList.toggle("active", b.dataset.view === v));
  window.scrollTo(0, 0);
}
document.querySelectorAll(".nav-btn").forEach(b => b.onclick = () => switchView(b.dataset.view));

function show(screen) {  // 议会视图内部屏
  document.querySelectorAll("#view-council .screen").forEach(s => s.classList.remove("active"));
  $(screen).classList.add("active");
  switchView("council");
  window.scrollTo(0, 0);
}


/* toast 提示（非阻塞） */
function toast(msg, warn) {
  const t = document.createElement("div");
  t.className = "toast" + (warn ? " warn" : "");
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.classList.add("show"), 20);
  setTimeout(() => { t.classList.remove("show"); setTimeout(() => t.remove(), 300); }, 2600);
}

/* ═══════════ 视图1：对话一键卜卦 ═══════════ */
function chatBubble(role, html, cls = "") {
  const div = document.createElement("div");
  div.className = "chat-msg " + role + " " + cls;
  div.innerHTML = `<div class="bubble">${html}</div>`;
  $("chat-feed").appendChild(div);
  div.scrollIntoView({ behavior: "smooth", block: "end" });
  return div;
}

function chatChips(chips) {
  const row = document.createElement("div");
  row.className = "chat-chips";
  chips.forEach(c => {
    const b = document.createElement("button");
    b.className = "fbtn" + (c.primary ? " on" : "");
    b.textContent = c.label;
    b.onclick = () => { row.remove(); c.fn(); };
    row.appendChild(b);
  });
  $("chat-feed").appendChild(row);
  row.scrollIntoView({ behavior: "smooth" });
}

async function onChatSend() {
  const text = $("chat-input").value.trim();
  if (!text) return;
  $("chat-input").value = "";
  chatBubble("user", esc(text));
  const res = await fetch("/api/chat/prepare", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({ message: text, locale: locale() }),
  });
  const p = await res.json();
  if (!res.ok && p.error_code === "SAFETY_BLOCKED") {
    chatBubble("bot", `⚠️ ${esc(p.message || "该问题暂不能作答")}`, "warn");
    return;
  }
  const typeLabel = p.question_type_label || p.question_type_cn;
  chatBubble("bot",
    (locale() === "en"
      ? `Understood. <b>Question type: ${esc(typeLabel)}</b><br>` +
        (p.profile_ready
          ? `Birth profile found — ready to cast (${p.recommended_count} schools recommended).`
          : `No birth profile yet: chart-based schools will sit out; divination schools can still cast.`)
      : `已受理。<b>题型识别：${esc(typeLabel)}</b><br>` +
        (p.profile_ready
          ? `检测到记忆中的生辰档案，可直接起卦（推荐 ${p.recommended_count} 派出征）。`
          : `尚未录入生辰档案：命理星象类门派暂不出席，可先快卦（无需生辰）。`)));
  const chips = [];
  if (p.profile_ready) {
    chips.push({ label: `⚖️ 一键开议（${p.recommended_count} 派推荐出征）`, primary: true,
                 fn: () => startFromChat(text, p.question_type, null) });
  } else {
    chips.push({ label: `⚡ 快卦起议（${p.quick_count} 派无需生辰）`, primary: true,
                 fn: () => startFromChat(text, p.question_type, "quick") });
    chips.push({ label: "🧠 补录生辰档案", fn: () => openProfileOverlay(text, p.question_type) });
  }
  chips.push({ label: "🏛️ 去议会点将（自选门派）", fn: () => {
    $("q-text").value = text; $("q-type").value = p.question_type; show("screen-ask");
  }});
  chatChips(chips);
}

async function startFromChat(question, qtype, mode) {
  const profile = await (await fetch("/api/memory/profile")).json();
  const input = {
    question, question_type: qtype, locale: locale(),
    birth: profile.birth || {}, name: profile.name || null,
    extras: profile.extras || {},
  };
  if (mode === "quick") {
    input.school_ids = ["liuyao","meihua","qimen","liuren","taiyi","tarot","qiuqian","cezi"];
  }
  chatBubble("bot", `议会开启中…${mode === "quick" ? "（快卦阵容）" : "（推荐阵容）"} 过程消息将在此滚动，起卦仪式会弹窗请你亲手操作。`, "phase");
  wsMode = "chat";
  openCouncil(input, (msg) => {
    const r = msg.report || {};
    chatBubble("bot",
      `<div class="chat-report"><b>${esc(r.headline || "（无综述）")}</b><br>` +
      (msg.tally || []).slice(0, 4).map(t => `· ${esc(t.topic_title)}（${t.majority_count}/${t.total_votes}）`).join("<br>") +
      `</div>`);
    chatChips([
      { label: "📜 查看完整报告", primary: true, fn: () => renderReportScreen(msg) },
      { label: "💬 再问一题", fn: () => {} },
    ]);
  });
}

function openProfileOverlay(question, qtype) {
  $("profile-overlay").classList.remove("hidden");
  $("p-save").onclick = async () => {
    const profile = {
      birth: {
        date: $("p-date").value || null,
        time: $("p-time").value || null,
        time_unknown: !$("p-time").value,
        calendar: "solar",
        gender: $("p-gender").value || null,
        birthplace: $("p-place").value || null,
      },
      name: $("p-name").value.trim() || null,
      extras: {},
    };
    await fetch("/api/memory/profile", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(profile),
    });
    $("profile-overlay").classList.add("hidden");
    chatBubble("bot", "档案已存入记忆 ✅ 正在开启议会…", "phase");
    startFromChat(question, qtype, null);
  };
}

$("chat-send").onclick = onChatSend;
$("chat-input").addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); onChatSend(); }
});

/* ═══════════ 议会：WS + 事件流（live/chat 双模式） ═══════════ */
function feedEvent(tag, html, cls = "") {
  if (wsMode === "chat") {
    chatBubble("bot", `<span class="tag">${tag}</span>${html}`, "evt " + cls);
  } else {
    const div = document.createElement("div");
    div.className = "evt " + cls;
    div.innerHTML = `<div class="tag">${tag}</div>${html}`;
    $("feed").appendChild(div);
    div.scrollIntoView({ behavior: "smooth", block: "end" });
  }
}

/* ───────── 三幕直播剧场：阶段指示器 + 动态票仓条 ───────── */
function setAct(act) {
  if (!act || act < currentAct) return;
  currentAct = act;
  document.querySelectorAll("#act-indicator .act-step").forEach(step => {
    const n = Number(step.dataset.act);
    step.classList.toggle("active", n === act);
    step.classList.toggle("done", n < act);
  });
}

function resetTheater() {
  currentAct = 0;
  stanceBySchool = {};
  stanceTotals.yes = stanceTotals.abstain = stanceTotals.no = 0;
  document.querySelectorAll("#act-indicator .act-step").forEach(step => {
    step.classList.remove("active", "done");
  });
  updateVoteTally();
}

function stanceFromPositions(positions) {
  let score = 0, seen = 0;
  (positions || []).forEach(pos => {
    const direction = pos && pos.direction;
    if (!direction) return;
    seen += 1;
    if (direction === "positive") score += 1;
    else if (direction === "negative") score -= 1;
  });
  if (!seen) return "abstain";
  if (score > 0) return "yes";
  if (score < 0) return "no";
  return "abstain";
}

function updateVoteTally() {
  const totals = { yes: 0, abstain: 0, no: 0 };
  Object.values(stanceBySchool).forEach(stance => {
    totals[stance] = (totals[stance] || 0) + 1;
  });
  stanceTotals.yes = totals.yes;
  stanceTotals.abstain = totals.abstain;
  stanceTotals.no = totals.no;
  const sum = totals.yes + totals.abstain + totals.no || 1;
  const pct = value => `${Math.round((value / sum) * 1000) / 10}%`;
  const yesEl = $("vt-yes"), abstainEl = $("vt-abstain"), noEl = $("vt-no");
  if (yesEl) yesEl.textContent = totals.yes;
  if (abstainEl) abstainEl.textContent = totals.abstain;
  if (noEl) noEl.textContent = totals.no;
  const barYes = $("vt-bar-yes"), barAbstain = $("vt-bar-abstain"), barNo = $("vt-bar-no");
  if (barYes) barYes.style.width = pct(totals.yes);
  if (barAbstain) barAbstain.style.width = pct(totals.abstain);
  if (barNo) barNo.style.width = pct(totals.no);
  const bar = $("vote-tally-bar");
  if (bar) {
    bar.setAttribute("aria-label", locale() === "en"
      ? `${totals.yes} in favor, ${totals.abstain} abstain, ${totals.no} against`
      : `赞成 ${totals.yes}，观望 ${totals.abstain}，反对 ${totals.no}`);
  }
}

function debateActionLabel(action) {
  const en = locale() === "en";
  const labels = {
    attack: en ? "⚔️ Rebut" : "⚔️ 驳斥",
    concede: en ? "🤝 Second" : "🤝 附议",
    hold: en ? "⚖️ Hold" : "⚖️ 坚持",
  };
  return labels[action] || action;
}

function openCouncil(input, onFinal) {
  sessionId = "c" + Date.now().toString(36);
  window.__lastQuestion = input.question || "";
  resetTheater();
  lastCouncilContext = null;
  $("btn-poster").disabled = true;
  $("btn-printable").removeAttribute("href");
  $("report-dissent").classList.add("hidden");
  if (wsMode === "live") {
    show("screen-live");
    $("feed").innerHTML = ""; $("stance-list").innerHTML = "";
    $("live-phase").textContent = locale() === "en" ? "Opening the council…" : "开启议会…";
  }
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/${sessionId}`);
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.kind === "event") handleEvent(msg.data);
    else if (msg.kind === "ritual") handleRitual(msg.data);
    else if (msg.kind === "final") { lastFinal = msg; (onFinal || renderReportScreen)(msg); }
    else if (msg.kind === "payment_required") {
      if (window.MysticAuth) window.MysticAuth.showPaywall(msg);
      if (wsMode === "live") {
        $("live-phase").textContent = locale() === "en"
          ? "Not enough Credits — top up to continue" : "Credits 不足，请先充值后重试";
      }
      try { ws.close(); } catch (e) { /* 已关闭 */ }
    }
    else if (msg.kind === "error") feedEvent("⚠️ 异常", `<pre>${esc(JSON.stringify(msg, null, 1))}</pre>`, "sys");
  };
  ws.onopen = () => ws.send(JSON.stringify({ type: "start", input }));
  ws.onclose = () => {
    if (wsMode === "live" && $("screen-live").classList.contains("active"))
      $("live-phase").textContent = "连接断开";
  };
}

function handleEvent(d) {
  const name = d.name || SCHOOLS[d.school]?.name || d.school || "";
  switch (d.type) {
    case "council_open":
      setAct(1);
      feedEvent("🐎 第一幕 · 起盘落座", `参战门派：${(d.names || []).join("、")}`, "sys");
      break;
    case "school_dropped":
      feedEvent("⚠️ 退场", `<b>${esc(d.name)}</b> 未能出席：${esc(d.reason)}`, "sys");
      break;
    case "reading_done":
      setAct(1);
      feedEvent(`${d.name} · 立论`,
        `<span class="grade">${d.grade}</span><b>${esc(d.name)}</b>（置信 ${(d.confidence ?? 0).toFixed(2)}）：${esc(d.stance)}`,
        "reading");
      updateStance(d.school, d.name, null);
      if (d.school && !stanceBySchool[d.school]) stanceBySchool[d.school] = "abstain";
      updateVoteTally();
      break;
    case "agenda_done":
      setAct(2);
      feedEvent("议长 · 议程", (d.agenda || []).map(t => `「${esc(t.title)}」`).join("　"), "sys");
      break;
    case "round_start":
      setAct(2);
      if (wsMode === "live") { $("live-round").textContent = `第 ${d.round} / ${d.max_rounds} 轮`; }
      feedEvent(`第 ${d.round} 轮`, "—— 当庭交锋 ——", "sys");
      break;
    case "debate_failed":
      feedEvent("⚠️ 发言失败", `<b>${esc(d.name)}</b> 第${d.round}轮发言生成失败（跳过）`, "sys");
      break;
    case "debate_done": {
      const act = debateActionLabel(d.action);
      const target = d.target ? ` → ${esc(SCHOOLS[d.target]?.name || d.target)}` : "";
      feedEvent(`第${d.round}轮 · ${d.name}`,
        `<span class="act-${d.action} badge-act">${act}</span>${target}<br><b>${esc(d.name)}：</b>${esc(d.speech)}`,
        "debate");
      (d.positions || []).forEach(p => updateStance(d.school, d.name, p));
      if (d.school) stanceBySchool[d.school] = stanceFromPositions(d.positions);
      updateVoteTally();
      break;
    }
    case "convergence":
      feedEvent("议长 · 判定", `${esc(d.reason)}（${esc(d.overall)}）`, "sys");
      break;
    case "vote_failed":
      feedEvent("⚠️ 弃权", `<b>${esc(d.name)}</b> 投票失败，明示弃权`, "sys");
      if (d.school) stanceBySchool[d.school] = "abstain";
      updateVoteTally();
      break;
    case "vote_done":
      feedEvent("表决", `<b>${esc(d.name)}</b> 投出 ${(d.votes || []).length} 票`, "vote");
      updateVoteTally();
      break;
    case "tally_done":
      setAct(3);
      feedEvent("计票", (d.tally || []).map(t => `「${esc(t.topic_title)}」${t.majority_count}/${t.total_votes} 票通过`).join("<br>"), "vote");
      break;
    case "synthesis_start":
      setAct(3);
      feedEvent("议长", "落槌定音，撰写综述…", "sys");
      break;
  }
}

const stanceMap = {};
function updateStance(school, name, pos) {
  if (!school) return;
  if (!stanceMap[school]) {
    stanceMap[school] = { name, topics: {} };
    const row = document.createElement("div");
    row.className = "stance-row"; row.id = "st-" + school;
    $("stance-list").appendChild(row);
  }
  if (pos) stanceMap[school].topics[pos.topic_id] = pos;
  renderStanceRow(school);
}
function renderStanceRow(school) {
  const el = $("st-" + school); if (!el) return;
  const info = stanceMap[school];
  const chips = Object.entries(info.topics).map(([tid, p]) =>
    `<div>${tid}：<span class="stance-chip chip-${p.direction}">${{positive:"正",negative:"负",neutral:"中",conditional:"条件"}[p.direction] || p.direction}</span>
     <div class="confbar"><i style="width:${Math.round((p.confidence || 0) * 100)}%"></i></div></div>`).join("");
  el.innerHTML = `<div class="who"><b>${esc(info.name || school)}</b></div>${chips || '<span class="hint">立论中…</span>'}`;
}

/* ═══════════ 议会表单与点将台 ═══════════ */
CITIES.forEach(c => {
  ["b-place", "m-place", "p-place"].forEach(id => {
    const o = document.createElement("option"); o.textContent = c; $(id).appendChild(o);
  });
});
$("b-time-unknown").addEventListener("change", e => { $("b-time").disabled = e.target.checked; });

$("btn-next").onclick = async () => {
  const input = collectInput();
  if (!input.question.trim()) { toast("请写下你要问的事情", true); return; }
  const res = await fetch("/api/validate", {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(input),
  });
  renderPicks(await res.json());
  show("screen-pick");
};

function collectInput() {
  const extras = {};
  if ($("x-char").value.trim()) extras.char = $("x-char").value.trim()[0];
  if ($("x-sitting").value) extras.sitting = $("x-sitting").value;
  if ($("x-build-year").value) extras.build_year = $("x-build-year").value;
  return {
    question: $("q-text").value.trim(),
    question_type: $("q-type").value,
    locale: locale(),
    birth: {
      date: $("b-date").value || null,
      time: $("b-time-unknown").checked ? null : ($("b-time").value || null),
      time_unknown: $("b-time-unknown").checked,
      calendar: $("b-cal").value,
      gender: $("b-gender").value || null,
      birthplace: $("b-place").value || null,
    },
    name: $("b-name").value.trim() || null,
    extras,
  };
}

const GROUP_META = {
  recommended: { title: "🟢 推荐出征（输入就绪 · 擅长此题）", desc: "默认全选，可取消" },
  optional: { title: "🟡 可选（就绪，但非此题强项）", desc: "想听更多声音可手动勾选" },
  unavailable: { title: "⚪ 未解锁（缺少必需输入）", desc: "回上一屏补充信息即可启用" },
};

function renderPicks(classified) {
  const grid = $("school-grid");
  grid.innerHTML = "";
  picked.clear();
  const en = locale() === "en";
  const metaText = {
    recommended: en ? { title: "🟢 Recommended (ready · strong fit)", desc: "Selected by default; uncheck any" }
      : GROUP_META.recommended,
    optional: en ? { title: "🟡 Optional (ready, weaker fit)", desc: "Check to hear more voices" }
      : GROUP_META.optional,
    unavailable: en ? { title: "⚪ Locked (missing inputs)", desc: "Go back and fill in the required fields" }
      : GROUP_META.unavailable,
  };
  const renderGroup = (bucket, meta, lock, key) => {
    if (!bucket.length) return;
    const byFaction = {};
    bucket.forEach(s => {
      SCHOOLS[s.id] = s;
      const fac = (en ? s.display_faction : s.faction) || s.faction;
      (byFaction[fac] = byFaction[fac] || []).push(s);
    });
    const box = document.createElement("div");
    box.className = "pick-group";
    box.innerHTML = `<div class="pg-head"><b>${metaText[key].title}</b><span class="hint">${metaText[key].desc}</span></div>`;
    for (const faction of Object.keys(byFaction)) {
      const frow = document.createElement("div");
      frow.innerHTML = `<div class="pg-faction">${esc(faction)}</div>`;
      const row = document.createElement("div");
      row.className = "pg-row";
      byFaction[faction].forEach(s => {
        const chip = document.createElement("div");
        const isRec = !lock && bucket === classified.recommended;
        const displayName = (en ? s.display_name : s.name) || s.name;
        const displayExpertise = (en ? s.expertise_en : s.expertise) || s.expertise || [];
        chip.dataset.id = s.id;
        chip.className = "school-chip " + (isRec ? "on" : "off") + (lock ? " locked" : "");
        chip.innerHTML = `<span class="ava">${s.avatar}</span><span class="nm">${esc(displayName)}</span>
          <div class="meta">${displayExpertise.slice(0, 3).map(esc).join(" · ")}${s.ritual ? (en ? " · ritual" : " · 仪式") : ""}</div>
          ${(s.missing || []).length ? `<div class="miss">${en ? "Missing: " : "缺："}${s.missing.map(m => (en ? MISS_EN[m] : MISS_CN[m]) || m).join(en ? ", " : "、")}</div>` : ""}`;
        chip.title = (en ? s.display_notes : s.notes) || "";
        if (isRec) picked.add(s.id);
        chip.onclick = () => {
          if (lock) return;
          chip.classList.toggle("on");
          chip.classList.contains("on") ? picked.add(s.id) : picked.delete(s.id);
          updateCount();
        };
        row.appendChild(chip);
      });
      frow.appendChild(row);
      box.appendChild(frow);
    }
    grid.appendChild(box);
  };
  renderGroup(classified.recommended, GROUP_META.recommended, false, "recommended");
  renderGroup(classified.optional, GROUP_META.optional, false, "optional");
  renderGroup(classified.unavailable, GROUP_META.unavailable, true, "unavailable");
  updateCount();
}
function updateCount() {
  $("pick-count").textContent = locale() === "en"
    ? `${picked.size} schools selected (locked schools will not attend)`
    : `已点 ${picked.size} 派出征（未解锁门派不会出场）`;
}
$("btn-back").onclick = () => show("screen-ask");
$("btn-start").onclick = () => {
  if (!picked.size) { toast("至少点一派", true); return; }
  const input = collectInput();
  input.school_ids = [...picked];
  wsMode = "live";
  openCouncil(input);
};

/* ═══════════ 报告渲染 ═══════════ */
function renderReportScreen(msg) {
  const r = msg.report || {};
  mdContent = r.markdown || "";
  const blob = new Blob([mdContent || "无存档"], { type: "text/markdown" });
  $("btn-md").href = URL.createObjectURL(blob);
  $("btn-md").download = `mystic-council-${msg.sid}.md`;
  $("report-headline").textContent = r.headline || "（无综述）";
  let html = "";
  (msg.tally || []).forEach(t => {
    const tie = t.tie_broken_by_moderator ? " · 平票议长裁定" : "";
    html += `<h3>${esc(t.topic_title)} <small>（${t.majority_count}/${t.total_votes} 票${tie}）</small></h3>`;
    html += `<div class="claim"><b>多数派结论：</b>${esc(t.majority_claim)}<br>
      <small>${(t.majority_reasons || []).slice(0, 5).map(x => "· " + esc(x)).join("<br>")}</small></div>`;
    (t.dissent || []).forEach(dd => {
      html += `<div class="dissent"><b>少数派异见（${dd.count} 票）：</b>${esc(dd.claim)}</div>`;
    });
  });
  if (r.highlights?.length) html += `<h3>辩论精彩回合</h3>` + r.highlights.map(h => `<p class="hl">◆ ${esc(h)}</p>`).join("");
  html += `<h3>综合建议</h3><div class="advice">${tinyMd(r.overall_advice || "")}</div>`;
  html += `<h3>各派原始意见（完整保留）</h3>`;
  (msg.readings || []).forEach(rd => {
    html += `<div class="claim"><b>${esc(rd.school_name)}</b>（${rd.verdict_grade || ""}，置信 ${(rd.confidence || 0).toFixed(2)}）<br>
      ${esc(rd.stance_summary || "")}<br><small>${(rd.key_findings || []).slice(0, 4).map(k => "· " + esc(k)).join("<br>")}</small></div>`;
  });
  html += `<p class="hint">${esc(r.disclaimer || "")}</p>`;
  $("report-body").innerHTML = html;
  lastCouncilContext = {
    sid: msg.sid,
    question: msg.question || window.__lastQuestion || "",
    report: r, tally: msg.tally || [], readings: msg.readings || [],
  };
  renderDissentScroll(msg.tally || []);
  const posterBtn = $("btn-poster");
  if (posterBtn) posterBtn.disabled = false;
  const pdfBtn = $("btn-printable");
  if (pdfBtn && msg.sid) {
    pdfBtn.href = `/api/report/${encodeURIComponent(msg.sid)}/printable?locale=${locale()}`;
  }
  setAct(3);
  const twinLink = $("btn-to-twin");
  if (twinLink) {
    const url = new URL("/app/twin", window.location.origin);
    url.searchParams.set("from", "council");
    url.searchParams.set("lang", locale());
    if (window.__lastQuestion) url.searchParams.set("q", window.__lastQuestion);
    twinLink.href = url.toString();
  }
  show("screen-report");
  document.dispatchEvent(new CustomEvent("mystic:report"));
}
function plainText(md) {
  return String(md || "")
    .replace(/^#{1,6}\s*/gm, "")
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/^[-·]\s*/gm, "")
    .replace(/\n{2,}/g, "\n")
    .trim();
}

function renderDissentScroll(tally) {
  const box = $("report-dissent");
  if (!box) return;
  const items = [];
  (tally || []).forEach(topic => {
    (topic.dissent || []).forEach(item => items.push({
      topic: topic.topic_title || "", claim: item.claim || "", count: item.count || 0,
    }));
  });
  if (!items.length) {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }
  const en = locale() === "en";
  box.innerHTML = `
    <div class="dissent-scroll-head">
      <span class="wax-seal" aria-hidden="true">封</span>
      <div>
        <h3>${en ? "Dissenting Opinion" : "少数派警示录"}<small>${en ? " · minority record, sealed and preserved" : " · 封蜡存档 · 不因多数票而删除"}</small></h3>
        <p>${en ? "The minority is preserved verbatim below, so you can weigh what the majority chose to discount." : "以下异见原文保留。多数派的结论不是唯一真相，请一并权衡。"}</p>
      </div>
    </div>
    <ol class="dissent-scroll-list">${items.map(item => `
      <li><span class="dissent-topic">${esc(item.topic || "")}</span>
        <p>${esc(item.claim || "")}</p>
        <span class="dissent-count">${item.count} ${en ? "votes" : "票"}</span></li>`).join("")}</ol>`;
  box.classList.remove("hidden");
}

function buildCouncilPosterData() {
  const context = lastCouncilContext || {};
  const report = context.report || {};
  const tally = context.tally || [];
  let yes = 0, abstain = 0, no = 0;
  const dissents = [];
  tally.forEach(topic => {
    const total = Number(topic.total_votes) || 0;
    const majority = Number(topic.majority_count) || 0;
    const against = (topic.dissent || []).reduce((sum, item) => sum + (Number(item.count) || 0), 0);
    yes += majority;
    no += against;
    abstain += Math.max(0, total - majority - against);
    (topic.dissent || []).forEach(item => dissents.push({
      claim: item.claim || "", count: item.count || 0, topic: topic.topic_title || "",
    }));
  });
  if (!tally.length) {
    yes = stanceTotals.yes; abstain = stanceTotals.abstain; no = stanceTotals.no;
  }
  return {
    question: context.question || window.__lastQuestion || "",
    verdict: report.headline || "",
    summary: plainText(report.overall_advice || ""),
    votes: { yes, abstain, no },
    dissents,
    schools: (context.readings || []).map(item => item.school_name).filter(Boolean).slice(0, 10),
    date: new Date().toISOString().slice(0, 10),
    domain: "mystic-council.app",
  };
}

function onPosterClick() {
  if (!window.MysticPoster) {
    toast(locale() === "en" ? "Poster module is still loading — try again." : "海报模块加载中，请稍后再试", true);
    return;
  }
  const canvas = window.MysticPoster.renderCouncilPoster(buildCouncilPosterData(), locale());
  window.MysticPoster.openPosterPreview(canvas, `mystic-council-verdict-${Date.now()}.png`);
}

$("btn-poster").onclick = onPosterClick;
$("btn-again").onclick = () => { show("screen-ask"); $("q-text").value = ""; };

/* ═══════════ 仪式组件（议会 WS + 详卦共用） ═══════════ */
function handleRitual(d) {
  $("ritual-title").textContent = d.title || d.name;
  $("ritual-prompt").textContent = d.prompt || "";
  const body = $("ritual-body"); body.innerHTML = "";
  $("ritual-overlay").classList.remove("hidden");
  const reply = (value) => {
    $("ritual-overlay").classList.add("hidden");
    ws.send(JSON.stringify({ type: "ritual_reply", value }));
    feedEvent(d.name, "仪式完成 ✓", "sys");
  };
  buildRitualUI(d.kind, body, reply);
}

/** 仪式 UI 构建器 */
function buildRitualUI(kind, container, done) {
  container.innerHTML = "";
  if (kind === "coin_toss") {
    container.innerHTML = `<div id="coins">${[0,1,2].map(() =>
      `<span class="coin3d"><span class="disc">?</span></span>`).join("")}</div>
      <div class="toss-row" id="tosses"></div>
      <button class="btn primary" id="toss-btn">掷铜钱（0/6）</button>`;
    const tosses = [];
    $("toss-btn").onclick = () => {
      const coins = [...container.querySelectorAll(".coin3d")];
      coins.forEach(c => c.classList.add("shaking"));
      $("toss-btn").disabled = true;
      setTimeout(() => {
        const backs = [0, 1, 2, 3][Math.floor(Math.random() * 4)];
        const faces = { 0: ["字","字","字"], 1: ["背","字","字"], 2: ["背","背","字"], 3: ["背","背","背"] }[backs];
        coins.forEach((c, i) => {
          c.classList.remove("shaking");
          c.querySelector(".disc").textContent = faces[i];
          setTimeout(() => c.classList.add("flip"), i * 120);   // 依次翻开
        });
        tosses.push(backs);
        setTimeout(() => {
          const t = document.createElement("div");
          t.className = "toss done"; t.textContent = `第${tosses.length}掷：${backs}背`;
          $("tosses").appendChild(t);
          $("toss-btn").textContent = `掷铜钱（${tosses.length}/6）`;
          if (tosses.length >= 6) {
            $("toss-btn").textContent = "成卦 ✓";
            container.classList.add("ritual-flash");
            setTimeout(() => done({ tosses }), 550);
          } else {
            $("toss-btn").disabled = false;
          }
        }, 550);
      }, 600);
    };
  } else if (kind === "draw_cards") {
    container.innerHTML = `<div class="tarot-grid" id="tgrid"></div>
      <p class="hint" id="tarot-hint">亲选 5 张（编号即牌位）</p>`;
    const sel = new Set();
    for (let i = 0; i < 78; i++) {
      const c = document.createElement("div");
      c.className = "tarot-card"; c.textContent = "✦";
      c.style.animationDelay = `${Math.min(i * 12, 900)}ms`;   // 依次发牌
      c.onclick = () => {
        if (sel.has(i)) { sel.delete(i); c.classList.remove("picked"); }
        else if (sel.size < 5) { sel.add(i); c.classList.add("picked"); }
        $("tarot-hint").textContent = `已选 ${sel.size} / 5 张`;
        if (sel.size === 5) setTimeout(() => done({ picks: [...sel] }), 400);
      };
      $("tgrid").appendChild(c);
    }
  } else if (kind === "numbers") {
    container.innerHTML = `<div class="row" style="justify-content:center">
      <input type="number" id="num1" placeholder="第一个数(1-300)" style="max-width:170px">
      <input type="number" id="num2" placeholder="第二个数" style="max-width:170px"></div><br>
      <button class="btn primary" id="num-ok">起卦</button>`;
    $("num-ok").onclick = () => done({ numbers: `${parseInt($("num1").value)||7},${parseInt($("num2").value)||13}` });
  } else if (kind === "char") {
    container.innerHTML = `<input type="text" id="cz" maxlength="1" placeholder="写一个字" style="max-width:140px;font-size:1.5rem;text-align:center"><br><br>
      <button class="btn primary" id="cz-ok">呈字</button>`;
    $("cz-ok").onclick = () => { if (!$("cz").value.trim()) { toast("请写一个字", true); return; } done({ char: $("cz").value.trim() }); };
  } else if (kind === "shake") {
    container.innerHTML = `<div style="min-height:76px"><span class="shake-tube">🎐</span><span class="lot-drop" id="lot" style="display:none">🎋</span></div><br>
      <button class="btn primary" id="shk">摇签落定</button>`;
    $("shk").onclick = () => {
      $("shk").disabled = true;
      setTimeout(() => {
        const lot = $("lot");
        if (lot) { lot.style.display = ""; lot.style.animation = "none"; void lot.offsetWidth; lot.style.animation = ""; }
        container.classList.add("ritual-flash");
        setTimeout(() => done({ confirm: true }), 650);
      }, 700);
    };
  } else {
    container.innerHTML = `<button class="btn primary" id="gen-ok">继续</button>`;
    $("gen-ok").onclick = () => done({ confirm: true });
  }
}

/* ═══════════ 视图3：单派详卦 ═══════════ */
async function initSolo() {
  const schools = await (await fetch(`/api/schools?locale=${locale()}`)).json();
  const byFaction = {};
  const en = locale() === "en";
  schools.forEach(s => {
    SCHOOLS[s.id] = s;
    const fac = (en ? s.display_faction : s.faction) || s.faction;
    (byFaction[fac] = byFaction[fac] || []).push(s);
  });
  const grid = $("solo-grid"); grid.innerHTML = "";
  for (const [faction, list] of Object.entries(byFaction)) {
    const box = document.createElement("div");
    box.className = "pick-group";
    box.innerHTML = `<div class="pg-faction">${esc(faction)}</div>`;
    const row = document.createElement("div");
    row.className = "pg-row";
    list.forEach(s => {
      const chip = document.createElement("div");
      chip.className = "school-chip solo-chip";
      const displayName = (en ? s.display_name : s.name) || s.name;
      const displayNotes = (en ? s.display_notes : s.notes) || "";
      chip.innerHTML = `<span class="ava">${s.avatar}</span><span class="nm">${esc(displayName)}</span>
        <div class="meta">${esc(displayNotes)}</div>`;
      chip.title = ((en ? s.expertise_en : s.expertise) || []).join(" · ");
      chip.onclick = () => openSolo(s);
      row.appendChild(chip);
    });
    box.appendChild(row);
    grid.appendChild(box);
  }
}

async function openSolo(s) {
  soloCurrent = s;
  soloRitualData = null; soloSessionId = null;
  $("solo-picker").classList.add("hidden");
  $("solo-detail").classList.remove("hidden");
  $("solo-result").innerHTML = "";
  $("solo-chat-card").classList.add("hidden");
  $("solo-chat-feed").innerHTML = "";
  const en = locale() === "en";
  const displayName = (en ? s.display_name : s.name) || s.name;
  const displayExpertise = (en ? s.expertise_en : s.expertise) || s.expertise || [];
  $("solo-title").innerHTML = `<span style="font-size:1.6rem">${s.avatar}</span> <b>${esc(displayName)}</b>
    <span class="hint" style="margin-left:10px">${esc(displayExpertise.join(" · "))}</span>`;
  if (!$("solo-question").value) $("solo-question").value = $("q-text").value || "";

  const profile = await (await fetch("/api/memory/profile")).json();
  const req = new Set(s.requires || []);
  const inputs = $("solo-inputs"); inputs.innerHTML = "";
  const mk = (id, label, el) => {
    const row = document.createElement("div"); row.className = "row";
    row.innerHTML = `<label>${label}</label>`; el.id = id; row.appendChild(el);
    inputs.appendChild(row); return el;
  };
  if (req.has("birth_date") || req.has("birth_time")) {
    const d = mk("sb-date", L("app.date", "出生日期"), document.createElement("input"));
    d.type = "date"; d.value = profile.birth?.date || "";
    if (req.has("birth_time")) {
      const t = mk("sb-time", L("app.time", "出生时刻"), document.createElement("input"));
      t.type = "time"; t.value = profile.birth?.time || "";
    }
  }
  if (req.has("gender")) {
    const g = mk("sb-gender", L("app.gender", "性别"), document.createElement("select"));
    g.innerHTML = `<option value="">${en ? "Select" : "请选择"}</option><option value="male">${L("app.male", "男")}</option><option value="female">${L("app.female", "女")}</option>`;
    g.value = profile.birth?.gender || "";
  }
  if (req.has("birthplace")) {
    const p = mk("sb-place", L("app.place", "出生地"), document.createElement("select"));
    p.innerHTML = `<option value="">${en ? "Select" : "请选择"}</option>` + CITIES.map(c => `<option>${c}</option>`).join("");
    p.value = profile.birth?.birthplace || "";
  }
  if (req.has("name")) {
    const n = mk("sb-name", L("app.name", "姓名"), document.createElement("input"));
    n.value = profile.name || "";
  }
  if (req.has("char") && !s.ritual) {   // 有仪式时以仪式收字为准
    const c = mk("sb-char", L("app.char", "测一个字"), document.createElement("input"));
    c.maxLength = 1; c.value = profile.extras?.char || "";
  }

  const ritualBox = $("solo-ritual"); ritualBox.innerHTML = "";
  if (s.ritual) {
    const titles = en
      ? { coin_toss: "💰 Liu Yao · Coin Toss", draw_cards: "🃏 Tarot · Draw Cards", numbers: "🌸 Plum Blossom · Two Numbers",
          char: "✍️ Ce Zi · One Character", shake: "🎋 Oracle Lots · Shake" }
      : { coin_toss: "💰 六爻·铜钱摇卦", draw_cards: "🃏 塔罗·亲手抽牌", numbers: "🌸 梅花·报数起卦",
          char: "✍️ 测字·写一个字", shake: "🎋 求签·摇签筒" };
    const prompts = en
      ? { coin_toss: "Toss three coins six times", draw_cards: "Pick 5 of 78 cards", numbers: "Say two numbers",
          char: "Write one character", shake: "Shake the cup" }
      : { coin_toss: "掷三枚铜钱六次", draw_cards: "从78张中亲选5张", numbers: "报两个数",
          char: "写一个字", shake: "摇签" };
    const box = document.createElement("div");
    box.className = "solo-ritual-box";
    box.innerHTML = `<b>${titles[s.ritual] || (en ? "Ritual" : "仪式")}</b><span class="hint">${prompts[s.ritual] || ""}</span><div class="ritual-inline"></div>`;
    ritualBox.appendChild(box);
    const inline = box.querySelector(".ritual-inline");
    const redo = document.createElement("button");
    redo.className = "btn"; redo.textContent = en ? "Redo ritual" : "重做仪式"; redo.style.display = "none";
    redo.onclick = () => { soloRitualData = null; redo.style.display = "none"; updateSoloHint(); buildRitualUI(s.ritual, inline, (v) => { soloRitualData = v; redo.style.display = ""; updateSoloHint(); }); };
    box.appendChild(redo);
    buildRitualUI(s.ritual, inline, (v) => { soloRitualData = v; redo.style.display = ""; updateSoloHint(); });
  }
  updateSoloHint();
}

function updateSoloHint() {
  if (!soloCurrent) return;
  const en = locale() === "en";
  $("solo-ready-hint").textContent = (soloCurrent.ritual && !soloRitualData)
    ? (en ? "Complete the ritual above first" : "请先完成上方起卦仪式")
    : (en ? "Ready to cast" : "就绪，可起卦");
}

$("solo-back").onclick = () => {
  $("solo-detail").classList.add("hidden");
  $("solo-picker").classList.remove("hidden");
};

$("solo-cast").onclick = async () => {
  if (!soloCurrent) return;
  const q = $("solo-question").value.trim();
  if (!q) { toast("请写下所问之事", true); return; }
  if (soloCurrent.ritual && !soloRitualData) { toast("请先完成起卦仪式", true); return; }
  const birth = { calendar: "solar" };
  const get = (id) => $(id) ? $(id).value : "";
  if ($("sb-date")) { birth.date = get("sb-date") || null; birth.time = get("sb-time") || null; birth.time_unknown = !get("sb-time"); }
  if ($("sb-gender")) birth.gender = get("sb-gender") || null;
  if ($("sb-place")) birth.birthplace = get("sb-place") || null;
  const extras = {};
  if ($("sb-char") && get("sb-char")) extras.char = get("sb-char");
  const payload = {
    school_id: soloCurrent.id, question: q, question_type: "general", locale: locale(),
    birth, name: get("sb-name") || null, extras, ritual: soloRitualData,
  };
  if (soloRitualData && soloRitualData.char) payload.extras.char = soloRitualData.char;
  $("solo-cast").disabled = true; $("solo-cast").textContent = locale() === "en" ? "Casting…" : "推演中…";
  try {
    const res = await fetch("/api/solo/cast", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      toast(`${locale() === "en" ? "Reading failed" : "详卦失败"}：${err.message || err.detail || res.status}`, true);
      return;
    }
    renderSoloResult(await res.json());
  } catch (e) {
    toast(`${locale() === "en" ? "Request failed" : "请求失败"}：${e}`, true);
  } finally {
    $("solo-cast").disabled = false; $("solo-cast").textContent = L("app.solo_cast", "起卦详断 📿");
  }
};

function renderSoloResult(r) {
  soloSessionId = r.session_id;
  const en = locale() === "en";
  const conf = Math.round((r.confidence || 0) * 100);
  const schoolName = (en ? (r.school.display_name || r.school.name_en) : r.school.name) || r.school.name;
  const schoolExpertise = (en ? r.school.expertise_en : r.school.expertise) || [];
  $("solo-result").innerHTML = `
    <div class="card">
      <div class="sch-head"><span class="ava" style="font-size:1.7rem">${r.school.avatar}</span>
        <div><div class="nm">${esc(schoolName)} · ${en ? "Detailed Reading" : "详卦"}</div>
        <div class="fac">${esc(schoolExpertise.join(" · "))}</div></div>
        <span class="grade">${esc(r.grade)} · ${en ? "confidence" : "置信"}${conf}%</span></div>
      <p class="summary">${esc(r.summary)}</p>
      <div class="detail-md">${tinyMd(r.detail_markdown)}</div>
      <details class="board-box"><summary>${en ? "Raw board (JSON)" : "查看原始盘面（JSON）"}</summary>
        <pre>${esc(JSON.stringify(r.board, null, 2))}</pre></details>
      <div class="hint">${en ? "Moment" : "占问时刻"} ${esc(r.moment)} · seed ${esc(r.seed)} ${en ? "(reproducible)" : "（可复现）"} · ${en ? "saved to memory" : "已存入记忆"}</div>
    </div>`;
  $("solo-chat-card").classList.remove("hidden");
  $("solo-chat-feed").innerHTML = "";
  soloChatBubble("assistant", en ? "The detailed reading is above. You can keep asking this oracle." : "已为你详断如上，可继续追问本席。");
  $("solo-result").scrollIntoView({ behavior: "smooth" });
  loadMemoryView();
}

function soloChatBubble(role, text) {
  const div = document.createElement("div");
  div.className = "solo-msg " + role;
  div.innerHTML = role === "assistant" ? tinyMd(text) : esc(text);
  $("solo-chat-feed").appendChild(div);
  div.scrollIntoView({ behavior: "smooth", block: "end" });
}

async function soloChatSend() {
  const text = $("solo-chat-input").value.trim();
  if (!text || !soloSessionId) return;
  $("solo-chat-input").value = "";
  soloChatBubble("user", text);
  const res = await fetch("/api/solo/chat", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({ session_id: soloSessionId, message: text, locale: locale() }),
  });
  if (!res.ok) { soloChatBubble("assistant", locale() === "en" ? "(Follow-up failed, please retry.)" : "（追问失败，请稍后再试）"); return; }
  const r = await res.json();
  soloChatBubble("assistant", r.reply);
}
$("solo-chat-send").onclick = soloChatSend;
$("solo-chat-input").addEventListener("keydown", e => {
  if (e.key === "Enter") { e.preventDefault(); soloChatSend(); }
});

/* ═══════════ 视图4：记忆 ═══════════ */
async function loadProfileForm() {
  const p = await (await fetch("/api/memory/profile")).json();
  $("m-date").value = p.birth?.date || "";
  $("m-time").value = p.birth?.time || "";
  $("m-time-unknown").checked = !!p.birth?.time_unknown;
  $("m-gender").value = p.birth?.gender || "";
  $("m-place").value = p.birth?.birthplace || "";
  $("m-name").value = p.name || "";
  $("m-char").value = p.extras?.char || "";
}

$("m-save").onclick = async () => {
  const body = {
    birth: {
      date: $("m-date").value || null,
      time: $("m-time-unknown").checked ? null : ($("m-time").value || null),
      time_unknown: $("m-time-unknown").checked,
      calendar: "solar",
      gender: $("m-gender").value || null,
      birthplace: $("m-place").value || null,
    },
    name: $("m-name").value.trim() || null,
    extras: $("m-char").value.trim() ? { char: $("m-char").value.trim() } : {},
  };
  await fetch("/api/memory/profile", {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body),
  });
  $("m-save").textContent = locale() === "en" ? "Saved ✓" : "已保存 ✓";
  setTimeout(() => $("m-save").textContent = L("app.save_profile", "保存档案"), 1500);
};

async function loadMemoryView() {
  const list = await (await fetch("/api/memory/sessions")).json();
  const box = $("memory-list");
  if (!list.length) { box.innerHTML = `<p class="hint">暂无记录。去「对话起卦」或「单派详卦」试一卦。</p>`; return; }
  box.innerHTML = list.map(s => `
    <div class="mem-row" data-sid="${esc(s.session_id)}" data-kind="${esc(s.kind)}">
      <span class="mem-badge ${s.kind}">${s.kind === "council" ? "🏛️ 议会" : "📿 详卦"}</span>
      <div class="mem-main">
        <div class="mem-q">${esc(s.question || "")}</div>
        <div class="mem-h">${esc(s.headline || (s.school_ids || []).join("、"))}</div>
      </div>
      <div class="mem-time">${esc((s.created_at || "").replace("T", " "))}</div>
    </div>`).join("");
  box.querySelectorAll(".mem-row").forEach(row => {
    row.onclick = async () => {
      const sid = row.dataset.sid, kind = row.dataset.kind;
      if (kind === "council") {
        const res = await fetch(`/api/report/${sid}`);
        if (!res.ok) { toast("该议会记录不可恢复（可能来自 CLI 本地运行）", true); return; }
        renderReportScreen(await res.json());
      } else {
        const res = await fetch(`/api/solo/session/${sid}`);
        if (!res.ok) { toast("详卦记录不可恢复", true); return; }
        const d = await res.json();
        const spec = SCHOOLS[d.session.school_ids[0]] || { avatar: "🔮", name: d.session.school_ids[0], expertise: [] };
        switchView("solo");
        $("solo-picker").classList.add("hidden");
        $("solo-detail").classList.remove("hidden");
        soloSessionId = sid; soloCurrent = spec;
        $("solo-title").innerHTML = `<span style="font-size:1.6rem">${spec.avatar}</span> <b>${esc(spec.name)}</b>`;
        $("solo-question").value = d.session.question || "";
        $("solo-result").innerHTML = "";
        $("solo-chat-card").classList.remove("hidden");
        $("solo-chat-feed").innerHTML = "";
        d.chat.forEach(m => soloChatBubble(m.role, m.content));
      }
    };
  });
}

/* ═══════════ 每日一签 / Daily Oracle（免费，零 Credits） ═══════════ */
let dailyOracleData = null;

async function loadDailyOracle() {
  const card = $("daily-oracle-card");
  if (!card) return;
  try {
    const res = await fetch(`/api/daily-oracle?locale=${locale()}`);
    if (!res.ok) { card.classList.add("hidden"); return; }
    dailyOracleData = await res.json();
    renderDailyOracle();
    card.classList.remove("hidden");
  } catch (e) {
    card.classList.add("hidden");
  }
}

function renderDailyOracle() {
  if (!dailyOracleData) return;
  const en = locale() === "en";
  const sign = dailyOracleData.sign || {};
  const dos = (en ? sign.do_en : sign.do_zh) || [];
  const avoids = (en ? sign.avoid_en : sign.avoid_zh) || [];
  const streakEl = $("daily-oracle-streak");
  if (streakEl) {
    streakEl.textContent = `${L("daily.streak", "连续打卡")} ${dailyOracleData.streak || 1}${en ? " day(s)" : " 天"}`;
  }
  const body = $("daily-oracle-body");
  if (!body) return;
  body.innerHTML =
    `<h2>${esc(en ? sign.title_en : sign.title_zh)}</h2>
     <p class="daily-oracle-insight">${esc(en ? sign.insight_en : sign.insight_zh)}</p>
     <div class="daily-oracle-cols">
       <div><h3>${esc(L("daily.do", "今日宜"))}</h3><ul>${dos.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
       <div><h3>${esc(L("daily.avoid", "今日忌"))}</h3><ul>${avoids.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
     </div>
     <p class="hint">${esc(L("daily.note", "零 LLM 消耗 · 每天 0:00 更新 · 免费"))}</p>`;
}

/* ═══════════ URL 预填 / 预设 / 统一语义路由 ═══════════ */
async function applyPreset(preset, question) {
  try {
    const res = await fetch("/api/chat/prepare", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ message: question, locale: locale() }),
    });
    if (!res.ok) return;
    const prep = await res.json();
    const ids = (prep.presets || {})[preset] || [];
    if (!ids.length) return;
    picked = new Set(ids);
    document.querySelectorAll("#school-grid .school-chip").forEach(chip => {
      const on = picked.has(chip.dataset.id) && !chip.classList.contains("locked");
      chip.classList.toggle("on", on);
      if (!on) picked.delete(chip.dataset.id);
    });
    updateCount();
  } catch (e) { /* 预选失败不影响手动点将 */ }
}

async function applyRouteAndPrefill() {
  const params = new URLSearchParams(window.location.search);
  const q = (params.get("q") || "").trim();
  const preset = params.get("preset") || "";
  if (q) {
    $("q-text").value = q;
    $("chat-input").value = q;
    window.__lastQuestion = q;
  }
  const path = window.location.pathname;
  if (path.endsWith("/app/oracles")) { switchView("solo"); return; }
  if (path.endsWith("/app/vault")) { switchView("memory"); return; }

  switchView("council");
  show("screen-ask");
  if (!q) return;
  try {
    const res = await fetch("/api/validate", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(collectInput()),
    });
    renderPicks(await res.json());
    if (preset) await applyPreset(preset, q);
    show("screen-pick");
  } catch (e) { /* 服务未就绪时停在表单 */ }
}

document.addEventListener("mystic:langchange", () => {
  initSolo();
  updateCount();
  renderDailyOracle();
  renderModeBadge();
  if (lastCouncilContext) {
    renderDissentScroll(lastCouncilContext.tally || []);
    const pdfBtn = $("btn-printable");
    if (pdfBtn && lastCouncilContext.sid) {
      pdfBtn.href = `/api/report/${encodeURIComponent(lastCouncilContext.sid)}/printable?locale=${locale()}`;
    }
  }
  if ($("view-solo").classList.contains("active")) {
    const grid = $("solo-grid");
    if (grid) grid.innerHTML = "";
  }
});

/* ═══════════ 初始化 ═══════════ */
(async function init() {
  const en = locale() === "en";
  chatBubble("bot", en
    ? "Welcome to the Mystic Council ☯<br>Ask <b>one real question</b> and I will summon the schools to debate it — or visit a single oracle for a detailed reading. Everything is saved in your Vault."
    : "贫道乃玄学议会迎宾 ☯<br>直接<b>问一件事</b>，我为你召集门派议会对质；或去「单派详卦」找某位宗师单独细断。所有卦例与档案都存于「记忆」。");
  loadProfileForm();
  loadMemoryView();
  initSolo();
  loadDailyOracle();
  applyRouteAndPrefill();
  fetch("/api/config").then(r => r.json()).then(c => {
    appConfig = c;
    renderModeBadge();
  });
})();
