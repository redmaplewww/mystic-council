/* 赛博分身 · 独立页面脚本 */
const $ = (id) => document.getElementById(id);

const CITIES = ["北京","上海","广州","深圳","杭州","成都","重庆","武汉","西安","南京","天津","苏州",
  "长沙","郑州","沈阳","哈尔滨","长春","石家庄","太原","济南","合肥","福州","厦门","南昌","南宁",
  "昆明","贵阳","兰州","西宁","银川","呼和浩特","拉萨","乌鲁木齐","海口","青岛","大连","宁波",
  "无锡","佛山","东莞","香港","澳门","台北","高雄"];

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

/* ═══════════ 视图5：赛博分身（三步主线：建分身 → 关键决策算命 → 人生轨迹） ═══════════ */
const AV_DOMAIN_CN = { career: "事业", wealth: "财运", marriage: "姻缘", health: "健康",
                       education: "学业", general: "综合" };
const BIG5_CN = { openness: "开放性", conscientiousness: "尽责性", extraversion: "外向性",
                  agreeableness: "宜人性", neuroticism: "情绪敏感" };
let avRunTimer = null;
let avBusy = false;
let avMode = "trajectory";
let avBuilt = false;
let avHasDirection = false;
let avQuickDone = 0;

async function avApi(path, body) {
  const opts = body ? { method: "POST", headers: { "Content-Type": "application/json" },
                        body: JSON.stringify(body) } : undefined;
  const r = await fetch(path, opts);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || r.statusText);
  return d;
}

function avRunIdFromError(msg) {
  const m = String(msg || "").match(/(traj-[\w]+|pan-[\w]+)/);
  return m ? m[1] : null;
}

function avSetBusy(busy, msg) {
  avBusy = busy;
  ["av-btn-run", "av-btn-read", "av-btn-auto"].forEach(id => {
    const el = $(id); if (el) el.disabled = busy;
  });
  if (msg !== undefined && $("av-direction-note")) $("av-direction-note").textContent = msg;
}

function avShow(name) {
  document.querySelectorAll("main .screen").forEach(s => s.classList.remove("active"));
  const el = $("av-screen-" + name);
  if (el) el.classList.add("active");
  document.querySelectorAll("#main-nav .nav-btn[data-av]").forEach(b =>
    b.classList.toggle("active", b.dataset.av === name));
  document.querySelectorAll(".av-link[data-av]").forEach(b =>
    b.classList.toggle("active", b.dataset.av === name));
  window.scrollTo(0, 0);
}

/* ───────── 画像卡 ───────── */
function avBar(label, v, max) {
  const pct = Math.max(4, Math.min(100, ((v || 0) / max) * 100));
  return `<div class="av-bar"><span class="av-bar-l">${esc(label)}</span>
    <div class="av-bar-t"><i style="width:${pct}%"></i></div>
    <span class="av-bar-v">${v ?? "?"}</span></div>`;
}

function renderAvatarProfile(d) {
  const p = d.profile || {};
  const f = p.facts || {}, per = p.personality || {}, val = p.values || {},
        st = p.style || {}, my = p.mystic || {}, cal = p.calibration || {};
  const comp = { L0_none: "未建档", L1_quick: "快速档", L2_standard: "标准档", L3_deep: "深度档" }[p.completeness] || p.completeness;
  const weights = Object.entries(val.weights || {}).sort((a, b) => (b[1] || 0) - (a[1] || 0));
  $("av-profile-card").innerHTML = `
    <div class="av-profile">
      <div class="av-profile-head">
        <b>📊 你的画像</b>
        <span class="hint">v${p.version}　${comp}　${p.answered} 题样本</span>
      </div>
      <div class="av-layers">
        <div class="av-layer"><h4>事实层</h4>
          ${esc(f.name || "匿名")} ｜ ${esc(f.education || "学历?")} ｜ ${esc(f.occupation || "职业?")} ｜
          ${esc(f.family || "家庭?")} ｜ ${esc(f.city || "城市?")}</div>
        <div class="av-layer"><h4>人格层（大五）</h4>
          ${Object.entries(per.big5 || {}).map(([k, v]) => avBar(BIG5_CN[k] || k, v, 5)).join("")}
          <div class="hint">决策：${esc(per.decision_style || "?")} ｜ 风险：${esc(per.risk_appetite || "?")}</div></div>
        <div class="av-layer"><h4>价值层（前四）</h4>
          ${weights.slice(0, 4).map(([k, v]) => avBar(k, v, 5)).join("")}</div>
        <div class="av-layer"><h4>命理层</h4>
          ${(my.facets || []).length ? `<div class="hint">${esc(my.facets.join("、"))}</div>` : `<div class="hint">未生成</div>`}
          ${(my.tensions || []).map(t => `<div class="av-tension">⚡ ${esc(t)}</div>`).join("")}</div>
      </div>
      <div class="av-cal-summary">一致性：<b class="${(cal.score ?? 0) >= 75 ? "good" : (cal.score ?? 0) >= 50 ? "mid" : "low"}">${cal.score != null ? cal.score + " / 100" : "未校准"}</b>
        ${cal.backtest_score != null ? `<span class="hint">（问答 ${cal.qa_score} · 回测 ${cal.backtest_score}）</span>` : ""}</div>
    </div>`;
}

