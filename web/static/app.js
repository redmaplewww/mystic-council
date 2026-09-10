/* 玄学议会前端（vanilla JS）*/
const $ = (id) => document.getElementById(id);
const SCHOOLS = [];
let picked = new Set();
let ws = null;
let sessionId = null;
let mdContent = "";

const CITIES = ["北京","上海","广州","深圳","杭州","成都","重庆","武汉","西安","南京","天津","苏州",
  "长沙","郑州","沈阳","哈尔滨","长春","石家庄","太原","济南","合肥","福州","厦门","南昌","南宁",
  "昆明","贵阳","兰州","西宁","银川","呼和浩特","拉萨","乌鲁木齐","海口","青岛","大连","宁波",
  "无锡","佛山","东莞","香港","澳门","台北","高雄"];

const MISS_CN = {
  birth_date: "出生日期", birth_time: "出生时刻", gender: "性别", birthplace: "出生地",
  name: "姓名", char: "测字", sitting: "坐向", build_year: "建造年份",
};

function show(screen) {
  document.querySelectorAll(".screen").forEach(s => s.classList.remove("active"));
  $(screen).classList.add("active");
  window.scrollTo(0, 0);
}

function feed(tag, html, cls = "") {
  const div = document.createElement("div");
  div.className = "evt " + cls;
  div.innerHTML = `<div class="tag">${tag}</div>${html}`;
  $("feed").appendChild(div);
  div.scrollIntoView({ behavior: "smooth", block: "end" });
}

/* ───────── 屏1：表单 ───────── */
CITIES.forEach(c => {
  const o = document.createElement("option"); o.textContent = c; $("b-place").appendChild(o);
});

$("b-time-unknown").addEventListener("change", e => { $("b-time").disabled = e.target.checked; });

