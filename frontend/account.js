"use strict";
const $ = (selector) => document.querySelector(selector);
const formatTime = ts => new Date(ts * 1000).toLocaleString("zh-CN");

async function api(path, method = "GET", body) {
  const r = await Auth.request("/api/v1/auth/" + path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const result = await r.json();
  if (!r.ok) throw new Error(result.detail || "操作失败");
  return result;
}

function action(label, fn) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "badge btn-plain";
  button.textContent = label;
  button.onclick = async () => {
    button.disabled = true;
    try { await fn(); }
    catch (err) { alert(err.message); }
    finally { button.disabled = false; }
  };
  return button;
}

function row(label) {
  const el = document.createElement("div");
  el.className = "security-row";
  const name = document.createElement("span");
  name.textContent = label;
  el.append(name);
  return el;
}

async function loadSessions() {
  const list = await api("sessions");
  $("#sessions").replaceChildren(...list.map(session => {
    const self = session.sid === Auth.user.session_id;
    const item = row((self ? "当前会话 · " : "") + formatTime(session.created) + " 登录，" +
                     formatTime(session.expires) + " 到期");
    if (!self) item.append(action("撤销", async () => {
      await api("sessions/" + session.sid, "DELETE");
      await loadSessions();
    }));
    return item;
  }));
}

async function loadUsers() {
  const list = await api("users");
  $("#users").replaceChildren(...list.map(user => {
    const item = row(user.username + (user.active ? "" : " · 已停用"));
    const select = $("#roles").cloneNode(true);
    select.removeAttribute("id");
    select.setAttribute("aria-label", user.username + " 的角色");
    select.value = user.role;
    select.disabled = user.id === Auth.user.id;
    item.append(select);
    if (!select.disabled) {
      const update = async body => {
        await api("users/" + user.id, "PATCH", body);
        await loadUsers();
      };
      item.append(action("保存角色", async () => {
        if (select.value !== user.role && confirm("确认修改 " + user.username + " 的角色？")) {
          await update({ role: select.value });
        }
      }), action(user.active ? "停用" : "启用", async () => {
        if (confirm("确认更改 " + user.username + " 的账号状态？")) {
          await update({ active: !user.active });
        }
      }));
    }
    return item;
  }));
}

function bindForm(form, path, done) {
  form.onsubmit = async event => {
    event.preventDefault();
    const feedback = form.querySelector(".feedback");
    const button = form.querySelector("button");
    feedback.textContent = "";
    button.disabled = true;
    try {
      await api(path, "POST", Object.fromEntries(new FormData(form)));
      form.reset();
      feedback.textContent = "操作成功";
      await done();
    } catch (err) { feedback.textContent = err.message; }
    finally { button.disabled = false; }
  };
}

document.addEventListener("credit-ready", async () => {
  $("#signOutAll").onclick = () => Auth.logout(true);
  bindForm($("#changePassword"), "change-password", Auth.signedOut);
  try {
    await loadSessions();
    if (Auth.can("users")) {
      bindForm($("#createUser"), "users", loadUsers);
      await loadUsers();
    }
  } catch (err) { alert(err.message); }
});