/* ───────── ① 建分身向导 ───────── */
const AV_SETUP_TITLES = {
  1: "第一步 · 让分身认识你",
  2: "第二步 · 让分身学会你的选择方式",
  3: "第三步 · 生成你的赛博分身",
};

function avMiniStep(n) {
  [1, 2, 3].forEach(i => { const el = $("av-m" + i); if (el) el.classList.toggle("on", i <= n); });
  const t = $("av-setup-title");
  if (t) t.textContent = AV_SETUP_TITLES[n] || AV_SETUP_TITLES[1];
}

async function avWizardInit() {
  const sel = $("av-w-place");
  if (sel && sel.options.length <= 1) CITIES.forEach(c => sel.add(new Option(c, c)));
  let prof = null, mem = {};
  try { prof = await avApi("api/avatar/profile"); } catch (e) { /* 忽略 */ }
  try { mem = await avApi("api/memory/profile"); } catch (e) { /* 忽略 */ }
  const birth = mem.birth || {};
  if (birth.date) $("av-w-date").value = birth.date;
  if (birth.time && !birth.time_unknown) $("av-w-time").value = birth.time;
  if (birth.gender) $("av-w-gender").value = birth.gender;
  if (birth.birthplace) $("av-w-place").value = birth.birthplace;
  if (birth.time_unknown) $("av-w-tu").checked = true;
  if (mem.name) $("av-w-name").value = mem.name;
  const f = (prof && prof.profile && prof.profile.facts) || {};
  if (f.education) $("av-w-edu").value = { "高中及以下": "a", "大专": "b", "本科": "c", "硕士及以上": "d" }[f.education] || "";
  if (f.occupation) $("av-w-job").value = f.occupation;
  if (f.city) $("av-w-city").value = f.city;
  if (f.family) $("av-w-fam").value = { "单身无对象": "a", "恋爱中": "b", "已婚未育": "c", "已婚有孩": "d", "未透露": "e" }[f.family] || "";
  const answered = (prof && prof.profile && prof.profile.answered) || 0;
  const hasBirth = !!birth.date;
  avBuilt = !!(prof && prof.profile && prof.profile.version > 0 && birth.date);
  avQuickDone = 0;
  if (avBuilt) {
    renderAvatarProfile(prof);
    $("av-wiz-ready").classList.remove("hidden");
    $("av-wiz3-note").textContent = `已恢复画像 v${prof.profile.version}（${prof.profile.answered} 题样本）——无需重做。`;
    avMiniStep(3);
    $("av-wiz-1").classList.add("hidden");
    $("av-wiz-2").classList.add("hidden");
    $("av-wiz-3").classList.remove("hidden");
  } else if (hasBirth) {
    avMiniStep(2);
    $("av-wiz-1").classList.add("hidden");
    $("av-wiz-2").classList.remove("hidden");
    $("av-wiz-3").classList.add("hidden");
    avQuickNext();
  } else {
    avMiniStep(1);
    $("av-wiz-1").classList.remove("hidden");
    $("av-wiz-2").classList.add("hidden");
    $("av-wiz-3").classList.add("hidden");
  }
  try {
    const prefs = JSON.parse(localStorage.getItem("avPrefs") || "null");
    if (prefs) {
      if (prefs.horizon_years) $("av-horizon").value = String(prefs.horizon_years);
      if (prefs.node_budget && $("av-budget")) $("av-budget").value = String(prefs.node_budget);
      if (prefs.schools_per_node && $("av-schools")) $("av-schools").value = String(prefs.schools_per_node);
      if (typeof prefs.fork === "boolean") $("av-fork").checked = prefs.fork;
    }
  } catch (e) { /* 忽略 */ }
}