$("btn-next").onclick = async () => {
  const input = collectInput();
  if (!input.question.trim()) { alert("请写下你要问的事情"); return; }
  const res = await fetch("/api/validate", {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(input),
  });
  const schools = await res.json();
  renderPicks(schools);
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

/* ───────── 屏2：点将台 ───────── */
function renderPicks(schools) {
  const grid = $("school-grid"); grid.innerHTML = "";
  picked.clear();
  schools.forEach(s => {
    SCHOOLS[s.id] = s;
    const chip = document.createElement("div");
    chip.className = "school-chip " + (s.ready ? "on" : "off");
    if (s.ready) picked.add(s.id);
    chip.innerHTML = `<span class="ava">${s.avatar}</span><span class="nm">${s.name}</span>
      <div class="meta">${s.faction}${s.ritual ? " · 仪式" : ""}</div>
      ${s.ready ? "" : `<div class="miss">缺：${s.missing.map(m => MISS_CN[m] || m).join("、")}</div>`}`;
    if (s.ready) chip.onclick = () => {
      chip.classList.toggle("on");
      chip.classList.contains("on") ? picked.add(s.id) : picked.delete(s.id);
      updateCount();
    };
    grid.appendChild(chip);
  });
  updateCount();
}
function updateCount() { $("pick-count").textContent = `已点 ${picked.size} 派出征`; }
$("btn-back").onclick = () => show("screen-ask");
$("btn-start").onclick = startCouncil;

/* ───────── 屏3：议会直播 ───────── */
async function startCouncil() {
  if (!picked.size) { alert("至少点一派"); return; }
  show("screen-live");
  $("feed").innerHTML = ""; $("stance-list").innerHTML = "";
  $("live-phase").textContent = "开启议会…";
  const input = collectInput();
  input.school_ids = [...picked];
  sessionId = "c" + Date.now().toString(36);
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/${sessionId}`);
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.kind === "event") handleEvent(msg.data);
    else if (msg.kind === "ritual") handleRitual(msg.data);
    else if (msg.kind === "final") handleFinal(msg);
    else if (msg.kind === "error") feed("⚠️ 异常", `<pre>${JSON.stringify(msg, null, 1)}</pre>`, "sys");
  };
  ws.onopen = () => ws.send(JSON.stringify({ type: "start", input }));
  ws.onclose = () => { if ($("screen-live").classList.contains("active")) $("live-phase").textContent = "连接断开"; };
}

function handleEvent(d) {
  const name = (d.name || SCHOOLS[d.school]?.name || d.school || "") ;
  switch (d.type) {
    case "council_open":
      $("live-phase").textContent = `${d.names.length} 派入场，起盘推演中…`;
      feed("开局", `参战门派：${d.names.join("、")}`, "sys");
      break;
    case "engine_start":
      feed(`${d.name}`, `排盘起卦中…`, "sys");
      break;
    case "reading_start": break;
    case "reading_done":
      feed(`${d.name} · 立论`,
        `<span class="grade">${d.grade}${d.degraded ? " ·降级" : ""}</span><b>${d.name}</b>（置信 ${(d.confidence ?? 0).toFixed(2)}）：${d.stance}`,
        "reading");
      updateStance(d.school, name, null);
      break;
    case "agenda_done":
      feed("议长 · 议程", d.agenda.map(t => `「${t.title}」${t.focus}`).join("<br>"), "sys");
      $("live-phase").textContent = "议程已定，进入对抗辩论";
      break;
    case "round_start":
      $("live-round").textContent = `第 ${d.round} / ${d.max_rounds} 轮`;
      feed(`第 ${d.round} 轮`, "—— 辩论开始 ——", "sys");
      break;
    case "debate_start":
      feed(`${d.name}`, `<i>${d.name} 正在陈词…</i>`, "sys");
      break;
    case "debate_done": {
      const act = { attack: "⚔️ 驳斥", hold: "🛡️ 坚持", concede: "🏳️ 让步" }[d.action] || d.action;
      const target = d.target ? ` → ${SCHOOLS[d.target]?.name || d.target}` : "";
      feed(`第${d.round}轮 · ${d.name}`,
        `<span class="act-${d.action}">${act}${target}</span><br><b>${d.name}：</b>${d.speech}`,
        "debate");
      (d.positions || []).forEach(p => updateStance(d.school, d.name, p));
      break;
    }
    case "convergence":
      feed("议长 · 判定", `${d.reason}（${d.overall}）`, "sys");
      break;
    case "vote_start": break;
    case "vote_done":
      feed("表决", `<b>${d.name}</b> 投出 ${(d.votes || []).length} 票`, "vote");
      break;
    case "tally_done":
      feed("计票", d.tally.map(t => `「${t.topic_title}」${t.majority_count}/${t.total_votes} 票通过`).join("<br>"), "vote");
      break;
    case "synthesis_start":
      $("live-phase").textContent = "议长撰写综述…";
      break;
    case "rituals_done": break;
    default:
      if (d.type?.endsWith("_done") || d.type?.endsWith("_start")) break;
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
  el.innerHTML = `<div class="who"><b>${info.name || school}</b></div>${chips || '<span class="hint">立论中…</span>'}`;
}

/* ───────── 仪式交互 ───────── */
function handleRitual(d) {
  $("ritual-title").textContent = d.title || d.name;
  $("ritual-prompt").textContent = d.prompt || "";
  const body = $("ritual-body"); body.innerHTML = "";
  $("ritual-overlay").classList.remove("hidden");

  const reply = (value) => {
    $("ritual-overlay").classList.add("hidden");
    ws.send(JSON.stringify({ type: "ritual_reply", value }));
    feed(d.name, "仪式完成 ✓", "sys");
  };

  if (d.kind === "coin_toss") {
    let tosses = [];
    body.innerHTML = `<div><span class="coin">💰</span><span class="coin">💰</span><span class="coin">💰</span></div>
      <div class="toss-row" id="tosses"></div>
      <button class="btn primary" id="toss-btn">掷铜钱（${0}/6）</button>`;
    const btn = $("toss-btn");
    btn.onclick = () => {
      document.querySelectorAll(".coin").forEach(c => c.classList.add("shaking"));
      setTimeout(() => {
        document.querySelectorAll(".coin").forEach(c => c.classList.remove("shaking"));
        const backs = [0, 1, 2, 3][Math.floor(Math.random() * 4)];
        tosses.push(backs);
        const t = document.createElement("div");
        t.className = "toss done";
        t.textContent = `第${tosses.length}掷：${backs}背`;
        $("tosses").appendChild(t);
        btn.textContent = `掷铜钱（${tosses.length}/6）`;
        if (tosses.length >= 6) { btn.disabled = true; btn.textContent = "成卦 ✓"; setTimeout(() => reply({ tosses }), 500); }
      }, 500);
    };
  } else if (d.kind === "draw_cards") {
    body.innerHTML = `<div class="tarot-grid" id="tgrid"></div>
      <p class="hint" id="tarot-hint">亲选 5 张（编号即牌位）</p>`;
    const grid = $("tgrid"); const sel = new Set();
    for (let i = 0; i < 78; i++) {
      const c = document.createElement("div");
      c.className = "tarot-card"; c.textContent = "✦";
      c.onclick = () => {
        if (sel.has(i)) { sel.delete(i); c.classList.remove("picked"); }
        else if (sel.size < 5) { sel.add(i); c.classList.add("picked"); }
        $("tarot-hint").textContent = `已选 ${sel.size} / 5 张`;
        if (sel.size === 5) setTimeout(() => reply({ picks: [...sel] }), 400);
      };
      grid.appendChild(c);
    }
  } else if (d.kind === "numbers") {
    body.innerHTML = `<input type="text" id="num1" placeholder="第一个数（1~300）" style="max-width:180px">
      <input type="text" id="num2" placeholder="第二个数" style="max-width:180px"><br><br>
      <button class="btn primary" id="num-ok">起卦</button>`;
    $("num-ok").onclick = () => reply({ numbers: `${parseInt($("num1").value)||7},${parseInt($("num2").value)||13}` });
  } else if (d.kind === "char") {
    body.innerHTML = `<input type="text" id="cz" maxlength="1" placeholder="写一个字" style="max-width:120px;font-size:1.4rem;text-align:center"><br><br>
      <button class="btn primary" id="cz-ok">呈字</button>`;
    $("cz-ok").onclick = () => { if (!$("cz").value.trim()) return alert("请写一个字"); reply({ char: $("cz").value.trim() }); };
  } else if (d.kind === "shake") {
    body.innerHTML = `<div><span class="coin shaking">🎋</span></div><br>
      <button class="btn primary" id="shk">摇签落定</button>`;
    $("shk").onclick = () => reply({ confirm: true });
  } else {
    body.innerHTML = `<button class="btn primary" onclick='reply({confirm:true})'>继续</button>`;
  }
}

/* ───────── 屏4：终局报告 ───────── */
function handleFinal(msg) {
  const r = msg.report || {};
  mdContent = r.markdown || "";
  $("live-phase").textContent = "议会散场";
  feed("终局", "报告生成完毕，即将跳转…", "sys");
  const blob = new Blob([mdContent || "无存档"], { type: "text/markdown" });
  $("btn-md").href = URL.createObjectURL(blob);
  $("btn-md").download = `mystic-council-${msg.sid}.md`;

  $("report-headline").textContent = r.headline || "（无综述）";
  let html = "";
  (msg.tally || []).forEach(t => {
    html += `<h3>${t.topic_title} <small>（${t.majority_count}/${t.total_votes} 票${t.tie_broken_by_moderator ? " · 平票议长裁定" : ""}）</small></h3>`;
    html += `<div class="claim"><b>多数派结论：</b>${t.majority_claim}<br>
      <small>${(t.majority_reasons || []).slice(0, 5).map(x => "· " + x).join("<br>")}</small></div>`;
    (t.dissent || []).forEach(dd => {
      html += `<div class="dissent"><b>少数派异见（${dd.count} 票）：</b>${dd.claim}</div>`;
    });
  });
  if (r.highlights?.length) html += `<h3>辩论精彩回合</h3>` + r.highlights.map(h => `<p class="hl">◆ ${h}</p>`).join("");
  html += `<h3>综合建议</h3><p>${r.overall_advice || ""}</p>`;
  html += `<h3>各派原始意见（完整保留）</h3>`;
  (msg.readings || []).forEach(rd => {
    html += `<div class="claim"><b>${rd.school_name}</b>（${rd.verdict_grade || ""}，置信 ${(rd.confidence || 0).toFixed(2)}${rd.degraded ? " · 引擎降级" : ""}）<br>
      ${rd.stance_summary || ""}<br><small>${(rd.key_findings || []).slice(0, 4).map(k => "· " + k).join("<br>")}</small></div>`;
  });
  html += `<p class="hint">${r.disclaimer || ""}</p>`;
  $("report-body").innerHTML = html;
  setTimeout(() => show("screen-report"), 1200);
}

$("btn-again").onclick = () => {
  show("screen-ask");
  $("q-text").value = "";
};

/* 模式徽标 */
fetch("/api/config").then(r => r.json()).then(c => {
  $("mode-badge").textContent = c.fake_llm
    ? "离线模拟模式（未配置 DEEPSEEK_API_KEY）"
    : `推理引擎：${c.model} · 辩论轮数：${c.max_rounds}`;
});
