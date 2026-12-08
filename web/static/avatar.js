/* 赛博分身 · 独立页面脚本 */
const $ = (id) => document.getElementById(id);
const avLocale = () => (window.MysticI18n ? window.MysticI18n.locale : "zh");
const avT = (key, fallback) => (window.MysticI18n ? window.MysticI18n.t(key, fallback || key) : (fallback || key));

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
const AV_PHASE_CN = { queued: "排队中", read: "决策会诊", plan: "规划路径", skeleton: "提取节点",
                      nodes: "推演节点", fork: "对照支线", synthesis: "整理结果", done: "已完成", failed: "未完成" };
let avSchoolNames = {};
let avRunTimer = null;
let avBusy = false;
let avMode = "trajectory";
let avBuilt = false;
let avHasDirection = false;
let avQuickDone = 0;
let avAnswered = 0;
let avBusyTimer = null;
let avLifePlayback = null;
let avPartialCount = 0;
let avPartialData = [];
let avPartialTotal = 0;
let avCurrentJourney = null;
let avProfileData = null;
let avSetupStep = 1;
let avModeConfig = null;

const BIG5_KEYS = {
  openness: "big5.openness", conscientiousness: "big5.conscientiousness",
  extraversion: "big5.extraversion", agreeableness: "big5.agreeableness",
  neuroticism: "big5.neuroticism",
};

function avBig5Label(key) {
  return avT(BIG5_KEYS[key] || key, BIG5_CN[key] || key);
}

function avRenderModeBadge() {
  if (!avModeConfig) return;
  const fake = !!avModeConfig.fake_llm;
  $("mode-badge").textContent = fake
    ? avT("twin.mode_offline", "离线模拟")
    : avT("twin.mode_ai", "AI 已启用");
  $("mode-badge").classList.toggle("ai-enabled", !fake);
  $("mode-badge").title = fake
    ? avT("twin.mode_offline_title", "当前使用模拟回复")
    : `${avT("twin.mode_ai_title_prefix", "当前模型")}：${avModeConfig.model}`;
  $("mode-badge").classList.remove("hidden");
}

async function avApi(path, body) {
  const url = path.startsWith("/") ? path : "/" + path;
  let payload = body;
  if (body && typeof body === "object" && !Array.isArray(body)) {
    payload = { ...body, locale: avLocale() };
  }
  const opts = body ? { method: "POST", headers: { "Content-Type": "application/json" },
                        body: JSON.stringify(payload) } : undefined;
  const r = await fetch(url, opts);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || r.statusText);
  return d;
}

function avRunIdFromError(msg) {
  const m = String(msg || "").match(/(traj-[\w]+|pan-[\w]+|tree-[\w]+)/);
  return m ? m[1] : null;
}

function avSetBusy(busy, msg) {
  avBusy = busy;
  if (busy && !avBusyTimer) {
    const startedAt = Date.now();
    $("av-busy-elapsed").classList.remove("hidden");
    $("av-busy-elapsed").textContent = avLocale() === "en" ? "The AI is working. Please wait." : "AI 正在处理，请稍候。";
    avBusyTimer = setInterval(() => {
      const seconds = Math.floor((Date.now() - startedAt) / 1000);
      $("av-busy-elapsed").textContent = avLocale() === "en"
        ? `Waiting ${seconds}s. Results are saved to the run history.`
        : `已等待 ${seconds} 秒。分析结果会保存在推演记录中。`;
    }, 1000);
  } else if (!busy) {
    clearInterval(avBusyTimer);
    avBusyTimer = null;
    $("av-busy-elapsed").classList.add("hidden");
  }
  ["av-btn-run", "av-btn-read", "av-btn-auto", "av-decision-text", "av-decision-horizon"].forEach(id => {
    const el = $(id); if (el) el.disabled = busy;
  });
  $("av-btn-auto").disabled = busy || !avSelectedOptionId;
  document.querySelectorAll(".av-decision-opt, .av-mode, .decision-examples button").forEach(button => button.disabled = busy);
  $("av-btn-read").setAttribute("aria-busy", String(busy));
  $("av-read-label").textContent = busy
    ? (avLocale() === "en" ? "Working…" : "AI 正在处理…")
    : avT("twin.read_btn", "先算一卦，看看吉凶");
  const status = $("av-operation-status");
  status.textContent = msg || "";
  status.classList.toggle("hidden", !msg);
  status.classList.toggle("error", !!msg && /失败|错误|⚠/.test(msg));
}

const AV_SCREEN_NAMES = { setup: "我的分身", decide: "决策推演", journey: "人生轨迹", verify: "对话与校准", history: "推演记录" };

function avUpdateCouncilLink() {
  const link = $("btn-to-council");
  if (!link) return;
  const url = new URL("/app/council", window.location.origin);
  url.searchParams.set("from", "twin");
  url.searchParams.set("lang", avLocale());
  const question = ($("av-decision-text")?.value || "").trim();
  if (question) url.searchParams.set("q", question);
  link.href = url.toString();
}

function avPrefillFromUrl() {
  const params = new URLSearchParams(window.location.search);
  const question = (params.get("q") || "").trim();
  if (!question || !$("av-decision-text")) return;
  $("av-decision-text").value = question;
  if (params.get("from") === "council") avShow("decide", false);
}

function avRefreshSchoolNames() {
  avApi("api/schools?locale=" + avLocale()).then(schools => {
    avSchoolNames = Object.fromEntries(
      schools.map(school => [school.id, school.display_name || school.name]));
  }).catch(() => {});
}

function avToggleMenu(open) {
  $("app-sidebar").classList.toggle("is-open", open);
  $("sidebar-scrim").classList.toggle("hidden", !open);
  $("menu-toggle").setAttribute("aria-expanded", String(open));
  document.querySelector(".app-shell").inert = open;
  if (open) $("main-nav").querySelector(".active").focus();
}