async function avWizard1Next() {
  const date = $("av-w-date").value;
  if (!date) { $("av-wiz1-note").textContent = "⚠ 出生日期必填（命理时间轴的地基）"; return; }
  $("av-wiz1-note").textContent = "保存中…";
  try {
    await avApi("api/memory/profile", {
      birth: { date, time: $("av-w-time").value || null, time_unknown: $("av-w-tu").checked,
               gender: $("av-w-gender").value, calendar: "solar",
               birthplace: $("av-w-place").value || null },
      name: $("av-w-name").value || null });
    const posts = [];
    if ($("av-w-edu").value) posts.push({ question_id: "t1_edu", option_id: $("av-w-edu").value });
    if ($("av-w-job").value.trim()) posts.push({ question_id: "t1_job", text: $("av-w-job").value.trim() });
    if ($("av-w-city").value.trim()) posts.push({ question_id: "t1_city", text: $("av-w-city").value.trim() });
    if ($("av-w-fam").value) posts.push({ question_id: "t1_family", option_id: $("av-w-fam").value });
    for (const p of posts) { try { await avApi("api/avatar/interview/answer", p); } catch (e) { /* 已答过 */ } }
    $("av-wiz1-note").textContent = "✅ 已保存";
    avMiniStep(2);
    $("av-wiz-1").classList.add("hidden");
    $("av-wiz-2").classList.remove("hidden");
    avQuickDone = 0;
    avQuickNext();
  } catch (e) { $("av-wiz1-note").textContent = "⚠ " + e.message; }
}

async function avQuickNext() {
  const box = $("av-quick-box");
  try {
    const d = await avApi("api/avatar/interview/next?target=L1_quick");
    const q = d.question;
    if (!q || q.kind !== "choice" || avQuickDone >= 6) {
      box.innerHTML = `<div class="hint">🎉 快测完成，可继续生成分身。</div>`;
      $("av-wiz2-note").textContent = "性格底样已入画像";
      return;
    }
    box.innerHTML = `<div class="av-q-text">Q${avQuickDone + 1} · ${esc(q.text)}</div>
      <div class="av-opts">` + q.options.map(o =>
        `<button class="btn av-opt" data-opt="${o.id}">${esc(o.label)}</button>`).join("") + `</div>`;
    document.querySelectorAll(".av-opt").forEach(b => b.onclick = async () => {
      b.parentElement.querySelectorAll(".av-opt").forEach(x => x.disabled = true);
      try { await avApi("api/avatar/interview/answer", { question_id: q.id, option_id: b.dataset.opt }); }
      catch (e) { /* 已答过 */ }
      avQuickDone++;
      avQuickNext();
    });
  } catch (e) { box.innerHTML = `<div class="hint">⚠ ${esc(e.message)}</div>`; }
}

async function avWizard3Go() {
  $("av-wiz3-note").textContent = "存量挖掘中…（历史卦例 → 画像初稿）";
  try {
    await avApi("api/avatar/profile/seed", {});
    $("av-wiz3-note").textContent = "命理层排盘中…（八字/紫微/吠陀）";
    const d = await avApi("api/avatar/profile/mystic", {});
    renderAvatarProfile(d);
    $("av-wiz-ready").classList.remove("hidden");
    avBuilt = true;
    avMiniStep(3);
    const p = d.profile || {};
    $("av-wiz3-note").textContent = `✅ 分身就绪（画像 v${p.version}，${p.answered} 题样本）。`;
  } catch (e) { $("av-wiz3-note").textContent = "⚠ " + e.message; }
}

/* ───────── ② 关键决策算命 ───────── */
function avSetMode(mode) {
  avMode = mode;
  document.querySelectorAll(".av-mode").forEach(b => b.classList.toggle("active", b.dataset.mode === mode));
  const panorama = mode === "panorama";
  $("av-traj-block").classList.toggle("hidden", panorama);
  $("av-mode-desc").textContent = panorama
    ? "以你的画像为人物底本，从当前年龄推演 18 年：事业、婚恋、子女、置业、父母养老、健康与人际全盘。"
    : "先对你提出的决策算命，再由你指定分身的选择，推演未来 3~10 年的影响树。";
  $("av-btn-run").classList.toggle("hidden", !panorama);
}

let avDecisionRunId = null;

