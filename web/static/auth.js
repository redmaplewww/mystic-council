/* 账号系统：登录/注册/登出 + 401 拦截（index.html 与 avatar.html 共用） */
/* ═══════════ 账号系统 ═══════════ */
let currentUser = null;
let authMode = "login";

const _origFetch = window.fetch.bind(window);
window.fetch = async (...args) => {
  const resp = await _origFetch(...args);
  if (resp.status === 401 && !String(args[0] || "").includes("api/auth/")) {
    showAuthOverlay();
  }
  return resp;
};

function showAuthOverlay() {
  const ov = $("auth-overlay");
  if (ov) ov.classList.remove("hidden");
}

function hideAuthOverlay() {
  const ov = $("auth-overlay");
  if (ov) ov.classList.add("hidden");
}

function setAuthMode(mode) {
  authMode = mode;
  $("auth-tab-login").classList.toggle("primary", mode === "login");
  $("auth-tab-register").classList.toggle("primary", mode === "register");
  $("auth-title").textContent = mode === "login" ? "🔐 登录玄学议会" : "✨ 注册新账号";
  $("auth-sub").textContent = mode === "login"
    ? "账号用于隔离你的档案、卦例与赛博分身数据"
    : "注册后你的数据仅自己可见；首个账号会继承本机已有数据";
  $("auth-submit").textContent = mode === "login" ? "登录" : "注册并登录";
  $("auth-password").autocomplete = mode === "login" ? "current-password" : "new-password";
  $("auth-note").textContent = "";
}

async function checkAuth() {
  try {
    const r = await _origFetch("api/auth/me");
    if (r.ok) {
      const d = await r.json();
      currentUser = d.user;
      $("user-name").textContent = "👤 " + d.user.username;
      $("user-bar").classList.remove("hidden");
      hideAuthOverlay();
      return true;
    }
  } catch (e) { /* 忽略 */ }
  showAuthOverlay();
  return false;
}

async function submitAuth() {
  const username = $("auth-username").value.trim();
  const password = $("auth-password").value;
  if (!username || !password) { $("auth-note").textContent = "⚠ 请填写用户名和密码"; return; }
  $("auth-submit").disabled = true;
  $("auth-note").textContent = authMode === "login" ? "登录中…" : "注册中…";
  try {
    const r = await _origFetch("api/auth/" + authMode, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || "操作失败");
    location.reload();
  } catch (e) {
    $("auth-note").textContent = "⚠ " + e.message;
    $("auth-submit").disabled = false;
  }
}

async function doLogout() {
  try { await _origFetch("api/auth/logout", { method: "POST" }); } catch (e) { /* 忽略 */ }
  location.reload();
}

function initAuth() {
  $("auth-tab-login").onclick = () => setAuthMode("login");
  $("auth-tab-register").onclick = () => setAuthMode("register");
  $("auth-submit").onclick = submitAuth;
  $("auth-password").addEventListener("keydown", e => { if (e.key === "Enter") submitAuth(); });
  $("btn-logout").onclick = doLogout;
  checkAuth();
}

/* 启动 */
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => { initAuth(); });
} else {
  initAuth();
}
