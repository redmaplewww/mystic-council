/* 账号与商业化前端：本地恢复 / Email OTP 登录 / Credits 余额徽章 / 402 柔和付费墙
 *
 * 依赖：/i18n.js（可选，缺失时回退中文）
 * 暴露：window.MysticAuth = { open, close, showPaywall, refresh, isLoggedIn, logout }
 */
(function () {
  "use strict";

  const nativeFetch = window.fetch.bind(window);
  const state = {
    user: null,
    wallet: null,
    providers: { local_mode: true, email_otp: true, google_oauth: false },
    sessionPromise: null,
    modal: null,
    paywall: null,
    otpEmail: "",
    otpSent: false,
  };

  function t(key, fallback) {
    return window.MysticI18n ? window.MysticI18n.t(key, fallback || key) : (fallback || key);
  }

  function locale() {
    return window.MysticI18n ? window.MysticI18n.locale : "zh";
  }

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  async function apiJson(path, options) {
    const response = await nativeFetch(path, options);
    let data = {};
    try { data = await response.json(); } catch (err) { data = {}; }
    return { ok: response.ok, status: response.status, data: data };
  }

  function afterAuthChange() {
    renderSlots();
    renderModal();
    document.dispatchEvent(new CustomEvent("mystic:authchange", { detail: { user: state.user, wallet: state.wallet } }));
  }

  function setSession(data) {
    if (data && data.user) state.user = data.user;
    if (data && data.wallet) state.wallet = data.wallet;
    state.sessionPromise = Promise.resolve(!!state.user);
    afterAuthChange();
  }

  function clearSession() {
    state.user = null;
    state.wallet = null;
    state.sessionPromise = Promise.resolve(false);
    afterAuthChange();
  }

  async function ensureSession() {
    if (state.user) return true;
    if (!state.sessionPromise) {
      state.sessionPromise = (async function () {
        try {
          const me = await apiJson("/api/auth/me");
          if (me.ok) { state.user = me.data.user; state.wallet = me.data.wallet; return true; }
        } catch (err) { /* 未登录 */ }
        if (state.providers && state.providers.local_mode) {
          try {
            const local = await apiJson("/api/auth/local", { method: "POST" });
            if (local.ok) { state.user = local.data.user; state.wallet = local.data.wallet; return true; }
          } catch (err) { /* 公网模式或非本机 */ }
        }
        return false;
      })();
    }
    return state.sessionPromise;
  }

  async function refreshWallet() {
    if (!state.user) return null;
    try {
      const result = await apiJson("/api/billing/wallet");
      if (result.ok) { state.wallet = result.data; renderSlots(); }
    } catch (err) { /* 忽略网络抖动 */ }
    return state.wallet;
  }

  /* ---------------- 顶栏徽章与登录按钮 ---------------- */

  function renderSlots() {
    const slots = document.querySelectorAll("[data-auth-slot]");
    slots.forEach(function (slot) {
      if (state.user) {
        const balance = state.wallet ? state.wallet.balance : null;
        slot.innerHTML =
          '<a class="credits-badge" href="/pricing" title="' + esc(t("auth.balance_title", "Credits 钱包")) + '">' +
          '<span class="credits-icon">✦</span> ' +
          (balance == null ? "—" : esc(balance)) + " " + esc(t("auth.credits_unit", "Credits")) + "</a>" +
          '<button type="button" class="account-btn" data-auth-open>' + esc(t("auth.account", "账户")) + "</button>";
      } else {
        slot.innerHTML =
          '<button type="button" class="account-btn" data-auth-open>' + esc(t("auth.login", "登录")) + "</button>";
      }
      slot.classList.remove("hidden");
    });
    document.querySelectorAll("[data-auth-open]").forEach(function (button) {
      button.onclick = openModal;
    });
  }

  /* ---------------- 账号 / 登录弹窗 ---------------- */

  function ensureModal() {
    if (state.modal) return state.modal;
    const overlay = document.createElement("div");
    overlay.className = "auth-overlay hidden";
    overlay.id = "auth-overlay";
    overlay.addEventListener("click", function (event) {
      if (event.target === overlay) closeModal();
    });
    state.modal = overlay;
    document.body.appendChild(overlay);
    return overlay;
  }

  function openModal() {
    ensureModal();
    state.modal.classList.remove("hidden");
    renderModal();
  }

  function closeModal() {
    if (state.modal) state.modal.classList.add("hidden");
  }

  function modalError(message) {
    const box = document.getElementById("auth-error");
    if (box) { box.textContent = message || ""; box.classList.toggle("hidden", !message); }
  }

  function renderModal() {
    const overlay = ensureModal();
    const isEn = locale() === "en";
    if (!state.user) {
      overlay.innerHTML =
        '<div class="auth-card" role="dialog" aria-modal="true" aria-label="' + esc(t("auth.login_title", "登录")) + '">' +
        '<button type="button" class="auth-close" data-auth-close aria-label="' + esc(t("auth.close", "关闭")) + '">×</button>' +
        "<h3>" + esc(t("auth.login_title", "登录 Mystic Council")) + "</h3>" +
        '<p class="hint">' + esc(t("auth.login_note", "邮箱验证码登录，无需密码。")) + "</p>" +
        '<form id="auth-otp-form" class="auth-form">' +
        '<label for="auth-email">' + esc(t("auth.email_label", "邮箱")) + "</label>" +
        '<input id="auth-email" type="email" autocomplete="email" required placeholder="you@example.com">' +
        '<button type="submit" class="btn primary" id="auth-send-code">' + esc(t("auth.send_code", "发送验证码")) + "</button>" +
        "</form>" +
        '<div id="auth-otp-step2" class="auth-form' + (state.otpSent ? "" : " hidden") + '">' +
        '<label for="auth-code">' + esc(t("auth.code_label", "6 位验证码")) + "</label>" +
        '<input id="auth-code" inputmode="numeric" maxlength="6" autocomplete="one-time-code" placeholder="000000">' +
        '<button type="button" class="btn primary" id="auth-verify">' + esc(t("auth.verify", "验证并登录")) + "</button>" +
        "</div>" +
        (state.providers && state.providers.local_mode
          ? '<button type="button" class="btn ghost auth-local" id="auth-local">' + esc(t("auth.local_login", "本机直接进入（本地模式）")) + "</button>"
          : '<p class="hint">' + esc(t("auth.public_mode", "公网模式：请使用邮箱验证码登录。")) + "</p>") +
        '<p class="auth-error hidden" id="auth-error" role="alert"></p>' +
        '<p class="hint auth-legal">' + esc(t("auth.legal_note", "继续即表示同意服务条款与隐私政策。")) +
        ' <a href="/legal/terms">' + esc(t("legal.terms", "条款")) + "</a> · " +
        '<a href="/legal/privacy">' + esc(t("legal.privacy", "隐私")) + "</a> · " +
        '<a href="/legal/refund">' + esc(t("legal.refund", "退款")) + "</a></p>" +
        "</div>";
      bindLoggedOut();
    } else {
      const balance = state.wallet ? state.wallet.balance : 0;
      overlay.innerHTML =
        '<div class="auth-card" role="dialog" aria-modal="true" aria-label="' + esc(t("auth.account", "账户")) + '">' +
        '<button type="button" class="auth-close" data-auth-close aria-label="' + esc(t("auth.close", "关闭")) + '">×</button>' +
        "<h3>" + esc(t("auth.account", "我的账户")) + "</h3>" +
        '<p class="auth-identity">' + esc(state.user.email || state.user.username || "") + "</p>" +
        '<div class="auth-balance"><span>' + esc(t("auth.balance", "Credits 余额")) + "</span><strong>" + esc(balance) + "</strong></div>" +
        '<a class="btn primary" href="/pricing">' + esc(t("auth.topup", "充值 Credits")) + "</a>" +
        '<div class="auth-actions">' +
        '<button type="button" class="btn ghost" id="auth-export">' + esc(t("auth.export", "导出我的数据")) + "</button>" +
        '<button type="button" class="btn ghost" id="auth-logout">' + esc(t("auth.logout", "退出登录")) + "</button>" +
        '<button type="button" class="btn danger" id="auth-delete">' + esc(t("auth.delete", "注销并删除全部数据")) + "</button>" +
        "</div>" +
        '<p class="hint">' + esc(t("auth.delete_note", "删除后不可恢复，符合 GDPR 被遗忘权。")) + "</p>" +
        '<p class="auth-error hidden" id="auth-error" role="alert"></p>' +
        "</div>";
      bindLoggedIn();
    }
    document.querySelectorAll("[data-auth-close]").forEach(function (button) {
      button.onclick = closeModal;
    });
    if (isEn) { /* 文案已由 i18n 提供 */ }
  }

  function bindLoggedOut() {
    const form = document.getElementById("auth-otp-form");
    if (form) {
      form.onsubmit = async function (event) {
        event.preventDefault();
        const email = (document.getElementById("auth-email").value || "").trim();
        if (!email) return;
        const result = await apiJson("/api/auth/otp/request", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email: email, locale: locale() }),
        });
        if (!result.ok) { modalError(result.data.detail || t("auth.otp_failed", "验证码发送失败")); return; }
        state.otpEmail = email;
        state.otpSent = true;
        const step2 = document.getElementById("auth-otp-step2");
        if (step2) step2.classList.remove("hidden");
        modalError("");
        if (result.data.dev_code) {
          const codeInput = document.getElementById("auth-code");
          if (codeInput) codeInput.value = result.data.dev_code;
          modalError(t("auth.dev_code", "本地调试模式：验证码已自动填入。"));
        }
      };
    }
    const verify = document.getElementById("auth-verify");
    if (verify) {
      verify.onclick = async function () {
        const email = state.otpEmail || (document.getElementById("auth-email").value || "").trim();
        const code = (document.getElementById("auth-code").value || "").trim();
        const result = await apiJson("/api/auth/otp/verify", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email: email, code: code }),
        });
        if (!result.ok) { modalError(result.data.detail || t("auth.otp_failed", "验证失败")); return; }
        state.otpSent = false;
        setSession(result.data);
        closeModal();
      };
    }
    const local = document.getElementById("auth-local");
    if (local) {
      local.onclick = async function () {
        const result = await apiJson("/api/auth/local", { method: "POST" });
        if (!result.ok) { modalError(result.data.detail || t("auth.local_failed", "本机登录不可用")); return; }
        setSession(result.data);
        closeModal();
      };
    }
  }

  function bindLoggedIn() {
    const logout = document.getElementById("auth-logout");
    if (logout) {
      logout.onclick = async function () {
        await apiJson("/api/auth/logout", { method: "POST" });
        clearSession();
        closeModal();
      };
    }
    const exportButton = document.getElementById("auth-export");
    if (exportButton) {
      exportButton.onclick = async function () {
        const response = await nativeFetch("/api/auth/export");
        if (!response.ok) { modalError(t("auth.export_failed", "导出失败")); return; }
        const data = await response.json();
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
        const link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = "mystic-council-account-export.json";
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(function () { URL.revokeObjectURL(link.href); }, 2000);
      };
    }
    const remove = document.getElementById("auth-delete");
    if (remove) {
      remove.onclick = async function () {
        if (!window.confirm(t("auth.delete_confirm", "确定注销账号并永久删除全部数据？此操作不可恢复。"))) return;
        const result = await apiJson("/api/auth/account", { method: "DELETE" });
        if (!result.ok) { modalError(result.data.detail || t("auth.delete_failed", "删除失败")); return; }
        clearSession();
        closeModal();
        window.location.href = "/";
      };
    }
  }

  /* ---------------- 402 柔和付费墙 ---------------- */

  function ensurePaywall() {
    if (state.paywall) return state.paywall;
    const overlay = document.createElement("div");
    overlay.className = "paywall-overlay hidden";
    overlay.id = "paywall-overlay";
    overlay.addEventListener("click", function (event) {
      if (event.target === overlay) overlay.classList.add("hidden");
    });
    state.paywall = overlay;
    document.body.appendChild(overlay);
    return overlay;
  }

  function showPaywall(data) {
    data = data || {};
    const overlay = ensurePaywall();
    const required = data.required == null ? "—" : data.required;
    const balance = data.balance == null ? (state.wallet ? state.wallet.balance : "—") : data.balance;
    const pack = data.recommended_pack || "starter";
    const packNames = { starter: "Starter · $9.99 / 100", oracle: "Oracle · $19.99 / 260", blueprint: "Blueprint · $39.99 / 600" };
    overlay.innerHTML =
      '<div class="paywall-card" role="dialog" aria-modal="true" aria-label="' + esc(t("paywall.title", "Credits 不足")) + '">' +
      '<button type="button" class="auth-close" id="paywall-close" aria-label="' + esc(t("auth.close", "关闭")) + '">×</button>' +
      '<div class="paywall-glyph">✦</div>' +
      "<h3>" + esc(t("paywall.title", "这次推演需要更多 Credits")) + "</h3>" +
      '<p class="hint">' + esc(t("paywall.body", "你的余额不足以开启本次议会或推演。充值是一次性点数包，无自动续费。")) + "</p>" +
      '<div class="paywall-figures">' +
      '<div><span>' + esc(t("paywall.required", "本次需要")) + "</span><strong>" + esc(required) + "</strong></div>" +
      '<div><span>' + esc(t("paywall.balance", "当前余额")) + "</span><strong>" + esc(balance) + "</strong></div>" +
      "</div>" +
      '<p class="paywall-recommend">' + esc(t("paywall.recommended", "推荐套餐")) + "：<b>" + esc(packNames[pack] || pack) + "</b></p>" +
      '<div class="paywall-actions">' +
      '<a class="btn primary" href="/pricing">' + esc(t("paywall.cta", "查看充值套餐")) + "</a>" +
      '<button type="button" class="btn ghost" id="paywall-later">' + esc(t("paywall.later", "稍后再说")) + "</button>" +
      "</div></div>";
    overlay.classList.remove("hidden");
    const close = document.getElementById("paywall-close");
    if (close) close.onclick = function () { overlay.classList.add("hidden"); };
    const later = document.getElementById("paywall-later");
    if (later) later.onclick = function () { overlay.classList.add("hidden"); };
  }

  /* ---------------- 全局 fetch：自动会话 + 402 拦截 ---------------- */

  window.fetch = async function (resource, options) {
    let url;
    try {
      url = new URL(resource instanceof Request ? resource.url : resource, location.href);
    } catch (err) {
      return nativeFetch(resource, options);
    }
    const isApi = url.origin === location.origin && url.pathname.indexOf("/api/") === 0;
    const isAuthApi = url.pathname.indexOf("/api/auth/") === 0;
    if (isApi && !isAuthApi) { await ensureSession(); }
    const response = await nativeFetch(resource, options);
    if (isApi && response.status === 402) {
      try {
        const payload = await response.clone().json();
        showPaywall(payload);
      } catch (err) { showPaywall({}); }
    }
    return response;
  };

  /* ---------------- 初始化 ---------------- */

  async function init() {
    try {
      const providers = await apiJson("/api/auth/providers");
      if (providers.ok) state.providers = providers.data;
    } catch (err) { /* 使用默认值 */ }
    await ensureSession();
    renderSlots();
    document.addEventListener("mystic:langchange", function () {
      renderSlots();
      if (state.modal && !state.modal.classList.contains("hidden")) renderModal();
    });
    document.addEventListener("mystic:authchange", function () {
      renderSlots();
    });
  }

  window.MysticAuth = {
    state: state,
    open: openModal,
    close: closeModal,
    showPaywall: showPaywall,
    refresh: refreshWallet,
    ensureSession: ensureSession,
    // 兼容旧页面调用名（avatar.js 曾使用全局 checkAuth）
    checkAuth: ensureSession,
    isLoggedIn: function () { return !!state.user; },
    logout: async function () { await apiJson("/api/auth/logout", { method: "POST" }); clearSession(); },
  };

  init();
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", renderSlots);
  } else {
    renderSlots();
  }
})();