async function avReadDecision() {
  const decision = $("av-decision-text").value.trim();
  if (!decision) { $("av-decision-note").textContent = "⚠ 先写下你面临的决策"; return; }
  if (avBusy) return;
  avSetBusy(true, "多流派会诊中…（这个决策的吉凶与条件）");
  $("av-decision-result").classList.add("hidden");
  try {
    const d = await avApi("api/avatar/decision/read", {
      decision, horizon_years: +$("av-decision-horizon").value });
    avDecisionRunId = d.run_id;
    const root = d.doc.root;
    const facets = (root.facets || []).map(fv => {
      const g = fv.grade || "平";
      const cls = g.includes("吉") ? "good" : g.includes("凶") ? "low" : "mid";
      return `<span class="av-facet ${cls}">${esc(fv.facet)} ${esc(g)}</span>`;
    }).join("");
    $("av-decision-reading").innerHTML = `<div class="av-reading-card">
      <div class="av-reading-head">🔮 决策会诊 · <b>${esc(root.grade)}</b>
        <span class="hint">${esc((root.school_ids || []).join("、"))}</span></div>
      <div class="av-facets">${facets}</div>
      <p>${esc(root.summary)}</p>
      ${root.dissent && root.dissent !== "诸派结论一致" ? `<p class="hint">⚖️ 分歧：${esc(root.dissent)}</p>` : ""}
    </div>`;
    $("av-decision-options").innerHTML = (root.options || []).map(o =>
      `<button class="btn av-opt av-decision-opt" data-opt="${esc(o.id)}" title="${esc(o.description)}">
        <b>${esc(o.label)}</b><span class="hint">${esc(o.description)}</span></button>`).join("");
    document.querySelectorAll(".av-decision-opt").forEach(b =>
      b.onclick = () => avChooseDecision(b.dataset.opt));
    $("av-decision-result").classList.remove("hidden");
    $("av-decision-note").textContent = "会诊完成，请指定分身的选择（或让分身自己选）";
    avSetBusy(false);
  } catch (e) { avSetBusy(false, "⚠ " + e.message); }
}

async function avChooseDecision(optionId) {
  if (!avDecisionRunId) { $("av-decision-note").textContent = "⚠ 请先算命"; return; }
  if (avBusy) return;
  avSetBusy(true, "已指定选择，开始推演未来影响树…（可离开页面，回来自动接回）");
  $("av-progress-card").classList.remove("hidden");
  $("av-run-events").innerHTML = "";
  try {
    const d = await avApi("api/avatar/decision/choose", {
      run_id: avDecisionRunId, option_id: optionId });
    avPollRun(d.run_id);
  } catch (e) {
    const rid = avRunIdFromError(e.message);
    if (rid) { avPollRun(rid); } else { avSetBusy(false, "⚠ " + e.message); }
  }
}

async function avStartPanoramaOnly() {
  if (avBusy) return;
  avSetBusy(true, "正在基于你的画像生成人物卡并排队…");
  $("av-progress-card").classList.remove("hidden");
  $("av-run-events").innerHTML = "";
  try {
    const d = await avApi("api/avatar/panorama/start", {});
    $("av-mode-desc").textContent = `🎬 「${d.character.name}」${d.start_age}→${d.end_age} 岁全景推演已启动`;
    avPollRun(d.run_id);
  } catch (e) {
    const rid = avRunIdFromError(e.message);
    if (rid) { avPollRun(rid); } else { avSetBusy(false, "⚠ " + e.message); }
  }
}

function avPollRun(runId) {
  if (avRunTimer) clearInterval(avRunTimer);
  avSetBusy(true, "推演进行中…（可离开页面，回来后自动接回进度）");
  $("av-progress-card").classList.remove("hidden");
  avRunTimer = setInterval(async () => {
    try {
      const run = await avApi(`api/avatar/trajectory/${runId}`);
      const prog = run.progress || {};
      $("av-run-events").innerHTML = (prog.events || []).slice(-8).map(e =>
        `<div class="evt sys"><div class="tag">[${esc(e.phase)}] ${esc((e.ts || "").slice(11, 19))}</div>${esc(e.event)}</div>`).join("");
      if (run.status === "done" || run.status === "failed") {
        clearInterval(avRunTimer); avRunTimer = null;
        avSetBusy(false);
        if (run.status === "failed") {
          $("av-run-events").insertAdjacentHTML("beforeend", "<div class='evt debate'><b>推演失败</b>，请检查生辰档案后重试</div>");
        } else if (run.timeline && run.timeline.kind === "decision_tree" && run.timeline.root) {
          renderDecisionTree(run.timeline);
          avShow("journey");
          avMiniStep(3);
        } else if (run.timeline && (run.timeline.nodes || []).length) {
          renderTimeline(run.timeline);
          avShow("journey");
          avMiniStep(3);
        }
        loadAvatarHistory();
      }
    } catch (e) { /* 轮询失败静默重试 */ }
  }, 2000);
}

