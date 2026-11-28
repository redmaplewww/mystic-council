/* 本地工作区：自动恢复档案和会话。 */
let currentUser = null;
let localSessionPromise = null;
const sessionFetch = window.fetch.bind(window);

async function openLocalWorkspace() {
  try {
    const response = await sessionFetch("api/auth/local", { method: "POST" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "无法恢复本地档案");
    currentUser = data.user;
    const userName = document.getElementById("user-name");
    const userBar = document.getElementById("user-bar");
    if (userName) userName.textContent = "本地空间";
    if (userBar) userBar.classList.remove("hidden");
    return true;
  } catch (error) {
    localSessionPromise = null;
    let notice = document.getElementById("local-session-error");
    if (!notice) {
      notice = document.createElement("p");
      notice.id = "local-session-error";
      notice.className = "hint";
      notice.setAttribute("role", "alert");
      document.querySelector("main").prepend(notice);
    }
    notice.textContent = "本地空间连接失败，请刷新页面重试。" + error.message;
    return false;
  }
}

function checkAuth() {
  localSessionPromise ??= openLocalWorkspace();
  return localSessionPromise;
}

window.fetch = async (resource, options) => {
  const url = new URL(resource instanceof Request ? resource.url : resource, location.href);
  if (url.origin === location.origin && url.pathname.startsWith("/api/") && !url.pathname.startsWith("/api/auth/")) {
    if (!await checkAuth()) throw new Error("本地空间尚未连接，请刷新重试。");
  }
  return sessionFetch(resource, options);
};

checkAuth();
