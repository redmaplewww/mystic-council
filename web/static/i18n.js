/* 玄学议会 · 轻量 i18n 运行时（零构建、零依赖）
 * 语言优先级：URL ?lang= > localStorage.mystic_lang > navigator.language（非 zh* 默认 en）
 * 用法：
 *   静态文案：<h2 data-i18n="nav.council">问事开议</h2>
 *   占位符：<input data-i18n-placeholder="app.chat_placeholder" placeholder="…">
 *   标题：  <button data-i18n-title="common.close" title="关闭">
 *   富文本：<p data-i18n-html="landing.hero_sub">
 *   切换器：<button data-lang-toggle>EN / 中文</button>
 * 请求层可直接读取 window.MysticI18n.locale 并附带 locale 参数。
 */
(function () {
  "use strict";

  var scriptEl = document.currentScript;
  var base = "";
  if (scriptEl && scriptEl.src) {
    base = scriptEl.src.replace(/i18n\.js(?:[?#].*)?$/, "");
  }

  var STORAGE_KEY = "mystic_lang";
  var state = { lang: "zh", dict: {}, ready: false, listeners: [] };

  function normalize(lang) {
    return lang === "en" ? "en" : "zh";
  }

  function fromUrl() {
    try {
      var q = new URLSearchParams(window.location.search).get("lang");
      return q ? normalize(q) : null;
    } catch (e) {
      return null;
    }
  }

  function fromStorage() {
    try {
      var v = localStorage.getItem(STORAGE_KEY);
      return v ? normalize(v) : null;
    } catch (e) {
      return null;
    }
  }

  function fromBrowser() {
    var nav = (navigator.language || "zh").toLowerCase();
    return nav.indexOf("zh") === 0 ? "zh" : "en";
  }

  function detect() {
    return fromUrl() || fromStorage() || fromBrowser();
  }

  function t(key, fallback) {
    var value = state.dict[key];
    return value === undefined || value === null || value === ""
      ? (fallback === undefined ? key : fallback)
      : value;
  }

  function apply(root) {
    var scope = root || document;
    scope.querySelectorAll("[data-i18n]").forEach(function (el) {
      el.textContent = t(el.getAttribute("data-i18n"), el.textContent);
    });
    scope.querySelectorAll("[data-i18n-html]").forEach(function (el) {
      el.innerHTML = t(el.getAttribute("data-i18n-html"), el.innerHTML);
    });
    scope.querySelectorAll("[data-i18n-placeholder]").forEach(function (el) {
      el.setAttribute("placeholder", t(el.getAttribute("data-i18n-placeholder"), el.getAttribute("placeholder") || ""));
    });
    scope.querySelectorAll("[data-i18n-title]").forEach(function (el) {
      el.setAttribute("title", t(el.getAttribute("data-i18n-title"), el.getAttribute("title") || ""));
    });
    scope.querySelectorAll("[data-i18n-aria-label]").forEach(function (el) {
      el.setAttribute("aria-label", t(el.getAttribute("data-i18n-aria-label"), el.getAttribute("aria-label") || ""));
    });
  }

  function syncToggles() {
    document.querySelectorAll("[data-lang-toggle]").forEach(function (el) {
      el.textContent = t("nav.lang_toggle", state.lang === "zh" ? "EN / 中文" : "中文 / EN");
      el.setAttribute("aria-label", state.lang === "zh" ? "Switch to English" : "切换到中文");
      el.classList.toggle("is-en", state.lang === "en");
    });
  }

  function setDocumentLang() {
    document.documentElement.lang = state.lang === "en" ? "en" : "zh-CN";
  }

  function emit() {
    var detail = { lang: state.lang, dict: state.dict };
    state.listeners.forEach(function (fn) {
      try { fn(detail); } catch (e) { /* 监听器失败不影响主流程 */ }
    });
    try {
      document.dispatchEvent(new CustomEvent("mystic:langchange", { detail: detail }));
    } catch (e) { /* 旧浏览器忽略 */ }
  }

  function loadDict(lang) {
    var url = base + "i18n/" + lang + ".json";
    return fetch(url, { cache: "no-cache" }).then(function (res) {
      if (!res.ok) throw new Error("i18n load failed: " + res.status);
      return res.json();
    });
  }

  function setLang(lang, opts) {
    var next = normalize(lang);
    opts = opts || {};
    state.lang = next;
    setDocumentLang();
    try { localStorage.setItem(STORAGE_KEY, next); } catch (e) { /* 隐私模式 */ }
    if (opts.persistUrl !== false) {
      try {
        var url = new URL(window.location.href);
        url.searchParams.set("lang", next);
        window.history.replaceState(null, "", url.toString());
      } catch (e) { /* file:// 等环境忽略 */ }
    }
    var ready = loadDict(next).then(function (dict) {
      state.dict = dict || {};
      state.ready = true;
      apply();
      syncToggles();
      emit();
      return state.dict;
    }).catch(function () {
      state.dict = state.dict || {};
      apply();
      syncToggles();
      emit();
      return state.dict;
    });
    return ready;
  }

  function toggle() {
    return setLang(state.lang === "zh" ? "en" : "zh");
  }

  function bindToggles() {
    document.querySelectorAll("[data-lang-toggle]").forEach(function (el) {
      if (el.dataset.i18nToggleBound) return;
      el.dataset.i18nToggleBound = "1";
      el.addEventListener("click", function (ev) {
        ev.preventDefault();
        toggle();
      });
    });
  }

  function init() {
    state.lang = detect();
    setDocumentLang();
    bindToggles();
    return setLang(state.lang);
  }

  window.MysticI18n = {
    get locale() { return state.lang; },
    get ready() { return state.ready; },
    t: t,
    apply: apply,
    setLang: setLang,
    toggle: toggle,
    onChange: function (fn) { if (typeof fn === "function") state.listeners.push(fn); return fn; },
    init: init
  };
  window.__mysticLocale = function () { return state.lang; };

  // 先同步确定语言：页面脚本在 DOMContentLoaded 之前调用 locale() 也能拿到正确值，
  // 避免 ?lang=en / localStorage=en 时动态内容先按中文渲染。
  state.lang = detect();
  setDocumentLang();

  function boot() {
    init();
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", function () {
        bindToggles();
        apply();
        syncToggles();
      });
    }
  }

  boot();

  // bfcache 返回（浏览器直接恢复旧 DOM）时重新应用当前语言。
  window.addEventListener("pageshow", function (event) {
    if (event.persisted) init();
  });
})();