/* ───────── ③ 人生轨迹 ───────── */
function avGradeChip(grade) {
  const cls = (grade || "").includes("吉") ? "good" : (grade || "").includes("凶") ? "low" : "mid";
  return `<span class="grade ${cls}">${esc(grade || "?")}</span>`;
}

function avFacetChips(cons) {
  const fvs = (cons && cons.facet_verdicts) || [];
  if (!fvs.length) return "";
  return `<div class="av-facets">` + fvs.map(fv => {
    const g = fv.grade || "平";
    const cls = g.includes("吉") ? "good" : g.includes("凶") ? "low" : "mid";
    return `<span class="av-facet ${cls}" title="${esc((fv.summary || "").slice(0, 120))}">${esc(fv.facet)} ${esc(g)}</span>`;
  }).join("") + `</div>`;
}

function avFacetDetails(cons) {
  const fvs = (cons && cons.facet_verdicts) || [];
  if (!fvs.length) return "";
  return `<details class="av-facet-details"><summary>六面详断</summary>` +
    fvs.map(fv => `<div class="av-facet-row"><b>${esc(fv.facet)}（${esc(fv.grade || "?")}）</b>` +
      (fv.timing ? `<span class="hint">时机：${esc(fv.timing)}</span>` : "") +
      `<div>${esc(fv.summary || "")}</div>` +
      (fv.supporting_schools && fv.supporting_schools.length ? `<div class="hint">支持门派：${esc(fv.supporting_schools.join("、"))}</div>` : "") +
      `</div>`).join("") + `</details>`;
}

function renderDecisionTree(doc) {
  const root = doc.root;
  if (!root) return;
  const chip = (g) => {
    const cls = (g || "").includes("吉") ? "good" : (g || "").includes("凶") ? "low" : "mid";
    return `<span class="grade ${cls}">${esc(g || "?")}</span>`;
  };
  const nodeHtml = (n, isRoot) => {
    const cls = ["dnode-card", isRoot ? "root" : "", n.kind === "side" ? "side" : "",
                 n.chosen_option_id ? "chosen" : ""].join(" ");
    const facets = (n.facets || []).map(fv => {
      const g = fv.grade || "平";
      const c = g.includes("吉") ? "good" : g.includes("凶") ? "low" : "mid";
      return `<span class="av-facet ${c}">${esc(fv.facet)} ${esc(g)}</span>`;
    }).join("");
    const chosenLabel = n.chosen_option_id
      ? (n.options || []).find(o => o.id === n.chosen_option_id)?.label || "" : "";
    return `<div class="dtree-node">
      <div class="${cls}">
        <div class="dnode-year">${n.year}年 · ${n.age}岁 ${n.kind === "decision" ? "· 🔀 新决策" : ""} ${chip(n.grade)}</div>
        <div class="dnode-title">${esc(n.title)}</div>
        ${n.summary ? `<div class="dnode-meta">${esc(n.summary.slice(0, 100))}…</div>` : ""}
        ${facets ? `<div class="av-facets">${facets}</div>` : ""}
        ${chosenLabel ? `<div class="dnode-meta">✅ ${esc(chosenLabel)}</div>` : ""}
        <details class="dnode-detail"><summary>详情</summary>
          <div>${esc(n.summary || "")}</div>
          ${n.dissent ? `<div class="hint">分歧：${esc(n.dissent)}</div>` : ""}
          ${n.choice_reason ? `<div class="hint">选择理由：${esc(n.choice_reason)}</div>` : ""}
          ${(n.options || []).length ? `<div class="hint">选项：${esc(n.options.map(o => o.label).join(" / "))}</div>` : ""}
        </details>
      </div>
      ${(n.children || []).length ? `<div class="dchildren">${n.children.map(c => nodeHtml(c, false)).join("")}</div>` : ""}
    </div>`;
  };
  $("av-journey-timeline").innerHTML =
    `<div class="dtree-head">🌳 ${esc(doc.decision)}<span class="hint">（${doc.horizon_years} 年　分身选择：${esc(doc.chosen_label || "")}）</span></div>
     <div class="dtree-wrap">${nodeHtml(root, true)}</div>`;
}