function avShow(name, updateHistory = true) {
  if (!Object.hasOwn(AV_SCREEN_NAMES, name)) name = "setup";
  document.querySelectorAll("main .screen").forEach(s => s.classList.remove("active"));
  const el = $("av-screen-" + name);
  if (el) el.classList.add("active");
  document.querySelectorAll("#main-nav .nav-btn[data-av]").forEach(b => {
    b.classList.toggle("active", b.dataset.av === name);
    if (b.dataset.av === name) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  document.querySelectorAll(".av-link[data-av]").forEach(b =>
    b.classList.toggle("active", b.dataset.av === name));
  const screenLabel = avT("twin." + name, AV_SCREEN_NAMES[name]);
  $("av-page-name").textContent = screenLabel;
  document.title = `${screenLabel} · ${avT("twin.title", "赛博分身")}`;
  if (updateHistory && location.hash !== "#" + name) history.pushState(null, "", "#" + name);
  avToggleMenu(false);
  $("workspace").focus({ preventScroll: true });
  window.scrollTo(0, 0);
  avLifePlayback?.refresh();
}

function avUpdateProfileStatus(profile) {
  avAnswered = profile?.answered || 0;
  const defaultName = avT("twin.sidebar_name_default", "你的赛博分身");
  const name = profile?.facts?.name || window.MysticAuth?.user?.username || window.currentUser?.username || defaultName;
  $("av-sidebar-name").textContent = name;
  $("av-sidebar-initial").textContent = name.slice(0, 1);
  $("av-sidebar-state").textContent = avBuilt
    ? `${avT("twin.sidebar_state_ready_prefix", "画像")} v${profile?.version || 1} · ${avT("twin.can_simulate", "可开始推演")}`
    : avT("twin.sidebar_state_new", "从认识自己开始");
  $("av-nav-setup-state").textContent = avBuilt
    ? avT("twin.nav_state_ready", "已建立")
    : avT("twin.nav_state_pending", "待建立");
  $("av-profile-status").textContent = avBuilt
    ? `${avT("twin.profile_status_ready_prefix", "画像")} v${profile?.version || 1}`
    : avT("twin.profile_status_none", "尚未建立分身");
  $("av-profile-required").classList.toggle("hidden", avBuilt);
  const canCalibrate = avBuilt && avAnswered >= 8;
  $("av-btn-calstart").disabled = !canCalibrate;
  $("av-cal-complete").classList.toggle("hidden", canCalibrate);
  const en = avLocale() === "en";
  $("av-cal-readiness").textContent = canCalibrate
    ? (en ? `${avAnswered} profile answers are ready for calibration.`
          : `已有 ${avAnswered} 道画像回答，可以开始校准。`)
    : (en ? `${avAnswered} profile questions answered. Build the twin and answer at least 8 to calibrate.`
          : `已完成 ${avAnswered} 道画像问题，完成至少 8 道并生成分身后可校准。`);
}

/* ───────── 画像卡 ───────── */
function avBar(label, v, max) {
  const pct = Math.max(4, Math.min(100, ((v || 0) / max) * 100));
  return `<div class="av-bar"><span class="av-bar-l">${esc(label)}</span>
    <div class="av-bar-t"><i style="width:${pct}%"></i></div>
    <span class="av-bar-v">${v ?? "?"}</span></div>`;
}

function renderAvatarProfile(d) {
  avProfileData = d;
  const p = d.profile || {};
  const f = p.facts || {}, per = p.personality || {}, val = p.values || {},
        st = p.style || {}, my = p.mystic || {}, cal = p.calibration || {};
  const comp = avT("twin.comp_" + (p.completeness || "L0_none"), p.completeness || "L0_none");
  const weights = Object.entries(val.weights || {}).sort((a, b) => (b[1] || 0) - (a[1] || 0));
  avUpdateProfileStatus(p);
  $("av-wiz3-go").textContent = avBuilt
    ? avT("twin.update_profile", "更新分身画像")
    : avT("twin.create_profile", "生成我的分身");
  $("av-generation-guide").textContent = avBuilt
    ? avT("twin.generation_ready", "画像已保存。你可以开始推演，通过对话与校准持续完善它。")
    : avT("twin.generation_new", "整合你的历史卦例、选择方式与出生盘，生成第一版分身。");
  $("av-profile-card").innerHTML = `
    <div class="av-profile">
      <div class="av-profile-head">
        <b>${avT("twin.profile_title", "你的分身画像")}</b>
        <span class="hint">v${p.version}　${comp}　${p.answered} ${avT("twin.profile_samples", "题样本")}</span>
      </div>
      <div class="av-layers">
        <div class="av-layer"><h4>${avT("twin.profile_facts_layer", "事实层")}</h4>
          ${esc(f.name || avT("twin.profile_anon", "匿名"))} ｜ ${esc(f.education || avT("twin.profile_edu_unknown", "学历?"))} ｜
          ${esc(f.occupation || avT("twin.profile_job_unknown", "职业?"))} ｜
          ${esc(f.family || avT("twin.profile_family_unknown", "家庭?"))} ｜ ${esc(f.city || avT("twin.profile_city_unknown", "城市?"))}</div>
        <div class="av-layer"><h4>${avT("twin.profile_personality_layer", "人格层（大五）")}</h4>
          ${Object.entries(per.big5 || {}).map(([k, v]) => avBar(avBig5Label(k), v, 5)).join("")}
          <div class="hint">${avT("twin.profile_decision", "决策")}：${esc(per.decision_style || "?")} ｜ ${avT("twin.profile_risk", "风险")}：${esc(per.risk_appetite || "?")}</div></div>
        <div class="av-layer"><h4>${avT("twin.profile_values_layer", "价值层（前四）")}</h4>
          ${weights.slice(0, 4).map(([k, v]) => avBar(k, v, 5)).join("")}</div>
        <div class="av-layer"><h4>${avT("twin.profile_mystic_layer", "命理层")}</h4>
          ${(my.facets || []).length ? `<div class="hint">${esc(my.facets.join("、"))}</div>` : `<div class="hint">${avT("twin.profile_no_mystic", "未生成")}</div>`}
          ${(my.tensions || []).map(t => `<div class="av-tension">${esc(t)}</div>`).join("")}</div>
        <div class="av-layer"><h4>${avT("twin.profile_style_layer", "表达风格")}</h4><div>${esc(st.summary || avT("twin.profile_no_style", "随着访谈与对话逐步完善"))}</div></div>
      </div>
      <div class="av-cal-summary">${avT("twin.profile_consistency", "一致性")}：<b class="${(cal.score ?? 0) >= 75 ? "good" : (cal.score ?? 0) >= 50 ? "mid" : "low"}">${cal.score != null ? cal.score + " / 100" : avT("twin.profile_uncalibrated", "未校准")}</b>
        ${cal.backtest_score != null ? `<span class="hint">（${avT("twin.profile_backtest", "回测")} ${cal.backtest_score}）</span>` : ""}</div>
    </div>`;
}

/* ───────── ① 建分身向导 ───────── */
const AV_SETUP_TITLES = {
  1: "让分身认识你",
  2: "你会怎样作出选择？",
  3: "生成你的赛博分身",
};
const AV_SETUP_TITLE_KEYS = {
  1: "twin.setup_title_1",
  2: "twin.setup_title_2",
  3: "twin.setup_title_3",
};

function avMiniStep(n) {
  avSetupStep = n;
  [1, 2, 3].forEach(i => {
    const el = $("av-m" + i);
    el.classList.toggle("on", i <= n);
    if (i === n) el.setAttribute("aria-current", "step");
    else el.removeAttribute("aria-current");
  });
  const t = $("av-setup-title");
  if (t) t.textContent = avT(AV_SETUP_TITLE_KEYS[n] || AV_SETUP_TITLE_KEYS[1],
                            AV_SETUP_TITLES[n] || AV_SETUP_TITLES[1]);
  const descKeys = {
    1: "twin.setup_desc_1",
    2: "twin.setup_desc_2",
    3: avBuilt ? "twin.setup_desc_3_ready" : "twin.setup_desc_3_new",
  };
  const descFallback = {
    1: "填写出生信息，建立你的命理时间轴。",
    2: "通过真实的情境选择，理解你的性格与取舍。",
    3: avBuilt ? "你的画像已经就绪，可以继续探索或更新资料。" : "整合资料，建立第一版五层画像。",
  };
  $("av-setup-description").textContent = avT(descKeys[n], descFallback[n]);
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
  $("av-w-time").disabled = !!birth.time_unknown;
  if (mem.name) $("av-w-name").value = mem.name;
  const f = (prof && prof.profile && prof.profile.facts) || {};
  if (f.education) $("av-w-edu").value = { "高中及以下": "a", "大专": "b", "本科": "c", "硕士及以上": "d" }[f.education] || "";
  if (f.occupation) $("av-w-job").value = f.occupation;
  if (f.city) $("av-w-city").value = f.city;
  if (f.family) $("av-w-fam").value = { "单身无对象": "a", "恋爱中": "b", "已婚未育": "c", "已婚有孩": "d", "未透露": "e" }[f.family] || "";
  const answered = (prof && prof.profile && prof.profile.answered) || 0;
  const hasBirth = !!birth.date;
  avBuilt = prof?.ready ?? !!(prof?.profile?.mystic?.facets?.length && birth.date);
  avUpdateProfileStatus(prof?.profile);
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
}

async function avWizard1Next() {
  const date = $("av-w-date").value;
  if (!date) { $("av-wiz1-note").textContent = "⚠ 出生日期必填（命理时间轴的地基）"; return; }
  if (!$("av-profile-form").reportValidity()) return;
  $("av-wiz1-next").disabled = true;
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
    for (const p of posts) await avApi("api/avatar/interview/answer", { ...p, replace_existing: true });
    $("av-wiz1-note").textContent = "已保存";
    avMiniStep(2);
    $("av-wiz-1").classList.add("hidden");
    $("av-wiz-2").classList.remove("hidden");
    avQuickDone = 0;
    avQuickNext();
  } catch (e) { $("av-wiz1-note").textContent = "保存失败，请重试。" + e.message; }
  finally { $("av-wiz1-next").disabled = false; }
}

async function avSubmitQuick(question, answer) {
  const box = $("av-quick-box");
  box.querySelectorAll("button, input, textarea").forEach(control => control.disabled = true);
  $("av-wiz2-note").textContent = "正在保存回答…";
  try {
    const data = await avApi("api/avatar/interview/answer", { question_id: question.id, ...answer });
    avUpdateProfileStatus(data.profile);
    await avQuickNext();
  } catch (error) {
    $("av-wiz2-note").textContent = "回答保存失败，可重试。" + error.message;
    box.querySelectorAll("button, input, textarea").forEach(control => control.disabled = false);
  }
}

async function avQuickNext() {
  const box = $("av-quick-box");
  $("av-wiz2-next").disabled = true;
  box.innerHTML = '<div class="skeleton-line"></div><div class="skeleton-line short"></div>';
  try {
    const data = await avApi("api/avatar/interview/next?target=L1_quick");
    const progress = data.progress?.tiers?.tier1 || { done: 0, total: 10 };
    avQuickDone = progress.done;
    $("av-wiz2-note").textContent = `画像问题已完成 ${progress.done} / ${progress.total}`;
    const question = data.question;
    if (!question) {
      box.innerHTML = '<div class="quick-complete"><h3>快测已完成</h3><p>接下来，AI 会把这些回答整合为你的分身画像。</p></div>';
      $("av-wiz2-next").disabled = false;
      $("av-wiz2-next").textContent = "继续生成分身";
      return;
    }
    const heading = `<h3 class="av-q-text">${esc(question.text)}</h3>`;
    if (question.kind === "choice") {
      box.innerHTML = heading + '<div class="av-opts">' + question.options.map(option =>
        `<button class="btn av-opt" data-opt="${esc(option.id)}">${esc(option.label)}</button>`).join("") + '</div>';
      box.querySelectorAll(".av-opt").forEach(button => {
        button.onclick = () => avSubmitQuick(question, { option_id: button.dataset.opt });
      });
    } else {
      box.innerHTML = heading + `<form id="av-quick-form"><label class="sr-only" for="av-quick-text">${esc(question.text)}</label>
        <input id="av-quick-text" maxlength="1000" required placeholder="${esc(question.hint || "按你的实际情况填写")}">
        <div class="av-actions"><span class="hint">这会帮助分身理解你的现实处境。</span><button class="btn primary" type="submit">保存回答</button></div></form>`;
      $("av-quick-form").onsubmit = event => {
        event.preventDefault();
        const text = $("av-quick-text").value.trim();
        if (text) avSubmitQuick(question, { text });
      };
    }
  } catch (error) {
    box.innerHTML = `<p class="hint">问题加载失败。${esc(error.message)}</p><button class="btn secondary" id="av-quick-retry">重新加载</button>`;
    $("av-quick-retry").onclick = avQuickNext;
  }
}

async function avWizard3Go() {
  $("av-wiz3-go").disabled = true;
  $("av-wiz3-go").textContent = "AI 正在生成…";
  $("av-wiz3-go").setAttribute("aria-busy", "true");
  $("av-wiz3-note").textContent = "存量挖掘中…（历史卦例 → 画像初稿）";
  try {
    await avApi("api/avatar/profile/seed", {});
    $("av-wiz3-note").textContent = "命理层排盘中…（八字/紫微/吠陀）";
    const d = await avApi("api/avatar/profile/mystic", {});
    avBuilt = true;
    renderAvatarProfile(d);
    $("av-wiz-ready").classList.remove("hidden");
    avMiniStep(3);
    const p = d.profile || {};
    $("av-wiz3-note").textContent = `分身就绪（画像 v${p.version}，${p.answered} 题样本）。`;
  } catch (e) { $("av-wiz3-note").textContent = "生成失败，请重试。" + e.message; }
  finally {
    $("av-wiz3-go").disabled = false;
    $("av-wiz3-go").textContent = avBuilt ? "更新分身画像" : "生成我的分身";
    $("av-wiz3-go").setAttribute("aria-busy", "false");
  }
}

/* ───────── ② 关键决策算命 ───────── */
function avSetMode(mode) {
  avMode = mode;
  document.querySelectorAll(".av-mode").forEach(b => {
    b.classList.toggle("active", b.dataset.mode === mode);
    b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
  });
  const panorama = mode === "panorama";
  $("av-traj-block").classList.toggle("hidden", panorama);
  $("av-mode-desc").textContent = panorama
    ? "以你的画像为人物底本，从当前年龄推演 18 年：事业、婚恋、子女、置业、父母养老、健康与人际全盘。"
    : "";
  $("av-btn-run").classList.toggle("hidden", !panorama);
  $("av-operation-status").classList.add("hidden");
}

let avDecisionRunId = null;
let avSelectedOptionId = null;

function avResetDecision() {
  if (avBusy) return;
  avDecisionRunId = null;
  avSelectedOptionId = null;
  $("av-btn-auto").disabled = true;
  $("av-decision-result").classList.add("hidden");
  $("av-operation-status").classList.add("hidden");
  $("av-decision-note").textContent = "写清楚你在考虑的几条路，先看各自吉凶。";
}

function avNewDecision() {
  avShow("decide");
  if (avBusy) return;
  avCurrentJourney = null;
  avSetJourneyReady(false);
  avSetMode("trajectory");
  avResetDecision();
  $("av-decision-text").value = "";
  $("av-decision-horizon").value = "3";
  $("av-progress-card").classList.add("hidden");
  $("av-decision-text").focus();
}

function avPresentDecision(runId, doc) {
  avDecisionRunId = runId;
  avSelectedOptionId = null;
  $("av-btn-auto").disabled = true;
  const root = doc.root;
  $("av-decision-text").value = doc.decision || root.question || "";
  if (doc.simulation_mode !== "selected_path") {
    avDecisionRunId = null;
    $("av-decision-horizon").value = "3";
    avUpdateWalkButton();
    $("av-decision-result").classList.add("hidden");
    $("av-decision-note").textContent = "已填入上次的问题。请重新算命，查看各条道路的吉凶，再选路让分身走 3–5 年。";
    return;
  }
  $("av-decision-horizon").value = String(Math.max(3, Math.min(5, doc.horizon_years || 3)));
  avUpdateWalkButton();
  const facets = (root.facets || []).map(fv => {
    const grade = fv.grade || "平";
    const state = grade.includes("吉") ? "good" : grade.includes("凶") ? "low" : "mid";
    return `<span class="av-facet ${state}">${esc(fv.facet)} ${esc(grade)}</span>`;
  }).join("");
  $("av-decision-reading").innerHTML = `<details class="av-reading-card"><summary>查看算命总论与各派分歧</summary>
    <div class="av-reading-head">决策会诊 <b>${esc(root.grade)}</b>
      <span class="hint">${esc((root.school_ids || []).map(id => avSchoolNames[id] || id).join("、"))}</span></div>
    <div class="av-facets">${facets}</div><p>${esc(root.summary)}</p>
    ${root.dissent && root.dissent !== "诸派结论一致" ? `<p class="hint">分歧：${esc(root.dissent)}</p>` : ""}
  </details>`;
  $("av-decision-options").innerHTML = (root.options || []).map(option =>
    `<button class="btn av-opt av-decision-opt" data-opt="${esc(option.id)}" aria-pressed="false">
      <span class="option-heading"><b>${esc(option.label)}</b>${option.grade ? avGradeChip(option.grade) : ""}</span>
      <span class="hint">${esc(option.description)}</span>
      ${option.fortune ? `<span class="option-fortune">${esc(option.fortune)}</span>` : ""}
      ${option.opportunity ? `<span class="hint"><strong>机会</strong> ${esc(option.opportunity)}</span>` : ""}
      ${option.risk ? `<span class="hint"><strong>风险</strong> ${esc(option.risk)}</span>` : ""}
      <span class="option-select-label">选择这条路</span></button>`).join("");
  document.querySelectorAll(".av-decision-opt").forEach(button =>
    button.onclick = () => {
      avSelectedOptionId = button.dataset.opt;
      document.querySelectorAll(".av-decision-opt").forEach(option => {
        const selected = option === button;
        option.setAttribute("aria-pressed", String(selected));
        option.querySelector(".option-select-label").textContent = selected ? "已选这条路" : "选择这条路";
      });
      $("av-choose-note").textContent = `你选择了「${button.querySelector("b").textContent}」。`;
      $("av-btn-auto").disabled = false;
    });
  $("av-decision-result").classList.remove("hidden");
  $("av-choose-note").textContent = "请选择一条道路。";
  $("av-decision-note").textContent = "算命完成，往下查看各条道路的吉凶。";
}

function avUpdateWalkButton() {
  $("av-btn-auto").textContent = `让分身沿这条路走 ${$("av-decision-horizon").value} 年`;
}

async function avReadDecision() {
  const decision = $("av-decision-text").value.trim();
  if (!decision) { $("av-decision-note").textContent = "⚠ 先写下你面临的决策"; return; }
  if (!avBuilt) { $("av-decision-note").textContent = "请先在「我的分身」完成建档。"; return; }
  if (avBusy) return;
  avSetBusy(true, "多流派会诊中…（这个决策的吉凶与条件）");
  $("av-decision-result").classList.add("hidden");
  try {
    const d = await avApi("api/avatar/decision/read", {
      decision, horizon_years: +$("av-decision-horizon").value });
    avPresentDecision(d.run_id, d.doc);
    avSetBusy(false, "算命完成。看过吉凶后，由你选定一条道路。");
    $("av-decision-result").scrollIntoView({ block: "start" });
  } catch (e) { avSetBusy(false, "⚠ " + e.message); }
}

async function avChooseDecision(optionId) {
  if (!avDecisionRunId) { $("av-decision-note").textContent = "⚠ 请先算命"; return; }
  if (avBusy) return;
  if (!optionId) { $("av-choose-note").textContent = "请先选定一条道路。"; return; }
  avSetBusy(true, "分身正在沿你选定的道路逐年生活，记录会自动保存。");
  $("av-progress-card").classList.remove("hidden");
  $("av-run-events").innerHTML = "";
  try {
    const d = await avApi("api/avatar/decision/choose", {
      run_id: avDecisionRunId, option_id: optionId,
      horizon_years: +$("av-decision-horizon").value });
    avPollRun(d.run_id);
  } catch (e) {
    const rid = avRunIdFromError(e.message);
    if (rid) { avPollRun(rid); } else { avSetBusy(false, "⚠ " + e.message); }
  }
}

async function avStartPanoramaOnly() {
  if (avBusy) return;
  if (!avBuilt) { avSetBusy(false, "请先在「我的分身」建立画像，再开始全景推演。"); return; }
  avSetBusy(true, "正在基于你的画像生成人物卡并排队…");
  $("av-progress-card").classList.remove("hidden");
  $("av-run-events").innerHTML = "";
  try {
    const d = await avApi("api/avatar/panorama/start", {});
    $("av-mode-desc").textContent = `「${d.character.name}」${d.start_age}→${d.end_age} 岁全景推演已启动`;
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
  $("av-progress-title").textContent = "推演正在进行";
  avPartialCount = 0;
  avPartialData = [];
  avPartialTotal = 0;
  const partialBox = $("av-partial-timeline");
  if (partialBox) { partialBox.innerHTML = ""; partialBox.classList.add("hidden"); }
  avLoadNotifyPref();
  let pollPending = false;
  avRunTimer = setInterval(async () => {
    if (pollPending) return;
    pollPending = true;
    try {
      const run = await avApi(`api/avatar/trajectory/${runId}`);
      const prog = run.progress || {};
      $("av-run-events").innerHTML = (prog.events || []).slice(-8).map(e =>
        `<div class="evt sys"><div class="tag">${esc(AV_PHASE_CN[e.phase] || e.phase)} ${esc((e.ts || "").slice(11, 19))}</div>${esc(e.event)}</div>`).join("");
      const partial = prog.partial_years || [];
      if (run.status === "running" && partial.length) {
        avRenderPartialYears(partial, run);
        $("av-progress-title").textContent = avLocale() === "en"
          ? `Simulating · ${partial.length}${prog.total ? " / " + prog.total : ""} years lit`
          : `推演进行中 · 已点亮 ${partial.length}${prog.total ? " / " + prog.total : ""} 年`;
      }
      if (run.status === "done" || run.status === "failed") {
        clearInterval(avRunTimer); avRunTimer = null;
        avSetBusy(false);
        if (partialBox) partialBox.classList.add("hidden");
        $("av-progress-title").textContent = run.status === "done" ? "本次推演已完成" : "推演未完成";
        $("av-decision-result").classList.add("hidden");
        avDecisionRunId = null;
        avSelectedOptionId = null;
        $("av-btn-auto").disabled = true;
        $("av-decision-note").textContent = "推演已结束，可以查看轨迹，或输入新的决策。";
        if (run.status === "failed") {
          avSetBusy(false, "本次推演未完成。已生成的内容可在推演记录中查看，也可以重新发起。");
          $("av-run-events").insertAdjacentHTML("beforeend", "<div class='evt debate'><b>推演未完成</b>，已生成的内容已保存到记录。</div>");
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
    } catch (e) {
      avSetBusy(true, "暂时无法获取进度，正在自动重连。后台推演会继续运行。");
    } finally { pollPending = false; }
  }, 2000);
}

/* ───────── 逐年流式点亮：progress.partial_years 增量渲染 ───────── */
function avPartialYearCard(year, index) {
  const en = avLocale() === "en";
  const dev = year.development || {};
  return `<article class="partial-year">
    <div class="partial-year-head"><span>${en ? "Year " : "第 "}${index + 1}${en ? "" : " 年"} · ${esc(String(year.year || ""))}</span>${avGradeChip(year.grade)}</div>
    <h4>${esc(year.title || "")}</h4>
    <p>${esc(year.summary || "")}</p>
    <dl class="partial-state">
      <div><dt>${en ? "Action" : "分身怎么做"}</dt><dd>${esc((dev.action || "").slice(0, 140) || "—")}</dd></div>
      <div><dt>${en ? "Career" : "事业"}</dt><dd>${esc(dev.career || "—")}</dd></div>
      <div><dt>${en ? "Finances" : "财务"}</dt><dd>${esc(dev.finances || "—")}</dd></div>
      <div><dt>${en ? "Relationships" : "关系"}</dt><dd>${esc(dev.relationships || "—")}</dd></div>
    </dl></article>`;
}

function avPartialOrbit(years) {
  const width = 640, height = 132, left = 40, right = width - 40;
  const count = Math.max(1, years.length);
  const points = years.map((year, index) => {
    const x = count === 1 ? width / 2 : left + ((right - left) * index) / (count - 1);
    const y = [92, 66, 80, 52, 86][index % 5];
    return { x: x, y: y, label: year.year || "" };
  });
  const path = points.map((point, index) => `${index ? "L" : "M"} ${point.x} ${point.y}`).join(" ");
  return `<svg class="partial-orbit-svg" viewBox="0 0 ${width} ${height}" aria-hidden="true">
    <path class="partial-orbit-guide" d="M ${left} 116 H ${right}"/>
    <path class="partial-orbit-track" d="${path}"/>
    ${points.map(point => `<circle class="partial-orbit-star" cx="${point.x}" cy="${point.y}" r="6"/>`).join("")}
    ${points.map(point => `<text x="${point.x}" y="${height - 8}" text-anchor="middle">${esc(String(point.label))}</text>`).join("")}
  </svg>`;
}

function avRenderPartialYears(years, run, force) {
  const box = $("av-partial-timeline");
  if (!box) return;
  avPartialData = years;
  avPartialTotal = (run && run.progress && run.progress.total) || avPartialTotal;
  if (!force && years.length === avPartialCount && box.classList.contains("partial-ready")) return;
  const en = avLocale() === "en";
  box.classList.remove("hidden");
  box.innerHTML = `<div class="partial-head">
      <b>${en ? "Lit so far" : "已点亮"} ${years.length}${avPartialTotal ? " / " + avPartialTotal : ""} ${en ? "years" : " 年"}</b>
      <span class="hint">${en ? "Each finished year lights up instantly. You may leave — enable the completion email to receive the final record."
                             : "每完成一年即时点亮，不必等全部年份跑完；可离场，开启完成邮件通知后接收最终记录。"}</span>
    </div>
    <div class="partial-orbit">${avPartialOrbit(years)}</div>
    <div class="partial-years">${years.map((year, index) => avPartialYearCard(year, index)).join("")}</div>`;
  box.classList.add("partial-ready");
  const newest = box.querySelector(".partial-years .partial-year:last-child");
  if (newest) newest.classList.add("just-lit");
  avPartialCount = years.length;
}

/* ───────── 完成通知开关 ───────── */
async function avLoadNotifyPref() {
  const toggle = $("av-notify-toggle");
  if (!toggle) return;
  try {
    const data = await avApi("api/avatar/notify");
    const en = avLocale() === "en";
    toggle.checked = !!data.enabled;
    toggle.disabled = !data.email_bound;
    const hint = $("av-notify-hint");
    if (!hint) return;
    if (!data.email_bound) {
      hint.textContent = en
        ? "No email bound. Sign in with an email verification code to enable completion notices."
        : "当前账号未绑定邮箱：用邮箱验证码登录后可开启完成通知。";
    } else if (data.enabled) {
      hint.textContent = en
        ? `Completion email will be sent to ${data.email_masked}.`
        : `推演完成后将发送到 ${data.email_masked}。`;
    } else {
      hint.textContent = en
        ? "Enable to receive one email when the run finishes — safe to leave this page."
        : "开启后推演完成会发送一封通知邮件，可安心离场。";
    }
  } catch (e) { /* 通知是旁路能力：失败不影响推演 */ }
}

function avBindNotify() {
  const toggle = $("av-notify-toggle");
  if (!toggle) return;
  toggle.onchange = async () => {
    const want = toggle.checked;
    toggle.disabled = true;
    try {
      await avApi("api/avatar/notify", { enabled: want });
    } catch (e) {
      toggle.checked = !want;
    }
    await avLoadNotifyPref();
  };
}

/* ───────── 5 年星轨海报与精装 PDF ───────── */
function avSetJourneyReady(ready) {
  ["av-btn-poster", "av-journey-print"].forEach(id => {
    const button = $(id);
    if (button) button.disabled = !ready;
  });
}

function avUpdatePrintMeta(doc) {
  const meta = $("print-meta");
  if (!meta) return;
  const title = (doc && (doc.chosen_label || doc.decision)) ||
    (avCurrentJourney && avCurrentJourney.timeline && avCurrentJourney.timeline.character &&
      avCurrentJourney.timeline.character.name) || "赛博分身推演";
  meta.textContent = `${title} · ${new Date().toLocaleDateString("en-CA")} · 玄学议会 Mystic Council`;
}

function avBuildStarPosterData() {
  const en = avLocale() === "en";
  if (!avCurrentJourney) {
    return { title: en ? "Life Track" : "人生轨迹", subtitle: "", years: [], summary: "", domain: "mystic-council.app" };
  }
  if (avCurrentJourney.kind === "timeline") {
    const tl = avCurrentJourney.timeline || {};
    const nodes = (tl.nodes || []).slice(0, 5);
    return {
      title: tl.character?.name
        ? `${tl.character.name} · ${en ? "Panorama" : "全景人生"}`
        : (en ? "Panorama Life Track" : "全景人生推演"),
      subtitle: String(tl.direction?.rationale || tl.character?.bio || "").slice(0, 140),
      years: nodes.map(node => ({
        year: node.year, title: node.label || node.question || "",
        keyword: (node.consensus && node.consensus.grade) || "",
      })),
      summary: String(nodes[0]?.consensus?.summary || tl.character?.bio || "").slice(0, 220),
      domain: "mystic-council.app",
    };
  }
  const doc = avCurrentJourney.doc || {};
  const years = avMainLifeNodes(doc.root || {});
  return {
    title: doc.chosen_label || doc.decision || (en ? "The Path You Chose" : "你所选择的道路"),
    subtitle: String(doc.decision || "").slice(0, 140),
    years: years.slice(0, 5).map(year => ({
      year: year.year, title: year.title || "",
      keyword: String((year.development && year.development.career) || year.grade || "").slice(0, 18),
    })),
    summary: String((doc.root && doc.root.summary) || "").slice(0, 220),
    domain: "mystic-council.app",
  };
}

function avPosterClick() {
  if (!window.MysticPoster) {
    $("av-operation-status").textContent = avLocale() === "en"
      ? "Poster module is still loading — try again." : "海报模块加载中，请稍后再试。";
    $("av-operation-status").classList.remove("hidden");
    return;
  }
  const canvas = window.MysticPoster.renderStarPathPoster(avBuildStarPosterData(), avLocale());
  window.MysticPoster.openPosterPreview(canvas, `mystic-council-star-path-${Date.now()}.png`);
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

function avLifeYearLabel(year, startYear) {
  const elapsed = year - startYear;
  return elapsed > 0 ? `第 ${elapsed} 年` : "起点";
}

function avMainLifeNodes(root) {
  const years = [];
  let node = (root.children || []).find(child => child.kind !== "side");
  while (node) {
    years.push(node);
    node = (node.children || []).find(child => child.kind !== "side");
  }
  return years;
}

function avLifeOrbitMarkup(years, startYear) {
  if (!years.length) return "";
  const route = "M 48 143 C 192 143 244 52 408 70 S 703 162 912 52";
  return `<section class="life-orbit" aria-labelledby="life-orbit-heading">
    <div class="orbit-heading"><div><h3 id="life-orbit-heading">行运星轨</h3><p>随年份前行，回看分身的经历。</p></div>
      <button class="btn secondary compact" id="life-orbit-play" type="button">暂停动画</button></div>
    <svg class="orbit-map" viewBox="0 0 960 190" aria-hidden="true">
      <path class="orbit-guide" d="M48 172H912"/><path class="orbit-track" d="${route}"/>
      <path class="orbit-trace" id="life-orbit-trace" d="${route}" pathLength="1"/>
      ${years.map(() => `<circle class="orbit-stop" r="5"/>`).join("")}
      <circle class="orbit-traveler-ring" id="life-orbit-ring" r="11"/><circle class="orbit-traveler" id="life-orbit-star" r="4"/>
    </svg><div class="orbit-years" role="group" aria-label="按年份查看经历">
      ${years.map((year, index) => `<button type="button" data-life-year="${index}"><span>${avLifeYearLabel(year.year, startYear)}</span><b>${year.year}</b></button>`).join("")}
    </div><div class="orbit-current"><div><span id="life-orbit-year" class="orbit-current-year"></span>
      <h4 id="life-orbit-title"></h4><p id="life-orbit-summary"></p></div>
      <button class="av-link" id="life-orbit-jump" type="button">查看这一年<svg class="icon"><use href="#icon-arrow"/></svg></button></div>
    <p class="orbit-note" id="life-orbit-note">星轨按年份顺序展开，点击年份可查看对应经历。</p>
  </section>`;
}

function avInitLifePlayback(years, startYear) {
  const region = document.querySelector(".life-orbit");
  if (!region || !years.length) return;
  const trace = $("life-orbit-trace");
  const star = $("life-orbit-star");
  const ring = $("life-orbit-ring");
  const play = $("life-orbit-play");
  const buttons = [...region.querySelectorAll("[data-life-year]")];
  const length = trace.getTotalLength();
  const duration = Math.min(9000, Math.max(3200, years.length * 1600));
  const preference = matchMedia("(prefers-reduced-motion: reduce)");
  const animation = trace.animate([{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], { duration, fill: "both" });
  animation.pause();
  let frame = null;
  let selected = -1;
  let wantsPlay = !preference.matches && years.length > 1;
  let visible = false;
  let stopped = false;

  function showYear(index) {
    if (selected === index) return;
    selected = index;
    const year = years[index];
    buttons.forEach((button, position) => {
      if (position === index) button.setAttribute("aria-current", "step");
      else button.removeAttribute("aria-current");
    });
    $("life-orbit-year").textContent = `${avLifeYearLabel(year.year, startYear)} · ${year.year} 年`;
    $("life-orbit-title").textContent = year.title;
    $("life-orbit-summary").textContent = year.summary;
  }

  function draw(progress) {
    const point = trace.getPointAtLength(length * progress);
    [star, ring].forEach(element => {
      element.setAttribute("cx", point.x);
      element.setAttribute("cy", point.y);
    });
    showYear(Math.round(progress * (years.length - 1)));
  }

  function updateButton() {
    const finished = Number(animation.currentTime) >= duration;
    play.textContent = animation.playState === "running" ? "暂停动画" : finished ? "重播星轨" : "播放星轨";
    play.setAttribute("aria-pressed", String(animation.playState === "running"));
  }

  function tick() {
    frame = null;
    if (stopped || animation.playState !== "running") return;
    draw(Math.min(1, Number(animation.currentTime || 0) / duration));
    frame = requestAnimationFrame(tick);
  }

  function refresh() {
    if (stopped) return;
    const active = $("av-screen-journey").classList.contains("active");
    const canPlay = wantsPlay && visible && active && !document.hidden && !preference.matches;
    if (canPlay) {
      animation.play();
      if (frame === null) frame = requestAnimationFrame(tick);
    } else {
      animation.pause();
      cancelAnimationFrame(frame);
      frame = null;
    }
    updateButton();
  }

  region.querySelectorAll(".orbit-stop").forEach((stop, index) => {
    const point = trace.getPointAtLength(length * index / Math.max(1, years.length - 1));
    stop.setAttribute("cx", point.x);
    stop.setAttribute("cy", point.y);
  });
  buttons.forEach((button, index) => button.onclick = () => {
    wantsPlay = false;
    animation.currentTime = duration * index / Math.max(1, years.length - 1);
    refresh();
    draw(index / Math.max(1, years.length - 1));
  });
  play.onclick = () => {
    if (Number(animation.currentTime) >= duration) animation.currentTime = 0;
    wantsPlay = !wantsPlay;
    refresh();
  };
  $("life-orbit-jump").onclick = () => {
    const year = $("life-year-" + selected);
    year.scrollIntoView({ block: "start", behavior: preference.matches ? "instant" : "smooth" });
    year.querySelector("h3").focus({ preventScroll: true });
  };
  animation.onfinish = () => {
    wantsPlay = false;
    draw(1);
    updateButton();
  };
  function applyPreference() {
    play.classList.toggle("hidden", preference.matches || years.length < 2);
    if (preference.matches) {
      wantsPlay = false;
      animation.currentTime = duration;
      $("life-orbit-note").textContent = "已按系统设置减少动态效果，点击年份查看对应经历。";
    } else {
      $("life-orbit-note").textContent = "星轨按年份顺序展开，点击年份可查看对应经历。";
    }
    refresh();
  }
  const observer = new IntersectionObserver(entries => {
    visible = entries[0].isIntersecting;
    refresh();
  }, { threshold: 0.1 });
  observer.observe(region);
  document.addEventListener("visibilitychange", refresh);
  preference.addEventListener("change", applyPreference);
  avLifePlayback = {
    refresh,
    stop() {
      stopped = true;
      cancelAnimationFrame(frame);
      animation.cancel();
      observer.disconnect();
      document.removeEventListener("visibilitychange", refresh);
      preference.removeEventListener("change", applyPreference);
    },
  };
  draw(0);
  applyPreference();
}

function renderSelectedLife(doc) {
  avLifePlayback?.stop();
  avLifePlayback = null;
  avCurrentJourney = { kind: "decision", doc };
  avSetJourneyReady(true);
  avUpdatePrintMeta(doc);
  const years = avMainLifeNodes(doc.root);
  const labels = { career: "事业与学业", finances: "财务", relationships: "家庭与关系", wellbeing: "身心与生活" };
  $("av-journey-timeline").innerHTML = `<div class="life-route-head">
    <h2>${esc(doc.chosen_label || "所选道路")}</h2><p>${esc(doc.decision)}</p>
    <span class="hint">从 ${doc.root.year} 年出发 · 计划 ${doc.horizon_years} 年 · 已记录 ${years.length} 年</span>
    <details class="life-origin"><summary>回看出发时的吉凶</summary><p>${esc(doc.root.summary)}</p></details>
    </div>${avLifeOrbitMarkup(years, doc.root.year)}<ol class="life-years">${years.map((year, index) => {
      const development = year.development || {};
      return `<li class="life-year" id="life-year-${index}"><div class="life-year-heading"><span>第 ${index + 1} 年 · ${year.year} 年 · ${year.age} 岁</span>${avGradeChip(year.grade)}</div>
        <h3 tabindex="-1">${esc(year.title)}</h3>
        <div class="life-action"><h4>分身怎么做</h4><p>${esc(development.action)}</p></div>
        <div class="life-events"><h4>这一年发生了什么</h4><p>${esc(year.summary)}</p></div>
        <dl class="life-state">${Object.entries(labels).map(([field, label]) =>
          `<div><dt>${label}</dt><dd>${esc(development[field] || "尚未记录")}</dd></div>`).join("")}</dl>
        ${development.next_focus ? `<p class="life-next"><strong>${index === doc.horizon_years - 1 ? "几年后的处境" : "接下来的打算"}</strong>${esc(development.next_focus)}</p>` : ""}
        <details class="life-reading"><summary>查看本年的命理依据</summary><p>${esc(year.reading_summary || "")}</p><p>${esc(year.dissent || "")}</p>
          <div class="av-facets">${(year.facets || []).map(facet => `<span class="av-facet">${esc(facet.facet)} ${esc(facet.grade)}</span>`).join("")}</div>
          <p class="hint">参断：${esc((year.school_ids || []).map(id => avSchoolNames[id] || id).join("、"))}</p></details>
      </li>`;
    }).join("")}</ol>`;
  avInitLifePlayback(years, doc.root.year);
}

function renderDecisionTree(doc) {
  const root = doc.root;
  if (!root) return;
  const annual = doc.simulation_mode === "selected_path";
  document.querySelector(".journey-legend").classList.toggle("hidden", annual);
  if (annual) {
    renderSelectedLife(doc);
    return;
  }
  avLifePlayback?.stop();
  avLifePlayback = null;
  avCurrentJourney = { kind: "decision", doc };
  avSetJourneyReady(true);
  avUpdatePrintMeta(doc);
  const years = avMainLifeNodes(root);
  const yearPositions = new Map(years.map((year, index) => [year.node_id, index]));
  const chip = (g) => {
    const cls = (g || "").includes("吉") ? "good" : (g || "").includes("凶") ? "low" : "mid";
    return `<span class="grade ${cls}">${esc(g || "?")}</span>`;
  };
  const nodeHtml = (n, isRoot) => {
    const isSide = n.kind === "side";
    const pathClass = isSide ? "path-side" : "path-main";
    const cls = ["dnode-card", isRoot ? "root" : "", isSide ? "side" : "chosen"].join(" ");
    const facets = (n.facets || []).map(fv => {
      const g = fv.grade || "平";
      const c = g.includes("吉") ? "good" : g.includes("凶") ? "low" : "mid";
      return `<span class="av-facet ${c}">${esc(fv.facet)} ${esc(g)}</span>`;
    }).join("");
    const chosenLabel = n.chosen_option_id
      ? (n.options || []).find(o => o.id === n.chosen_option_id)?.label || "" : "";
    return `<div class="dtree-node ${pathClass}" ${yearPositions.has(n.node_id) ? `id="life-year-${yearPositions.get(n.node_id)}"` : ""}>
      <div class="${cls}">
        <div class="dnode-year"><span class="path-label">${isSide ? "对照支线" : isRoot ? "起点" : "主线"}</span> ${n.year}年 · ${n.age}岁 ${n.kind === "decision" ? "· 新决策" : ""} ${chip(n.grade)}</div>
        <h3 class="dnode-title" tabindex="-1">${esc(n.title)}</h3>
        ${n.summary ? `<div class="dnode-meta">${esc(n.summary.slice(0, 100))}…</div>` : ""}
        ${facets ? `<div class="av-facets">${facets}</div>` : ""}
        ${chosenLabel ? `<div class="dnode-meta">${esc(chosenLabel)}</div>` : ""}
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
    `<div class="dtree-head">${esc(doc.decision)}<span class="hint">（${doc.horizon_years} 年　分身选择：${esc(doc.chosen_label || "")}）</span></div>
     ${avLifeOrbitMarkup(years, root.year)}
     <p class="tree-scroll-hint hint">左右滚动查看完整路径，展开节点查看依据。</p>
     <div class="dtree-wrap" role="region" aria-label="人生路径图，可左右滚动查看节点" tabindex="0">${nodeHtml(root, true)}</div>`;
  avInitLifePlayback(years, root.year);
}

function renderTimeline(tl) {
  avLifePlayback?.stop();
  avLifePlayback = null;
  avCurrentJourney = { kind: "timeline", timeline: tl };
  avSetJourneyReady(true);
  avUpdatePrintMeta({ decision: (tl.character && tl.character.name) || "" });
  document.querySelector(".journey-legend").classList.remove("hidden");
  const nodes = tl.nodes || [];
  if (!nodes.length) return;
  const forks = tl.branches || [];
  const years = nodes.map(node => ({ year: node.year, title: node.label || node.question, summary: node.consensus?.summary || "" }));
  const startYear = nodes[0].year;
  const charCard = tl.character ? `<div class="av-charcard">
      <h3>${esc(tl.character.name)} · 全景人生推演</h3>
      <div class="hint">${esc(tl.character.bio).slice(0, 300)}…</div></div>` : "";
  $("av-journey-timeline").innerHTML = charCard + avLifeOrbitMarkup(years, startYear) + nodes.map((n, index) => {
    const brs = forks.filter(b => b.parent_node_id === n.node_id);
    const cons = n.consensus || {};
    return `<div class="tl-node" id="life-year-${index}">
      <div class="tl-head"><span class="tl-year">${n.year}年</span><span class="hint">约${n.age || "?"}岁　${esc(n.kind_cn)}</span>
        ${avGradeChip(cons.grade)}</div>
      <div class="tl-anchor">${esc(n.label)}</div>
      <h3 class="tl-q" tabindex="-1">${esc(n.question)}</h3>
      ${avFacetChips(cons)}
      <div class="tl-cons">${esc(cons.summary || "")}
        ${cons.timing ? `<span class="hint">（时机：${esc(cons.timing)}）</span>` : ""}</div>
      ${cons.dissent && cons.dissent !== "诸派结论一致" ? `<div class="tl-dissent">分歧：${esc(cons.dissent)}</div>` : ""}
      ${avFacetDetails(cons)}
      <details class="tl-readings"><summary>各派断语（${(n.readings || []).length} 派）</summary>` +
        (n.readings || []).map(r =>
          `<div class="tl-reading"><b>${esc(r.school_name)}</b> <span class="grade">${esc(r.verdict_grade || "?")}</span>
           <div>${esc(r.stance_summary || "")}</div></div>`).join("") +
      `</details>
      <div class="tl-decision">分身决策：<b>${esc((n.decision && n.decision.choice) || "?")}</b>
        —— ${esc((n.decision && n.decision.rationale) || "")}
        <div class="hint">依据：${esc((n.decision && n.decision.personality_grounding) || "")}</div></div>
      <div class="hint">参断：${esc((n.school_ids || []).map(id => avSchoolNames[id] || id).join("、") || "—")}</div>
      ${brs.length ? `<div class="tl-forks">` + brs.map(b =>
        `<div class="tl-fork ${(b.option && b.option.id === "seize") ? "f-seize" : "f-avoid"}">
          <div class="tl-fork-head">岔路 ${b.year}年 · 若选「${esc(b.option && b.option.label)}」</div>
          <div>${esc(b.narrative)}</div>
          <div class="hint">结局：${esc(b.outcome)} ｜ 风险：${esc(b.risk)}</div></div>`).join("") + "</div>" : ""}
    </div>`;
  }).join("") + (tl.archive_path
    ? `<div class="hint" style="margin-top:8px">完整报告已存档：${esc(tl.archive_path)}</div>` : "");
  avInitLifePlayback(years, startYear);
}

async function avRestoreLatest() {
  try {
    const runs = await avApi("api/avatar/trajectory");
    if (!runs || !runs.length) return;
    for (const r of runs.slice(0, 4)) {
      const run = await avApi(`api/avatar/trajectory/${r.run_id}`);
      if (run.status === "awaiting_choice" && run.timeline?.root) {
        avPresentDecision(r.run_id, run.timeline);
        return;
      }
      if (run.status === "running" || run.status === "pending") {
        avPollRun(r.run_id);
        avShow("decide");
      }
      if (run.timeline && run.timeline.kind === "decision_tree" && run.timeline.root) {
        renderDecisionTree(run.timeline);
        avMiniStep(3);
        return;
      }
      if (run.timeline && (run.timeline.nodes || []).length) {
        renderTimeline(run.timeline);
        avMiniStep(3);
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
  if (!msg || $("av-chat-send").disabled) return;
  if (!avBuilt) { $("av-chat-note").textContent = "请先建立分身，再开始对话。"; return; }
  $("av-chat-input").value = "";
  avChatBubble("user", msg);
  $("av-chat-send").disabled = true;
  $("av-chat-note").textContent = "分身正在思考…";
  try {
    const d = await avApi("api/avatar/chat", { message: msg });
    avChatBubble("twin", d.reply);
    $("av-chat-note").textContent = "你可以继续追问，也可以纠正分身的理解。";
  } catch (e) {
    $("av-chat-note").textContent = "发送失败，消息已恢复，可重试。" + e.message;
    $("av-chat-input").value = msg;
    $("av-chat-feed").lastElementChild?.remove();
  } finally {
    $("av-chat-send").disabled = false;
    $("av-chat-input").focus();
  }
}

async function avLoadChatHistory() {
  try {
    const msgs = await avApi("api/avatar/chat/history?limit=40");
    $("av-chat-feed").innerHTML = "";
    msgs.forEach(m => avChatBubble(m.role === "user" ? "user" : "twin", m.content));
  } catch (e) { $("av-chat-note").textContent = "对话记录加载失败，可刷新页面重试。"; }
}

async function avCorrection() {
  const box = $("av-correction-box");
  box.classList.remove("hidden");
  box.innerHTML = `<label class="field" for="av-corr-text">分身哪里理解错了？</label><textarea id="av-corr-text" rows="3" placeholder="例如：我其实面对机会不会观望，会先小成本试一下"></textarea>
    <div class="av-actions"><span class="hint">生成画像补丁，应用后立即生效</span>
    <button class="btn primary" id="av-corr-go">生成修改建议</button></div><div id="av-corr-sug" role="status"></div>`;
  $("av-corr-go").onclick = async () => {
    const statement = $("av-corr-text").value.trim();
    if (!statement) return;
    $("av-corr-go").disabled = true;
    try {
      const d = await avApi("api/avatar/correction", { statement });
      $("av-corr-sug").innerHTML = d.suggestions.length
        ? d.suggestions.map((s, i) => `<div class="av-sug"><b>${esc(s.field)}</b>：${esc(s.issue)} → ${esc(s.suggested_value)}
            <button class="btn av-sug-apply" data-i="${i}">应用</button></div>`).join("")
        : "<div class='hint'>未生成建议（说具体点更有效）</div>";
      document.querySelectorAll(".av-sug-apply").forEach(b => b.onclick = async () => {
        b.disabled = true;
        try {
          const r = await avApi("api/avatar/profile/patch", { index: +b.dataset.i });
          $("av-corr-sug").innerHTML = "<div class='hint'>已更新画像</div>";
          if (r.profile) renderAvatarProfile(r);
        } catch (e) {
          b.disabled = false;
          b.textContent = "重试应用";
          $("av-chat-note").textContent = "画像更新失败。" + e.message;
        }
      });
    } catch (e) { $("av-corr-sug").innerHTML = `<div class="hint">⚠ ${esc(e.message)}</div>`; }
    finally { $("av-corr-go").disabled = false; }
  };
  $("av-corr-text").focus();
}

async function avCalStart() {
  if (!avBuilt) { $("av-cal-report").textContent = "请先建立分身，再开始校准。"; return; }
  $("av-btn-calstart").disabled = true;
  $("av-cal-report").textContent = "";
  try {
    const d = await avApi("api/avatar/calibrate/start", { n: 6 });
    avCalNext(d.questions, 0, []);
  } catch (e) {
    $("av-cal-report").innerHTML = `<div class="hint">校准启动失败，请重试。${esc(e.message)}</div>`;
    $("av-btn-calstart").disabled = false;
  }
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
    box.querySelectorAll(".av-opt").forEach(button => button.disabled = true);
    try {
      const d = await avApi("api/avatar/calibrate/answer", { question_id: q.id, option_id: b.dataset.opt });
      const r = d.result;
      results.push(r);
      $("av-cal-result").innerHTML = `<div class="av-cal-cmp ${r.score >= 1 ? "good" : r.score >= 0.5 ? "mid" : "low"}">
        你「${esc(r.user.label)}」· 分身「${esc(r.avatar.label)}」 → ${r.score >= 1 ? "一致 ✓" : r.score >= 0.5 ? "接近 ~" : "不一致 ✗"}</div>`;
      setTimeout(() => avCalNext(questions, idx + 1, results), 900);
    } catch (e) {
      $("av-cal-result").innerHTML = `<div class="hint">保存失败，请重试。${esc(e.message)}</div>`;
      box.querySelectorAll(".av-opt").forEach(button => button.disabled = false);
    }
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
  finally { $("av-btn-calstart").disabled = false; }
}

function avSubTab(name) {
  document.querySelectorAll(".av-subtab").forEach(b => {
    b.classList.toggle("active", b.dataset.sub === name);
    b.setAttribute("aria-selected", String(b.dataset.sub === name));
    b.tabIndex = b.dataset.sub === name ? 0 : -1;
  });
  $("av-sub-chat").classList.toggle("hidden", name !== "chat");
  $("av-sub-calib").classList.toggle("hidden", name !== "calib");
}

/* ───────── 历史 ───────── */
async function loadAvatarHistory() {
  $("av-history-refresh").disabled = true;
  try {
    const runs = await avApi("api/avatar/trajectory");
    $("av-history-count").textContent = runs.length ? `${runs.length} 条记录` : "";
    const statusNames = { done: "已完成", failed: "失败", running: "推演中", pending: "等待中", awaiting_choice: "待选择" };
    $("av-history-list").innerHTML = runs.length ? runs.map(r => {
      const dir = r.direction || {};
      return `<button class="av-run-row" data-id="${esc(r.run_id)}">
        <b>${(dir.domains || []).map(x => AV_DOMAIN_CN[x] || x).join("、") || "综合"}</b>
        <span class="hint run-description">${esc((dir.rationale || "").slice(0, 80))}</span>
        <span class="grade ${r.status === "done" ? "good" : r.status === "failed" ? "low" : "mid"}">${esc(statusNames[r.status] || r.status)}</span>
        <time class="hint" datetime="${esc(r.created_at || "")}">${esc((r.created_at || "").slice(0, 16).replace("T", " "))}</time></button>`;
    }).join("") : `<div class="empty-state"><span class="empty-symbol"><svg class="icon"><use href="#icon-history"/></svg></span><h3>还没有推演记录</h3><p>从一个真实的选择开始，完成后的路径会保存在这里。</p><button class="btn primary" id="av-history-first">发起第一次推演</button></div>`;
    if ($("av-history-first")) $("av-history-first").onclick = () => avShow("decide");
    document.querySelectorAll(".av-run-row").forEach(el => el.onclick = async () => {
      el.disabled = true;
      try {
        const run = await avApi(`api/avatar/trajectory/${el.dataset.id}`);
        if (run.status === "running" || run.status === "pending") {
          avPollRun(run.run_id);
          avShow("decide");
          return;
        }
        if (run.status === "awaiting_choice" && run.timeline?.root) {
          avSetMode("trajectory");
          avPresentDecision(run.run_id, run.timeline);
          avShow("decide");
          return;
        }
        if (run.timeline?.kind === "decision_tree" && run.timeline.root) renderDecisionTree(run.timeline);
        else if (run.timeline?.nodes?.length) renderTimeline(run.timeline);
        else {
          $("av-history-count").textContent = run.status === "failed" ? "这次推演失败，可发起新的推演。" : "这条记录尚未生成可查看的轨迹。";
          return;
        }
        avShow("journey");
      } catch (e) { $("av-history-count").textContent = "记录加载失败，请重试。"; }
      finally { el.disabled = false; }
    });
  } catch (e) { $("av-history-list").innerHTML = `<div class="empty-state"><h3>记录加载失败</h3><p>请检查连接，点击上方「刷新记录」重试。</p></div>`; }
  finally { $("av-history-refresh").disabled = false; }
}

/* ───────── 初始化 ───────── */
function initAvatar() {
  // 顶部导航
  document.querySelectorAll("[data-av]").forEach(b => b.onclick = () => avShow(b.dataset.av));
  // 向导
  $("av-profile-form").onsubmit = event => { event.preventDefault(); avWizard1Next(); };
  $("av-w-tu").onchange = () => { $("av-w-time").disabled = $("av-w-tu").checked; };
  $("av-w-date").max = new Date().toLocaleDateString("en-CA");
  $("av-wiz2-skip").onclick = () => { $("av-wiz-2").classList.add("hidden"); $("av-wiz-3").classList.remove("hidden"); avMiniStep(3); };
  $("av-wiz2-next").onclick = () => { $("av-wiz-2").classList.add("hidden"); $("av-wiz-3").classList.remove("hidden"); avMiniStep(3); };
  $("av-wiz3-go").onclick = avWizard3Go;
  $("av-wiz-edit").onclick = () => {
    $("av-wiz-1").classList.remove("hidden");
    $("av-wiz-3").classList.add("hidden");
    avMiniStep(1);
  };
  $("av-wiz-deep").onclick = () => { avShow("verify"); avSubTab("calib"); };
  $("av-wiz-verify").onclick = () => { avShow("verify"); avSubTab("chat"); };
  $("av-wiz-todecide").onclick = () => { avShow("decide"); };
  // 决策
  document.querySelectorAll(".av-mode").forEach(b => b.onclick = () => avSetMode(b.dataset.mode));
  $("av-btn-read").onclick = avReadDecision;
  $("av-btn-auto").onclick = () => avChooseDecision(avSelectedOptionId);
  $("av-btn-run").onclick = avStartPanoramaOnly;
  $("av-journey-again").onclick = avNewDecision;
  $("av-btn-poster").onclick = avPosterClick;
  $("av-journey-print").onclick = () => window.print();
  avBindNotify();
  $("av-decision-text").addEventListener("input", avResetDecision);
  $("av-decision-horizon").addEventListener("change", avUpdateWalkButton);
  document.querySelectorAll("[data-example]").forEach(button => button.onclick = () => {
    avResetDecision();
    $("av-decision-text").value = button.dataset.example;
    $("av-decision-text").focus();
  });
  // 验证
  document.querySelectorAll(".av-subtab").forEach(b => b.onclick = () => avSubTab(b.dataset.sub));
  $("av-chat-form").onsubmit = event => { event.preventDefault(); avChatSend(); };
  $("av-btn-notlike").onclick = avCorrection;
  $("av-btn-calstart").onclick = avCalStart;
  $("av-cal-complete").onclick = () => {
    avShow("setup");
    $("av-wiz-1").classList.add("hidden");
    $("av-wiz-3").classList.add("hidden");
    $("av-wiz-2").classList.remove("hidden");
    avMiniStep(2);
    avQuickNext();
  };
  $("av-history-refresh").onclick = loadAvatarHistory;
  $("menu-toggle").onclick = () => avToggleMenu(!$("app-sidebar").classList.contains("is-open"));
  $("sidebar-scrim").onclick = () => { avToggleMenu(false); $("menu-toggle").focus(); };
  window.addEventListener("keydown", event => {
    if (event.key === "Escape" && $("app-sidebar").classList.contains("is-open")) {
      avToggleMenu(false);
      $("menu-toggle").focus();
    }
    const activeOverlay = $("app-sidebar").classList.contains("is-open") ? $("app-sidebar") : null;
    if (event.key === "Tab" && activeOverlay) {
      const controls = [...activeOverlay.querySelectorAll("button:not(:disabled), a[href], input:not(:disabled)")]
        .filter(control => control.getClientRects().length > 0);
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
  });
  window.addEventListener("popstate", () => avShow(location.hash.slice(1) || (avBuilt ? "decide" : "setup"), false));
  window.matchMedia("(max-width: 720px)").addEventListener("change", () => avToggleMenu(false));
  document.querySelectorAll(".av-subtab").forEach(button => button.addEventListener("keydown", event => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === "Home" ? "chat" : event.key === "End" ? "calib" : button.dataset.sub === "chat" ? "calib" : "chat";
    avSubTab(next);
    $("av-tab-" + next).focus();
  }));
  avSetMode("trajectory");
  avSubTab("chat");
  avApi("api/config").then(config => {
    $("mode-badge").textContent = config.fake_llm ? "离线模拟" : "AI 已启用";
    $("mode-badge").classList.toggle("ai-enabled", !config.fake_llm);
    $("mode-badge").title = config.fake_llm ? "当前使用模拟回复" : `当前模型：${config.model}`;
    $("mode-badge").classList.remove("hidden");
  }).catch(() => {});
  // 恢复本地档案后初始化。
  (async () => {
    const ok = (window.MysticAuth && MysticAuth.checkAuth) ? await MysticAuth.checkAuth() : true;
    if (!ok) return;
    await avApi("api/schools?locale=" + avLocale()).then(schools => {
      avSchoolNames = Object.fromEntries(
        schools.map(school => [school.id, school.display_name || school.name]));
    }).catch(() => {});
    await avWizardInit();
    avShow(location.hash.slice(1) || (avBuilt ? "decide" : "setup"), false);
    avPrefillFromUrl();
    avUpdateCouncilLink();
    avLoadNotifyPref();
    loadAvatarHistory(); avRestoreLatest(); avLoadChatHistory();
  })();
}

/* 语言切换：刷新动态标签与导流链接（静态文案由 i18n.js 负责） */
document.addEventListener("mystic:langchange", () => {
  const active = document.querySelector("main .screen.active");
  const name = active ? active.id.replace("av-screen-", "") : "setup";
  avShow(name, false);
  avUpdateCouncilLink();
  avRefreshSchoolNames();
  avLoadNotifyPref();
  const partialBox = $("av-partial-timeline");
  if (avPartialData.length && partialBox && !partialBox.classList.contains("hidden")) {
    avRenderPartialYears(avPartialData, { progress: { total: avPartialTotal } }, true);
  }
});

document.addEventListener("input", event => {
  if (event.target && event.target.id === "av-decision-text") avUpdateCouncilLink();
});

/* 启动 */
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initAvatar);
} else {
  initAvatar();
}
