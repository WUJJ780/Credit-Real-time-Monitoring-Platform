"use strict";

// Node.js 内置测试框架。用最小 DOM 替身检查真实渲染函数，不访问网络。
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function loadScript(name, bindings = {}) {
  const context = vm.createContext({
    URLSearchParams,
    location: { search: "" },
    document: { addEventListener() {} },
    Auth: { can: () => true },
    ...bindings,
  });
  const script = fs.readFileSync(path.join(__dirname, "..", "frontend", name), "utf8");
  vm.runInContext(script, context);
  return context;
}

test("申请卡片按文本渲染动态字段", () => {
  const payload = '<img src=x onerror="alert(1)">';
  const context = loadScript("app.js", {
    app: {
      application_id: payload,
      status: "COMPLETED",
      elapsed_ms: 12,
      stage: "finalize",
      final_decision: {
        decision: "APPROVED",
        final_amount: payload,
        final_rate: payload,
        reasons: [payload],
        stage_results: { [payload]: payload },
      },
      audit_events: [{ ts: payload, agent: payload, message: payload }],
    },
  });
  const html = vm.runInContext("cardHTML(app, true)", context);
  assert.match(html, /&lt;img/);
  assert.doesNotMatch(html, /<img/i);
  assert.doesNotMatch(html, /onerror="/);
});

test("助手仅渲染当前支持的本地申请入口", () => {
  const appended = [];
  const log = { appendChild: (element) => appended.push(element), scrollHeight: 0 };
  const context = loadScript("chat.js", {
    document: {
      addEventListener() {},
      createElement: () => ({}),
      querySelector: () => log,
    },
    requestAnimationFrame: (fn) => fn(),
  });
  for (const url of ["javascript:alert(1)", "//example.invalid", "https://example.invalid", "/account"]) {
    context.action = { type: "navigate", url };
    vm.runInContext("appendAction(action)", context);
  }
  assert.equal(appended.length, 0);
  context.action = { type: "navigate", url: "/submit", label: '<img src=x>' };
  vm.runInContext("appendAction(action)", context);
  assert.equal(appended.length, 1);
  assert.match(appended[0].innerHTML, /href="\/submit"/);
  assert.match(appended[0].innerHTML, /&lt;img/);
  assert.doesNotMatch(appended[0].innerHTML, /<img/);
});

test("助手回答保留轻量 Markdown 并转义原始 HTML", () => {
  const context = loadScript("chat.js", { message: "**测试**\n<script>bad()</script>" });
  const html = vm.runInContext("mdRender(message)", context);
  assert.match(html, /<b>测试<\/b>/);
  assert.match(html, /&lt;script&gt;/);
  assert.doesNotMatch(html, /<script>/);
});