function renderTimeline(tl) {
  const nodes = tl.nodes || [];
  if (!nodes.length) return;
  const forks = tl.branches || [];
  const charCard = tl.character ? `<div class="av-charcard">
      <h3>👤 ${esc(tl.character.name)} · 全景人生推演</h3>
      <div class="hint">${esc(tl.character.bio).slice(0, 300)}…</div></div>` : "";
  $("av-journey-timeline").innerHTML = charCard + nodes.map(n => {
    const brs = forks.filter(b => b.parent_node_id === n.node_id);
    const cons = n.consensus || {};
    return `<div class="tl-node">
      <div class="tl-head"><span class="tl-year">${n.year}年</span><span class="hint">约${n.age || "?"}岁　${esc(n.kind_cn)}</span>
        ${avGradeChip(cons.grade)}</div>
      <div class="tl-anchor">🧭 ${esc(n.label)}</div>
      <div class="tl-q">🤖 ${esc(n.question)}</div>
      ${avFacetChips(cons)}
      <div class="tl-cons">📖 ${esc(cons.summary || "")}
        ${cons.timing ? `<span class="hint">（时机：${esc(cons.timing)}）</span>` : ""}</div>
      ${cons.dissent && cons.dissent !== "诸派结论一致" ? `<div class="tl-dissent">⚖️ 分歧：${esc(cons.dissent)}</div>` : ""}
      ${avFacetDetails(cons)}
      <details class="tl-readings"><summary>各派断语（${(n.readings || []).length} 派）</summary>` +
        (n.readings || []).map(r =>
          `<div class="tl-reading"><b>${esc(r.school_name)}</b> <span class="grade">${esc(r.verdict_grade || "?")}</span>
           <div>${esc(r.stance_summary || "")}</div></div>`).join("") +
      `</details>
      <div class="tl-decision">⚖️ 分身决策：<b>${esc((n.decision && n.decision.choice) || "?")}</b>
        —— ${esc((n.decision && n.decision.rationale) || "")}
        <div class="hint">依据：${esc((n.decision && n.decision.personality_grounding) || "")}</div></div>
      <div class="hint">参断：${esc((n.school_ids || []).join("、") || "—")}</div>
      ${brs.length ? `<div class="tl-forks">` + brs.map(b =>
        `<div class="tl-fork ${(b.option && b.option.id === "seize") ? "f-seize" : "f-avoid"}">
          <div class="tl-fork-head">岔路 ${b.year}年 · 若选「${esc(b.option && b.option.label)}」</div>
          <div>${esc(b.narrative)}</div>
          <div class="hint">结局：${esc(b.outcome)} ｜ 风险：${esc(b.risk)}</div></div>`).join("") + "</div>" : ""}
    </div>`;
  }).join("") + (tl.archive_path
    ? `<div class="hint" style="margin-top:8px">完整报告已存档：${esc(tl.archive_path)}</div>` : "");
}

async function avRestoreLatest() {
  try {
    const runs = await avApi("api/avatar/trajectory");
    if (!runs || !runs.length) return;
    for (const r of runs.slice(0, 4)) {
      const run = await avApi(`api/avatar/trajectory/${r.run_id}`);
      if (run.timeline && run.timeline.kind === "decision_tree" && run.timeline.root) {
        renderDecisionTree(run.timeline);
        avMiniStep(3);
        if (run.status === "running" || run.status === "pending") {
          $("av-progress-card").classList.remove("hidden");
          avPollRun(r.run_id);
          avShow("decide");
        }
        return;
      }
      if (run.timeline && (run.timeline.nodes || []).length) {
        renderTimeline(run.timeline);
        avMiniStep(3);
        if (run.status === "running" || run.status === "pending") {
          $("av-progress-card").classList.remove("hidden");
          avPollRun(r.run_id);
          avShow("decide");
        }
        return;
      }
    }
  } catch (e) { /* 忽略 */ }
}

/* ───────── 验证分身（次级） ───────── */
function avChatBubble(role, text) {
  const div = document.createElement("div");
  div.className = "av-msg " + (role === "user" ? "me" : "twin");
  div.innerHTML = tinyMd(text);
  $("av-chat-feed").appendChild(div);
  $("av-chat-feed").scrollTop = 1e9;
}

