"use strict";

// 访问令牌仅在本页内存中。刷新凭据由浏览器通过 HttpOnly Cookie 发送。
const Auth = (() => {
  const root = "/api/v1/auth";
  const channel = typeof BroadcastChannel === "function" ? new BroadcastChannel("credit-session") : null;
  let access, user, pending;
  let leaving = false;

  function leave() {
    if (leaving) return;
    leaving = true;
    access = null;
    document.body.replaceChildren();
    location.replace("/login");
  }

  if (channel) channel.onmessage = () => { if (user) leave(); };
  window.addEventListener("pageshow", (event) => { if (event.persisted) location.reload(); });

  async function renew() {
    const headers = { "X-Credit-Refresh": "1" };
    if (user) headers["X-Credit-Session"] = user.session_id;
    const r = await fetch(root + "/refresh", { method: "POST", headers, cache: "no-store" });
    if (r.status === 401 || r.status === 403) {
      leave();
      throw new Error("请重新登录");
    }
    if (!r.ok) throw new Error("会话服务暂不可用");
    const data = await r.json();
    access = data.access_token;
    user = data.user;
  }

  function refresh() {
    // 同一页合并并发请求，支持 Web Locks 的浏览器还会跨标签串行轮换。
    if (!pending) {
      const task = navigator.locks ? navigator.locks.request("credit-refresh", renew) : renew();
      pending = task.finally(() => { pending = null; });
    }
    return pending;
  }

  async function request(path, options = {}) {
    const url = new URL(path, location.origin);
    if (url.origin !== location.origin || !url.pathname.startsWith("/api/v1/") || leaving) {
      throw new Error("请求地址或会话无效");
    }
    const send = () => {
      const headers = new Headers(options.headers);
      headers.set("Authorization", "Bearer " + access);
      return fetch(url, { ...options, headers, cache: "no-store", redirect: "error" });
    };
    const sent = access;
    let r = await send();
    if (r.status === 401) {
      if (sent === access) await refresh();
      r = await send();
      if (r.status === 401) leave();
    }
    return r;
  }

  async function logout(all = false) {
    try {
      const r = await request(root + (all ? "/logout-all" : "/logout"), { method: "POST" });
      if (!r.ok) throw new Error();
      signedOut();
    } catch {
      if (!leaving) alert("注销失败，请检查连接并重试。");
    }
  }

  function signedOut() {
    channel?.postMessage("changed");
    leave();
  }

  async function login(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const message = document.getElementById("loginMessage");
    const button = form.querySelector("button");
    button.disabled = true;
    message.textContent = "正在验证…";
    try {
      const r = await fetch(root + "/login", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.fromEntries(new FormData(form))),
      });
      if (!r.ok) {
        message.textContent = r.status === 401 ? "用户名或密码错误，或账号不可用"
          : (await r.json()).detail || "登录失败";
        return;
      }
      channel?.postMessage("changed");
      location.replace("/");
    } catch {
      message.textContent = "连接失败，请检查网络后重试。";
    } finally {
      button.disabled = false;
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    const form = document.getElementById("loginForm");
    if (form) {
      form.addEventListener("submit", login);
      return;
    }
    try {
      await refresh();
      const permission = document.body.dataset.permission;
      if (permission && !can(permission)) {
        location.replace("/");
        return;
      }
      document.querySelectorAll("[data-require]").forEach(el => {
        if (!can(el.dataset.require)) el.hidden = true;
      });
      document.body.classList.remove("auth-pending");
      document.dispatchEvent(new Event("credit-ready"));
    } catch {
      if (leaving) return;
      document.body.classList.remove("auth-pending");
      document.body.textContent = "无法恢复登录状态，请检查网络并刷新页面。";
    }
  });

  function can(permission) { return !!user?.permissions.includes(permission); }
  return { request, logout, signedOut, can, get user() { return user; } };
})();