async function avChatSend() {
  const msg = $("av-chat-input").value.trim();
  if (!msg) return;
  $("av-chat-input").value = "";
  avChatBubble("user", msg);
  try { const d = await avApi("api/avatar/chat", { message: msg }); avChatBubble("twin", d.reply); }
  catch (e) { avChatBubble("twin", "（分身暂时失联：" + e.message + "）"); }
}

async function avLoadChatHistory() {
  try {
    const msgs = await avApi("api/avatar/chat/history?limit=40");
    $("av-chat-feed").innerHTML = "";
    msgs.forEach(m => avChatBubble(m.role === "user" ? "user" : "twin", m.content));
  } catch (e) { /* 忽略 */ }
}

async function avCorrection() {
  const box = $("av-correction-box");
  box.classList.remove("hidden");
  box.innerHTML = `<textarea id="av-corr-text" rows="3" placeholder="例如：我其实面对机会不会观望，会先小成本试一下"></textarea>
    <div class="av-actions"><span class="hint">生成画像补丁，应用后立即生效</span>
    <button class="btn primary" id="av-corr-go">生成补丁</button></div><div id="av-corr-sug"></div>`;
  $("av-corr-go").onclick = async () => {
    const statement = $("av-corr-text").value.trim();
    if (!statement) return;
    try {
      const d = await avApi("api/avatar/correction", { statement });
      $("av-corr-sug").innerHTML = d.suggestions.length
        ? d.suggestions.map((s, i) => `<div class="av-sug"><b>${esc(s.field)}</b>：${esc(s.issue)} → ${esc(s.suggested_value)}
            <button class="btn av-sug-apply" data-i="${i}">应用</button></div>`).join("")
        : "<div class='hint'>未生成建议（说具体点更有效）</div>";
      document.querySelectorAll(".av-sug-apply").forEach(b => b.onclick = async () => {
        const r = await avApi("api/avatar/profile/patch", { index: +b.dataset.i });
        $("av-corr-sug").innerHTML = "<div class='hint'>✅ 已应用</div>";
      });
    } catch (e) { $("av-corr-sug").innerHTML = `<div class="hint">⚠ ${esc(e.message)}</div>`; }
  };
}

async function avCalStart() {
  try {
    const d = await avApi("api/avatar/calibrate/start", { n: 6 });
    avCalNext(d.questions, 0, []);
  } catch (e) { $("av-cal-report").innerHTML = `<div class="hint">⚠ ${esc(e.message)}</div>`; }
}

function avCalNext(questions, idx, results) {
  const box = $("av-cal-box");
  if (idx >= questions.length) { avCalFinish(); return; }
  const q = questions[idx];
  box.innerHTML = `<div class="hint">情境 ${idx + 1}/${questions.length} —— 凭直觉选</div>
    <div class="av-q-text">${esc(q.text)}</div>
    <div class="av-opts">` + q.options.map(o =>
      `<button class="btn av-opt" data-opt="${o.id}">${esc(o.label)}</button>`).join("") + `</div>
    <div id="av-cal-result"></div>`;
  document.querySelectorAll(".av-opt").forEach(b => b.onclick = async () => {
    try {
      const d = await avApi("api/avatar/calibrate/answer", { question_id: q.id, option_id: b.dataset.opt });
      const r = d.result;
      results.push(r);
      $("av-cal-result").innerHTML = `<div class="av-cal-cmp ${r.score >= 1 ? "good" : r.score >= 0.5 ? "mid" : "low"}">
        你「${esc(r.user.label)}」· 分身「${esc(r.avatar.label)}」 → ${r.score >= 1 ? "一致 ✓" : r.score >= 0.5 ? "接近 ~" : "不一致 ✗"}</div>`;
      setTimeout(() => avCalNext(questions, idx + 1, results), 900);
    } catch (e) { $("av-cal-result").innerHTML = `<div class="hint">⚠ ${esc(e.message)}</div>`; }
  });
}

async function avCalFinish() {
  $("av-cal-box").innerHTML = "<div class='hint'>汇总一致性（含历史回测）…</div>";
  try {
    const d = await avApi("api/avatar/calibrate/finish", {});
    const c = d.calibration;
    let html = `<div class="av-score-line">一致性总分：<b class="${c.score >= 75 ? "good" : c.score >= 50 ? "mid" : "low"}">${c.score}</b>
      <span class="hint">（问答 ${c.qa_score}${c.backtest_score != null ? " · 回测 " + c.backtest_score : ""}）</span></div>`;
    if (c.backtest && c.backtest.length)
      html += `<table class="av-bt-table"><tr><th>人生大事</th><th>你的选择</th><th>分身重演</th><th>判定</th></tr>` +
        c.backtest.map(b => `<tr><td>${esc(b.event)}</td><td>${esc(b.actual_tag)}</td><td>${esc(b.avatar_tag)}</td>
        <td class="${b.match ? "good" : "low"}">${b.match ? "✓" : "✗"}</td></tr>`).join("") + "</table>";
    $("av-cal-box").innerHTML = "";
    $("av-cal-report").innerHTML = html;
  } catch (e) { $("av-cal-report").innerHTML = `<div class="hint">⚠ ${esc(e.message)}</div>`; }
}

function avSubTab(name) {
  document.querySelectorAll(".av-subtab").forEach(b => b.classList.toggle("active", b.dataset.sub === name));
  $("av-sub-chat").classList.toggle("hidden", name !== "chat");
  $("av-sub-calib").classList.toggle("hidden", name !== "calib");
}

/* ───────── 历史 ───────── */
async function loadAvatarHistory() {
  try {
    const runs = await avApi("api/avatar/trajectory");
    $("av-history-list").innerHTML = runs.length ? runs.map(r => {
      const dir = r.direction || {};
      return `<div class="av-run-row" data-id="${esc(r.run_id)}">
        <b>${(dir.domains || []).map(x => AV_DOMAIN_CN[x] || x).join("、") || "综合"}</b>
        <span class="hint">${esc((dir.rationale || "").slice(0, 40))}</span>
        <span class="grade ${r.status === "done" ? "good" : r.status === "failed" ? "low" : "mid"}">${esc(r.status)}</span>
        <span class="hint">${esc((r.created_at || "").slice(0, 16))}</span></div>`;
    }).join("") : "<div class='hint'>还没有推演记录</div>";
    document.querySelectorAll(".av-run-row").forEach(el => el.onclick = async () => {
      const run = await avApi(`api/avatar/trajectory/${el.dataset.id}`);
      if (run.timeline && run.timeline.kind === "decision_tree" && run.timeline.root) {
        renderDecisionTree(run.timeline);
      } else if (run.timeline && run.timeline.nodes) {
        renderTimeline(run.timeline);
      } else { return; }
      avShow("journey"); avMiniStep(3);
    });
  } catch (e) { $("av-history-list").innerHTML = "<div class='hint'>加载失败</div>"; }
}

/* ───────── 初始化 ───────── */
function initAvatar() {
  // 顶部导航
  document.querySelectorAll("[data-av]").forEach(b => b.onclick = () => avShow(b.dataset.av));
  // 向导
  $("av-wiz1-next").onclick = avWizard1Next;
  $("av-wiz2-skip").onclick = () => { $("av-wiz-2").classList.add("hidden"); $("av-wiz-3").classList.remove("hidden"); avMiniStep(3); };
  $("av-wiz2-next").onclick = () => { $("av-wiz-2").classList.add("hidden"); $("av-wiz-3").classList.remove("hidden"); avMiniStep(3); };
  $("av-wiz3-go").onclick = avWizard3Go;
  $("av-wiz-deep").onclick = () => { avShow("verify"); avSubTab("calib"); };
  $("av-wiz-verify").onclick = () => { avShow("verify"); avSubTab("chat"); };
  $("av-wiz-todecide").onclick = () => { avShow("decide"); };
  // 决策
  document.querySelectorAll(".av-mode").forEach(b => b.onclick = () => avSetMode(b.dataset.mode));
  $("av-btn-read").onclick = avReadDecision;
  $("av-btn-auto").onclick = () => avChooseDecision(null);
  $("av-btn-run").onclick = avStartPanoramaOnly;
  $("av-journey-again").onclick = () => avShow("decide");
  // 验证
  document.querySelectorAll(".av-subtab").forEach(b => b.onclick = () => avSubTab(b.dataset.sub));
  $("av-chat-send").onclick = avChatSend;
  $("av-chat-input").addEventListener("keydown", e => { if (e.key === "Enter") avChatSend(); });
  $("av-btn-notlike").onclick = avCorrection;
  $("av-btn-calstart").onclick = avCalStart;
  // 外语航
  // 独立页：登录后初始化
  (async () => {
    const ok = await checkAuth();
    if (!ok) return;
    await avWizardInit();
    if (avBuilt) avShow("decide"); else avShow("setup");
    loadAvatarHistory(); avRestoreLatest(); avLoadChatHistory();
  })();
}

/* 启动 */
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initAvatar);
} else {
  initAvatar();
}
